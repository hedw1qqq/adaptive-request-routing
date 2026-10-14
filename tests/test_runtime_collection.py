import base64
import copy
import json
import unittest

from scripts.runtime_collection import audit_runtime_collection
from tests.test_runtime_observation import fixture as observation_fixture


def fixture():
    observation = observation_fixture()
    origin = '2026-10-14T00:00:00Z'
    target = dict(component='replica-1', binding=dict(target='replica-1', service='replica-1', container_id='a'*64,
                  admin_origin='http://127.0.0.1:5001', admin_port=9081), image_id='sha256:'+'b'*64,
                  resources=dict(cpus='0-1', memory_mb=1, gomaxprocs=1))
    meta = dict(schema_version=1, protocol_version=2, kind='owned_app_runtime_collection', run_id='synthetic', project='arr-test',
                origin_utc=origin, interval_ns=10**9, probe_timeout_ns=5*10**9, http_timeout_ns=10**9, targets=[target],
                offset_definition='runner_monotonic_receive_since_receipt_start', research_results=False, runtime_verified=False, resource_verified=False)
    snapshot = dict(container_id='a'*64, image_id=target['image_id'], run_id='synthetic', project='arr-test', service='replica-1',
                    role='replica', oneoff='False', restart_policy='no', restart_count=0, paused=False, restarting=False,
                    running=True, status='running', started_utc=origin, finished_utc='0001-01-01T00:00:00Z', exit_code=0,
                    admin_bindings=[dict(HostIp='127.0.0.1', HostPort='5001')])
    probes, samples = [], []
    for ordinal, phase in enumerate(('initial', 'final'), 1):
        offset = ordinal*10**9
        utc = f'2026-10-14T00:00:0{ordinal}Z'
        probes.append(dict(schema_version=1, protocol_version=2, kind='owned_runtime_probe', run_id='synthetic', project='arr-test',
                           component='replica-1', ordinal=ordinal, phase=phase, scheduled_offset_ns=offset-2,
                           sent_offset_ns=offset-1, received_offset_ns=offset, verified_offset_ns=offset+1000000, utc=utc,
                           container_before=copy.deepcopy(snapshot), container_after=copy.deepcopy(snapshot),
                           response_bytes_base64=base64.b64encode(json.dumps(observation).encode()).decode(), http_status=200,
                           content_type='application/json', observation=copy.deepcopy(observation), failure=None, research_results=False))
        samples.append(dict(schema_version=1, protocol_version=2, run_id='synthetic', component='replica-1', offset_ns=offset, utc=utc,
                            cpu_seconds=.1, rss_bytes=12288, throttled_seconds=0, host_load=.25))
    summary = dict(schema_version=1, protocol_version=2, kind='runtime_collection_summary', run_id='synthetic', status='closed',
                   probe_count=2, unavailable_count=0, skipped_ticks=0, research_results=False)
    return meta, probes, samples, summary, dict(run_id='synthetic', start_utc=origin, project='arr-test')


class RuntimeCollectionTests(unittest.TestCase):
    def test_initial_failure_preserves_ordered_partial_evidence(self):
        meta, probes, samples, summary, receipt = fixture()
        other = copy.deepcopy(meta['targets'][0])
        other['component'] = other['binding']['service'] = other['binding']['target'] = 'replica-2'
        other['binding']['container_id'] = 'c'*64
        other['binding']['admin_origin'] = 'http://127.0.0.1:5002'
        meta['targets'].append(other)
        probes, samples = probes[:1], samples[:1]
        probes[0].update(observation=None, failure='cancelled', http_status=None, content_type=None, response_bytes_base64=None, container_after=None)
        samples[0].update(cpu_seconds=None, rss_bytes=None, throttled_seconds=None, host_load=None)
        summary.update(status='initial_failed', probe_count=1, unavailable_count=1)
        self.assertEqual(audit_runtime_collection(meta, probes, samples, summary, receipt)['status'], 'unknown')
        summary['status'] = 'closed'
        with self.assertRaises(ValueError): audit_runtime_collection(meta, probes, samples, summary, receipt)

    def test_boolean_parsed_counter_cannot_match_numeric_raw(self):
        args = fixture()
        args[1][-1]['observation']['cgroup_throttled_seconds'] = False
        with self.assertRaises(ValueError): audit_runtime_collection(*args)

    def test_paired_raw_observations_never_promote_global_gates(self):
        report = audit_runtime_collection(*fixture())
        self.assertEqual(report['status'], 'pass')
        self.assertFalse(report['runtime_verified']); self.assertFalse(report['resource_verified']); self.assertFalse(report['research_results'])

    def test_mutations_rejected(self):
        for mutation in ('ordinal', 'raw', 'projection', 'generation', 'image', 'port', 'timestamp', 'verified', 'count', 'extra', 'missing_final', 'cpu_regression'):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                meta, probes, samples, summary, receipt = fixture()
                p = probes[-1]
                if mutation == 'ordinal': p['ordinal'] = 1
                elif mutation == 'raw': p['response_bytes_base64'] = base64.b64encode(b'{}').decode()
                elif mutation == 'projection': samples[-1]['rss_bytes'] = 0
                elif mutation == 'generation': p['container_after']['started_utc'] = '2026-10-14T00:00:01Z'
                elif mutation == 'image': p['container_before']['image_id'] = 'sha256:'+'c'*64
                elif mutation == 'port': p['container_before']['admin_bindings'][0]['HostIp'] = '0.0.0.0'
                elif mutation == 'timestamp': p['utc'] = '2026-10-14T00:00:03Z'
                elif mutation == 'verified': p['verified_offset_ns'] = 0
                elif mutation == 'count': summary['probe_count'] = 3
                elif mutation == 'extra': meta['pretend_verified'] = True
                elif mutation == 'missing_final': p['phase'] = 'periodic'
                else:
                    p['observation']['process_cpu_seconds'] = .05
                    p['response_bytes_base64'] = base64.b64encode(json.dumps(p['observation']).encode()).decode()
                    samples[-1]['cpu_seconds'] = .05
                audit_runtime_collection(meta, probes, samples, summary, receipt)

    def test_unavailable_projection_is_null(self):
        meta, probes, samples, summary, receipt = fixture()
        probes[-1].update(observation=None, failure='http_unavailable', response_bytes_base64=None, http_status=None, content_type=None, container_after=None)
        samples[-1].update(cpu_seconds=None, rss_bytes=None, throttled_seconds=None, host_load=None)
        summary['unavailable_count'] = 1
        self.assertEqual(audit_runtime_collection(meta, probes, samples, summary, receipt)['status'], 'unknown')
        samples[-1]['cpu_seconds'] = 0
        with self.assertRaises(ValueError): audit_runtime_collection(meta, probes, samples, summary, receipt)

    def test_different_boot_counters_are_not_merged(self):
        meta, probes, samples, summary, receipt = fixture()
        p = probes[-1]
        for snapshot in (p['container_before'], p['container_after']): snapshot['started_utc'] = '2026-10-14T00:00:01Z'
        p['observation'].update(boot_id='b'*32, process_cpu_seconds=.01)
        p['response_bytes_base64'] = base64.b64encode(json.dumps(p['observation']).encode()).decode()
        samples[-1]['cpu_seconds'] = .01
        self.assertEqual(audit_runtime_collection(meta, probes, samples, summary, receipt)['status'], 'pass')

    def test_nanosecond_offsets_are_not_rounded_to_microseconds(self):
        args = fixture(); p, sample = args[1][-1], args[2][-1]
        p['received_offset_ns'] += 123
        p['utc'] = sample['utc'] = '2026-10-14T00:00:02.000000123Z'
        sample['offset_ns'] += 123
        self.assertEqual(audit_runtime_collection(*args)['status'], 'pass')


if __name__ == '__main__': unittest.main()
