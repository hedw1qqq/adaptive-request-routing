"""Synthetic physical stream fixtures, not experiment outcomes."""
import copy
import unittest
from scripts.replica_observation import audit_replica_stream


def fixture():
    boot = dict(schema_version=1, protocol_version=2, kind='replica_lifecycle', phase='boot',
                run_id='synthetic_test_fixture', replica_id='replica-4', boot_id='a'*32,
                origin_utc='2026-10-11T00:00:00Z', offset_ns=0, terminal_count=0, dropped=0, write_errors=0)
    event = dict(schema_version=1, protocol_version=2, run_id=boot['run_id'], replica_id=boot['replica_id'],
                 request_id='synthetic:0', boot_id=boot['boot_id'], terminal_sequence=1,
                 admit_offset_ns=1, start_offset_ns=2, end_offset_ns=3, queue_duration_ns=1,
                 service_duration_ns=1, captured_multiplier=1, work_class='short', outcome='success')
    return [boot, event, boot | dict(phase='shutdown', offset_ns=4, terminal_count=1)]


def audit(records):
    return audit_replica_stream(records, 'synthetic_test_fixture', 'replica-4')


class ReplicaObservationTests(unittest.TestCase):
    def test_closed_sequence_and_unknown_killed_tail(self):
        records = fixture()
        report = audit(records)
        self.assertTrue(report['physical_complete'])
        self.assertEqual(report['boots'][0]['tail_loss_count'], 0)
        report = audit(records[:2])
        self.assertFalse(report['physical_complete'])
        self.assertIsNone(report['boots'][0]['tail_loss_count'])
        self.assertEqual(report['boots'][0]['reasons'], ['missing_shutdown'])
        # Concurrent callbacks can enqueue sequence 2 before sequence 1.
        records = fixture()
        second = records[1] | dict(request_id='synthetic:1', terminal_sequence=2)
        records.insert(1, second)
        records[-1]['terminal_count'] = 2
        self.assertTrue(audit(records)['physical_complete'])

    def test_two_boot_domains_are_separate(self):
        first = fixture()[:2]
        second = [row | {'boot_id': 'b'*32} for row in fixture()]
        second[1]['request_id'] = 'synthetic:1'
        report = audit(first + second)
        self.assertEqual(len(report['boots']), 2)
        self.assertFalse(report['boots'][0]['physical_complete'])
        self.assertTrue(report['boots'][1]['physical_complete'])

    def test_corrupted_or_foreign_stream_is_rejected(self):
        for change in ('duplicate_boot', 'duplicate_shutdown', 'duplicate_event', 'foreign_boot', 'foreign_run',
                       'foreign_replica', 'legacy', 'wrong_origin', 'before_boot', 'after_shutdown', 'duplicate_request', 'negative_stage'):
            rows = copy.deepcopy(fixture())
            if change == 'duplicate_boot': rows.insert(1, rows[0])
            elif change == 'duplicate_shutdown': rows.append(rows[-1])
            elif change == 'duplicate_event': rows.insert(2, rows[1])
            elif change == 'foreign_boot': rows[1]['boot_id'] = 'f'*32
            elif change == 'foreign_run': rows[1]['run_id'] = 'foreign'
            elif change == 'foreign_replica': rows[1]['replica_id'] = 'foreign'
            elif change == 'legacy': del rows[1]['boot_id']; del rows[1]['terminal_sequence']
            elif change == 'wrong_origin': rows[-1]['origin_utc'] = '2026-10-11T00:00:01Z'
            elif change == 'before_boot': rows[0], rows[1] = rows[1], rows[0]
            elif change == 'after_shutdown': rows[1], rows[2] = rows[2], rows[1]
            elif change == 'negative_stage': rows[1]['end_offset_ns'] = 0
            else:
                extra = copy.deepcopy(rows[1]); extra['terminal_sequence'] = 2; rows.insert(2, extra)
            with self.subTest(change=change), self.assertRaises(ValueError): audit(rows)

    def test_losses_stay_visible_without_allocating_declared_count(self):
        rows = fixture(); rows[-1]['terminal_count'] = 2; rows[-1]['dropped'] = 1
        report = audit(rows)
        self.assertFalse(report['physical_complete'])
        self.assertEqual(report['boots'][0]['tail_loss_count'], 1)
        rows = fixture(); rows[1]['terminal_sequence'] = 2; rows[-1]['terminal_count'] = 2
        boot = audit(rows)['boots'][0]
        self.assertFalse(boot['physical_complete'])
        self.assertEqual(boot['known_sequence_gap_count'], 1)
        self.assertEqual(boot['tail_loss_count'], 0)
        self.assertEqual(boot['missing_terminal_count'], 1)
        rows = fixture(); rows[-1]['terminal_count'] = 2**64-1
        self.assertFalse(audit(rows)['physical_complete'])
