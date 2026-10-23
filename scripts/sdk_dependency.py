"""One explicitly supplied local SDK dependency; integrity is not source/precision proof."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

from scripts import monotonic_reference as mono
from scripts.artifact_retention import (copy_exact, load_document, publish_directory,
                                       require, source_file, sync_directory)

MANIFEST = 'sdk-dependency.json'
FILES = {'k6-clock-spike', 'report.json', MANIFEST, 'checksums.sha256'}
FLAGS = dict(source_verified=False, accuracy_verified=False, research_results=False,
             independent_backup=False)


def identity(reference):
    """Never dereference locations recorded by a run on another machine."""
    require(isinstance(reference, dict) and
            reference.keys() == {'kind', 'clock_source', 'path', 'bytes', 'sha256',
                'descriptor_path', 'descriptor_sha256', 'reported_version',
                'base_k6_commit', 'go_version', 'source_verified'}, 'SDK reference keys mismatch')
    return {key: value for key, value in reference.items() if key not in ('path', 'descriptor_path')}


def document(path, limit=65536):
    with source_file(path) as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, 'SDK metadata exceeds bound')
    return load_document(raw.decode('utf-8')), raw


def write(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode('utf-8')


def stamps(root):
    require({p.name for p in root.iterdir()} == FILES, 'SDK dependency file set mismatch')
    values = {}
    for name in sorted(FILES):
        info = (root / name).lstat()
        require(stat.S_ISREG(info.st_mode) and
                not getattr(info, 'st_file_attributes', 0) & 0x400, 'nonregular SDK dependency payload')
        if name == 'k6-clock-spike' and os.name != 'nt':
            require(bool(info.st_mode & 0o111), 'SDK dependency executable mode mismatch')
        values[name] = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_mode)
    return values


def verify(root, expected=None):
    root = Path(root).absolute()
    require(root.resolve() == root and stat.S_ISDIR(root.lstat().st_mode) and
            not getattr(root.lstat(), 'st_file_attributes', 0) & 0x400,
            'SDK dependency must be an explicit regular directory')
    before = stamps(root)
    meta, raw = document(root / MANIFEST)
    require(isinstance(meta, dict) and meta.keys() == {'schema_version', 'kind', 'reference',
            'payloads', *FLAGS} and type(meta['schema_version']) is int and
            meta['schema_version'] == 1 and meta['kind'] == 'local_monotonic_sdk_dependency' and
            all(meta[k] is False for k in FLAGS), 'SDK dependency metadata mismatch')
    reference = mono.descriptor(root / 'k6-clock-spike')
    observed = identity(reference)
    require(encode(meta['reference']) == encode(observed), 'SDK dependency reference mismatch')
    if expected is not None:
        require(encode(identity(expected)) == encode(observed), 'SDK dependency does not match run reference')
    payloads = {
        'k6-clock-spike': dict(bytes=reference['bytes'], sha256=reference['sha256']),
        'report.json': dict(bytes=(root / 'report.json').stat().st_size,
                            sha256=reference['descriptor_sha256'])}
    require(meta['payloads'] == payloads, 'SDK dependency payload index mismatch')
    sums = ''.join(f'{sha}  {name}\n' for name, sha in sorted({
        **{name: record['sha256'] for name, record in payloads.items()},
        MANIFEST: hashlib.sha256(raw).hexdigest()}.items())).encode('ascii')
    with source_file(root / 'checksums.sha256') as stream:
        require(stream.read(4097) == sums, 'SDK dependency checksum index mismatch')
    require(stamps(root) == before, 'SDK dependency changed during verification')
    return reference


def capture(binary, destination):
    binary, destination = Path(binary).absolute(), Path(destination).absolute()
    reference = mono.descriptor(binary)
    parent = destination.parent
    require(parent.is_dir() and parent.resolve() == parent and not destination.exists() and
            not destination.is_symlink(), 'fresh SDK dependency destination required')
    source = binary.parent.resolve()
    require(source != destination and source not in destination.parents and
            destination not in source.parents, 'SDK source/destination overlap')
    with tempfile.TemporaryDirectory(prefix='.sdk-staging-', dir=parent) as temporary:
        staging = Path(temporary) / 'dependency'
        staging.mkdir()
        payloads = {}
        for name, original in [('k6-clock-spike', binary), ('report.json', binary.parent / 'report.json')]:
            with source_file(original) as inp:
                size = os.fstat(inp.fileno()).st_size
                with (staging / name).open('xb') as out:
                    copy_exact(inp, out, size)
                    out.flush()
                    os.fsync(out.fileno())
            if name == 'k6-clock-spike':
                (staging / name).chmod(0o755)
            payloads[name] = dict(bytes=size, sha256=reference[
                'sha256' if name == 'k6-clock-spike' else 'descriptor_sha256'])
        meta = dict(schema_version=1, kind='local_monotonic_sdk_dependency',
                    reference=identity(reference), payloads=payloads, **FLAGS)
        raw = encode(meta)
        write(staging / MANIFEST, raw)
        hashes = {name: value['sha256'] for name, value in payloads.items()}
        hashes[MANIFEST] = hashlib.sha256(raw).hexdigest()
        write(staging / 'checksums.sha256', ''.join(
            f'{sha}  {name}\n' for name, sha in sorted(hashes.items())).encode('ascii'))
        verify(staging, reference)
        mono.recheck(reference)
        sync_directory(staging)
        publish_directory(staging, destination)
        sync_directory(parent)
    return verify(destination, reference)


def audit(root, expected=None):
    """Missing evidence is UNKNOWN; supplied damaged evidence is FAIL."""
    if not Path(root).exists() and not Path(root).is_symlink():
        return dict(status='UNKNOWN', reason='SDK dependency not supplied/present', **FLAGS)
    try:
        reference = verify(root, expected)
        return dict(status='PASS', scope='local_dependency_integrity_only', reference=reference, **FLAGS)
    except (ValueError, OSError, TypeError, KeyError) as error:
        return dict(status='FAIL', reason=str(error), **FLAGS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('capture')
    create.add_argument('--binary', required=True)
    create.add_argument('--output', required=True)
    check = commands.add_parser('verify')
    check.add_argument('--root', required=True)
    check.add_argument('--reference', help='Explicit local run reference JSON; recorded paths are ignored')
    args = parser.parse_args()
    if args.command == 'capture':
        print(json.dumps(capture(args.binary, args.output), indent=2))
    else:
        expected = document(Path(args.reference))[0] if args.reference else None
        result = audit(args.root, expected)
        print(json.dumps(result, indent=2))
        return 0 if result['status'] == 'PASS' else 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
