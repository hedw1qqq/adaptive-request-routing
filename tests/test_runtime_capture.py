import copy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from scripts.compose_functional import APPS,capture_runtime
from tests.test_runtime_observation import fixture

def containers():
    return [dict(Id=str(i)*64,Image='sha256:'+'a'*64,Config=dict(Labels={'com.docker.compose.service':service,'com.docker.compose.oneoff':'False'},Env=['GOMAXPROCS=1']),
        HostConfig=dict(Memory=1048576),State=dict(Status='running',Running=True,StartedAt='2026-10-14T00:00:00Z'),
        NetworkSettings=dict(Ports={('9080' if service=='router' else '9081')+'/tcp':[dict(HostIp='127.0.0.1',HostPort=str(10000+i))]}))
        for i,service in enumerate(APPS,1)]

class RuntimeCaptureTests(unittest.TestCase):
    def responses(self,url):
        service=APPS[urlsplit(url).port-10001]
        return fixture() | dict(component=service) if url.endswith('/runtime') else dict(boot_id='a'*32)
    def command(self,args,env):
        return SimpleNamespace(stdout=f'127.0.0.1:{10001+APPS.index(args[-2])}'.encode())
    def test_duplicate_and_stopped_rejected_before_endpoint(self):
        original=containers(); changed=copy.deepcopy(original);changed[0]['State']['Running']=False;changed[0]['State']['Status']='exited'
        for rows in [original+[changed[0]],changed]:
            with self.subTest(count=len(rows)),patch('scripts.compose_functional.inspect_project',return_value=rows),patch('scripts.compose_functional.command',side_effect=self.command),patch('scripts.compose_functional.get_json',side_effect=self.responses) as read,patch('scripts.compose_functional.write_json'):
                with self.assertRaises(ValueError):capture_runtime([],{},Path('unused'),'synthetic','synthetic','test')
                read.assert_not_called()

    def test_matching_running_generations_capture(self):
        with patch('scripts.compose_functional.inspect_project',return_value=containers()),patch('scripts.compose_functional.command',side_effect=self.command),patch('scripts.compose_functional.get_json',side_effect=self.responses),patch('scripts.compose_functional.write_json') as save:
            result=capture_runtime([],{},Path('unused'),'synthetic','synthetic','test')
            self.assertEqual(set(result),set(APPS));self.assertTrue(save.called)

if __name__=='__main__':unittest.main()
