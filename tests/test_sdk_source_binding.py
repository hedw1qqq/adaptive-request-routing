"""SDK execution/source evidence contracts; fixtures are not research results."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import tarfile
import unittest
from unittest.mock import patch

from scripts.source_binding import verify_owned_app_chain, verify_generator_execution, bind_source
from scripts.source_options import validate_evidence, add_sdk_arguments, attach_sdk
from scripts.sdk_binding import evidence_state, verify_sdk_binding


def fixture():
    image = 'sha256:' + 'a' * 64
    build = dict(context='synthetic', daemon_id='daemon', image_id=image)
    receipt = dict(run_id='synthetic', project='arr-run-' + '1' * 12, cleanup_verified=True)
    config = dict(replicas=dict(endpoints=[dict(id='replica-1')]))
    services = {name: dict(image=image, platform='linux/amd64', entrypoint=['/' + role],
                          command=['synthetic'], volumes=[]) for name, role in
                [('router', 'router'), ('clock-relay', 'clock-relay'), ('replica-1', 'replica')]}
    command = ['run', '--config', '/data/k6-config.json', '--quiet', '--no-usage-report',
               '--new-machine-readable-summary=false', '--log-format=json', '--log-output=stdout',
               '/work/load/monotonic-bound-workload.mjs']
    reference = dict(path='/foreign-machine/sdk/k6')
    services['generator'] = dict(entrypoint=['/arr-k6'], command=command, volumes=[
        dict(type='bind', target='/data', source='/owned/input', read_only=True),
        dict(type='bind', target='/work/load', source='/owned/input/load', read_only=True),
        dict(type='bind', target='/arr-k6', source=reference['path'], read_only=True)])
    ids = {name: f'{i:064x}' for i, name in enumerate(services, 1)}
    base = dict(run_id=receipt['run_id'], project=receipt['project'], context='synthetic', daemon_id='daemon')
    ownership = [base | dict(phase='created', creation_verified=True, container_ids=ids),
                 base | dict(phase='removed', cleanup_verified=True, container_ids={}, network_ids={})]
    settings = [dict(service=name, container_id=ids[name], image_id=image, read_only=True, source_paths_match=True,
                     **{k: value[k] for k in ('entrypoint', 'command')})
                for name, value in services.items()]
    container = dict(container_id=ids['generator'], image_id=image, service='generator', role='generator',
                     run_id=receipt['run_id'], project=receipt['project'], started_utc='2026-10-13T00:00:00Z')
    states = [dict(context='synthetic', daemon_id='daemon', inspection=dict(path='/arr-k6', args=command, container=container))]
    return build, receipt, config, dict(services=services), ownership, settings, states, reference


class SDKSourceBindingTests(unittest.TestCase):
    def test_sdk_desired_mount_and_actual_execution_both_required(self):
        build, receipt, config, spec, ownership, settings, states, ref = fixture()
        verify_owned_app_chain(build, build, receipt, config, spec, ownership, settings, monotonic=True, reference=ref)
        verify_generator_execution(build, receipt, spec, settings, states, monotonic=True)
        for mode in ('entrypoint', 'writable', 'path', 'mount_target', 'extra_mount', 'legacy_js', 'unobserved'):
            with self.subTest(mode=mode):
                desired, actual = deepcopy(spec), deepcopy(states)
                generator = desired['services']['generator']
                if mode == 'entrypoint': generator['entrypoint'] = ['k6']
                elif mode == 'writable': generator['volumes'][-1]['read_only'] = False
                elif mode == 'path': generator['volumes'][-1]['source'] = '/other/k6'
                elif mode == 'mount_target': generator['volumes'][-1]['target'] = '/k6'
                elif mode == 'extra_mount': generator['volumes'].append(dict(type='bind', source='/other', target='/work', read_only=True))
                elif mode == 'legacy_js': generator['command'][-1] = '/work/load/workload.mjs'
                elif mode == 'unobserved': actual[0]['inspection']['path'] = 'k6'
                with self.assertRaises(ValueError):
                    verify_owned_app_chain(build, build, receipt, config, desired, ownership, settings, monotonic=True, reference=ref)
                    verify_generator_execution(build, receipt, desired, settings, actual, monotonic=True)
        with self.assertRaises(ValueError): verify_generator_execution(build, receipt, spec, settings, states)

    def test_actual_sdk_identity_arguments_and_start_are_checked(self):
        build, receipt, _, spec, _, settings, states, _ = fixture()
        for mode in ('args', 'image', 'container', 'daemon', 'start', 'empty'):
            with self.subTest(mode=mode):
                actual = deepcopy(states)
                if mode == 'args': actual[0]['inspection']['args'] = ['other']
                elif mode == 'image': actual[0]['inspection']['container']['image_id'] = 'sha256:' + 'b' * 64
                elif mode == 'container': actual[0]['inspection']['container']['container_id'] = 'f' * 64
                elif mode == 'daemon': actual[0]['daemon_id'] = 'other'
                elif mode == 'start': actual[0]['inspection']['container']['started_utc'] = ''
                else: actual = []
                with self.assertRaises(ValueError): verify_generator_execution(build, receipt, spec, settings, actual, monotonic=True)

    def test_sdk_settings_need_actual_entrypoint_command_and_readonly(self):
        build, receipt, config, spec, ownership, settings, _, ref = fixture()
        for mode in ('missing_entrypoint', 'wrong_entrypoint', 'missing_command', 'wrong_command', 'writable'):
            with self.subTest(mode=mode):
                changed = deepcopy(settings)
                actual = next(r for r in changed if r['service'] == 'generator')
                if mode == 'missing_entrypoint': actual.pop('entrypoint')
                elif mode == 'wrong_entrypoint': actual['entrypoint'] = ['k6']
                elif mode == 'missing_command': actual.pop('command')
                elif mode == 'wrong_command': actual['command'] = ['other']
                else: actual['read_only'] = False
                with self.assertRaises(ValueError):
                    verify_owned_app_chain(build, build, receipt, config, spec, ownership, changed, monotonic=True, reference=ref)

    def test_source_options_sdk_group_never_silently_dropped(self):
        base = {k: Path('synthetic') for k in ('repo', 'build_root', 'binary_root', 'runner_root')}
        sdk = dict(rebuild_root='rebuild', source_root='source', dependency_root='dependency')
        validate_evidence(base | dict(sdk_evidence=sdk))
        for value in ({}, dict(sdk_evidence=sdk), base | dict(sdk_evidence={}),
                      base | dict(sdk_evidence=sdk | dict(extra='x')),
                      base | dict(sdk_evidence=sdk | dict(source_root=None))):
            with self.subTest(value=value), self.assertRaises(ValueError): validate_evidence(value)
        parser = argparse.ArgumentParser()
        add_sdk_arguments(parser)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            attach_sdk(parser.parse_args(['--sdk-rebuild-root', 'x']), parser, base)
        args = parser.parse_args(['--sdk-rebuild-root', 'rebuild', '--sdk-source-root', 'source', '--sdk-dependency-root', 'dependency'])
        self.assertEqual(attach_sdk(args, parser, base)['sdk_evidence'], {k: Path(v) for k, v in sdk.items()})
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit): attach_sdk(args, parser, None)

    def test_absent_evidence_unknown_but_explicit_failed_or_invalid_build_not_unknown(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = {k: root / k for k in ('rebuild_root', 'source_root', 'dependency_root')}
            self.assertEqual(evidence_state(evidence)['status'], 'unknown')
            evidence['rebuild_root'].mkdir()
            report = evidence['rebuild_root'] / 'report.json'
            report.write_text(json.dumps(dict(kind='committed_sdk_rebuild_probe', status='failed')))
            self.assertEqual(evidence_state(evidence)['status'], 'fail')
            report.write_text('[]')
            with self.assertRaises(ValueError): evidence_state(evidence)

    def test_sdk_commit_may_differ_but_committed_inputs_must_match(self):
        evidence = dict(rebuild_root='rebuild', source_root='source', dependency_root='dependency')
        reference = dict(sha256='a' * 64, descriptor_sha256='b' * 64)
        report = dict(status='pass', sdk_build_verified=True, source_commit='c' * 40,
                      binary_sha256=reference['sha256'], descriptor_sha256=reference['descriptor_sha256'],
                      committed_inputs={'overlay.go': dict(bytes=20, sha256='d' * 64)})
        build = dict(commit='e' * 40, source_files=[dict(path='overlay.go', bytes=20, sha256='d' * 64)])
        with patch('scripts.sdk_binding.evidence_state', return_value=None), \
             patch('scripts.sdk_build_proof.verify', return_value=report), \
             patch('scripts.sdk_dependency.verify', return_value=reference):
            self.assertEqual(verify_sdk_binding('repo', evidence, reference, build), report)
            build['source_files'][0]['sha256'] = 'f' * 64
            with self.assertRaises(ValueError): verify_sdk_binding('repo', evidence, reference, build)

    def test_corrupt_sdk_tar_is_a_contract_failure(self):
        evidence = dict(rebuild_root='rebuild', source_root='source', dependency_root='dependency')
        with patch('scripts.sdk_binding.evidence_state', return_value=None), \
             patch('scripts.sdk_build_proof.verify', side_effect=tarfile.ReadError('damaged')):
            with self.assertRaisesRegex(ValueError, 'invalid SDK source archive'):
                verify_sdk_binding('repo', evidence, {}, {})

    def test_failed_app_build_is_not_masked_by_missing_sdk_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'build-failure.json').write_text('{}')
            (root / 'execution-receipt.json').write_text(json.dumps(dict(kind='owned_compose_monotonic_functional_execution')))
            sdk = {k: root / k for k in ('rebuild_root', 'source_root', 'dependency_root')}
            result = bind_source(root, root, root, root, root, sdk_evidence=sdk)
            self.assertEqual(result['status'], 'fail')
            self.assertEqual(result['reasons'], ['failed_source_capture'])

    def test_run_batch_and_canonical_cli_forward_same_sdk_group(self):
        from scripts import verify_run, batch_verification, canonical_manifest
        common = ['--input', 'synthetic-run', '--source-build-root', 'build', '--source-binary-root', 'binary',
                  '--source-runner-root', 'runner', '--sdk-rebuild-root', 'sdk-build',
                  '--sdk-source-root', 'sdk-source', '--sdk-dependency-root', 'sdk-dependency']
        cases = [(verify_run, 'verify_run', [], dict(gates={}), 0),
                 (batch_verification, 'verify_batch', ['audit'], dict(gates={}), 0),
                 (canonical_manifest, 'seal_run', ['seal'], dict(status='unsealed'), 1)]
        for module, function, prefix, result, expected_code in cases:
            with self.subTest(module=module.__name__):
                argv = [module.__name__, *prefix, *common]
                if module is canonical_manifest: argv += ['--output', 'synthetic-envelope']
                with patch('sys.argv', argv), patch.object(module, function, return_value=result) as action, \
                     redirect_stdout(io.StringIO()):
                    self.assertEqual(module.main(), expected_code)
                self.assertEqual(action.call_args.kwargs['source_evidence']['sdk_evidence'],
                                 dict(rebuild_root=Path('sdk-build'), source_root=Path('sdk-source'),
                                      dependency_root=Path('sdk-dependency')))


if __name__ == '__main__':
    unittest.main()
