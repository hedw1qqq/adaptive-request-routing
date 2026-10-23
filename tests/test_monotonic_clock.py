"""Independent conditional clock arithmetic; synthetic values, not accuracy."""
from copy import deepcopy
import unittest

from scripts.validate_contracts import validate_document


def binding():
    source=dict(schema_version=1,protocol_version=2,kind='producer_monotonic_bound_anchor',run_id='synthetic_test_fixture',scenario='work',iteration_index=0,
        clock_source='k6_go_monotonic_spike_v1',clock_module='k6/x/arrclock_spike',go_version='go1.27.2',epoch_id='a'*32,scenario_start_ns=5000,observed_ns=5100,
        clock_probes=[dict(probe_id=f'p{i}',sent_source_ns=1000+i*1000,received_source_ns=1200+i*1000) for i in range(3)])
    return dict(schema_version=1,protocol_version=2,kind='producer_monotonic_clock_binding',producer=source,
        host_probes=[dict(probe_id=f'p{i}',sent_source_ns=1000+i*1000,received_offset_ns=100+i*1000,sending_offset_ns=120+i*1000) for i in range(3)],
        host_launch_utc='2026-10-23T00:00:00Z',host_receipt_utc='2026-10-23T00:00:00.00001Z',host_receipt_offset_ns=10000,
        estimated_scenario_origin_utc='2026-10-23T00:00:00.00000401Z',estimated_measurement_origin_utc='2026-10-23T00:01:30.00000401Z',
        warmup_ns=90_000_000_000,conditional_lower_ns=3920,conditional_upper_ns=4100,conditional_interval_width_ns=180,
        clock_error_bound_ns=None,h1_eligible=False,h2_eligible=False)


class MonotonicClockContracts(unittest.TestCase):
    def test_exact_ns_interval_and_no_accuracy_claim(self):
        d=binding();self.assertEqual(validate_document('producer-monotonic-binding',d),d)
        # Actual wall receipt may jump; monotonic offsets are independently captured.
        d['host_receipt_utc']='2026-10-22T23:59:59Z'
        validate_document('producer-monotonic-binding',d)
        for name in ['producer-binding','producer-monotonic-anchor']:
            with self.assertRaises(ValueError):validate_document(name,d)

    def test_source_and_ledger_contradictions(self):
        for case in ['lower','upper','width','ownership','order','backwards','missing','epoch','unsafe','marker','projection','warmup','h1','h2','error_bound','utc','kind','extra']:
            d=deepcopy(binding());source=d['producer']
            if case in ['lower','upper']:d[f'conditional_{case}_ns']+=1
            elif case=='width':d['conditional_interval_width_ns']+=1
            elif case=='ownership':d['host_probes'][0]['sent_source_ns']+=1
            elif case=='order':d['host_probes'][1]['received_offset_ns']=0
            elif case=='backwards':source['clock_probes'][0]['received_source_ns']=999
            elif case=='missing':source['clock_probes'].pop()
            elif case=='epoch':source['epoch_id']='bad'
            elif case=='unsafe':source['scenario_start_ns']=2**53
            elif case=='marker':source['observed_ns']=20000
            elif case=='projection':d['estimated_scenario_origin_utc']='2026-10-23T00:00:00.000004011Z'
            elif case=='warmup':d['warmup_ns']=2**53-1
            elif case in ['h1','h2']:d[case+'_eligible']=True
            elif case=='error_bound':d['clock_error_bound_ns']=0
            elif case=='utc':d['host_launch_utc']='2026-10-23T00:00:00+01:00'
            elif case=='kind':source['kind']='producer_monotonic_anchor'
            elif case=='extra':source['scenario_start_unix_ms']=0
            with self.subTest(case=case),self.assertRaises(ValueError):validate_document('producer-monotonic-binding',d)

    def test_strict_request_and_ack(self):
        request=dict(schema_version=1,protocol_version=2,kind='producer_monotonic_probe',run_id='synthetic_test_fixture',probe_id='p0',clock_source='k6_go_monotonic_spike_v1',epoch_id='a'*32,sent_source_ns=1234)
        validate_document('producer-monotonic-probe',request)
        validate_document('producer-monotonic-ack',request|dict(acknowledged=True))
        for mutated in [request|dict(sent_source_ns=None),request|dict(sent_source_ns=2**53),request|dict(sent_unix_ms=1234),request|dict(clock_source='date_now_wall')]:
            with self.assertRaises(ValueError):validate_document('producer-monotonic-probe',mutated)
        with self.assertRaises(ValueError):validate_document('producer-monotonic-ack',request|dict(acknowledged=False))


if __name__=='__main__':unittest.main()
