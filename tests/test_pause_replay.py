import unittest

from tests.test_replica_observation import fixture
from scripts.pause_replay import audit_pause


def sample():
    rows = fixture()
    rows[1].update(end_offset_ns=1_250_000_010, service_duration_ns=1_250_000_008)
    rows[-1]['offset_ns'] = 1_250_000_011
    control = []
    for i, action in enumerate(('pause', 'resume')):
        t = i * 1_250_000_000
        cmd = {k: rows[0][k] for k in ('schema_version', 'run_id', 'replica_id', 'boot_id')}
        cmd.update(sequence=i+1, action=action, event_id='b'*32+'-'+action)
        ack = dict(command=cmd.copy(), lower_ns=t+4, applied_ns=t+5, upper_ns=t+6)
        control.append(dict(kind='service_control_v1', command=cmd, ack=ack, recovery=False,
                            http_status=200, planned_ns=t, send_ns=t+1, receive_ns=t+4))
    return control, rows


class PauseReplay(unittest.TestCase):
    def test_overlap(self):
        self.assertEqual(audit_pause(*sample())['active_service_ns'], {'synthetic:0': 8})

    def test_invalid(self):
        for change in (
            lambda c, r: c.pop(),
            lambda c, r: c[0].update(recovery=True),
            lambda c, r: c[1]['ack']['command'].update(boot_id='c'*32),
            lambda c, r: c[1].update(send_ns=0),
            lambda c, r: c[0]['ack'].update(applied_ns=7),
            lambda c, r: r.pop(),
            lambda c, r: r[-1].update(terminal_count=2),
            lambda c, r: r[1].update(end_offset_ns=8, service_duration_ns=6),
            lambda c, r: r[1].update(start_offset_ns=6, queue_duration_ns=5, service_duration_ns=1_250_000_004),
        ):
            c, r = sample()
            change(c, r)
            with self.assertRaises(ValueError):
                audit_pause(c, r)
