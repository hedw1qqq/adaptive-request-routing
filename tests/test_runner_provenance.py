import unittest
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from scripts.runner_provenance import compiler_environment, verify_runner_buildinfo,build_runner,resolve_compiler
from scripts.build_provenance import prepare_snapshot,save_document
from tests.test_build_provenance import repository


class RunnerProvenanceTests(unittest.TestCase):
    def test_bootstrap_resolves_only_pinned_sdk_then_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).absolute(); (root/'bin').mkdir(); (root/'bin/go').write_bytes(b'synthetic SDK')
            first=dict(GOVERSION='go1.23.6',GOOS='linux',GOARCH='amd64',GOROOT='/old')
            selected=first | dict(GOVERSION='go1.27.2',GOROOT=str(root))
            responses=[(json.dumps(v).encode(),b'') for v in (first,selected,selected)]
            with patch('scripts.runner_provenance.bounded_command',side_effect=responses) as calls:
                tool,raw,selection=resolve_compiler('bootstrap',compiler_environment({}),'1.27.2')
            self.assertEqual(tool,str(root/'bin/go'))
            self.assertEqual(calls.call_args_list[1].kwargs['env']['GOTOOLCHAIN'],'go1.27.2')
            self.assertEqual(calls.call_args_list[2].kwargs['env']['GOTOOLCHAIN'],'local')
            self.assertEqual(selection['bootstrap']['GOVERSION'],'go1.23.6')

    def test_capture_retains_binary_and_rejects_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); repo,commit=repository(root); evidence=root/'build'
            prepared=prepare_snapshot(repo,commit,evidence)
            names=('source.tar','snapshot-provenance.json','docker-version.json','build-intent.json','build.stdout','build.stderr','image.id','image-inspect.json')
            for name in names[2:]: (evidence/name).write_bytes(b'synthetic build payload')
            build=prepared | dict(status='built',requested_go_version='1.27.2',artifact_sha256={n:hashlib.sha256((evidence/n).read_bytes()).hexdigest() for n in names})
            save_document(evidence/'build-provenance.json',build)
            tool=root/'synthetic-go'; tool.write_bytes(b'synthetic compiler')
            native=dict(GOOS='linux',GOARCH='amd64',GOVERSION='go1.27.2')
            settings={'-buildmode':'exe','-compiler':'gc','-trimpath':'true','CGO_ENABLED':'0','GOOS':'linux','GOARCH':'amd64'}
            info=dict(GoVersion='go1.27.2',Path='github.com/hedw1qqq/adaptive-request-routing/cmd/experiment',
                      Main=dict(Path='github.com/hedw1qqq/adaptive-request-routing'),Settings=[dict(Key=k,Value=v) for k,v in settings.items()])
            def command(argv,**kwargs):
                if argv[1]=='env': return json.dumps(native).encode(),b''
                if argv[1]=='build':
                    Path(argv[argv.index('-o')+1]).write_bytes(b'synthetic compiled binary')
                    return b'synthetic output',b''
                return json.dumps(info).encode(),b''
            with patch('scripts.runner_provenance.shutil.which',return_value=str(tool)),patch('scripts.runner_provenance.bounded_command',side_effect=command) as calls:
                proof=build_runner(evidence,root/'runner')
                self.assertTrue(proof['compiler_verified']); self.assertFalse(proof['source_verified'])
                self.assertEqual(proof['binary_sha256'],hashlib.sha256(b'synthetic compiled binary').hexdigest())
                count=calls.call_count
                with self.assertRaises(ValueError): build_runner(evidence,root/'runner')
                self.assertEqual(calls.call_count,count)
            self.assertFalse((root/'runner/runner-build-failure.json').exists())

    def test_go_git_environment_is_closed(self):
        env=compiler_environment({'PATH':'safe','GOTOOLCHAIN':'auto','GOFLAGS':'-race','GIT_DIR':'foreign','CGO_ENABLED':'1','GOROOT':'foreign'})
        self.assertEqual(env['PATH'],'safe')
        self.assertEqual(env['GOTOOLCHAIN'],'local')
        self.assertEqual(env['CGO_ENABLED'],'0')
        self.assertNotIn('GIT_DIR',env)
        self.assertNotIn('GOROOT',env)
        self.assertEqual(env['GOENV'],'off')

    def test_binary_metadata_must_be_native_pinned_experiment(self):
        settings={'-buildmode':'exe','-compiler':'gc','-trimpath':'true','CGO_ENABLED':'0','GOOS':'windows','GOARCH':'amd64'}
        info=dict(GoVersion='go1.27.2',Path='github.com/hedw1qqq/adaptive-request-routing/cmd/experiment',
                  Main=dict(Path='github.com/hedw1qqq/adaptive-request-routing'),Settings=[dict(Key=k,Value=v) for k,v in settings.items()])
        self.assertEqual(verify_runner_buildinfo(info,'1.27.2','windows','amd64'),info)
        for field,value in [('GoVersion','go1.26.0'),('Path','test.binary')]:
            with self.assertRaises(ValueError): verify_runner_buildinfo(info | {field:value},'1.27.2','windows','amd64')
