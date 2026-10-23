"""Independent actual SDK/native raw and conditional phase audit, not science."""
import argparse
from pathlib import Path,PurePosixPath
from scripts.monotonic_direct import parse_stream,recheck,descriptor
from scripts.validate_contracts import load_document,validate_document
from scripts.verify_run import expected_work_class


def check_reference(reference,reference_root=None):
    if reference_root is None:recheck(reference)
    else:
        # Explicit operator mapping for Windows audits of WSL-native paths;
        # compare bytes/descriptor identity, never silently rewrite raw paths.
        binary=PurePosixPath(reference['path']);meta=PurePosixPath(reference['descriptor_path'])
        assert binary.name=='k6-clock-spike' and meta.parent==binary.parent and meta.name=='report.json'
        local=descriptor(reference_root/binary.name)
        assert {k:v for k,v in reference.items() if k not in ['path','descriptor_path']}=={k:v for k,v in local.items() if k not in ['path','descriptor_path']}


def check(root,reference_root=None):
    def doc(p):return load_document(p.read_text('utf8'))
    for mode in ['normal','cancel','wrong_script']:
        folder=root/mode;report=doc(folder/'report.json');raw=(folder/'k6.stdout').read_bytes()
        assert report['kind']=='native_monotonic_producer_functional_fixture' and report['mode']==mode
        assert report['child_joined'] and report['listener_closed'] and report['research_results'] is False
        assert report['source_verified'] is False and report['accuracy_verified'] is False
        reference=doc(folder/'reference.json')
        check_reference(reference,reference_root)
        clients=[load_document(line) for line in (folder/'client-events.jsonl').read_text().splitlines()]
        http=[load_document(line) for line in (folder/'http-observations.jsonl').read_text().splitlines()]
        assert len(http)==report['http_calls'] and len(clients)==report['client_records']
        for row in clients:validate_document('client-event',row)
        if mode!='normal':
            assert report['accepted'] is False and report['exit_error']
            if mode=='wrong_script':assert not clients and not http and b'ARR_EVENT ' not in raw and not (folder/'source.json').exists()
            else:assert (folder/'source.json').exists()
            try:parse_stream(raw,bound=True)
            except ValueError:pass
            else:raise AssertionError('failed child accepted as closed stream')
            print(mode,'raw retained; API rejects, child/listener joined')
            continue
        assert report['accepted'] is True and not report['exit_error']
        parsed,summary,source=parse_stream(raw,bound=True)
        assert parsed==clients and summary==doc(folder/'summary.json') and source==doc(folder/'source.json')
        binding=doc(folder/'binding.json');validate_document('producer-monotonic-binding',binding);assert binding['producer']==source
        rows=doc(folder/'timeline.json');assert len(rows)==1 and rows[0]['outcome']=='applied'
        for row in rows:validate_document('timeline',row)
        assert rows[0]['origin_utc']==binding['estimated_measurement_origin_utc'] and rows[0]['anchor_uncertainty_ns'] is None
        plan=doc(folder/'load-plan.json');validate_document('load-plan',plan)
        assert summary['planned']==90 and summary['dropped_iterations']==0 and 89<=len(clients)<=90
        assert len({r['request_id'] for r in clients})==len(clients)==len(http)
        observed={r['request_id']:r for r in http};assert len(observed)==len(http)
        for row in clients:
            assert row['outcome']=='success' and row['replica_id']=='synthetic-replica' and row['status']==200
            request=observed[row['request_id']]
            assert all(request[k]==row[k] for k in ['run_id','request_id','work_index','work_class'])
            assert row['request_id']==f"{plan['run_id']}:{row['work_index']}" and row['work_class']==expected_work_class(plan['workload_seed'],row['work_index'],plan['long_fraction'])
        print('normal:',len(clients),'SDK/native HTTP records, source/summary/raw/ledger/timeline agree; accuracy unverified')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True)
    p.add_argument('--reference-root',type=Path,help='explicit local SDK directory mapping for a WSL-path fixture; integrity only')
    args=p.parse_args();check(args.input,args.reference_root)
