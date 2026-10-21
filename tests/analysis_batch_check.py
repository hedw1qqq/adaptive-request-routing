"""Go-owned metadata plus complete synthetic raw: whole-attempt primary joins."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from unittest.mock import patch

from analysis.batches import analyze_batches
from scripts.artifact_retention import inventory
from scripts.batch_verification import ROOT_FILES,encoded,recorded_path
from scripts.build_provenance import save_document
from scripts.validate_contracts import require
from tests.primary_raw_fixture import primary_raw,document
from tests.test_verify_run import resign


def rebind_receipts(root):
    if not (root/'batch-ledger.jsonl').exists(): return
    ledger=[json.loads(line) for line in (root/'batch-ledger.jsonl').read_text('utf-8').splitlines()]
    for row in ledger:
        if row['phase']=='finished':
            row['receipt_sha256']=hashlib.sha256((root/'runs'/row['run_id']/'execution-receipt.json').read_bytes()).hexdigest()
    (root/'batch-ledger.jsonl').write_bytes(b''.join(encoded(row) for row in ledger))
    receipt=json.loads((root/'execution-receipt.json').read_bytes())
    receipt['artifact_sha256']['batch-ledger.jsonl']=hashlib.sha256((root/'batch-ledger.jsonl').read_bytes()).hexdigest()
    document(root,'execution-receipt.json',receipt)


def materialize(source,destination):
    destination.mkdir(mode=0o700);(destination/'runs').mkdir(mode=0o700)
    for name in ROOT_FILES:
        if (source/name).is_file(): shutil.copyfile(source/name,destination/name)
    ledger_path=destination/'batch-ledger.jsonl'
    ledger=[json.loads(line) for line in ledger_path.read_text('utf-8').splitlines()] if ledger_path.exists() else []
    mapping=None
    for row in ledger:
        if row['phase']!='assigned': continue
        assignment=row['assignment'];mapping=str(recorded_path(assignment['directory']).parent.parent)
        root=destination/'runs'/assignment['run_id'];primary_raw(root,resolution=assignment['resolution'])
        receipt=json.loads((root/'execution-receipt.json').read_bytes());receipt['project']=assignment['project']
        document(root,'execution-receipt.json',receipt);resign(root)
    rebind_receipts(destination)
    return dict(root=destination,recorded_root=mapping)


def corrupt_client(root,run):
    directory=root/'runs'/run;path=directory/'client-events.jsonl'
    values=[json.loads(line) for line in path.read_text('utf-8').splitlines()]
    values[0]['full_call_duration_ns']+=1
    path.write_bytes(b''.join(encoded(value) for value in values));resign(directory);rebind_receipts(root)


def check(source,output):
    source=Path(source).absolute();output=Path(output).absolute()
    require(not output.resolve().is_relative_to(source.resolve()) and not source.resolve().is_relative_to(output.resolve()),
        'checker output overlaps input')
    output.mkdir(mode=0o700,exist_ok=False)
    inputs=[materialize(source/name,output/name) for name in ('E01','E05a','E01-aborted')]
    before=[inventory(item['root'],verify_receipts=False) for item in inputs]
    result=analyze_batches(inputs,resamples=40)
    require(all(inventory(item['root'],verify_receipts=False)==original for item,original in zip(inputs,before)),'synthetic raw changed')
    for h in ('H1','H2','H3'):
        comparison=result['comparisons'][h]
        require(comparison['nominal_n']==10 and comparison['available_n']==1 and len(comparison['missing_blocks'])==9 and
            comparison['variants'] is None and comparison['summary_null_reason']=='incomplete_nominal_blocks',
            'incomplete primary coverage became a subset inference')
        point=comparison['blocks'][0]
        require(point['block_id']==2006 and len(point['variants'])==(1 if h=='H2' else 6),'wrong primary block/variants')
    repeat=next(b for b in result['batches'] if b['batch_id'].endswith('E05a'))
    aborted=next(b for b in result['batches'] if b['batch_id'].endswith('aborted'))
    require(aborted['audit']['receipt_status']=='aborted' and not aborted['audit']['runs'] and
        all(a['state']=='not_started' for a in aborted['audit']['attempts']) and
        aborted['blocks'][0]['status']=='not_observed','zero-dispatch slots were fabricated or erased')
    require([a['state'] for a in repeat['audit']['attempts']]==['external_invalid','observed'] and
        repeat['blocks'][0]['candidate_attempt']==2 and repeat['blocks'][0]['status']=='observed_descriptive','wrong repeat selection')
    old={j['run_id'] for j in repeat['audit']['attempts'][0]['jobs'] if j['run_id']}
    for pair in result['comparisons']['H1']['blocks'][0]['variants'].values():
        require(pair['treatment_run_id'] not in old and pair['comparator_run_id'] not in old,'attempts mixed')
    reverse=analyze_batches(reversed(inputs),resamples=40)
    require(reverse==result,'batch input permutation changed output')
    bad=output/'bad-nonprimary';shutil.copytree(inputs[1]['root'],bad)
    member=next(run for run,item in repeat['audit']['runs'].items() if item['attempt']==2 and
        item['canonical_job']['job']['variant']=='with_age')
    corrupt_client(bad,member)
    rejected=analyze_batches([inputs[0],dict(root=bad,recorded_root=inputs[1]['recorded_root'])],resamples=40)
    require(rejected['comparisons']['H1']['available_n']==rejected['comparisons']['H3']['available_n']==0,
        'bad nonprimary member failed to invalidate the whole block')
    require(rejected['comparisons']['H2']['available_n']==1,'unrelated primary cell was erased')
    prior=output/'bad-prior-attempt';shutil.copytree(inputs[1]['root'],prior);corrupt_client(prior,next(iter(old)))
    retained=analyze_batches([inputs[0],dict(root=prior,recorded_root=inputs[1]['recorded_root'])],resamples=40)
    require(retained['comparisons']['H1']['available_n']==1 and any(
        b['audit']['gates']['run_quality']['status']=='fail' for b in retained['batches']),
        'prior invalid attempt erased the later whole observation or lost its failure')
    try: analyze_batches([inputs[0],inputs[0]])
    except ValueError: pass
    else: raise ValueError('duplicate raw accepted')
    late=output/'late';shutil.copytree(inputs[0]['root'],late)
    from analysis.batches import _summarize
    def mutate(*args,**kwargs):
        value=_summarize(*args,**kwargs)
        with (late/'batch-inputs.json').open('ab') as stream: stream.write(b' ')
        return value
    with patch('analysis.batches._summarize',side_effect=mutate):
        try: analyze_batches([dict(root=late,recorded_root=inputs[0]['recorded_root'])],resamples=40)
        except ValueError: pass
        else: raise ValueError('late raw mutation survived final guard')
    result['fixture_kind']='synthetic_test_fixture'
    save_document(output/'summary.json',result)
    print(json.dumps(dict(batches=3,retained_runs=sum(len(b['audit']['runs']) for b in result['batches']),
        primary_pairs=3,paired_variants=13,nominal_n=10,available_n=1,inference_unavailable=True,research_results=False)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();check(args.input,args.output)
