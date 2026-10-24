import base64
import copy
import json
import hashlib
from pathlib import Path
import tempfile
import unittest

from scripts.engine_stats_observation import audit_engine_stats
from tests.compose_owner_check import check_stats


def fixture():
    source=dict(id='a'*64,read='2026-10-15T00:00:01Z',cpu_stats=dict(cpu_usage=dict(total_usage=1250000000),throttling_data=dict(throttled_time=0)),memory_stats=dict(usage=8192,limit=1048576))
    snapshot=dict(container_id='a'*64,project='arr-test',service='prometheus',run_id='synthetic',role='prometheus',oneoff='False',status='running',running=True,paused=False,restarting=False,
                  restart_policy='no',image_id='sha256:'+'b'*64,started_utc='2026-10-15T00:00:00Z',finished_utc='0001-01-01T00:00:00Z',exit_code=0,restart_count=0,admin_bindings=None)
    return dict(schema_version=1,protocol_version=2,kind='owned_engine_stats',run_id='synthetic',project='arr-test',context='test-local',daemon_id='daemon-test',endpoint_sha256='c'*64,
                api='1.51',server_api='1.51',minimum_api='1.24',target=dict(component='prometheus',container_id='a'*64,image_id='sha256:'+'b'*64,role='prometheus'),
                expected_generation=snapshot['started_utc'],scope='container_cgroup',request_path='/v1.51/containers/'+'a'*64+'/stats?stream=false&one-shot=true',sent_utc='2026-10-15T00:00:00Z',received_utc='2026-10-15T00:00:01Z',verified_utc='2026-10-15T00:00:02Z',duration_ns=2000000000,
                container_before=snapshot,container_after=copy.deepcopy(snapshot),response_bytes_base64=base64.b64encode(json.dumps(source).encode()).decode(),http_status=200,content_type='application/json',
                values=dict(response_id='a'*64,observed_utc=source['read'],cpu_seconds=1.25,throttled_seconds=0.,memory_usage_bytes=8192,memory_limit_bytes=1048576,reasons={}),failure=None,
                research_results=False,runtime_verified=False,resource_verified=False)


class EngineStatsObservationTests(unittest.TestCase):
    def test_zero_read_after_verified_generator_stop_remains_unknown(self):
        row = fixture()
        row['target'].update(component='generator', role='generator')
        for snapshot in (row['container_before'], row['container_after']):
            snapshot.update(service='generator', role='generator')
        row['container_after'].update(status='exited', running=False, finished_utc='2026-10-15T00:00:02Z')
        body = json.dumps(dict(id='a'*64, read='0001-01-01T00:00:00Z',
                               cpu_stats=dict(cpu_usage=dict(total_usage=0)), memory_stats={})).encode()
        row.update(values=None, failure='generation_stopped', response_bytes_base64=base64.b64encode(body).decode())
        result = audit_engine_stats(row)
        self.assertEqual(result['status'], 'unknown')
        self.assertFalse(result['resource_verified'])
        self.assertIsNone(row['values'])
        self.assertEqual(base64.b64decode(row['response_bytes_base64']), body)

    def test_generator_start_and_stop_transitions_retain_unknown(self):
        row = fixture()
        row['target'].update(component='generator', role='generator')
        for snapshot in (row['container_before'], row['container_after']):
            snapshot.update(service='generator', role='generator')
        row['container_after'].update(status='exited', running=False, finished_utc='2026-10-15T00:00:02Z')
        row.update(values=None, failure='generation_stopped')
        self.assertEqual(audit_engine_stats(row)['status'], 'unknown')
        row['container_after']['started_utc'] = '2026-10-15T00:00:01Z'
        with self.assertRaises(ValueError): audit_engine_stats(row)
        row.update(container_after=None, response_bytes_base64=None, http_status=None, content_type=None, expected_generation='',
                   request_path='', sent_utc='', received_utc='', failure='generation_transition')
        self.assertEqual(audit_engine_stats(row)['status'], 'unknown')
        row['target']['component'] = 'prometheus'
        with self.assertRaises(ValueError): audit_engine_stats(row)

    def test_fixture_hash_ownership_and_counter_audit(self):
        proof = dict(run_id='synthetic', project='arr-test')
        created = dict(context='test-local', daemon_id='daemon-test', container_ids={})
        spec = {'services': {}}
        settings, samples = [], []
        for batch in range(2):
            for index, component in enumerate(('generator', 'clock-relay', 'prometheus', 'grafana')):
                row = fixture()
                container = hex(index + 10)[2:] * 64
                created['container_ids'][component] = container
                spec['services'][component] = {'image': row['target']['image_id']}
                row['target'].update(component=component, role=component, container_id=container)
                for snapshot in (row['container_before'], row['container_after']):
                    snapshot.update(service=component, role=component, container_id=container)
                row['request_path'] = '/v1.51/containers/' + container + '/stats?stream=false&one-shot=true'
                source = json.loads(base64.b64decode(row['response_bytes_base64']))
                source['id'] = container
                row['response_bytes_base64'] = base64.b64encode(json.dumps(source).encode()).decode()
                row['values']['response_id'] = container
                if component == 'generator':
                    row.update(values=None, response_bytes_base64=None, http_status=None, content_type=None,
                               failure='not_running', container_after=None, expected_generation='', request_path='', sent_utc='', received_utc='')
                    row['container_before'].update(status='created', running=False, started_utc='0001-01-01T00:00:00Z')
                samples.append(row)
                if batch == 0:
                    settings.append(dict(service=component, image_id=row['target']['image_id']))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'settings.json').write_text(json.dumps(settings), encoding='utf-8')
            def write_rows():
                payload = ''.join(json.dumps(r) + '\n' for r in samples).encode()
                (root / 'engine-stats.jsonl').write_bytes(payload)
                seal = dict(proof, schema_version=1, protocol_version=2, kind='owned_engine_stats_fixture', rows=8,
                            sha256=hashlib.sha256(payload).hexdigest(), research_results=False, runtime_verified=False, resource_verified=False)
                (root / 'engine-stats-proof.json').write_text(json.dumps(seal), encoding='utf-8')
            write_rows()
            check_stats(root, proof, created, spec)
            created['container_ids']['grafana'] = 'f' * 64
            with self.assertRaises(AssertionError):
                check_stats(root, proof, created, spec)
            created['container_ids']['grafana'] = 'd' * 64
            source = json.loads(base64.b64decode(samples[-1]['response_bytes_base64']))
            source['cpu_stats']['cpu_usage']['total_usage'] = 1
            samples[-1]['response_bytes_base64'] = base64.b64encode(json.dumps(source).encode()).decode()
            samples[-1]['values']['cpu_seconds'] = 1e-9
            write_rows()
            with self.assertRaises(AssertionError):
                check_stats(root, proof, created, spec)

    def test_optional_response_id_is_unknown_and_never_filled_from_target(self):
        for value in (None, ''):
            with self.subTest(value=value):
                row = fixture()
                source = json.loads(base64.b64decode(row['response_bytes_base64']))
                source['id'] = value
                row['response_bytes_base64'] = base64.b64encode(json.dumps(source).encode()).decode()
                row['values']['response_id'] = None
                row['values']['reasons'] = {'response_id': 'field_unavailable'}
                self.assertEqual(audit_engine_stats(row)['status'], 'unknown')
                row['values']['response_id'] = row['target']['container_id']
                row['values']['reasons'] = {}
                with self.assertRaises(ValueError):
                    audit_engine_stats(row)

    def test_exact_cgroup_projection_is_not_rss_or_global_gate(self):
        report=audit_engine_stats(fixture())
        self.assertEqual(report['status'],'pass')
        self.assertEqual(report['scope'],'container_cgroup')
        self.assertFalse(report['runtime_verified']);self.assertFalse(report['resource_verified']);self.assertFalse(report['research_results'])

    def test_negative_raw_projection_identity_and_bounds(self):
        for mode in ('raw','bool','generation','id','api','reason','scope','bytes','timestamp','flags'):
            with self.subTest(mode=mode),self.assertRaises(ValueError):
                row=fixture()
                if mode=='raw':row['response_bytes_base64']=base64.b64encode(b'{}').decode()
                elif mode=='bool':row['values']['throttled_seconds']=False
                elif mode=='generation':row['container_after']['started_utc']='2026-10-15T00:00:01Z'
                elif mode=='id':row['target']['container_id']='d'*64
                elif mode=='api':row['api']='1.99'
                elif mode=='reason':row['values']['reasons']['cpu_seconds']='field_unavailable'
                elif mode=='scope':row['scope']='process_rss'
                elif mode=='bytes':row['response_bytes_base64']=base64.b64encode(b'x'*65538).decode()
                elif mode=='timestamp':row['received_utc']='2026-10-15T00:00:03Z'
                else:row['runtime_verified']=True
                audit_engine_stats(row)

    def test_created_is_unknown_without_stats_request(self):
        row=fixture();row.update(values=None,response_bytes_base64=None,http_status=None,content_type=None,failure='not_running',container_after=None,expected_generation='',sent_utc='',received_utc='')
        row['container_before'].update(status='created',running=False,started_utc='0001-01-01T00:00:00Z')
        self.assertEqual(audit_engine_stats(row)['status'],'unknown')
        row['values']=fixture()['values']
        with self.assertRaises(ValueError):audit_engine_stats(row)


if __name__=='__main__':unittest.main()
