"""Actual SDK Docker relay/raw/ownership audit; never an accuracy proof."""
import argparse
from pathlib import Path
from scripts.validate_contracts import load_document,validate_document
from scripts.monotonic_direct import parse_stream,CLOCK_SOURCE
from tests.monotonic_native_check import check_reference
from tests.docker_clock_check import check_networks


def check(root,reference_root=None):
    def doc(path):return load_document(path.read_text('utf8'))
    for mode in ['complete','setup-fail']:
        folder=root/mode;proof=doc(folder/'fixture.json')
        assert proof['kind']=='docker_monotonic_clock_functional_fixture' and proof['mode']==mode and proof['clock_source']==CLOCK_SOURCE
        assert proof['source_verified'] is False and proof['accuracy_verified'] is False
        check_networks(folder,proof)
        check_reference(doc(folder/'producer-reference.json'),reference_root)
        mount=doc(folder/'sdk-mount.json')
        assert mount['type']=='bind' and mount['destination']=='/arr-k6' and mount['read_only'] is True and mount['observed_source'] and mount['source_verified'] is False
        states=[load_document(line) for line in (folder/'states.jsonl').read_text('utf8').splitlines()]
        statuses=[s['inspection']['container']['status'] for s in states]
        if mode=='complete':assert statuses==['created','running','exited']
        else:assert statuses in [['created','running','exited'],['created','exited','exited']]
        generations=[]
        for row in states:
            view=row['inspection'];container=view['container']
            assert container['container_id']==proof['container_id'] and container['project']==proof['project'] and container['run_id']==proof['run_id']
            assert container['image_id']==proof['image_id'] and container['service']==container['role']=='generator'
            assert container['restart_count']==0 and container['restart_policy']=='no'
            assert view['path']=='/arr-k6' and view['args']==['run','--config','/data/k6-config.json','--quiet','--no-usage-report','--new-machine-readable-summary=false','--log-format=json','--log-output=stdout','/work/load/monotonic-bound-workload.mjs']
            assert view['tty'] is False and view['auto_remove'] is False and view['log_driver']=='json-file' and view['log_options_empty'] is True
            assert row['context']==states[0]['context'] and row['daemon_id']==states[0]['daemon_id']
            generations.append(container['started_utc'])
        assert generations[0]=='0001-01-01T00:00:00Z' and generations[1]==generations[2]!=generations[0]
        records=[load_document(line) for line in (folder/'records.jsonl').read_text('utf8').splitlines()]
        raw=(folder/'stdout.log').read_bytes()
        if mode=='setup-fail':
            assert states[-1]['inspection']['container']['exit_code']!=0 and not records
            assert proof['client_count']==proof['summary_count']==0 and not (folder/'producer-binding.json').exists()
            assert raw and b'ARR_MONO_BOUND_ANCHOR ' not in raw and b'ARR_EVENT ' not in raw
            print('bad credential: zero work; failed source retained and owned cleanup joined')
            continue
        assert states[-1]['inspection']['container']['exit_code']==0
        clients,summary,source=parse_stream(raw,bound=True)
        expected=[dict(kind='monotonic_anchor',payload=source)]+[dict(kind='client',payload=r) for r in clients]+[dict(kind='monotonic_summary',payload=summary)]
        assert records==expected and len(clients)==proof['client_count']>=50 and proof['summary_count']==1
        assert summary['dropped_iterations']==0 and abs(summary['planned']-len(clients))<=1
        binding=doc(folder/'producer-binding.json');validate_document('producer-monotonic-binding',binding)
        assert binding['producer']==source and binding['warmup_ns']==0
        for row in clients:
            assert row['outcome']=='transport_error' and row['status'] is None and row['replica_id'] is None
        print(len(clients),'actual SDK Docker transport-error observations; 3ns probes, raw/interval/networks/lifecycle agree; accuracy unknown')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True);p.add_argument('--reference-root',type=Path)
    args=p.parse_args();check(args.input,args.reference_root)
