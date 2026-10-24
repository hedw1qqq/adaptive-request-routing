"""Bounded immutable retention of raw artifacts. Never a scientific seal."""
import argparse
import ctypes
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys
import tempfile
import zipfile

MAX_FILES = 10000
MAX_BYTES = 1 << 30
CHUNK = 128 << 10
METADATA_BYTES = 8 << 20
INDEX = 'retention-manifest.json'
CHECKSUMS = 'checksums.sha256'
SECRET = re.compile(rb'(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|(?i:ARR_CLOCK_TOKEN["\s]*[:=]["\s]*[A-Za-z0-9_+/=-]{16,}|Bearer\s+[A-Za-z0-9_+/=-]{16,}))')


class RetentionError(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise RetentionError(reason)


def load_document(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, 'duplicate JSON key')
            value[key] = item
        return value
    def constant(_):
        raise RetentionError('nonfinite JSON number')
    def number(text):
        value = float(text)
        require(math.isfinite(value), 'nonfinite JSON number')
        return value
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant, parse_float=number)


def receipt_identity(value, relative, observed):
    require(isinstance(value, dict) and type(value.get('schema_version')) is int and value['schema_version'] == 1 and
            type(value.get('protocol_version')) is int and value['protocol_version'] == 2 and
            value.get('kind') in ('functional_batch_execution', 'functional_monotonic_batch_execution', 'owned_compose_functional_execution', 'native_functional_execution',
                                 'owned_compose_monotonic_functional_execution', 'native_monotonic_functional_execution'), 'unsupported retained receipt')
    if value['kind'] in ('functional_monotonic_batch_execution','owned_compose_monotonic_functional_execution', 'native_monotonic_functional_execution'):
        from scripts.validate_contracts import validate_document
        try:
            schema=('batch-monotonic-execution' if value['kind']=='functional_monotonic_batch_execution' else
                    'native-monotonic-execution' if value['kind'].startswith('native_') else 'compose-monotonic-execution')
            validate_document(schema, value)
        except (ValueError, TypeError, KeyError) as error:
            raise RetentionError('invalid monotonic retained receipt') from error
    require(value.get('status') in ('completed', 'invalid', 'invalid_limit', 'aborted'), 'active/unknown retained status')
    declared = value.get('artifact_sha256')
    require(isinstance(declared, dict), 'missing receipt payload hashes')
    base = PurePosixPath(relative).parent
    for name, sha in declared.items():
        safe_path(name)
        require(isinstance(sha, str) and re.fullmatch('[0-9a-f]{64}', sha), 'invalid receipt payload hash')
        path = (base / name).as_posix()
        require(name != 'execution-receipt.json' and path in observed and observed[path] == sha, 'receipt payload missing/hash mismatch')
    identity = dict(kind=value['kind'], status=value['status'], id=value.get('run_id', value.get('batch_id')))
    require(isinstance(identity['id'], str) and 0 < len(identity['id']) <= 128, 'invalid receipt identity')
    return identity


def publish_directory(source, destination):
    try:
        if os.name == 'nt':
            # Windows os.rename fails if dst exists, including an empty directory.
            os.rename(source, destination)
        elif sys.platform.startswith('linux'):
            library = ctypes.CDLL(None, use_errno=True)
            rename = getattr(library, 'renameat2', None)
            require(rename is not None, 'atomic no-replace directory publication unavailable')
            rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
            rename.restype = ctypes.c_int
            if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1) != 0:
                raise OSError(ctypes.get_errno(), 'renameat2 no-replace failed')
        else:
            raise RetentionError('unsupported atomic directory publication platform')
    except OSError as error:
        raise RetentionError('restore publication failed without overwrite') from error


def safe_path(name):
    require(isinstance(name, str) and name and len(name) <= 4096, 'invalid artifact path')
    require(not any(c in name for c in '\\:\x00\r\n?*|<>"'), 'unsafe artifact path')
    path = PurePosixPath(name)
    require(not path.is_absolute() and path.as_posix() == name and
            all(p not in ('', '.', '..') and not p.endswith((' ', '.')) for p in name.split('/')), 'unsafe artifact path')
    reserved = {'CON', 'PRN', 'AUX', 'NUL'} | {f'{p}{i}' for p in ('COM', 'LPT') for i in range(1, 10)}
    require(all(p.split('.')[0].upper() not in reserved for p in path.parts), 'reserved artifact path')
    return path


def path_set(names):
    spellings, files = {}, set()
    for name in names:
        parts = safe_path(name).parts
        require(name not in files, 'duplicate archive member')
        for i in range(1, len(parts) + 1):
            prefix = '/'.join(parts[:i])
            folded = prefix.casefold()
            require(folded not in spellings or spellings[folded] == prefix, 'case-aliased artifact path')
            require(i == len(parts) or prefix not in files, 'artifact file/directory collision')
            spellings[folded] = prefix
        require(not any(f.startswith(name + '/') for f in files), 'artifact file/directory collision')
        files.add(name)


def regular(info):
    return stat.S_ISREG(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400


def secret_name(name):
    base = PurePosixPath(name).name.casefold()
    require(base != '.env' and not base.startswith('.env.') and not base.endswith(('.key', '.pem')) and
            SECRET.search(name.encode('utf-8')) is None, 'secret filename')


def sync_directory(path):
    if os.name != 'nt':
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try: os.fsync(descriptor)
        finally: os.close(descriptor)


@contextmanager
def source_file(path):
    before = path.lstat()
    require(regular(before), 'nonregular/reparse source file')
    descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(descriptor, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        require(os.path.samestat(before, opened), 'source identity changed')
        yield stream
        after = os.fstat(stream.fileno())
        current = path.lstat()
        require(os.path.samestat(opened, current) and opened.st_size == after.st_size == current.st_size and
                opened.st_mtime_ns == after.st_mtime_ns == current.st_mtime_ns, 'source mutated during read')


def stream_hash(stream, name, limit):
    h, size, tail = hashlib.sha256(), 0, b''
    while chunk := stream.read(CHUNK):
        size += len(chunk)
        require(size <= limit, 'artifact byte budget exceeded')
        require(SECRET.search(tail + chunk) is None, f'credential pattern in {name}')
        tail = (tail + chunk)[-4096:]
        h.update(chunk)
    return size, h.hexdigest()


def copy_exact(source, target, size):
    remaining = size
    while remaining:
        chunk = source.read(min(CHUNK, remaining))
        require(chunk, 'artifact shortened while copying')
        target.write(chunk)
        remaining -= len(chunk)
    require(not source.read(1), 'artifact grew while copying')


class BoundedArchiveReader:
    """Fixed file extent and bounded individual reads, including stdlib EOCD reads."""
    def __init__(self, stream, max_bytes):
        self.stream = stream
        self.size = os.fstat(stream.fileno()).st_size
        require(self.size <= max_bytes + 4 * METADATA_BYTES, 'archive file exceeds bound')

    def tell(self):
        return self.stream.tell()

    def seek(self, offset, whence=0):
        position = offset + (0 if whence == 0 else self.tell() if whence == 1 else self.size)
        require(0 <= position <= self.size, 'archive seek outside fixed extent')
        return self.stream.seek(position)

    def read(self, size=-1):
        if size < 0: size = self.size - self.tell()
        require(size <= METADATA_BYTES, 'archive read exceeds metadata bound')
        return self.stream.read(min(size, self.size - self.tell()))

    def seekable(self):
        return True


def archive_preflight(stream, max_files):
    # _EndRecData is the bounded stdlib EOCD/ZIP64 decoder, checked against
    # CPython 3.12 and 3.10. The reader also caps its size=-1 calls.
    end = zipfile._EndRecData(stream)
    require(end is not None, 'missing archive directory')
    size, count = end[zipfile._ECD_SIZE], end[zipfile._ECD_ENTRIES_TOTAL]
    require(0 <= size <= METADATA_BYTES, 'archive directory exceeds metadata bound')
    require(0 <= count <= max_files + 2, 'archive member limit exceeded')
    start = end[zipfile._ECD_LOCATION] - size
    if end[zipfile._ECD_SIGNATURE] == zipfile.stringEndArchive64:
        start -= zipfile.sizeEndCentDir64 + zipfile.sizeEndCentDir64Locator
    stream.seek(start)
    data = stream.read(size)
    require(len(data) == size, 'truncated archive directory')
    offset, observed = 0, 0
    while offset < size:
        require(offset + zipfile.sizeCentralDir <= size, 'truncated archive directory entry')
        header = struct.unpack_from(zipfile.structCentralDir, data, offset)
        require(header[0] == zipfile.stringCentralDir, 'invalid archive directory entry')
        offset += zipfile.sizeCentralDir + sum(header[12:15])
        observed += 1
        require(observed <= max_files + 2 and offset <= size, 'archive directory entry limit exceeded')
    require(observed == count, 'archive directory count mismatch')
    stream.seek(0)


def limits(max_files, max_bytes):
    require(type(max_files) is int and 1 <= max_files <= 100000 and type(max_bytes) is int and
            1 <= max_bytes <= 1 << 40, 'invalid retention limits')


def inventory(root, *, max_files=MAX_FILES, max_bytes=MAX_BYTES, verify_receipts=True):
    """Hash a safe bounded tree; diagnostic callers may defer receipt semantics.

    Archive/restore/seal keep the strict default. With verify_receipts=False,
    receipt_identity stays None: the inventory is no receipt-validity proof.
    """
    limits(max_files, max_bytes)
    require(type(verify_receipts) is bool, 'invalid receipt verification option')
    root = Path(root).absolute()
    info = root.lstat()
    require(stat.S_ISDIR(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400, 'unsafe source directory')
    files, directories = [], 0
    def walk_error(_):
        raise RetentionError('unreadable source directory')
    for directory, dirs, names in os.walk(root, followlinks=False, onerror=walk_error):
        directories += len(dirs)
        require(directories <= max_files, 'artifact directory budget exceeded')
        for name in dirs:
            info = (Path(directory) / name).lstat()
            require(stat.S_ISDIR(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400, 'unsafe source directory')
        for name in names:
            path = Path(directory) / name
            rel = path.relative_to(root).as_posix()
            safe_path(rel)
            secret_name(rel)
            require(len(files) < max_files, 'artifact file budget exceeded')
            files.append((rel, path))
    files.sort()
    path_set([name for name, _ in files])
    entries, total = [], 0
    for name, path in files:
        with source_file(path) as stream:
            size, sha = stream_hash(stream, name, max_bytes - total)
        total += size
        entries.append(dict(path=name, bytes=size, sha256=sha))
    observed = {e['path']: e['sha256'] for e in entries}
    require('execution-receipt.json' in observed, 'retained root needs execution-receipt.json')
    identity = None
    for relative, path in files:
        if not verify_receipts or path.name != 'execution-receipt.json':
            continue
        with source_file(path) as stream:
            raw = stream.read((1 << 20) + 1)
        require(len(raw) <= 1 << 20 and hashlib.sha256(raw).hexdigest() == observed[relative], 'receipt changed/exceeds bound')
        value = load_document(raw.decode('utf-8'))
        found = receipt_identity(value, relative, observed)
        if relative == 'execution-receipt.json':
            identity = found
    return dict(schema_version=1, protocol_version=2, kind='retained_artifact_inventory',
                research_results=False, receipt_identity=identity, files=entries, total_bytes=total)


def index_bytes(index):
    return (json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def checksums(index, raw_index):
    rows = [f"{e['sha256']}  payload/{e['path']}\n" for e in index['files']]
    rows.append(f'{hashlib.sha256(raw_index).hexdigest()}  {INDEX}\n')
    return ''.join(rows).encode('utf-8')


def inspect_archive(bundle, *, max_files=MAX_FILES, max_bytes=MAX_BYTES, output=None):
    limits(max_files, max_bytes)
    try:
        with source_file(Path(bundle)) as file:
            reader = BoundedArchiveReader(file, max_bytes)
            archive_preflight(reader, max_files)
            return inspect_archive_contents(reader, max_files, max_bytes, output)
    except (OSError, zipfile.BadZipFile, KeyError, UnicodeError, ValueError, TypeError, RuntimeError, NotImplementedError, struct.error) as error:
        if isinstance(error, RetentionError):
            raise
        raise RetentionError('invalid retention archive') from error


def inspect_archive_contents(reader, max_files, max_bytes, output):
    with zipfile.ZipFile(reader) as source:
        members = source.infolist()
        require(len(members) <= max_files + 2, 'archive member limit exceeded')
        path_set([m.filename for m in members])
        for member in members:
            mode = member.external_attr >> 16
            require(not member.is_dir() and not stat.S_ISLNK(mode) and
                    (stat.S_IFMT(mode) in (0, stat.S_IFREG)), 'archive special member')
            require(0 <= member.file_size <= max_bytes, 'archive member exceeds byte budget')
        require(sum(m.file_size for m in members) <= max_bytes + 16 * (1 << 20), 'archive exceeds byte budget')
        require(source.getinfo(INDEX).file_size <= 8 << 20 and source.getinfo(CHECKSUMS).file_size <= 8 << 20, 'archive index exceeds bound')
        raw_index = source.read(INDEX)
        index = load_document(raw_index.decode('utf-8'))
        require(set(index) == {'schema_version', 'protocol_version', 'kind', 'research_results', 'receipt_identity', 'files', 'total_bytes'} and
                type(index['schema_version']) is int and index['schema_version'] == 1 and type(index['protocol_version']) is int and index['protocol_version'] == 2 and index['kind'] == 'retained_artifact_inventory' and index['research_results'] is False, 'unsupported retention inventory')
        require(isinstance(index['files'], list) and 0 < len(index['files']) <= max_files, 'invalid inventory files')
        names, total = [], 0
        for entry in index['files']:
            require(set(entry) == {'path', 'bytes', 'sha256'} and type(entry['bytes']) is int and 0 <= entry['bytes'] <= max_bytes and
                    isinstance(entry['sha256'], str) and re.fullmatch('[0-9a-f]{64}', entry['sha256']), 'invalid inventory entry')
            safe_path(entry['path']); secret_name(entry['path']); names.append('payload/' + entry['path']); total += entry['bytes']
        path_set(names)
        observed = {e['path']: e['sha256'] for e in index['files']}
        require('execution-receipt.json' in observed, 'archive root receipt missing')
        require(total == index['total_bytes'] and total <= max_bytes, 'inventory size mismatch')
        require(set(m.filename for m in members) == set(names) | {INDEX, CHECKSUMS}, 'undeclared/missing archive member')
        require(source.read(CHECKSUMS) == checksums(index, raw_index), 'checksum index mismatch')
        for entry in index['files']:
            member = source.getinfo('payload/' + entry['path'])
            require(member.file_size == entry['bytes'], 'archive length mismatch')
            if output is not None:
                path = output / entry['path']; path.parent.mkdir(parents=True, exist_ok=True)
                with source.open(member) as stream, path.open('xb') as target:
                    copy_exact(stream, target, entry['bytes'])
                    target.flush(); os.fsync(target.fileno())
            with source.open(member) as stream:
                size, sha = stream_hash(stream, entry['path'], entry['bytes'])
            require(size == entry['bytes'] and sha == entry['sha256'], 'payload checksum mismatch')
            if PurePosixPath(entry['path']).name == 'execution-receipt.json':
                require(entry['bytes'] <= 1 << 20, 'archive receipt exceeds bound')
                value = load_document(source.read(member).decode('utf-8'))
                found = receipt_identity(value, entry['path'], observed)
                if entry['path'] == 'execution-receipt.json':
                    require(found == index['receipt_identity'], 'archive receipt identity mismatch')
        return index


def verify_archive(bundle, **options):
    return inspect_archive(bundle, **options)


def archive(root, destination, *, max_files=MAX_FILES, max_bytes=MAX_BYTES):
    root, destination = Path(root).absolute(), Path(destination).absolute()
    require(not destination.exists(), 'archive destination exists')
    require(not destination.is_relative_to(root), 'archive destination inside source')
    before = inventory(root, max_files=max_files, max_bytes=max_bytes)
    descriptor, temporary = tempfile.mkstemp(prefix='.arr-retain-', suffix='.zip', dir=destination.parent)
    try:
        with os.fdopen(descriptor, 'w+b') as stream:
            with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as target:
                for entry in before['files']:
                    with source_file(root / entry['path']) as source, target.open('payload/' + entry['path'], 'w', force_zip64=True) as output:
                        copy_exact(source, output, entry['bytes'])
                raw_index = index_bytes(before)
                target.writestr(INDEX, raw_index); target.writestr(CHECKSUMS, checksums(before, raw_index))
            stream.flush(); os.fsync(stream.fileno())
        require(inventory(root, max_files=max_files, max_bytes=max_bytes) == before, 'source changed while archiving')
        require(verify_archive(temporary, max_files=max_files, max_bytes=max_bytes) == before, 'archive verification mismatch')
        os.link(temporary, destination)
        sync_directory(destination.parent)
    except OSError as error:
        raise RetentionError('archive publication failed without overwrite') from error
    finally:
        os.unlink(temporary)
    return before


def restore(bundle, destination, *, max_files=MAX_FILES, max_bytes=MAX_BYTES):
    destination = Path(destination).absolute()
    require(not destination.exists(), 'restore destination exists')
    index = verify_archive(bundle, max_files=max_files, max_bytes=max_bytes)
    # Staging contains only this invocation's files. Publication moves the whole
    # verified tree atomically and refuses even an existing empty destination.
    with tempfile.TemporaryDirectory(prefix='.arr-restore-', dir=destination.parent) as tmp:
        stage = Path(tmp) / 'payload'; stage.mkdir(mode=0o700)
        inspect_archive(bundle, max_files=max_files, max_bytes=max_bytes, output=stage)
        require(inventory(stage, max_files=max_files, max_bytes=max_bytes) == index, 'restored inventory mismatch')
        for directory, _, _ in os.walk(stage, topdown=False): sync_directory(directory)
        publish_directory(stage, destination)
        sync_directory(destination.parent)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('inventory', 'archive', 'verify', 'restore'))
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--max-files', type=int, default=MAX_FILES)
    parser.add_argument('--max-bytes', type=int, default=MAX_BYTES)
    args = parser.parse_args()
    options = dict(max_files=args.max_files, max_bytes=args.max_bytes)
    if args.operation == 'inventory': result = inventory(args.input, **options)
    elif args.operation == 'verify': result = verify_archive(args.input, **options)
    else:
        require(args.output is not None, 'output required')
        result = (archive if args.operation == 'archive' else restore)(args.input, args.output, **options)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (RetentionError, OSError, ValueError) as error:
        reason = str(error) if isinstance(error, RetentionError) else 'IO/format failure'
        print('artifact-retention: ' + reason, file=sys.stderr)
        raise SystemExit(1)
