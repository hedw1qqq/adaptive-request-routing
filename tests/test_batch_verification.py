"""General serial batch contracts; fixtures are synthetic, never study data."""
from copy import deepcopy
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.artifact_retention import inventory
from scripts.batch_verification import verify_batch, audit_and_publish_batch, verify_index
from tests.test_verify_run import run_fixture, resign


def encoded(value): return (json.dumps(value,separators=(',',':'),ensure_ascii=False)+'\n').encode()
def doc(root,name,value): (root/name).write_bytes(encoded(value))
def read(root,name): return json.loads((root/name).read_bytes())
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def row(phase,bi,attempt,ji,**values):
    return dict(schema_version=1,protocol_version=2,batch_id='synthetic_batch',phase=phase,
        block_index=bi,attempt=attempt,job_index=ji,assignment=None,run_id='',verdict=None,
        receipt_sha256=None,failure_reason=None) | values


def fixture(root,counts=(3,1),external=(),fatal=None,before_dispatch=False,cooldown_cancel=False):
    root.mkdir();(root/'runs').mkdir()
    seed=root/'runs'/'seed';run_fixture(seed)
    original=read(seed,'resolution.json')
    for path in seed.iterdir(): path.unlink()
    seed.rmdir()
    plan=dict(kind='',preliminary=False,primary_blocks=0,warmup_seconds=0,drain_seconds=0,cooldown_seconds=0,
        schedule_order_seed=0,order_algorithm='',registration_sha256='',e09_rates=None,e09_source=None)
    limits=dict(run_timeout_ms=60000,cleanup_timeout_ms=30000,per_run_artifact_bytes=1<<20,
        wall_budget_ms=86400000,artifact_budget_bytes=1<<30)
    schedule=dict(schema_version=1,protocol_version=2,kind='functional_fixture_batch_schedule',execution_authorized=False,
        research_results=False,plan=plan,blocks=[dict(selection=dict(cell_key='functional_fixture',block=i+1),
        jobs=[],functional_runs=[deepcopy(original) for _ in range(count)]) for i,count in enumerate(counts)],
        template_sha256={},limits=limits,max_block_attempts=2,runs=sum(counts),worst_run_attempts=2*sum(counts),
        worst_wall_ms=2*sum(counts)*150000,worst_artifact_bytes=0,metadata_reserve_bytes=0)
    schedule['metadata_reserve_bytes']=65536+2*len(encoded(schedule))+schedule['worst_run_attempts']*73728
    schedule['worst_artifact_bytes']=schedule['worst_run_attempts']*limits['per_run_artifact_bytes']+schedule['metadata_reserve_bytes']
    ledger=[];attempted=observed=invalid=serial=0;status='completed';stop=False
    for bi,count in enumerate(counts):
        for attempt in (1,2):
            bad=False
            for ji in range(count):
                serial+=1;run=f'br_{serial:032x}';project=f'arr-run-{serial:012x}';directory=root/'runs'/run
                resolution=deepcopy(original);resolution['load_plan']['run_id']=run
                assignment=dict(block_index=bi,attempt=attempt,job_index=ji,run_id=run,project=project,
                    directory=str(directory.absolute()),resolution=resolution,canonical_job=None,
                    limits=dict(run_timeout_ms=60000,cleanup_timeout_ms=30000,artifact_budget_bytes=1<<20))
                ledger.append(row('assigned',bi,attempt,ji,assignment=assignment,run_id=run))
                if before_dispatch:
                    ledger.append(row('not_attempted',bi,attempt,ji,run_id=run,failure_reason='parent_canceled_before_dispatch'))
                    status='aborted';stop=True;break
                run_fixture(directory)
                def replace(value):
                    if isinstance(value,dict): return {k:replace(v) for k,v in value.items()}
                    if isinstance(value,list): return [replace(v) for v in value]
                    return value.replace('synthetic_test_fixture',run) if isinstance(value,str) else value
                for path in directory.iterdir():
                    if path.name=='k6.stdout':
                        path.write_text(path.read_text('utf-8').replace('synthetic_test_fixture',run),encoding='utf-8')
                    else:
                        values=[replace(json.loads(line)) for line in path.read_text('utf-8').splitlines()]
                        path.write_bytes(b''.join(encoded(value) for value in values))
                for name,value in [('resolution.json',resolution),('resolved-config.json',resolution['config']),('load-plan.json',resolution['load_plan'])]:
                    doc(directory,name,value)
                proof=read(directory,'execution-receipt.json');proof['project']=project;doc(directory,'execution-receipt.json',proof);resign(directory)
                attempted+=1
                kind='fatal' if fatal==(bi,attempt,ji) else 'external_invalid' if (bi,attempt,ji) in external else 'observed'
                ledger.append(row('finished',bi,attempt,ji,run_id=run,verdict=dict(kind=kind,reason='' if kind=='observed' else 'fixture_failure'),
                    receipt_sha256=digest(directory/'execution-receipt.json')))
                if kind=='fatal': status='invalid';stop=True;break
                if kind=='external_invalid':
                    invalid+=1;bad=True
                    for pending in range(ji+1,count): ledger.append(row('not_attempted',bi,attempt,pending,failure_reason='block_attempt_invalid'))
                    break
            if stop: break
            if cooldown_cancel: status='aborted';stop=True;break
            ledger.append(row('block_attempt_finished',bi,attempt,-1,verdict=dict(kind='external_invalid' if bad else 'observed',reason='')))
            if not bad: observed+=1;break
            if attempt==2: status='invalid_limit';stop=True
        if stop: break
    proof=dict(schema_version=1,protocol_version=2,kind='functional_batch_execution',batch_id='synthetic_batch',status=status,
        schedule_sha256='',runs_attempted=attempted,blocks_observed=observed,external_invalid_attempts=invalid,
        failure_reason=None if status=='completed' else 'two_external_invalid_attempts' if status=='invalid_limit' else
        'parent_canceled' if status=='aborted' else 'execution_failed',artifact_sha256={},artifact_io_success=True,
        research_results=False,h1_eligible=False,h2_eligible=False)
    doc(root,'batch-schedule.json',schedule)
    (root/'batch-ledger.jsonl').write_bytes(b''.join(encoded(value) for value in ledger))
    doc(root,'execution-receipt.json',proof);resign_batch(root)


def resign_batch(root):
    r=read(root,'execution-receipt.json');r['artifact_sha256']={name:digest(root/name) for name in ('batch-schedule.json','batch-ledger.jsonl')}
    r['schedule_sha256']=r['artifact_sha256']['batch-schedule.json'];doc(root,'execution-receipt.json',r)


class BatchVerificationTests(unittest.TestCase):
    def test_multiple_blocks_full_slots_and_atomic_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root);before=inventory(root)
            report=verify_batch(root)
            for name in ('integrity','schedule','ledger','run_binding'):
                self.assertEqual(report['gates'][name]['status'],'pass',(name,report))
            self.assertEqual([a['state'] for a in report['attempts']],['observed','not_needed','observed','not_needed'])
            self.assertEqual(len(report['runs']),4)
            self.assertEqual(sum(len(a['jobs']) for a in report['attempts']),8)
            self.assertFalse(report['research_results']);self.assertFalse(report['h1_eligible'])
            self.assertEqual(inventory(root),before)
            target=Path(tmp)/'index';audit_and_publish_batch(root,target)
            self.assertEqual(verify_index(target)['scope'],'storage_integrity_only')
            with self.assertRaises((OSError,ValueError)): audit_and_publish_batch(root,target)
            self.assertEqual(inventory(root),before)

    def test_repeat_invalidates_whole_attempt_without_mixing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root,external=((0,1,1),))
            report=verify_batch(root)
            self.assertEqual(report['gates']['ledger']['status'],'pass',report)
            first,second=report['attempts'][:2]
            self.assertEqual(first['state'],'external_invalid');self.assertEqual(second['state'],'observed')
            self.assertEqual([j['state'] for j in first['jobs']],['finished','finished','not_attempted'])
            self.assertTrue(all(j['state']=='finished' for j in second['jobs']))
            self.assertEqual(len(report['runs']),6)
            self.assertEqual(report['gates']['exclusion_evidence']['status'],'unknown')
            self.assertTrue(all(not a['analysis_selected'] for a in report['attempts']))

    def test_fatal_and_two_invalid_preserve_unstarted_slots(self):
        for kwargs,state in [(dict(fatal=(0,1,1)),'fatal'),(dict(external=((0,1,0),(0,2,0))),'external_invalid'),
                             (dict(before_dispatch=True),'aborted')]:
            with self.subTest(kwargs=kwargs),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw';fixture(root,**kwargs);report=verify_batch(root)
                self.assertEqual(report['gates']['ledger']['status'],'pass',report)
                self.assertEqual(report['attempts'][0]['state'],state)
                self.assertFalse(report['h2_eligible'])
                self.assertEqual(len(report['attempts']),4)

    def test_rehashed_ledger_order_resolution_path_limits_and_counts_fail(self):
        for mutation,gate in [('order','ledger'),('foreign','ledger'),('path','ledger'),('limits','ledger'),
            ('resolution','ledger'),('count','ledger'),('orphan','run_binding'),('retained_config','run_binding'),('sha','run_binding')]:
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw';fixture(root)
                ledger=[json.loads(line) for line in (root/'batch-ledger.jsonl').read_text('utf-8').splitlines()]
                if mutation=='order': ledger[0],ledger[1]=ledger[1],ledger[0]
                elif mutation=='foreign': ledger[1]['run_id']='br_'+'f'*32
                elif mutation=='path': ledger[0]['assignment']['directory']=str(Path(tmp)/'outside')
                elif mutation=='limits': ledger[0]['assignment']['limits']['run_timeout_ms']+=1
                elif mutation=='resolution': ledger[0]['assignment']['resolution']['config']['seeds']['workload']+=1
                elif mutation=='count':
                    receipt=read(root,'execution-receipt.json');receipt['runs_attempted']-=1;doc(root,'execution-receipt.json',receipt)
                elif mutation=='orphan': (root/'runs'/'orphan').mkdir()
                elif mutation=='sha': ledger[1]['receipt_sha256']='f'*64
                else:
                    run=root/'runs'/ledger[0]['run_id'];r=read(run,'resolution.json');r['config']['seeds']['routing']+=1;doc(run,'resolution.json',r);resign(run)
                (root/'batch-ledger.jsonl').write_bytes(b''.join(encoded(value) for value in ledger));resign_batch(root)
                report=verify_batch(root)
                self.assertEqual(report['gates'][gate]['status'],'fail',report)
                if mutation=='retained_config': self.assertEqual(len(report['runs']),4)

    def test_zero_dispatch_without_ledger_retains_all_scheduled_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root,before_dispatch=True)
            (root/'batch-ledger.jsonl').unlink()
            r=read(root,'execution-receipt.json');r['artifact_sha256'].pop('batch-ledger.jsonl');doc(root,'execution-receipt.json',r)
            report=verify_batch(root)
            self.assertEqual(report['gates']['ledger']['status'],'pass',report)
            self.assertEqual(len(report['attempts']),4)
            self.assertTrue(all(a['state']=='not_started' for a in report['attempts']))
            self.assertEqual(report['runs'],{})

    def test_file_only_archive_restore_preserves_before_dispatch_audit(self):
        from scripts.artifact_retention import archive,restore
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';fixture(raw,before_dispatch=True)
            expected=verify_batch(raw)
            archive(raw,root/'retained.zip');restore(root/'retained.zip',root/'restored')
            self.assertFalse((root/'restored/runs').exists())
            restored=verify_batch(root/'restored',recorded_root=str(raw.absolute()))
            self.assertEqual(restored['gates']['run_binding']['status'],'pass',restored['gates'])
            self.assertEqual(restored,expected)

    def test_missing_populated_runs_is_not_validated_as_empty(self):
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            raw=Path(tmp)/'raw';fixture(raw)
            self.assertTrue((raw/'runs').resolve().is_relative_to(Path(tmp).resolve()))
            shutil.rmtree(raw/'runs')
            report=verify_batch(raw)
            self.assertEqual(report['gates']['run_binding']['status'],'fail')
            self.assertEqual(len(report['runs']),4)

    def test_canceled_cooldown_does_not_invent_block_summary(self):
        for external in ((),((0,1,1),)):
            with self.subTest(external=external),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw';fixture(root,external=external,cooldown_cancel=True)
                report=verify_batch(root)
                self.assertEqual(report['gates']['ledger']['status'],'pass',report)
                self.assertEqual(report['receipt_status'],'aborted')
                self.assertEqual(report['attempts'][0]['state'],'incomplete')
                self.assertEqual(report['ledger_counts']['blocks_observed'],0)

    def test_missing_fatal_receipt_is_retained_unknown_without_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root,fatal=(0,1,0))
            ledger=[json.loads(line) for line in (root/'batch-ledger.jsonl').read_text('utf-8').splitlines()]
            (root/'runs'/ledger[0]['run_id']/'execution-receipt.json').unlink();ledger[1]['receipt_sha256']=None
            (root/'batch-ledger.jsonl').write_bytes(b''.join(encoded(r) for r in ledger));resign_batch(root)
            report=verify_batch(root)
            self.assertEqual(report['gates']['ledger']['status'],'pass')
            self.assertEqual(report['gates']['run_binding']['status'],'unknown')
            self.assertEqual(len(report['runs']),1)
            self.assertEqual(report['attempts'][0]['state'],'fatal')

    def test_canceled_run_cannot_become_external_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root,external=((0,1,0),))
            ledger=[json.loads(line) for line in (root/'batch-ledger.jsonl').read_text('utf-8').splitlines()]
            run=root/'runs'/ledger[0]['run_id'];r=read(run,'execution-receipt.json')
            r.update(status='aborted',failure_reason='parent_canceled');doc(run,'execution-receipt.json',r)
            ledger[1]['receipt_sha256']=digest(run/'execution-receipt.json')
            (root/'batch-ledger.jsonl').write_bytes(b''.join(encoded(r) for r in ledger));resign_batch(root)
            report=verify_batch(root)
            self.assertEqual(report['gates']['run_binding']['status'],'fail')
            self.assertEqual(len(report['runs']),5)

    def test_event_budget_does_not_hide_other_assignments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root)
            report=verify_batch(root,max_events=10)
            self.assertEqual(report['gates']['ledger']['status'],'pass')
            self.assertEqual(len(report['runs']),4)
            self.assertEqual(report['gates']['run_quality']['status'],'fail')

    def test_publication_rejects_mutation_and_storage_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root);target=Path(tmp)/'index'
            original=verify_batch
            def changed(*args,**kwargs):
                result=original(*args,**kwargs);(root/'changed.txt').write_bytes(b'changed');return result
            with patch('scripts.batch_verification.verify_batch',side_effect=changed):
                with self.assertRaises(ValueError): audit_and_publish_batch(root,target)
            self.assertFalse(target.exists());self.assertFalse(list(Path(tmp).glob('.arr-batch-index-*')))
            (root/'changed.txt').unlink();audit_and_publish_batch(root,target)
            valid=(target/'batch-index.json').read_bytes()
            with (target/'batch-index.json').open('ab') as stream: stream.write(b' ')
            with self.assertRaises(ValueError): verify_index(target)
            # Rehashing cannot turn malformed metadata into a valid index DTO.
            value=json.loads(valid);value['gates']['ledger']['status']='bogus';doc(target,'batch-index.json',value)
            (target/'checksums.sha256').write_text(digest(target/'batch-index.json')+'  batch-index.json\n',encoding='utf-8')
            with self.assertRaises(ValueError): verify_index(target)

    def test_bad_child_receipt_never_erases_other_assigned_runs(self):
        for mutation in ('malformed','claimed_missing','payload_hash'):
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'raw';fixture(root)
                ledger=[json.loads(line) for line in (root/'batch-ledger.jsonl').read_text('utf-8').splitlines()]
                child=root/'runs'/ledger[0]['run_id'];proof=read(child,'execution-receipt.json')
                if mutation=='malformed': (child/'execution-receipt.json').write_bytes(b'not JSON\n')
                else:
                    proof['artifact_sha256']['missing.json' if mutation=='claimed_missing' else 'resolution.json']='0'*64
                    doc(child,'execution-receipt.json',proof)
                with self.assertRaises(ValueError): inventory(root)
                self.assertIsNone(inventory(root,verify_receipts=False)['receipt_identity'])
                report=verify_batch(root)
                self.assertEqual(len(report['attempts']),4,report)
                self.assertEqual(len(report['runs']),4,report)
                self.assertEqual(report['gates']['run_binding']['status'],'fail')
                others=[value for key,value in report['runs'].items() if key!=ledger[0]['run_id']]
                self.assertTrue(all(value['verification'] is not None for value in others))
                target=Path(tmp)/'index';audit_and_publish_batch(root,target)
                self.assertEqual(verify_index(target)['scope'],'storage_integrity_only')

    def test_late_raw_change_after_staging_verification_cancels_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root);target=Path(tmp)/'index'
            def changed(stage):
                result=verify_index(stage)
                (root/'changed-after-stage.txt').write_bytes(b'changed')
                return result
            with patch('scripts.batch_verification.verify_index',side_effect=changed):
                with self.assertRaisesRegex(ValueError,'raw changed before index publication'):
                    audit_and_publish_batch(root,target)
            self.assertFalse(target.exists())
            self.assertFalse(list(Path(tmp).glob('.arr-batch-index-*')))

    def test_external_registration_without_capture_fails_without_losing_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root)
            report=verify_batch(root,registration_evidence_root=Path(tmp)/'external')
            self.assertEqual(report['gates']['registration_reference_integrity']['status'],'fail')
            self.assertEqual(len(report['runs']),4)
            with self.assertRaises(ValueError):
                audit_and_publish_batch(root,Path(tmp)/'external'/'index',registration_evidence_root=Path(tmp)/'external')

    def test_late_ledger_error_keeps_already_parsed_assignments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root)
            ledger=[json.loads(line) for line in (root/'batch-ledger.jsonl').read_text('utf-8').splitlines()]
            ledger[-1]['job_index']=0
            (root/'batch-ledger.jsonl').write_bytes(b''.join(encoded(value) for value in ledger));resign_batch(root)
            report=verify_batch(root)
            self.assertEqual(report['gates']['ledger']['status'],'fail')
            self.assertEqual(len(report['runs']),4)
            self.assertTrue(all(value['verification'] is not None for value in report['runs'].values()))

    def test_output_alias_into_raw_is_rejected_before_audit_or_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'raw';fixture(root)
            alias=Path(tmp)/'alias'
            resolution=nullcontext()
            try: alias.symlink_to(root,target_is_directory=True)
            except OSError:
                # Windows without symlink privilege: simulate the resolved alias;
                # hosted Linux exercises the actual directory link.
                original=Path.resolve
                def resolved(path,*args,**kwargs):
                    return root/'index' if path==alias/'index' else original(path,*args,**kwargs)
                resolution=patch('scripts.batch_verification.Path.resolve',new=resolved)
            with resolution,patch('scripts.batch_verification.verify_batch',side_effect=AssertionError('audit must not run')):
                with self.assertRaises(ValueError): audit_and_publish_batch(root,alias/'index')


if __name__=='__main__': unittest.main()
