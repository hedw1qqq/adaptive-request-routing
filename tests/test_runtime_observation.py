import copy
import unittest
from scripts.runtime_observation import audit_runtime_observation

def fixture():
    return dict(schema_version=1,protocol_version=2,kind='linux_runtime_observation',run_id='synthetic',component='replica-1',
        boot_id='a'*32,observed_utc='2026-10-14T00:00:00Z',read_duration_ns=1000,go_version='go1.27.2',goos='linux',goarch='amd64',gomaxprocs=1,
        process_cpu_seconds=.1,process_rss_bytes=12288,process_allowed_cpus='0-1',cgroup_effective_cpus='0-1',
        cgroup_memory_limit_bytes=1048576,cgroup_memory_current_bytes=524288,cgroup_cpu_seconds=.2,cgroup_throttled_seconds=0,
        host_load=.25,host_ram_bytes=1000000,host_logical_cpus=2,cpu_model='Test CPU',kernel='6.8-test',cgroup_version='v2',reasons={},research_results=False)

class RuntimeObservationTests(unittest.TestCase):
    def test_identity_resources_and_domains(self):
        report=audit_runtime_observation(fixture(),'synthetic','replica-1','a'*32,dict(cpus='1,0',memory_mb=1,gomaxprocs=1))
        self.assertEqual(report['status'],'pass')
        self.assertFalse(report['runtime_verified']); self.assertFalse(report['research_results'])
        for key,value in [('run_id','foreign'),('component','router'),('boot_id','b'*32),('gomaxprocs',2),('cgroup_memory_limit_bytes',2),('cgroup_effective_cpus','0')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                audit_runtime_observation(fixture() | {key:value},'synthetic','replica-1','a'*32,dict(cpus='0-1',memory_mb=1,gomaxprocs=1))

    def test_unknown_is_explicit_and_never_zero(self):
        record=fixture() | dict(cgroup_memory_limit_bytes=None,reasons={'cgroup_memory_limit_bytes':'unlimited'})
        self.assertEqual(audit_runtime_observation(record,'synthetic','replica-1',resources=dict(cpus='0-1',memory_mb=1,gomaxprocs=1))['status'],'unknown')
        for changes in [dict(reasons={}),dict(process_cpu_seconds=float('nan')),dict(process_allowed_cpus='0-10000000'),dict(research_results=True),dict(extra='unregistered')]:
            with self.subTest(changes=changes),self.assertRaises(ValueError): audit_runtime_observation(record | changes,'synthetic','replica-1')

    def test_nonroot_or_v1_layout_does_not_become_enforced(self):
        record=copy.deepcopy(fixture()); record['reasons']={'cgroup_layout':'unsupported_or_unavailable'}
        for key in record:
            if key.startswith('cgroup_'): record[key]=None
        report=audit_runtime_observation(record,'synthetic','replica-1',resources=dict(cpus='0-1',memory_mb=1,gomaxprocs=1))
        self.assertEqual(report['status'],'unknown')

    def test_contradictory_group_reasons_rejected(self):
        for group,reason in [('cgroup_layout','changed_during_observation'),('cgroup_layout','unsupported_or_unavailable'),('cpuinfo','unavailable_or_invalid')]:
            with self.subTest(group=group,reason=reason),self.assertRaises(ValueError):
                audit_runtime_observation(fixture() | dict(reasons={group:reason}),'synthetic','replica-1')

    def test_v1_cpuacct_unavailability_needs_separate_reason(self):
        value=fixture() | dict(cgroup_version='v1',cgroup_cpu_seconds=None,cgroup_throttled_seconds=None,reasons={'cgroup_cpu_stat':'unavailable_or_invalid'})
        with self.assertRaises(ValueError):audit_runtime_observation(value,'synthetic','replica-1')

if __name__=='__main__': unittest.main()
