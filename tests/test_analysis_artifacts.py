"""Publication/storage contracts; synthetic batch evidence is not a scientific study."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from analysis.artifacts import publish_analysis,verify_analysis,FILES
from analysis.__main__ import load_inputs
from scripts.artifact_retention import inventory,publish_directory,sync_directory
from tests.test_batch_verification import fixture,read,doc

ROOT=Path(__file__).resolve().parents[1]


def resign(root):
    (root/'checksums.sha256').write_bytes(''.join(hashlib.sha256((root/n).read_bytes()).hexdigest()+'  '+n+'\n' for n in FILES).encode('ascii'))


class AnalysisArtifactTests(unittest.TestCase):
    def test_fresh_publication_repeats_exactly_and_stored_verify_is_only_storage(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,counts=(1,));before=inventory(raw,verify_receipts=False)
            first=publish_analysis([dict(root=raw)],parent/'one',resamples=20)
            second=publish_analysis([dict(root=raw)],parent/'two',resamples=20)
            self.assertEqual(first,second);self.assertFalse(first['h1_eligible']);self.assertEqual(first['comparisons'],{})
            self.assertEqual(first['batches'][0]['input_root'],str(raw.absolute()))
            for name in (*FILES,'checksums.sha256'): self.assertEqual((parent/'one'/name).read_bytes(),(parent/'two'/name).read_bytes())
            result=verify_analysis(parent/'one');self.assertEqual(result['status'],'storage_only')
            self.assertFalse(result['scientific_eligibility_verified']);self.assertEqual(inventory(raw,verify_receipts=False),before)
            sources=read(parent/'one','inputs.json')['analyzer'];self.assertFalse(sources['source_verified'])
            self.assertTrue(any(v['path']=='analysis/artifacts.py' for v in sources['files']))

    def test_stored_extra_corrupt_rehashed_science_flags_and_budgets_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,counts=(1,));out=parent/'out';publish_analysis([dict(root=raw)],out,resamples=2)
            with self.assertRaises(ValueError): verify_analysis(out,max_bytes=1)
            (out/'extra').write_text('x')
            with self.assertRaises(ValueError): verify_analysis(out)
            (out/'extra').unlink();original=(out/'analysis.json').read_bytes();(out/'analysis.json').write_bytes(original+b' ')
            with self.assertRaises(ValueError): verify_analysis(out)
            (out/'analysis.json').write_bytes(original);value=read(out,'analysis.json');value['h1_eligible']=True
            doc(out,'analysis.json',value);resign(out)
            with self.assertRaisesRegex(ValueError,'header/science flags'): verify_analysis(out)

    def test_destination_preflight_rejects_overlap_and_cached_inputs_before_analysis(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,counts=(1,));existing=parent/'existing';existing.mkdir()
            compiler=dict(repo=parent,build_root=raw,runner_root=raw,output=parent/'capture')
            cases=[([dict(root=raw)],existing),([dict(root=raw)],raw/'nested'),
                ([dict(root=raw,compiler_evidence=compiler)],parent/'capture'/'out'),
                ([dict(root=raw,registration_evidence_root=parent/'refs')],parent/'refs'),
                ([dict(root=raw,audit={})],parent/'out'),([],parent/'out')]
            with patch('analysis.artifacts.analyze_batches') as analyze:
                for inputs,out in cases:
                    with self.subTest(out=out),self.assertRaises((ValueError,FileNotFoundError)): publish_analysis(inputs,out)
                analyze.assert_not_called()

    def test_output_budget_failure_leaves_no_output_or_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,counts=(1,));before=set(parent.iterdir())
            with self.assertRaises(ValueError): publish_analysis([dict(root=raw)],parent/'out',max_output_bytes=100,resamples=2)
            self.assertEqual(set(parent.iterdir()),before)
            with self.assertRaises(ValueError): publish_analysis([dict(root=raw)],parent/'out',unexpected_option=True)

    def test_raw_mutation_after_staging_fsync_prevents_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,counts=(1,));out=parent/'out'
            def mutate(path):
                sync_directory(path)
                if Path(path).name=='artifact':
                    with (raw/'execution-receipt.json').open('ab') as stream: stream.write(b' ')
            with patch('analysis.artifacts.sync_directory',side_effect=mutate),self.assertRaises(ValueError):
                publish_analysis([dict(root=raw)],out,resamples=2)
            self.assertFalse(out.exists());self.assertFalse(list(parent.glob('.arr-analysis-*')))

    def test_external_guard_is_after_staging_and_can_reject(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,counts=(1,));synced=[]
            def sync(path): synced.append(Path(path).name);sync_directory(path)
            def reject(*args,**kwargs):
                self.assertIn('artifact',synced);raise ValueError('synthetic external evidence mutation')
            with patch('analysis.artifacts.sync_directory',side_effect=sync),patch('analysis.artifacts.guard_batch_evidence',side_effect=reject),self.assertRaises(ValueError):
                publish_analysis([dict(root=raw)],parent/'out',resamples=2)
            self.assertFalse((parent/'out').exists())

    def test_analyzer_file_mutation_after_staging_is_rejected_on_owned_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,counts=(1,));copy=parent/'source';(copy/'analysis').mkdir(parents=True);(copy/'requirements').mkdir()
            source=copy/'analysis/example.py';source.write_text('before');(copy/'requirements/schema.lock').write_text('synthetic')
            def mutate(path):
                sync_directory(path)
                if Path(path).name=='artifact': source.write_text('after')
            with patch('analysis.artifacts.ROOT',copy),patch('analysis.artifacts.sync_directory',side_effect=mutate),self.assertRaises(ValueError):
                publish_analysis([dict(root=raw)],parent/'out',resamples=2)
            self.assertFalse((parent/'out').exists())

    def test_atomic_output_collision_preserves_foreign_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,counts=(1,));out=parent/'out'
            def collide(stage,destination):
                destination.mkdir();(destination/'foreign').write_text('keep');publish_directory(stage,destination)
            with patch('analysis.artifacts.publish_directory',side_effect=collide),self.assertRaises(ValueError):
                publish_analysis([dict(root=raw)],out,resamples=2)
            self.assertEqual((out/'foreign').read_text(),'keep');self.assertFalse((out/'analysis.json').exists())

    def test_cli_relative_paths_storage_command_and_strict_input_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent=Path(tmp);raw=parent/'raw';fixture(raw,counts=(1,));inputs=parent/'inputs.json';doc(parent,'inputs.json',dict(batches=[dict(root='raw')]))
            self.assertEqual(load_inputs(inputs)[0]['root'],str(raw))
            def cli(*args):
                return subprocess.run([sys.executable,'-m','analysis',*map(str,args)],cwd=ROOT,
                    env=os.environ|dict(PYTHONUTF8='1'),capture_output=True,text=True,encoding='utf-8',timeout=60)
            result=cli('analyze','--inputs',inputs,'--output',parent/'out','--resamples',2)
            self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout)['status'],'descriptive_published')
            result=cli('verify','--input',parent/'out');self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)['status'],'storage_only')
            result=cli('analyze','--inputs',inputs,'--output',parent/'out');self.assertEqual(result.returncode,2)
            for text in ('{"batches":[],"batches":[]}','{"kind":"observed_primary_batch_calculation"}','x'*65537):
                inputs.write_text(text)
                with self.assertRaises(ValueError): load_inputs(inputs)


if __name__=='__main__': unittest.main()
