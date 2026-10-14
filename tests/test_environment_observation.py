import base64
import copy
import json
import unittest
from scripts.environment_observation import audit_environment_pair


def fixture():
    info = dict(daemon_id='daemon-test', server_version='28.3.2', os_type='linux', os='Docker Desktop', architecture='x86_64',
                kernel='6-test', logical_cpus=12, ram_bytes=1<<30, cgroup_version='1', cgroup_driver='cgroupfs')
    versions = dict(client_version='28.3.2', client_goos='windows', client_goarch='amd64', client_api_version='1.51',
                    server_version='28.3.2', server_goos='linux', server_goarch='amd64', server_api_version='1.51')
    engine = info | dict(versions=versions, compose_version='2.38.2', cpu_model=None, virtualization=None, power_plan=None, isolation=None,
                         reasons=dict(cpu_model='not_observed', virtualization='not_observed', power_plan='not_observed', isolation='not_observed'))
    host = dict(goos='windows', goarch='amd64', go_version='go1.27.2', gomaxprocs=12, available_logical_cpus=12,
                cpu_count_scope='process_start_available_logical_cpus', kernel='10.0.26100', cpu_model='Synthetic CPU', ram_bytes=2<<30,
                virtualization=None, power_plan=None, isolation=None, reasons=dict(virtualization='not_observed', power_plan='not_observed', isolation='not_observed'))
    encode = lambda b: base64.b64encode(b).decode()
    before = dict(schema_version=1, protocol_version=2, kind='run_environment_observation', run_id='synthetic', project='arr-test', phase='before',
                  observed_utc='2026-10-14T00:00:01Z', read_duration_ns=1000, context='test-local', endpoint_sha256='a'*64, daemon_id='daemon-test',
                  engine_info_bytes_base64=encode(json.dumps(info).encode()), engine_version_bytes_base64=encode(json.dumps(versions).encode()),
                  compose_version_bytes_base64=encode(b'2.38.2\n'), engine=engine, runner=host, failure=None,
                  research_results=False, runtime_verified=False, resource_verified=False)
    after = copy.deepcopy(before); after.update(phase='after', observed_utc='2026-10-14T00:00:02Z')
    receipt = dict(run_id='synthetic', project='arr-test', start_utc='2026-10-14T00:00:00Z', end_utc='2026-10-14T00:00:03Z')
    owned = [dict(phase='created', creation_verified=True, run_id='synthetic', project='arr-test', context='test-local', daemon_id='daemon-test')]
    return before, after, owned, receipt


class EnvironmentObservationTests(unittest.TestCase):
    def test_unobserved_host_facts_cannot_be_filled(self):
        for field in ('virtualization', 'power_plan', 'isolation'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                b,a,o,r=fixture()
                b['runner'][field]='invented_before'; a['runner'][field]='invented_after'
                del b['runner']['reasons'][field]; del a['runner']['reasons'][field]
                audit_environment_pair(b,a,o,r)

    def test_domains_and_explicit_unknown_never_promote_global_flags(self):
        args=fixture(); report=audit_environment_pair(*args)
        self.assertEqual(args[0]['runner']['ram_bytes'], 2*args[0]['engine']['ram_bytes'])
        self.assertEqual(report['status'], 'unknown')
        for field in ('runtime_verified', 'resource_verified', 'research_results'): self.assertFalse(report[field])

    def test_negative_identity_projection_type_and_reason_cases(self):
        for mode in ('raw', 'bool', 'extra', 'reason', 'binding', 'host', 'phase', 'owned', 'time', 'oversize', 'promotion'):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                b,a,o,r=fixture()
                if mode=='raw': a['engine_info_bytes_base64']=base64.b64encode(b'{}').decode()
                elif mode=='bool': a['engine']['logical_cpus']=True
                elif mode=='extra': a['engine']['Env']='unregistered'
                elif mode=='reason': del a['runner']['reasons']['virtualization']
                elif mode=='binding': a['endpoint_sha256']='b'*64
                elif mode=='host': a['runner']['ram_bytes']+=1
                elif mode=='phase': a['phase']='before'
                elif mode=='owned': o[0]['daemon_id']='foreign'
                elif mode=='time': a['observed_utc']='2026-10-14T00:00:04Z'
                elif mode=='oversize': a['engine_info_bytes_base64']=base64.b64encode(b'x'*8194).decode()
                else: a['runtime_verified']=True
                audit_environment_pair(b,a,o,r)

    def test_failed_observation_is_unknown_without_fake_engine(self):
        b,a,o,r=fixture(); a.update(failure='environment_observation_failed', engine=None)
        report=audit_environment_pair(b,a,o,r)
        self.assertIn('capture_failed', report['unavailable'])
        a['engine']=copy.deepcopy(b['engine'])
        with self.assertRaises(ValueError): audit_environment_pair(b,a,o,r)

    def test_engine_change_rejected_even_when_raw_and_projection_match(self):
        b,a,o,r=fixture()
        raw=json.loads(base64.b64decode(a['engine_info_bytes_base64']))
        raw['ram_bytes']+=1; a['engine']['ram_bytes']+=1
        a['engine_info_bytes_base64']=base64.b64encode(json.dumps(raw).encode()).decode()
        with self.assertRaises(ValueError): audit_environment_pair(b,a,o,r)


if __name__=='__main__': unittest.main()
