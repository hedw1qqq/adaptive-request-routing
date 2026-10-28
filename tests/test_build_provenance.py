"""Synthetic Git/build evidence, no scientific observations."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import json
import time
from unittest.mock import patch

from scripts.build_provenance import prepare_snapshot, bounded_command, build_image, save_document, source_inventory, ProvenanceError


def git(root, *args):
    return subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True).stdout


def repository(parent):
    root = parent / 'repo'; root.mkdir()
    git(root, 'init', '-b', 'main')
    (root/'source.txt').write_bytes(b'committed\n')
    git(root, 'add', 'source.txt')
    git(root, '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', 'commit', '-m', 'fixture')
    return root, git(root, 'rev-parse', 'HEAD').decode().strip()


class BuildProvenanceTests(unittest.TestCase):
    def test_git_replace_cannot_change_committed_source_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); repo, original = repository(parent)
            (repo/'source.txt').write_bytes(b'replacement\n'); git(repo, 'add', '.')
            git(repo, '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', 'commit', '-m', 'replacement')
            replacement = git(repo, 'rev-parse', 'HEAD').decode().strip()
            git(repo, 'replace', original, replacement)
            output = parent/'evidence'
            result = prepare_snapshot(repo, original, output)
            self.assertEqual(result['commit'], original)
            self.assertEqual((output/'source/source.txt').read_bytes(), b'committed\n')

    def test_failed_document_sync_does_not_publish_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'build-provenance.json'
            with patch('scripts.build_provenance.os.fsync', side_effect=OSError('synthetic IO')):
                with self.assertRaises(OSError): save_document(path, dict(status='built'))
            self.assertFalse(path.exists())

    def test_snapshot_mode_or_extra_directory_mutation_rejected(self):
        for mutation in ['mode', 'directory']:
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as tmp:
                parent = Path(tmp); repo, commit = repository(parent)
                output = parent/'evidence'; result = prepare_snapshot(repo, commit, output)
                path = output/'source/source.txt'; original_mode = path.stat().st_mode
                try:
                    if mutation == 'mode': path.chmod(0o444)
                    else: (output/'source/extra').mkdir()
                    with self.assertRaises(ProvenanceError): source_inventory(output/'source', result['source_files'])
                finally: path.chmod(original_mode)

    def test_build_binds_inspected_id_and_retains_false_scientific_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); repo, _ = repository(parent)
            (repo/'infra').mkdir()
            project = Path(__file__).resolve().parents[1]
            for name in ['Dockerfile', 'infra/images.lock.json', 'toolchain.lock.json']:
                (repo/name).write_bytes((project/name).read_bytes())
            git(repo, 'add', '.')
            git(repo, '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', 'commit', '-m', 'build fixture')
            commit = git(repo, 'rev-parse', 'HEAD').decode().strip()
            output = parent/'evidence'; prepared = prepare_snapshot(repo, commit, output)
            calls = []
            image_id = 'sha256:'+'a'*64
            with patch('scripts.build_provenance.bounded_command') as no_command:
                with self.assertRaises(ProvenanceError):
                    build_image(output, prepared | {'commit': '0'*40}, context='synthetic-context')
                no_command.assert_not_called()
            def command(argv, **options):
                calls.append(argv)
                if 'build' in argv:
                    Path(argv[argv.index('--iidfile')+1]).write_text(image_id+'\n', 'utf-8')
                    return b'synthetic build stdout\n', b'synthetic build stderr\n'
                if 'version' in argv: return b'{"Client":{"Version":"synthetic"},"Server":{"Version":"synthetic"}}', b''
                if 'info' in argv: return b'"synthetic-daemon"\n', b''
                image = dict(Id=image_id, Os='linux', Architecture='amd64', Config=dict(Labels={
                    'org.opencontainers.image.revision': commit,
                    'dev.arr.source_inventory_sha256': prepared['source_inventory_sha256']}))
                return json.dumps([image]).encode(), b''
            with patch('scripts.build_provenance.bounded_command', side_effect=command):
                result = build_image(output, prepared, context='synthetic-context')
            self.assertEqual(result['status'], 'built')
            self.assertEqual(result['image_id'], image_id)
            self.assertFalse(result['compiler_verified'])
            self.assertFalse(result['h1_eligible'])
            self.assertFalse(result['research_results'])
            build = next(c for c in calls if 'build' in c)
            self.assertIn('linux/amd64', build)
            self.assertTrue((output/'build-provenance.json').exists())
            self.assertEqual((output/'build.stdout').read_bytes(), b'synthetic build stdout\n')

    def test_failed_build_never_publishes_built_proof(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); repo, commit = repository(parent)
            output = parent/'evidence'; prepared = prepare_snapshot(repo, commit, output)
            with self.assertRaises(ProvenanceError): build_image(output, prepared, context='synthetic-context')
            self.assertFalse((output/'build-provenance.json').exists())
            self.assertTrue((output/'snapshot-provenance.json').exists())
    def test_snapshot_uses_committed_bytes_even_in_dirty_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); repo, commit = repository(parent)
            (repo/'source.txt').write_bytes(b'dirty\n')
            (repo/'untracked.txt').write_bytes(b'untracked\n')
            output = parent/'evidence'
            report = prepare_snapshot(repo, commit, output)
            self.assertEqual((output/'source/source.txt').read_bytes(), b'committed\n')
            self.assertFalse((output/'source/untracked.txt').exists())
            self.assertEqual((repo/'source.txt').read_bytes(), b'dirty\n')
            self.assertTrue(report['checkout_dirty'])
            self.assertFalse(report['source_dirty'])
            self.assertFalse(report['research_results'])
            self.assertFalse(report['compiler_verified'])
            self.assertEqual(report['commit'], commit)
            self.assertEqual(report['status'], 'prepared')
            self.assertEqual(report['source_files'][0]['sha256'], hashlib.sha256(b'committed\n').hexdigest())

    def test_existing_foreign_output_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); repo, commit = repository(parent)
            output = parent/'foreign'; output.mkdir(); (output/'keep').write_bytes(b'foreign')
            with self.assertRaises(ProvenanceError): prepare_snapshot(repo, commit, output)
            self.assertEqual((output/'keep').read_bytes(), b'foreign')

    def test_byte_file_and_commit_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); repo, commit = repository(parent)
            for i, options in enumerate([dict(max_bytes=1), dict(max_files=0)]):
                with self.subTest(options=options), self.assertRaises(ProvenanceError):
                    prepare_snapshot(repo, commit, parent/f'output-{i}', **options)
            with self.assertRaises(ProvenanceError): prepare_snapshot(repo, 'HEAD', parent/'ambiguous')

    def test_git_export_transformation_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); repo, _ = repository(parent)
            (repo/'.gitattributes').write_text('source.txt export-ignore\n', 'utf-8')
            git(repo, 'add', '.gitattributes')
            git(repo, '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', 'commit', '-m', 'fixture')
            commit = git(repo, 'rev-parse', 'HEAD').decode().strip()
            with self.assertRaises(ProvenanceError): prepare_snapshot(repo, commit, parent/'evidence')

    def test_secret_source_refused_without_echo(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp); repo, _ = repository(parent)
            credential = 'ghp_'+'x'*36
            (repo/'secret.txt').write_text(credential, 'utf-8')
            git(repo, 'add', 'secret.txt')
            git(repo, '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.invalid', 'commit', '-m', 'fixture')
            commit = git(repo, 'rev-parse', 'HEAD').decode().strip()
            with self.assertRaises(ProvenanceError) as error: prepare_snapshot(repo, commit, parent/'evidence')
            self.assertNotIn(credential, str(error.exception))

    def test_command_output_and_timeout_are_bounded(self):
        with self.assertRaises(ProvenanceError):
            bounded_command([sys.executable, '-c', "print('x'*10000)"], max_stdout=128)
        with self.assertRaises(ProvenanceError):
            bounded_command([sys.executable, '-c', 'import time; time.sleep(10)'], timeout=.1)

    def test_failed_command_retains_actual_exit_code_and_exact_streams(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix=Path(tmp)/'attempt'
            with self.assertRaises(ProvenanceError) as caught:
                bounded_command([sys.executable,'-c',"import sys;sys.stdout.write('out');sys.stderr.write('err');sys.exit(7)"],evidence_prefix=prefix)
            self.assertEqual(getattr(caught.exception,'returncode',None),7)
            self.assertEqual(prefix.with_suffix('.stdout').read_bytes(),b'out')
            self.assertEqual(prefix.with_suffix('.stderr').read_bytes(),b'err')

    def test_inherited_pipe_does_not_extend_timeout_until_descendant_exit(self):
        program = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(2)']); time.sleep(10)"
        start = time.monotonic()
        with self.assertRaises(ProvenanceError): bounded_command([sys.executable, '-c', program], timeout=.1)
        self.assertLess(time.monotonic()-start, 1.5)
