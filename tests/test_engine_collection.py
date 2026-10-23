import base64
import copy
import json
import unittest

from scripts.engine_collection import audit_engine_collection, COMPONENTS
from tests.test_engine_stats_observation import fixture


def collection_fixture():
    base = fixture()
    receipt = dict(run_id='synthetic', project='arr-test', start_utc='2026-10-15T00:00:00Z', end_utc='2026-10-15T00:00:10Z')
    created = dict(context='test-local', daemon_id='daemon-test', container_ids={})
    settings, targets, probes, samples = [], [], [], []
    for index, component in enumerate(COMPONENTS):
        target = dict(component=component, role=component, container_id=hex(10+index)[2:]*64, image_id=base['target']['image_id'])
        targets.append(target)
        created['container_ids'][component] = target['container_id']
        settings.append(dict(service=component, image_id=target['image_id']))
    for batch in range(2):
        for target in targets:
            row = fixture()
            row['target'] = copy.deepcopy(target)
            for snapshot in (row['container_before'], row['container_after']):
                snapshot.update(container_id=target['container_id'], service=target['component'], role=target['role'])
            row['request_path'] = '/v1.51/containers/' + target['container_id'] + '/stats?stream=false&one-shot=true'
            source = json.loads(base64.b64decode(row['response_bytes_base64']))
            source['id'] = target['container_id']
            row['response_bytes_base64'] = base64.b64encode(json.dumps(source).encode()).decode()
            row['values']['response_id'] = target['container_id']
            if batch == 0 and target['component'] == 'generator':
                row.update(values=None, response_bytes_base64=None, http_status=None, content_type=None, failure='not_running', container_after=None,
                           expected_generation='', request_path='', sent_utc='', received_utc='')
                row['container_before'].update(status='created', running=False, started_utc='0001-01-01T00:00:00Z')
            offset = len(probes)+1
            stamp = f'2026-10-15T00:00:0{offset}Z'
            probes.append(dict(schema_version=1, protocol_version=2, kind='owned_engine_stats_probe', run_id='synthetic', project='arr-test',
                               component=target['component'], ordinal=offset, phase='initial' if batch == 0 else 'final', scheduled_offset_ns=batch*4*10**9,
                               started_offset_ns=(offset-1)*10**9, finished_offset_ns=offset*10**9, utc=stamp, observation=row))
            row['duration_ns'] = 10**9
            reasons = dict(rss_bytes='not_observed', host_load='not_observed')
            values = dict(cpu_seconds=1.25, throttled_seconds=0., rss_bytes=None, host_load=None, cgroup_memory_usage_bytes=8192, cgroup_memory_limit_bytes=1048576)
            if row['values'] is None:
                for key in ('cpu_seconds','throttled_seconds','cgroup_memory_usage_bytes','cgroup_memory_limit_bytes'):
                    values[key] = None
                    reasons[key] = 'not_running'
            samples.append(dict(values, schema_version=1, protocol_version=2, run_id='synthetic', component=target['component'], offset_ns=offset*10**9, utc=stamp, reasons=reasons))
    generator_states = [dict(context='test-local', daemon_id='daemon-test', inspection=dict(container=probes[4]['observation']['container_before']))]
    meta = dict(schema_version=1, protocol_version=2, kind='owned_engine_collection', run_id='synthetic', project='arr-test', origin_utc=receipt['start_utc'],
                interval_ns=10**9, request_timeout_ns=5*10**9, targets=targets, cpu_scope='container_cgroup', memory_scope='container_cgroup_including_cache',
                offset_definition='runner_monotonic_finished_since_receipt_start', research_results=False, runtime_verified=False, resource_verified=False)
    summary = dict(schema_version=1, protocol_version=2, kind='engine_collection_summary', run_id='synthetic', status='closed', probe_count=8,
                   unavailable_count=1, skipped_ticks=0, research_results=False)
    return meta, probes, samples, summary, receipt, created, settings, generator_states


class EngineCollectionTests(unittest.TestCase):
    def test_api_inspection_metadata_is_complete_and_bound_to_samples(self):
        values=collection_fixture();meta,probes=values[:2]
        row=probes[0]['observation']
        meta.update(inspection_transport='pinned_local_engine_api_v1',inspection_api=row['api'],inspection_endpoint_sha256=row['endpoint_sha256'])
        audit_engine_collection(*values)
        meta['inspection_endpoint_sha256']='f'*64
        with self.assertRaises(ValueError):audit_engine_collection(*values)

    def test_paired_cgroup_collection_keeps_global_flags_false(self):
        report = audit_engine_collection(*collection_fixture())
        self.assertEqual(report['status'], 'unknown')
        self.assertEqual(report['unavailable_count'], 1)
        self.assertFalse(report['resource_verified'])

    def test_mutations_cannot_create_resource_proof(self):
        for mode in ('rss','bool','identity','count','generation','order','time','scope','reason','api','aux_generation','version_bool','duration'):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                args = collection_fixture()
                meta, probes, samples, summary = args[:4]
                if mode == 'rss': samples[1]['rss_bytes'] = 8192
                elif mode == 'bool': samples[1]['throttled_seconds'] = False
                elif mode == 'identity': meta['targets'][0]['container_id'] = 'f'*64
                elif mode == 'count': summary['probe_count'] = 9
                elif mode == 'generation': args[-1].clear()
                elif mode == 'order': probes[1]['component'] = 'grafana'
                elif mode == 'time': probes[1]['finished_offset_ns'] = 0
                elif mode == 'scope': meta['cpu_scope'] = 'app_process'
                elif mode == 'reason': samples[0]['reasons']['cpu_seconds'] = 'field_unavailable'
                elif mode == 'api': probes[-1]['observation']['endpoint_sha256'] = 'f'*64
                elif mode == 'version_bool': meta['schema_version'] = True
                elif mode == 'duration': probes[-1]['observation']['duration_ns'] = 2**62
                else:
                    row = probes[-1]['observation']
                    row['expected_generation'] = '2026-10-15T00:00:00.5Z'
                    for snapshot in (row['container_before'],row['container_after']):
                        snapshot['started_utc'] = row['expected_generation']
                audit_engine_collection(*args)

    def test_partial_collection_stays_unknown_and_missing_final_rejected(self):
        args = collection_fixture()
        args[1][:] = args[1][:4]
        args[2][:] = args[2][:4]
        args[3]['probe_count'] = 4
        with self.assertRaises(ValueError): audit_engine_collection(*args)
        args[3]['status'] = 'cancelled'
        self.assertEqual(audit_engine_collection(*args)['status'], 'unknown')


if __name__ == '__main__': unittest.main()
