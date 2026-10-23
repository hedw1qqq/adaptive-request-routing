"""Git/archive/buildinfo negative vectors, with no SDK build or binary execution."""
from copy import deepcopy
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest

from scripts import sdk_build_proof as proof


def archive(root, *, content=b'package main\n', link='AGENTS.md', mode=0o644):
    values = [('main.go', '100644', content), ('CLAUDE.md', '120000', link.encode())]
    rows = [dict(path=name, mode=mode, bytes=len(data), blob=proof.object_hash('blob', data),
                 sha256=hashlib.sha256(data).hexdigest()) for name, mode, data in values]
    commit = ('tree ' + proof.tree_hash(rows) + '\nauthor fixture\n\nfixture\n').encode()
    (root / 'sdk-commit.raw').write_bytes(commit)
    with tarfile.open(root / 'sdk-source.tar.gz', 'w:gz') as target:
        for name, git_mode, data in values:
            member = tarfile.TarInfo(name)
            if git_mode == '120000':
                member.type = tarfile.SYMTYPE
                member.linkname = link
                target.addfile(member)
            else:
                member.mode = mode
                member.size = len(data)
                target.addfile(member, io.BytesIO(data))
    return rows, proof.object_hash('commit', commit)


def buildinfo():
    settings = {'-buildmode': 'exe', '-compiler': 'gc', '-trimpath': 'true', '-tags': 'arrclock_spike',
                'CGO_ENABLED': '0', 'GOOS': 'linux', 'GOARCH': 'amd64', 'GOAMD64': 'v1',
                'vcs': 'git', 'vcs.revision': proof.PIN, 'vcs.modified': 'true'}
    return dict(GoVersion='go1.27.2', Path='go.k6.io/k6/v2',
                Main=dict(Path='go.k6.io/k6/v2', Version='v2.0.0-20260921150552-e0887846143a+dirty'),
                Settings=[dict(Key=k, Value=v) for k, v in settings.items()])


class SDKBuildProofTests(unittest.TestCase):
    def test_archive_git_objects_and_link_are_data_not_extracted(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rows, pin = archive(root)
            self.assertEqual(proof.verify_archive(root, rows, pin), proof.tree_hash(rows))
            self.assertEqual(sorted(p.name for p in root.iterdir()), ['sdk-commit.raw', 'sdk-source.tar.gz'])

    def test_wrong_commit_tree_blob_missing_file_and_foreign_link(self):
        for mode in ('commit', 'blob', 'sha', 'size', 'missing', 'duplicate', 'path', 'link'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                rows, pin = archive(root, link='../../outside' if mode == 'link' else 'AGENTS.md')
                if mode == 'commit': pin = '0' * 40
                elif mode == 'blob': rows[0]['blob'] = '0' * 40
                elif mode == 'sha': rows[0]['sha256'] = '0' * 64
                elif mode == 'size': rows[0]['bytes'] += 1
                elif mode == 'missing': rows.pop()
                elif mode == 'duplicate': rows.append(deepcopy(rows[0]))
                elif mode == 'path': rows[0]['path'] = '../outside'
                with self.assertRaises(ValueError): proof.verify_archive(root, rows, pin)

    def test_corrupt_gzip_fails(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rows, pin = archive(root)
            (root / 'sdk-source.tar.gz').write_bytes(b'not gzip')
            with self.assertRaises((ValueError, OSError)): proof.verify_archive(root, rows, pin)

    def test_git_archive_group_write_preserves_git_mode_but_world_write_rejected(self):
        for mode in (0o664, 0o666, 0o4755):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                rows, pin = archive(root, mode=mode)
                if mode == 0o664:
                    proof.verify_archive(root, rows, pin)
                else:
                    with self.assertRaises(ValueError): proof.verify_archive(root, rows, pin)

    def test_tree_sorting_directory_and_executable_modes(self):
        rows = []
        for name, mode in [('a.c', '100644'), ('a/file', '100755'), ('z', '100644')]:
            rows.append(dict(path=name, mode=mode, bytes=0, blob=proof.object_hash('blob', b''),
                             sha256=hashlib.sha256(b'').hexdigest()))
        self.assertEqual(proof.tree_hash(rows), proof.tree_hash(list(reversed(rows))))
        changed = deepcopy(rows)
        changed[1]['mode'] = '100644'
        self.assertNotEqual(proof.tree_hash(rows), proof.tree_hash(changed))

    def test_sdk_buildinfo_rejects_other_modules_compilers_tags_and_commits(self):
        self.assertEqual(proof.verify_buildinfo(buildinfo()), buildinfo())
        for mode in ('compiler', 'module', 'version', 'commit', 'cgo', 'tags', 'trimpath', 'duplicate'):
            with self.subTest(mode=mode):
                value = buildinfo()
                if mode == 'compiler': value['GoVersion'] = 'go1.26.8'
                elif mode == 'module': value['Path'] = 'other'
                elif mode == 'version': value['Main']['Version'] = 'v2.3.0'
                elif mode == 'duplicate': value['Settings'].append(value['Settings'][0].copy())
                else:
                    key = dict(commit='vcs.revision', cgo='CGO_ENABLED', tags='-tags', trimpath='-trimpath')[mode]
                    next(s for s in value['Settings'] if s['Key'] == key)['Value'] = 'wrong'
                with self.assertRaises(ValueError): proof.verify_buildinfo(value)


if __name__ == '__main__':
    unittest.main()
