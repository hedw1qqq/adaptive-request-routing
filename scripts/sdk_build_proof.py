"""Read retained SDK build evidence without rebuilding or executing its binary."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile

from scripts import sdk_dependency as dependency
from scripts.artifact_retention import index_bytes, safe_path, source_file, require
from scripts.build_provenance import bounded_document, bounded_command
from scripts.build_k6_clock_spike import verify_stream
from scripts.image_binary_provenance import file_digest, document

PIN = dependency.mono.PIN
LIMIT = 72 << 20
INPUTS = {'builder.py': 'scripts/build_k6_clock_spike.py',
          'arr_clock_spike.go': 'tools/k6-clock-spike/arr_clock_spike.go',
          'arr_clock_spike_test.go': 'tools/k6-clock-spike/arr_clock_spike_test.go',
          'selftest.mjs': 'tools/k6-clock-spike/selftest.mjs'}


def object_hash(kind, data):
    return hashlib.sha1(kind.encode() + b' ' + str(len(data)).encode() + b'\0' + data,
                        usedforsecurity=False).hexdigest()


def tree_hash(records):
    root = {}
    for row in records:
        require(isinstance(row, dict) and row.keys() == {'path', 'mode', 'blob', 'bytes', 'sha256'} and
                row['mode'] in ('100644', '100755', '120000') and type(row['bytes']) is int and
                0 <= row['bytes'] <= LIMIT and re.fullmatch('[0-9a-f]{40}', row['blob']) and
                re.fullmatch('[0-9a-f]{64}', row['sha256']), 'SDK tree record mismatch')
        parts = safe_path(row['path']).parts
        node = root
        for part in parts[:-1]:
            node = node.setdefault(part, {})
            require(isinstance(node, dict), 'SDK tree path collision')
        require(parts[-1] not in node, 'SDK tree duplicate/path collision')
        node[parts[-1]] = (row['mode'], row['blob'])
    def digest(node):
        body = b''
        for name, value in sorted(node.items(), key=lambda pair:
                (pair[0] + ('/' if isinstance(pair[1], dict) else '')).encode('utf-8')):
            mode, sha = ('40000', digest(value)) if isinstance(value, dict) else value
            body += mode.encode() + b' ' + name.encode('utf-8') + b'\0' + bytes.fromhex(sha)
        return object_hash('tree', body)
    return digest(root)


def verify_archive(root, records, pin=PIN):
    require(isinstance(records, list) and 0 < len(records) <= 5000 and
            sum(r['bytes'] for r in records) <= 64 << 20, 'SDK tree budget exceeded')
    with source_file(root / 'sdk-commit.raw') as stream:
        commit = stream.read(65537)
    require(len(commit) <= 65536 and object_hash('commit', commit) == pin, 'SDK commit object mismatch')
    match = re.match(rb'tree ([0-9a-f]{40})\n', commit)
    require(match is not None and tree_hash(records) == match[1].decode(), 'SDK root tree mismatch')
    with source_file(root / 'sdk-source.tar.gz') as stream:
        require((root / 'sdk-source.tar.gz').stat().st_size <= 32 << 20, 'SDK archive too large')
        with gzip.GzipFile(fileobj=stream) as compressed:
            raw = compressed.read(LIMIT + 1)
    require(len(raw) <= LIMIT, 'SDK archive expanded budget exceeded')
    expected = {r['path']: r for r in records}
    seen = set()
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as archive:
        for count, member in enumerate(archive, 1):
            require(count <= 6500, 'SDK archive entry budget exceeded')
            name = member.name.rstrip('/') if member.isdir() else member.name
            safe_path(name)
            if member.isdir():
                continue
            require(name in expected and name not in seen, 'SDK archive file set mismatch')
            row = expected[name]
            if row['mode'] == '120000':
                require(name == 'CLAUDE.md' and member.issym() and member.linkname == 'AGENTS.md',
                        'SDK archive unexpected link')
                data = member.linkname.encode('utf-8')
            else:
                require(member.isfile() and member.size == row['bytes'] and
                        member.mode in ((0o755, 0o775) if row['mode'] == '100755' else (0o644, 0o664)),
                        'SDK archive member type/size/mode mismatch')
                data = archive.extractfile(member).read(row['bytes'] + 1)
            require(len(data) == row['bytes'] and object_hash('blob', data) == row['blob'] and
                    hashlib.sha256(data).hexdigest() == row['sha256'], 'SDK archived blob mismatch')
            seen.add(name)
    require(seen == expected.keys(), 'SDK archive missing source')
    return match[1].decode()


def verify_buildinfo(info):
    require(isinstance(info, dict) and info.get('GoVersion') == 'go1.27.2' and
            info.get('Path') == 'go.k6.io/k6/v2' and isinstance(info.get('Main'), dict) and
            info['Main'].get('Path') == 'go.k6.io/k6/v2' and
            info['Main'].get('Version') == 'v2.0.0-20260921150552-e0887846143a+dirty',
            'SDK module/compiler identity mismatch')
    settings = {}
    require(isinstance(info.get('Settings'), list), 'SDK settings missing')
    for row in info['Settings']:
        require(isinstance(row, dict) and isinstance(row.get('Key'), str) and row['Key'] not in settings,
                'SDK duplicate/malformed setting')
        settings[row['Key']] = row['Value']
    expected = {'-buildmode': 'exe', '-compiler': 'gc', '-trimpath': 'true',
                '-tags': 'arrclock_spike', 'CGO_ENABLED': '0', 'GOOS': 'linux', 'GOARCH': 'amd64',
                'GOAMD64': 'v1', 'vcs': 'git', 'vcs.revision': PIN, 'vcs.modified': 'true'}
    require(all(settings.get(k) == v for k, v in expected.items()), 'SDK build settings mismatch')
    return info


def verify_commands(root, build, record):
    intent = bounded_document(root / 'intent.json')
    compiler = bounded_document(root / 'compiler-observation.json')
    selection = bounded_document(root / 'compiler-selection.json')
    daemon = bounded_document(root / 'docker-before.json')
    require(compiler['GOVERSION'] == 'go1.27.2' and compiler['GOOS'] == 'linux' and
            compiler['GOARCH'] == 'amd64' and selection['requested_version'] == '1.27.2' and
            selection['selected'] == compiler, 'SDK compiler observation mismatch')
    tool = compiler['GOROOT'] + '/bin/go'
    argv = intent['argv']
    require(isinstance(argv, list) and len(argv) == 8 and all(isinstance(v, str) for v in argv) and
            argv[1].endswith('/workspace/scripts/build_k6_clock_spike.py') and
            argv[2:5] == ['--sdk', record['sdk_path'], '--output'] and
            argv[5].endswith('/workspace/experiment-data/sdk-build') and argv[6:] == ['--go', tool] and
            intent['source_commit'] == record['source_commit'] and intent['sdk_commit'] == PIN and
            intent['compiler_sha256'] == record['compiler_sha256'] and
            re.fullmatch('[0-9a-f]{64}', intent['compiler_sha256']) and intent['research_results'] is False and
            intent['environment_controls'] == dict(GOTOOLCHAIN='local', GOWORK='off', GOENV='off', GOFLAGS='',
                CGO_ENABLED='0', DOCKER_CONTEXT=daemon['context'], GIT_NO_REPLACE_OBJECTS='1'),
            'SDK build intent/compiler controls mismatch')
    command_rows = bounded_document(build / 'commands.json')
    labels = ['unit-test', 'build', 'go-build-info', 'binary-version', 'native', 'docker',
              'docker-inspect', 'docker-remove', 'docker-after']
    require(command_rows['research_results'] is False and
            [r['label'] for r in command_rows['records']] == labels and
            all(type(r['returncode']) is int and r['returncode'] == 0 and
                type(r['elapsed_ns']) is int and r['elapsed_ns'] > 0 for r in command_rows['records']),
            'SDK build/fixture command failed or missing')
    commands = {r['label']: r['command'] for r in command_rows['records']}
    require(commands['unit-test'] == [tool, 'test', '-mod=vendor', '-p', '2', '-trimpath', '-tags=arrclock_spike',
            '.', '-run', '^TestARRClock', '-count=1', '-v'] and
            commands['build'] == [tool, 'build', '-mod=vendor', '-p', '2', '-trimpath', '-tags=arrclock_spike',
                '-ldflags=-X go.k6.io/k6/v2/internal/build.BuildOrigin=arrclock-feasibility', '-o',
                argv[5] + '/k6-clock-spike', '.'], 'SDK build/test arguments mismatch')
    require(commands['go-build-info'] == [tool, 'version', '-m', argv[5] + '/k6-clock-spike'] and
            commands['binary-version'] == [argv[5] + '/k6-clock-spike', 'version'] and
            not (root / 'builder.stderr').read_bytes() and
            bounded_document(root / 'builder.stdout')['status'] == 'feasibility_observed',
            'SDK build result mismatch')
    flags = ['run', '--quiet', '--no-usage-report', '--summary-mode', 'disabled',
             '--log-format=json', '--log-output=stdout']
    require(commands['native'] == [argv[5] + '/k6-clock-spike', *flags, argv[5] + '/selftest.mjs'],
            'SDK native fixture arguments mismatch')
    docker = commands['docker']
    require(isinstance(docker, list) and len(docker) >= 4 and
            re.fullmatch('arr-clockspike-[0-9a-f]{12}', docker[3]), 'SDK fixture owner missing')
    owner = docker[3]
    lock = bounded_document(root / 'workspace/infra/images.lock.json')
    require(docker == ['docker', 'run', '--name', owner, '--label', 'arr.clock-spike=' + owner,
            '--network', 'none', '--read-only', '--cpus', '2', '--memory', '2g', '--env', 'GOMAXPROCS=4',
            '--mount', 'type=bind,source=' + argv[5] + ',target=/diag,readonly', '--entrypoint',
            '/diag/k6-clock-spike', lock['images']['runtime']['reference'], *flags, '/diag/selftest.mjs'] and
            commands['docker-inspect'] == ['docker', 'inspect', owner], 'SDK Docker fixture arguments mismatch')
    inspected = bounded_document(build / 'docker-inspect.stdout', 1 << 20)
    require(isinstance(inspected, list) and len(inspected) == 1 and inspected[0]['Name'] == '/' + owner and
            inspected[0]['Config']['Labels'].get('arr.clock-spike') == owner and
            commands['docker-remove'] == ['docker', 'rm', '-f', inspected[0]['Id']] and
            commands['docker-after'] == ['docker', 'ps', '-aq', '--filter', 'label=arr.clock-spike=' + owner] and
            not (build / 'docker-after.stdout').read_bytes().strip(), 'SDK owned fixture cleanup mismatch')


def proof_hashes(root, sdk):
    names = ['report.json', 'intent.json', 'compiler-observation.json', 'compiler-selection.json', 'docker-before.json',
             'sdk-files-before.json', 'sdk-files-after.json', 'builder.stdout', 'builder.stderr',
             'repository/snapshot-provenance.json', 'repository/source.tar']
    files = [(root / name) for name in names]
    files += [sdk / 'sdk-source.tar.gz', sdk / 'sdk-commit.raw']
    build = root / 'workspace/experiment-data/sdk-build'
    files += list(build.iterdir())
    files += [root / 'workspace' / name for name in (*INPUTS.values(), 'infra/images.lock.json')]
    require(len(files) <= 96, 'SDK proof file budget exceeded')
    return {str(path): file_digest(path, 128 << 20) for path in files}


def verify(repo, rebuild_root, sdk_root, dependency_root, *, go='go'):
    from scripts.committed_source import verify_committed_source
    root, sdk = Path(rebuild_root).absolute(), Path(sdk_root).absolute()
    hashes = proof_hashes(root, sdk)
    record = bounded_document(root / 'report.json')
    require(record['kind'] == 'committed_sdk_rebuild_probe' and record['status'] == 'rebuild_observed' and
            record['sdk_commit'] == PIN and record['rebuild_matches_original'] is True and
            record['docker_identity_unchanged'] is True and record['cleanup_verified'] is True and
            all(record[k] is False for k in dependency.FLAGS), 'incomplete/promoted SDK build probe')
    source = bounded_document(root / 'repository/snapshot-provenance.json', 8 << 20)
    source['artifact_sha256'] = {'source.tar': file_digest(root / 'repository/source.tar', LIMIT)}
    verify_committed_source(Path(repo).absolute(), root / 'repository', source)
    require(source['commit'] == record['source_commit'] and
            source['source_inventory_sha256'] == record['source_inventory_sha256'], 'SDK own source mismatch')
    before = bounded_document(root / 'sdk-files-before.json', 2 << 20)
    after = bounded_document(root / 'sdk-files-after.json', 2 << 20)
    require(before == after and len(before) == record['sdk_tree_files'] and
            sum(r['bytes'] for r in before) == record['sdk_tree_bytes'] and
            hashlib.sha256(index_bytes(before)).hexdigest() == record['sdk_files_sha256'], 'SDK pre/post tree mismatch')
    tree = verify_archive(sdk, before)
    build = root / 'workspace/experiment-data/sdk-build'
    verify_commands(root, build, record)
    manifest = bounded_document(build / 'manifest.json')
    require(manifest['kind'] == 'k6_clock_tool_file_manifest' and manifest['schema_version'] == 1 and
            manifest['research_results'] is False and manifest['independent_backup'] is False and
            0 < len(manifest['files']) < 64, 'SDK builder manifest mismatch')
    sums = ''
    names = set()
    for row in manifest['files']:
        name = row['path']
        require(re.fullmatch('[A-Za-z0-9_.-]+', name) and name not in names, 'unsafe/duplicate SDK payload')
        require((build / name).stat().st_size == row['bytes'] and
                file_digest(build / name, 128 << 20) == row['sha256'], 'SDK builder payload mismatch')
        names.add(name)
        sums += row['sha256'] + '  ' + name + '\n'
    require({p.name for p in build.iterdir()} == names | {'manifest.json', 'SHA256SUMS'} and
            sum(r['bytes'] for r in manifest['files']) == manifest['total_bytes'] and
            (build / 'SHA256SUMS').read_text('utf-8') == sums + file_digest(build / 'manifest.json', 1 << 20) + '  manifest.json\n',
            'SDK builder inventory/checksums mismatch')
    entries = {e['path']: e for e in source['source_files']}
    for retained, name in INPUTS.items():
        require(file_digest(build / retained, 1 << 20) == entries[name]['sha256'] ==
                file_digest(root / 'workspace' / name, 1 << 20), 'SDK committed build input mismatch')
    name = 'infra/images.lock.json'
    require(file_digest(root / 'workspace' / name, 1 << 20) == entries[name]['sha256'], 'SDK fixture image lock mismatch')
    observed = bounded_document(build / 'source-observation.json')
    tree_entries = {r['path']: r for r in before}
    require(observed['base_commit'] == PIN and observed['source_verified'] is False and
            observed['research_results'] is False and observed['builder_sha256'] == entries[INPUTS['builder.py']]['sha256'] and
            observed['selftest_sha256'] == entries[INPUTS['selftest.mjs']]['sha256'], 'SDK source observation mismatch')
    require(set(observed['worktree_sha256']) == {'arr_clock_spike.go', 'arr_clock_spike_test.go', 'go.mod', 'go.sum',
            'vendor/modules.txt', 'js/modules/modules.go', 'lib/executor/helpers.go', 'lib/executor/ramping_arrival_rate.go'},
            'SDK observed source set mismatch')
    for name, sha in observed['worktree_sha256'].items():
        require(sha == (entries[INPUTS[name]]['sha256'] if name in INPUTS else tree_entries[name]['sha256']),
                'SDK observed source hash mismatch')
    reference = dependency.verify(dependency_root)
    rebuilt = dependency.mono.descriptor(build / 'k6-clock-spike')
    require(reference['sha256'] == rebuilt['sha256'] == record['rebuilt_binary_sha256'] == record['original_binary_sha256'],
            'SDK dependency differs from clean rebuild')
    descriptor = bounded_document(build / 'report.json')
    for label in ('native', 'docker'):
        with source_file(build / (label + '.stdout')) as stream:
            raw = stream.read((1 << 20) + 1)
        require(len(raw) <= 1 << 20 and verify_stream(raw) == descriptor[label], 'SDK fixture evidence mismatch')
    raw, _ = bounded_command([go, 'version', '-m', '-json', str(build / 'k6-clock-spike')], max_stdout=1 << 20)
    verify_buildinfo(document(raw))
    require(proof_hashes(root, sdk) == hashes and dependency.verify(dependency_root) == reference,
            'SDK proof/dependency changed during verification')
    verify_committed_source(Path(repo).absolute(), root / 'repository', source)
    return dict(schema_version=1, protocol_version=2, kind='observed_sdk_build_verification',
                status='pass', scope='sdk_build_dependency_chain_only', sdk_build_verified=True,
                source_commit=source['commit'], sdk_commit=PIN, sdk_tree=tree,
                source_inventory_sha256=source['source_inventory_sha256'],
                sdk_tree_files=len(before), sdk_tree_bytes=sum(r['bytes'] for r in before),
                compiler_sha256=record['compiler_sha256'],
                committed_inputs={name: dict(bytes=entries[name]['bytes'], sha256=entries[name]['sha256'])
                                  for name in (*INPUTS.values(), 'infra/images.lock.json')},
                binary_sha256=reference['sha256'], descriptor_sha256=reference['descriptor_sha256'],
                input_sha256=hashes, **dependency.FLAGS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'rebuild-root', 'sdk-root', 'dependency-root'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--go', default='go')
    args = parser.parse_args()
    try:
        result = verify(args.repo, args.rebuild_root, args.sdk_root, args.dependency_root, go=args.go)
    except (ValueError, OSError, KeyError, TypeError, tarfile.TarError) as error:
        result = dict(status='fail', reason=str(error), **dependency.FLAGS)
    print(json.dumps(result, indent=2))
    return 0 if result['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
