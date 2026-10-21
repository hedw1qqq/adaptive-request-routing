"""Functional calculation must retain drop rejection without analysing invalid data."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.cohort_check import check
from tests.test_verify_run import run_fixture,resign


def dropped_fixture(root,drops=1):
    run_fixture(root)
    summary=json.loads((root/'generator-summary.json').read_bytes());summary['dropped_iterations']=drops
    (root/'generator-summary.json').write_text(json.dumps(summary)+'\n',encoding='utf-8')
    path=root/'k6.stdout';lines=path.read_text('utf-8').splitlines()
    lines[-1]='ARR_SUMMARY '+json.dumps(summary)
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8');resign(root)


class CohortCheckTests(unittest.TestCase):
    def test_known_generator_drops_save_quality_diagnostic_without_calculating(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';dropped_fixture(raw)
            with patch('tests.cohort_check.summarize_cohort',side_effect=AssertionError('invalid run must not be analysed')):
                check(raw,root/'diagnostic.json')
            result=json.loads((root/'diagnostic.json').read_bytes())
            self.assertEqual(result['status'],'quality_invalid_generator_drops')
            self.assertEqual(result['generator_gate']['status'],'fail')
            self.assertIsNone(result['calculation'])
            self.assertFalse(result['research_results']);self.assertFalse(result['h2_eligible'])

    def test_accounting_contradiction_is_not_downgraded_to_known_drops(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';dropped_fixture(raw,drops=3)
            with self.assertRaises(ValueError): check(raw,root/'diagnostic.json')
            self.assertFalse((root/'diagnostic.json').exists())

    def test_invalid_client_row_cannot_hide_behind_generator_drops(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';dropped_fixture(raw)
            path=raw/'client-events.jsonl';value=json.loads(path.read_text('utf-8'));value['full_call_duration_ns']+=1
            path.write_text(json.dumps(value)+'\n',encoding='utf-8');resign(raw)
            with self.assertRaises(ValueError): check(raw,root/'diagnostic.json')
            self.assertFalse((root/'diagnostic.json').exists())


if __name__=='__main__': unittest.main()
