"""Committed source snapshots and retained local Docker build evidence; no scientific seal."""
import argparse
import asyncio
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import stat
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

from scripts.artifact_retention import safe_path, path_set, secret_name, stream_hash, source_file, index_bytes, load_document, sync_directory

MAX_FILES = 2000
MAX_BYTES = 64 << 20
METADATA_BYTES = 2 << 20


class ProvenanceError(ValueError):
    pass


class CommandFailure(ProvenanceError):
    """Owned command failure; None means its final return code was unobserved."""
    def __init__(self, message, *, returncode=None):
        super().__init__(message)
        self.returncode=returncode


def require(value, reason):
    if not value: raise ProvenanceError(reason)


def bounded_command(argv, *, cwd=None, env=None, timeout=60, max_stdout=METADATA_BYTES, max_stderr=METADATA_BYTES, evidence_prefix=None):
    require(isinstance(argv, list) and argv and all(isinstance(s, str) and s and '\x00' not in s for s in argv), 'invalid command argv')
    require(0 < timeout <= 900 and 0 < max_stdout <= MAX_BYTES + (8 << 20) and 0 < max_stderr <= METADATA_BYTES, 'invalid command bounds')
    async def execute():
        loop = asyncio.get_running_loop()
        class Capture(asyncio.SubprocessProtocol):
            def __init__(self):
                self.closed = loop.create_future()
                self.buffers, self.reason = {1: bytearray(), 2: bytearray()}, None
            def connection_made(self, transport): self.transport = transport
            def pipe_data_received(self, fd, data):
                limit = max_stdout if fd == 1 else max_stderr
                remaining = limit-len(self.buffers[fd])
                self.buffers[fd].extend(data[:remaining])
                if len(data) > remaining:
                    self.reason = 'command output bound exceeded'
                    self.transport.close()
            def pipe_connection_lost(self, fd, error):
                if error is not None: self.reason = 'command pipe IO failure'
            def connection_lost(self, error):
                if error is not None: self.reason = 'command transport IO failure'
                if not self.closed.done(): self.closed.set_result(None)
        transport, protocol = await loop.subprocess_exec(Capture, *argv, cwd=cwd, env=env,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            try: await asyncio.wait_for(asyncio.shield(protocol.closed), timeout)
            except asyncio.TimeoutError:
                protocol.reason = 'command timeout'
                # Public subprocess transport close cancels pipe reads and kills
                # the owned root child; inherited descendant handles cannot hold
                # a blocking reader thread open. External build state is unknown.
                transport.close()
                try: await asyncio.wait_for(asyncio.shield(protocol.closed), 2)
                except asyncio.TimeoutError: protocol.reason = 'command root/pipe closure unconfirmed'
            stdout, stderr = bytes(protocol.buffers[1]), bytes(protocol.buffers[2])
            if evidence_prefix is not None:
                for suffix, data in [('.stdout', stdout), ('.stderr', stderr)]:
                    with Path(str(evidence_prefix)+suffix).open('xb') as target:
                        target.write(data); target.flush(); os.fsync(target.fileno())
            if protocol.reason is not None:
                raise CommandFailure(protocol.reason,returncode=transport.get_returncode())
            if transport.get_returncode()!=0:
                raise CommandFailure('command failed; output values withheld',returncode=transport.get_returncode())
            return stdout, stderr
        finally: transport.close()
    try:
        return asyncio.run(execute())
    except OSError as error:
        raise CommandFailure('command IO failure',returncode=None) from error


def git_command(repo, *args, **options):
    environment = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    return bounded_command(['git', '--no-replace-objects', '-C', str(repo), '-c', 'core.autocrlf=false', '-c', 'core.eol=lf', *args], env=environment, **options)[0]


def tree_entries(raw, max_files, max_bytes):
    require(raw.endswith(b'\x00'), 'invalid Git tree framing')
    entries, total = [], 0
    for record in raw[:-1].split(b'\x00'):
        fields, name = record.split(b'\t', 1)
        mode, kind, blob, size = fields.decode('ascii').split()
        name = name.decode('utf-8')
        safe_path(name); secret_name(name)
        require(mode in ('100644', '100755') and kind == 'blob' and re.fullmatch('[0-9a-f]{40}', blob), 'unsupported Git source entry')
        require(size.isdecimal(), 'invalid Git blob size')
        size = int(size); total += size
        require(len(entries) < max_files and total <= max_bytes, 'source file/byte bound exceeded')
        entries.append(dict(path=name, mode=mode, blob=blob, bytes=size))
    path_set([e['path'] for e in entries])
    require(entries, 'empty committed source')
    return entries


class BoundedTarReader(io.BytesIO):
    def read(self, size=-1):
        require(0 <= size <= MAX_BYTES, 'tar metadata read exceeds bound')
        return super().read(size)


def extract_snapshot(raw, entries, destination):
    expected = {e['path']: e for e in entries}
    seen, records = set(), []
    with tarfile.open(fileobj=BoundedTarReader(raw), mode='r|', bufsize=65536) as source:
        count = 0
        for member in source:
            count += 1
            require(count <= 3 * len(entries), 'tar member bound exceeded')
            name = member.name.rstrip('/') if member.isdir() else member.name
            safe_path(name)
            if member.isdir(): continue
            require(member.isfile() and name in expected and name not in seen, 'unexpected source archive member')
            entry = expected[name]
            require(member.size == entry['bytes'] and bool(member.mode & 0o111) == (entry['mode'] == '100755'), 'source archive size/mode mismatch')
            stream = source.extractfile(member)
            require(stream is not None, 'missing source archive body')
            data = stream.read(entry['bytes'] + 1)
            require(len(data) == entry['bytes'], 'source archive body size mismatch')
            blob = hashlib.sha1(b'blob '+str(len(data)).encode('ascii')+b'\x00'+data, usedforsecurity=False).hexdigest()
            require(blob == entry['blob'], 'Git archive differs from committed blob')
            # Scan before source bytes reach a Docker build context.
            _, digest = stream_hash(io.BytesIO(data), name, entry['bytes'])
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as output:
                output.write(data); output.flush(); os.fsync(output.fileno())
            path.chmod(0o755 if entry['mode'] == '100755' else 0o644)
            records.append(entry | dict(sha256=digest, host_mode=stat.S_IMODE(path.stat().st_mode)))
            seen.add(name)
    require(seen == expected.keys(), 'Git archive missing committed files')
    return sorted(records, key=lambda e: e['path'])


def source_inventory(source, expected):
    info = source.lstat()
    require(stat.S_ISDIR(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400, 'unsafe source root')
    directories = {str(parent) for e in expected for parent in PurePosixPath(e['path']).parents if str(parent) != '.'}
    actual = set()
    def walk_error(_): raise ProvenanceError('unreadable source directory')
    for root, dirs, files in os.walk(source, followlinks=False, onerror=walk_error):
        for name in dirs:
            path = Path(root)/name
            info = path.lstat()
            require(stat.S_ISDIR(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400 and
                    path.relative_to(source).as_posix() in directories, 'extra/unsafe source directory')
        for name in files:
            require(len(actual) < len(expected), 'extra source file')
            actual.add((Path(root)/name).relative_to(source).as_posix())
    observed = []
    for entry in expected:
        with source_file(source / entry['path']) as stream:
            size, digest = stream_hash(stream, entry['path'], entry['bytes'])
        require(size == entry['bytes'] and digest == entry['sha256'], 'committed snapshot changed')
        require(stat.S_IMODE((source/entry['path']).lstat().st_mode) == entry['host_mode'], 'source host mode changed')
        observed.append(entry['path'])
    require(actual == set(observed), 'source snapshot extra/missing file')
    return hashlib.sha256(index_bytes(expected)).hexdigest()


def save_document(path, value):
    path = Path(path)
    descriptor, name = tempfile.mkstemp(prefix='.arr-proof-', dir=path.parent)
    temporary = Path(name)
    published = False
    try:
        with os.fdopen(descriptor, 'wb') as output:
            output.write(index_bytes(value)); output.flush(); os.fsync(output.fileno())
        os.link(temporary, path)
        published = True
        sync_directory(path.parent)
    except OSError:
        if published and path.exists() and os.path.samestat(temporary.lstat(), path.lstat()): path.unlink()
        raise
    finally: temporary.unlink()


def prepare_snapshot(repo, commit, output, *, max_files=MAX_FILES, max_bytes=MAX_BYTES):
    require(isinstance(commit, str) and re.fullmatch('[0-9a-f]{40}', commit), 'full committed40hex SHA required')
    require(type(max_files) is int and 1 <= max_files <= MAX_FILES and type(max_bytes) is int and 1 <= max_bytes <= MAX_BYTES, 'invalid snapshot bounds')
    repo, output = Path(repo).absolute(), Path(output).absolute()
    require(not output.exists(), 'source output exists')
    try:
        require(git_command(repo, 'rev-parse', '--show-object-format').strip() == b'sha1', 'unsupported Git object format')
        require(git_command(repo, 'rev-parse', '--verify', commit+'^{commit}').decode('ascii').strip() == commit, 'commit does not resolve exactly')
        entries = tree_entries(git_command(repo, 'ls-tree', '-rlz', commit), max_files, max_bytes)
        dirty = bool(git_command(repo, 'status', '--porcelain=v1', '--untracked-files=normal'))
        output.mkdir(mode=0o700, exist_ok=False)
        source = output / 'source'; source.mkdir(mode=0o700)
        raw = git_command(repo, 'archive', '--format=tar', commit, max_stdout=max_bytes+(8 << 20))
        with (output/'source.tar').open('xb') as target:
            target.write(raw); target.flush(); os.fsync(target.fileno())
        files = extract_snapshot(raw, entries, source)
        report = dict(schema_version=1, protocol_version=2, kind='committed_build_provenance', research_results=False,
                      status='prepared', source_kind='git_commit_snapshot', commit=commit, source_dirty=False,
                      checkout_dirty=dirty, source_files=files, source_inventory_sha256=source_inventory(source, files),
                      source_tar_sha256=hashlib.sha256(raw).hexdigest(), git_version=git_command(repo, '--version').decode('utf-8').strip(),
                      compiler_verified=False, runtime_verified=False, resource_verified=False, h1_eligible=False, h2_eligible=False,
                      image_id=None, built_at_utc=None)
        save_document(output/'snapshot-provenance.json', report)
        return report
    except (OSError, ValueError, KeyError, UnicodeError, tarfile.TarError) as error:
        if isinstance(error, ProvenanceError): raise
        raise ProvenanceError('committed source preparation failed') from error


def retain_stream(output, name, data):
    path = output / name
    if path.exists(): require(path.read_bytes() == data, 'retained command stream mismatch')
    else:
        with path.open('xb') as target:
            target.write(data); target.flush(); os.fsync(target.fileno())
    return hashlib.sha256(data).hexdigest()


def bounded_document(path, limit=METADATA_BYTES):
    try:
        with source_file(path) as source:
            raw = source.read(limit+1)
        require(len(raw) <= limit, 'provenance document exceeds bound')
        return load_document(raw.decode('utf-8'))
    except (OSError, ValueError, UnicodeError, RecursionError) as error:
        if isinstance(error, ProvenanceError): raise
        raise ProvenanceError('invalid provenance document') from error


def build_image(output, prepared, *, context, timeout=600):
    output = Path(output).absolute()
    require(isinstance(context, str) and re.fullmatch('[A-Za-z0-9_.-]{1,128}', context), 'explicit Docker context required')
    require(prepared.get('status') == 'prepared' and prepared.get('source_dirty') is False and
            prepared.get('image_id') is None, 'fresh prepared source required')
    require(bounded_document(output/'snapshot-provenance.json', 8 << 20) == prepared,
            'prepared snapshot contract changed')
    source = output/'source'
    require(not any((output/name).exists() for name in ('image.id', 'build.stdout', 'build.stderr', 'build-provenance.json', 'build-failure.json')), 'build evidence already exists')
    try:
        digest = source_inventory(source, prepared['source_files'])
        require(digest == prepared['source_inventory_sha256'], 'prepared inventory binding mismatch')
        images = bounded_document(source/'infra/images.lock.json')
        toolchain = bounded_document(source/'toolchain.lock.json')
        require(images['schema_version'] == 1 and images['platform'] == toolchain['target'] == 'linux/amd64', 'unsupported pinned build platform')
        builder, runtime = [images['images'][key]['reference'] for key in ('builder', 'runtime')]
        require(all(re.fullmatch('[a-z0-9./_-]+@sha256:[0-9a-f]{64}', reference) for reference in (builder, runtime)), 'unpinned build image')
        require((source/'Dockerfile').is_file(), 'missing committed Dockerfile')
        base = ['docker', '--context', context]
        def daemon():
            value = load_document(bounded_command(base+['info', '--format', '{{json .ID}}'])[0].decode('utf-8'))
            require(isinstance(value, str) and 0 < len(value) <= 128, 'invalid Docker daemon identity')
            return value
        identity = daemon()
        version, _ = bounded_command(base+['version', '--format', '{{json .}}'])
        load_document(version.decode('utf-8'))
        retain_stream(output, 'docker-version.json', version)
        argv = base+['build', '--platform', 'linux/amd64', '--progress', 'plain', '--iidfile', str(output/'image.id'),
                     '--build-arg', 'GO_IMAGE='+builder, '--build-arg', 'RUNTIME_IMAGE='+runtime,
                     '--label', 'org.opencontainers.image.revision='+prepared['commit'],
                     '--label', 'dev.arr.source_inventory_sha256='+digest, '-f', str(source/'Dockerfile'), str(source)]
        save_document(output/'build-intent.json', dict(schema_version=1, protocol_version=2, research_results=False,
                      context=context, daemon_id=identity, commit=prepared['commit'], source_inventory_sha256=digest,
                      argv=argv, timeout_seconds=timeout))
        stdout, stderr = bounded_command(argv, timeout=timeout, evidence_prefix=output/'build')
        retain_stream(output, 'build.stdout', stdout); retain_stream(output, 'build.stderr', stderr)
        with source_file(output/'image.id') as source_id:
            raw_id = source_id.read(128)
        image_id = raw_id.decode('ascii').strip()
        require(re.fullmatch('sha256:[0-9a-f]{64}', image_id), 'invalid output image identity')
        raw_inspect, _ = bounded_command(base+['image', 'inspect', image_id])
        records = load_document(raw_inspect.decode('utf-8'))
        require(isinstance(records, list) and len(records) == 1, 'ambiguous built image')
        image = records[0]
        require(image['Id'] == image_id and image['Os'] == 'linux' and image['Architecture'] == 'amd64' and
                image['Config']['Labels']['org.opencontainers.image.revision'] == prepared['commit'] and
                image['Config']['Labels']['dev.arr.source_inventory_sha256'] == digest, 'built image mapping mismatch')
        require(daemon() == identity and source_inventory(source, prepared['source_files']) == digest, 'build daemon/source changed')
        retain_stream(output, 'image-inspect.json', raw_inspect)
        files = ['source.tar', 'snapshot-provenance.json', 'docker-version.json', 'build-intent.json',
                 'build.stdout', 'build.stderr', 'image.id', 'image-inspect.json']
        hashes = {}
        for name in files:
            with source_file(output/name) as stream:
                _, hashes[name] = stream_hash(stream, name, MAX_BYTES+(8 << 20))
        require(hashes['source.tar'] == prepared['source_tar_sha256'], 'source archive changed')
        report = prepared | dict(status='built', context=context, daemon_id=identity, platform='linux/amd64',
                                 builder_reference=builder, runtime_reference=runtime, image_id=image_id,
                                 requested_go_version=toolchain['go'], observed_binary_go_version=None,
                                 built_at_utc=datetime.now(timezone.utc).isoformat(), artifact_sha256=hashes)
        save_document(output/'build-provenance.json', report)
        return report
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, RecursionError) as error:
        if not (output/'build-failure.json').exists():
            save_document(output/'build-failure.json', dict(schema_version=1, protocol_version=2,
                          kind='committed_build_failure', research_results=False, status='failed',
                          commit=prepared.get('commit'), context=context, source_verified=False,
                          compiler_verified=False, runtime_verified=False, reason='build_contract_io_or_execution_failed'))
        if isinstance(error, ProvenanceError): raise
        raise ProvenanceError('build provenance failed; evidence retained') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path.cwd())
    parser.add_argument('--commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--build', action='store_true')
    parser.add_argument('--context')
    args = parser.parse_args()
    require(not args.build or args.context, '--build requires --context')
    report = prepare_snapshot(args.repo, args.commit, args.output)
    if args.build: report = build_image(args.output, report, context=args.context)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    try: main()
    except (ProvenanceError, OSError, ValueError):
        print('build-provenance: source/IO/contract/budget failure', file=sys.stderr)
        raise SystemExit(1)
