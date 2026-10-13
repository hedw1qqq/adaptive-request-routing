import copy
import unittest
from pathlib import Path
import tempfile
from scripts.source_binding import verify_runner_observations,bind_source,verify_owned_app_chain,verify_generator_execution,single_inspection


class SourceBindingTests(unittest.TestCase):
    def test_inspection_must_be_single_object(self):
        for value in ([],[{},{}],[None],{}):
            with self.assertRaises(ValueError): single_inspection(value)
        self.assertEqual(single_inspection([dict(Id='synthetic')]),dict(Id='synthetic'))
    def test_missing_historical_evidence_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            result=bind_source(root,root/'build',root/'binary',root/'runner',root/'run')
            self.assertEqual(result['status'],'unknown')
            self.assertFalse(result['source_verified'])

    def test_explicit_failure_is_not_missing_legacy_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/'runner-build-failure.json').write_text('{}')
            self.assertEqual(bind_source(root,root,root,root,root)['status'],'fail')

    def test_generator_actual_execution_is_bound(self):
        command=['run','--config','/data/k6-config.json','--quiet','--no-usage-report','--new-machine-readable-summary=false','--log-format=json','--log-output=stdout','/work/load/workload.mjs']
        build=dict(context='synthetic',daemon_id='daemon')
        receipt=dict(run_id='synthetic',project='project')
        spec=dict(services=dict(generator=dict(command=command)))
        settings=[dict(service='generator',container_id='1'*64,image_id='sha256:'+'2'*64)]
        container=dict(container_id='1'*64,image_id='sha256:'+'2'*64,service='generator',role='generator',run_id='synthetic',project='project',started_utc='2026-10-13T00:00:00Z')
        rows=[dict(context='synthetic',daemon_id='daemon',inspection=dict(path='k6',args=command,container=container))]
        verify_generator_execution(build,receipt,spec,settings,rows)
        for field,value in [('path','foreign'),('args',['foreign'])]:
            changed=copy.deepcopy(rows); changed[0]['inspection'][field]=value
            with self.assertRaises(ValueError): verify_generator_execution(build,receipt,spec,settings,changed)

    def test_owned_app_chain_rejects_image_runner_and_identity_changes(self):
        image='sha256:'+'a'*64
        build=dict(context='synthetic',daemon_id='daemon',image_id=image)
        binary=dict(context='synthetic',daemon_id='daemon',image_id=image)
        receipt=dict(run_id='synthetic',project='arr-run-'+'1'*12,cleanup_verified=True)
        config=dict(replicas=dict(endpoints=[dict(id='replica-1')]))
        services={name:dict(image=image,platform='linux/amd64',entrypoint=['/'+role],command=['synthetic'],volumes=[])
                  for name,role in [('router','router'),('clock-relay','clock-relay'),('replica-1','replica')]}
        services['generator']=dict(command=['k6','/work/load/workload.mjs'],volumes=[dict(type='bind',target='/data',source='/owned/input',read_only=True),dict(type='bind',target='/work/load',source='/owned/input/load',read_only=True)])
        ids={name:f'{i:064x}' for i,name in enumerate(services,1)}
        base=dict(run_id=receipt['run_id'],project=receipt['project'],context='synthetic',daemon_id='daemon')
        ownership=[base | dict(phase='created',creation_verified=True,container_ids=ids),
                   base | dict(phase='removed',cleanup_verified=True,container_ids={},network_ids={})]
        settings=[dict(service=name,container_id=ids[name],image_id=image,read_only=True,source_paths_match=True,
                       **({k:value[k] for k in ('entrypoint','command')} if name!='generator' else {}))
                  for name,value in services.items()]
        verify_owned_app_chain(build,binary,receipt,config,dict(services=services),ownership,settings)
        for field,value in [('image_id','sha256:'+'b'*64),('container_id','f'*64),('entrypoint',['/other']),('source_paths_match',False)]:
            changed=copy.deepcopy(settings); changed[0][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                verify_owned_app_chain(build,binary,receipt,config,dict(services=services),ownership,changed)

    def test_runner_exact_before_after_identity(self):
        proof=dict(binary_sha256='a'*64,binary_bytes=20,requested_go_version='1.27.2',goos='linux',goarch='amd64')
        before=dict(schema_version=1,protocol_version=2,kind='runner_executable_observation',run_id='synthetic',phase='before',status='captured',
                    bytes=20,sha256='a'*64,go_version='go1.27.2',goos='linux',goarch='amd64',research_results=False)
        after=before | dict(phase='after',status='unchanged')
        verify_runner_observations(proof,before,after,'synthetic')
        for field,value in [('sha256','b'*64),('run_id','foreign'),('status','invalid'),('research_results',True),('bytes',True)]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                verify_runner_observations(proof,before,after | {field:value},'synthetic')
