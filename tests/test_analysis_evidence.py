"""Provenance composition/guards; fabricated PASS objects here are logic fixtures only."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis.evidence import preflight,guard_run_source,provenance,PROOF_GATES
from analysis.run_inputs import analyze_run
from scripts.verify_run import gate
from tests.primary_raw_fixture import primary_raw


def compiler(root,output):
    return dict(repo=root,build_root=root/'build',runner_root=root/'runner',output=output)


def audit(commit='a'*40):
    bound=dict(status='pass',source_verified=True,commit=commit)
    report=dict(gates=dict(source=gate('pass')),observations=dict(source_binding=bound))
    return dict(gates={name:gate('pass') for name in PROOF_GATES},attempts=[],runs=dict(r=dict(verification=report)),
        compiler_reproduction_observation=dict(compiler_fingerprint=dict(commit=commit)))


class EvidenceTests(unittest.TestCase):
    def test_cross_raw_proof_and_other_capture_overlaps_fail_before_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=root/'raw-a';b=root/'raw-b';a.mkdir();b.mkdir()
            output=b/'compiler'
            with self.assertRaises(ValueError): preflight([dict(root=a,compiler_evidence=compiler(root,output)),dict(root=b)])
            self.assertFalse(output.exists())
            output=root/'binary'/'compiler';output.parent.mkdir()
            source=dict(repo=root,build_root=root/'build',binary_root=output.parent,runner_root=root/'runner')
            with self.assertRaises(ValueError): preflight([dict(root=a,compiler_evidence=compiler(root,output)),dict(root=b,source_evidence=source)])
            self.assertFalse(output.exists())
            output=root/'capture'
            with self.assertRaises(ValueError): preflight([dict(root=a,compiler_evidence=compiler(root,output)),
                dict(root=b,compiler_evidence=compiler(root,output))])
            self.assertFalse(output.exists())

    def test_missing_proofs_allowed_but_cached_capture_and_invalid_options_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);output=root/'capture';options=compiler(root,output)
            normalized=preflight([dict(root=root/'raw',compiler_evidence=options)])
            self.assertFalse(output.exists())
            options['output']=root/'elsewhere'
            self.assertEqual(normalized[0]['compiler_evidence']['output'],output)
            options['output']=output
            output.mkdir()
            with self.assertRaises(ValueError): preflight([dict(root=root/'raw',compiler_evidence=options)])
            for bad in (dict(source_evidence=dict(report={})),dict(compiler_evidence=options|dict(approved=True))):
                with self.subTest(bad=bad),self.assertRaises(ValueError): preflight([dict(root=root/'raw',**bad)])

    def test_actual_missing_and_failed_source_evidence_are_kept_separate(self):
        for failed in (False,True):
            with self.subTest(failed=failed),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);raw=root/'raw';primary_raw(raw)
                evidence=dict(repo=root,build_root=root/'build',binary_root=root/'binary',runner_root=root/'runner')
                if failed:
                    (root/'runner').mkdir();(root/'runner/runner-build-failure.json').write_bytes(b'{}\n')
                result=analyze_run(raw,source_evidence=evidence)
                self.assertEqual(result['verification']['gates']['source']['status'],'fail' if failed else 'unknown')
                self.assertEqual(result['status'],'quality_invalid' if failed else 'descriptive_calculated')
                self.assertFalse(result['source_verified']);self.assertFalse(result['h2_eligible'])

    def test_late_successful_source_must_equal_original_and_unknown_is_never_upgraded(self):
        report=dict(gates=dict(source=gate('pass')),observations=dict(source_binding=dict(status='pass',source_verified=True,commit='a'*40)))
        options=dict(repo='repo',build_root='build',binary_root='binary',runner_root='runner')
        previous=report['observations']['source_binding']
        with patch('analysis.evidence.bind_source',return_value=deepcopy(previous)) as bind:
            guard_run_source(Path('raw'),report,options);self.assertEqual(bind.call_args.kwargs['run_root'],Path('raw'))
        for changed in (dict(status='unknown'),previous|dict(commit='b'*40),previous|dict(source_verified=False)):
            with self.subTest(changed=changed),patch('analysis.evidence.bind_source',return_value=changed),self.assertRaises(ValueError):
                guard_run_source(Path('raw'),report,options)
        report['gates']['source']=gate('unknown','missing')
        with patch('analysis.evidence.bind_source',side_effect=AssertionError('unknown must remain unknown')):
            guard_run_source(Path('raw'),report,options)

    def test_verified_chain_pair_identity_is_not_pilot_or_scientific_approval(self):
        value=audit();value['gates']['registration_inputs']=gate('unknown','pilot_validity_not_attested')
        result=provenance([dict(audit=value)],dict(H1=dict(blocks=[dict(metadata=dict(metadata_agreement=True))])))
        self.assertEqual(result['source']['status'],result['pair_provenance']['status'],'pass')
        self.assertEqual(result['registration_inputs']['status'],'unknown')

    def test_mixed_commits_and_unbound_pass_are_failures(self):
        first=audit();second=audit('b'*40)
        result=provenance([dict(audit=first),dict(audit=second)],{})
        self.assertEqual(result['source_consistency']['status'],'fail')
        self.assertEqual(result['pair_provenance']['status'],'fail')
        first['runs']['r']['verification']['observations']['source_binding']['source_verified']=False
        self.assertEqual(provenance([dict(audit=first)],{})['source']['status'],'fail')

    def test_no_runs_and_external_verdicts_do_not_create_proof(self):
        value=audit();value['runs']={}
        result=provenance([dict(audit=value)],{})
        self.assertEqual(result['source']['status'],'unknown')
        value=audit();value['attempts']=[dict(state='external_invalid')]
        result=provenance([dict(audit=value)],dict(H1=dict(blocks=[{}])))
        self.assertEqual(result['external_exclusion_evidence']['status'],'unknown')
        self.assertEqual(result['pair_provenance']['status'],'unknown')


if __name__=='__main__': unittest.main()
