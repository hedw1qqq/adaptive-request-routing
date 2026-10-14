"""Synthetic reconciliation fixtures; never experimental results."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
import hashlib

from tests.test_replica_observation import fixture as replica_fixture
from scripts.verify_run import reconcile_events, bounded_rows, verify_run, expected_work_class
from tests.test_generator_input_observation import fixture as input_fixture


def fixture():
    run = 'synthetic_test_fixture'
    client = json.loads((Path(__file__).parent / 'fixtures/contracts/client-valid.json').read_text('utf-8'))
    client.update(request_id=run+':0', work_index=0)
    physical = replica_fixture()
    physical = [r | {'replica_id': 'replica-1'} for r in physical]
    physical[1]['request_id'] = client['request_id']
    router = dict(schema_version=1, protocol_version=2, run_id=run, request_id=client['request_id'],
                  reserve_offset_ns=1, terminal_offset_ns=3, token_id=0, replica_id='replica-1', epoch=0,
                  selected_reason='policy', n_before=0, score_seconds=.01, decision_wait_ns=1,
                  decision_compute_ns=1, feedback_duration_ns=2, upstream_duration_ns=2, attempted=True,
                  outcome='success', penalty_sample_ns=None, estimator_eligible=True, age_active=False,
                  age_changes_winner=False)
    return [client], [router], {'replica-1': physical}


def run_fixture(root):
    root.mkdir()
    clients, routers, physical = fixture()
    config = json.loads((Path(__file__).parent / 'fixtures/contracts/config-valid.json').read_text('utf-8'))
    config['arrivals'].update(start_rate_rps=1, stages=[dict(duration_s=1, rate_rps=1, transition='hold')],
                              preallocated_vus=1, max_vus=1)
    run = clients[0]['run_id']
    load = dict(schema_version=1, protocol_version=2, run_id=run, endpoint='http://router:8080/v1/work',
                workload_seed=str(config['seeds']['workload']), profile='delay', response_bytes=256,
                long_fraction=0, index_offset=0, start_rate_rps=1, stages=[dict(duration_ms=1000, target_rate_rps=1)],
                preallocated_vus=1, max_vus=1, client_deadline_ms=2500, graceful_stop_ms=5000)
    resolution = dict(schema_version=1, protocol_version=2, kind='protocol2_load_resolution', research_results=False,
                      config=config, load_plan=load, measurement_start_offset_ms=0, measurement_end_offset_ms=1000)
    summary = dict(schema_version=1, protocol_version=2, run_id=run, planned=1, actual=1, terminal=1,
                   dropped_iterations=0, iterations=1, preallocated_vus=1, max_vus=1, achieved_rate_rps=1,
                   k6_version='2.3.0')
    def document(name, value): (root / name).write_text(json.dumps(value)+'\n', 'utf-8')
    def rows(name, values): (root / name).write_text(''.join(json.dumps(v)+'\n' for v in values), 'utf-8')
    for name, value in [('resolved-config.json', config), ('load-plan.json', load),
                        ('resolution.json', resolution), ('generator-summary.json', summary)]: document(name, value)
    rows('client-events.jsonl', clients); rows('router.stdout', routers)
    rows('policy-traces.jsonl', []); rows('health-events.jsonl', [])
    for endpoint in config['replicas']['endpoints']:
        replica = endpoint['id']
        values = physical['replica-1'] if replica == 'replica-1' else [
            r | {'replica_id': replica, 'terminal_count': 0} for r in (physical['replica-1'][0], physical['replica-1'][-1])]
        rows(replica+'.stdout', values)
    anchor = dict(schema_version=1, protocol_version=2, kind='producer_anchor', run_id=run,
                  scenario='work', iteration_index=0, scenario_start_unix_ms=1000,
                  observed_unix_ms=1001, clock_probes=[])
    raw = json.dumps(dict(level='info', msg='ARR_ANCHOR '+json.dumps(anchor)))+'\n'
    raw += ''.join(json.dumps(dict(level='info', msg='ARR_EVENT '+json.dumps(v)))+'\n' for v in clients)
    (root / 'k6.stdout').write_text(raw+'ARR_SUMMARY '+json.dumps(summary)+'\n', 'utf-8')
    rows('timeline.jsonl', [])
    receipt = dict(schema_version=1, protocol_version=2, kind='owned_compose_functional_execution', run_id=run,
                   status='completed', start_utc='2026-10-11T00:00:00Z', end_utc='2026-10-11T00:00:03Z',
                   client_events=1, estimated_measurement_origin_utc='2026-10-11T00:00:01Z',
                   measurement_duration_ms=1000, observed_completion_relation='after_conditional_upper',
                   measurement_completion_verified=False, failure_reason=None, artifact_sha256={},
                   artifact_io_success=True, research_results=False, h1_eligible=False, h2_eligible=False,
                   physical_complete=False, resource_verified=False, project='arr-run-'+'a'*12,
                   cleanup_verified=True, readiness_verified=True, settings_requests_verified=True, source_verified=False)
    document('execution-receipt.json', receipt)
    resign(root)


def resign(root):
    path = root / 'execution-receipt.json'
    receipt = json.loads(path.read_text('utf-8'))
    receipt['artifact_sha256'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                  for p in root.iterdir() if p.is_file() and p != path}
    path.write_text(json.dumps(receipt)+'\n', 'utf-8')


class ReconciliationTests(unittest.TestCase):
    def test_partial_environment_capture_is_failed_not_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; run_fixture(root)
            (root / 'environment-after.json').write_text('{}\n', encoding='utf-8')
            resign(root)
            report = verify_run(root)
            self.assertEqual(report['gates']['environment']['status'], 'fail')
            self.assertEqual(report['gates']['runtime']['status'], 'unknown')
            self.assertFalse(report['research_results'])

    def test_partial_runtime_capture_is_failed_not_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; run_fixture(root)
            (root / 'runtime-collection.json').write_text('{}\n', encoding='utf-8')
            resign(root)
            report = verify_run(root)
            self.assertEqual(report['gates']['app_runtime_collection']['status'], 'fail')
            self.assertEqual(report['gates']['runtime']['status'], 'unknown')
            self.assertFalse(report['research_results'])

    def test_optional_source_evidence_is_explicit_and_not_science(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'run'; run_fixture(root)
            evidence=dict(repo=tmp,build_root=Path(tmp)/'build',binary_root=Path(tmp)/'binary',runner_root=Path(tmp)/'runner')
            report=verify_run(root,source_evidence=evidence)
            self.assertEqual(report['gates']['source']['status'],'unknown')
            self.assertFalse(report['h1_eligible']); self.assertFalse(report['h2_eligible'])
            with self.assertRaises(ValueError): verify_run(root,source_evidence={'repo':tmp})

    def test_malformed_generator_mount_shape_returns_failed_gate(self):
        for spec in (dict(services=dict(generator=[])),dict(services=dict(generator=dict(volumes=[dict(target='/data',source=None)])))):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'run'; run_fixture(root)
                (root/'compose.json').write_text(json.dumps(spec),encoding='utf-8'); resign(root)
                self.assertEqual(verify_run(root)['gates']['generator_input']['status'],'fail')

    def test_partial_new_generator_capture_is_not_legacy(self):
        for mode in ('copy_only','owned_mount_only'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)/'run'; run_fixture(root)
                if mode=='copy_only':
                    path=root/'input/load/core.mjs'; path.parent.mkdir(parents=True); path.write_bytes(b'partial capture')
                else:
                    spec=dict(services=dict(generator=dict(volumes=[dict(target='/data',source='/owned/input'),
                                                                    dict(target='/work/load',source='/owned/input/load')])))
                    (root/'compose.json').write_text(json.dumps(spec),encoding='utf-8')
                resign(root)
                self.assertEqual(verify_run(root)['gates']['generator_input']['status'],'fail')

    def test_generator_copies_are_independently_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'run'; run_fixture(root)
            before,after,payloads=input_fixture()
            for name,data in payloads.items():
                path=root/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(data)
            for name,value in [('generator-source-before.json',before),('generator-source-after.json',after)]:
                (root/name).write_text(json.dumps(value)+'\n',encoding='utf-8')
            resign(root)
            result=verify_run(root)
            self.assertEqual(result['gates']['generator_input']['status'],'pass')
            self.assertEqual(result['gates']['source']['status'],'unknown')
            (root/'input/load/core.mjs').write_bytes(b'corrupt copied input'); resign(root)
            self.assertEqual(verify_run(root)['gates']['generator_input']['status'],'fail')

    def test_work_class_matches_pinned_js_vectors(self):
        vectors = [('0', ['short', 'short', 'long']), ('1001', ['short', 'short', 'long']),
                   ('18446744073709551615', ['long', 'short', 'long'])]
        for seed, expected in vectors:
            self.assertEqual([expected_work_class(seed, i, .3) for i in [0, 1, 63]], expected)
    def test_raw_parser_rejects_fatal_unknown_markers_and_bad_order(self):
        for change in ['fatal', 'panic', 'unknown', 'summary_first', 'anchor_last']:
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / 'run'; run_fixture(root)
                path = root/'k6.stdout'; lines = path.read_text('utf-8').splitlines()
                if change in ['fatal', 'panic']:
                    lines.append(json.dumps(dict(level=change, msg='synthetic failure')))
                elif change == 'unknown': lines.append('ARR_UNKNOWN {}')
                elif change == 'summary_first': lines = [lines[-1]]+lines[:-1]
                else: lines = lines[1:]+lines[:1]
                path.write_text('\n'.join(lines)+'\n', 'utf-8'); resign(root)
                self.assertEqual(verify_run(root)['gates']['generator']['status'], 'fail')

    def test_same_request_physical_work_class_must_match_client(self):
        clients, routers, physical = fixture()
        physical['replica-1'][1]['work_class'] = 'long'
        with self.assertRaises(ValueError):
            reconcile_events(clients, routers, physical, run_id='synthetic_test_fixture')

    def test_work_identity_recomputed_from_frozen_seed_and_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; run_fixture(root)
            clients_path = root/'client-events.jsonl'
            client = json.loads(clients_path.read_text('utf-8')); client['work_class'] = 'long'
            clients_path.write_text(json.dumps(client)+'\n', 'utf-8')
            raw_path = root/'k6.stdout'; raw = raw_path.read_text('utf-8').splitlines()
            raw[1] = json.dumps(dict(level='info', msg='ARR_EVENT '+json.dumps(client)))
            raw_path.write_text('\n'.join(raw)+'\n', 'utf-8')
            physical_path = root/'replica-1.stdout'; physical = [json.loads(s) for s in physical_path.read_text('utf-8').splitlines()]
            physical[1]['work_class'] = 'long'
            physical_path.write_text(''.join(json.dumps(v)+'\n' for v in physical), 'utf-8')
            resign(root)
            self.assertEqual(verify_run(root)['gates']['generator']['status'], 'fail')

    def test_deep_json_fails_as_structured_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; run_fixture(root)
            (root/'resolution.json').write_text('['*1500+'0'+']'*1500+'\n', 'utf-8')
            resign(root)
            self.assertEqual(verify_run(root)['gates']['configuration']['status'], 'fail')

    def test_policy_trace_must_match_actual_winner_projection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; run_fixture(root)
            clients, routers, _ = fixture()
            candidate = dict(replica_id='replica-1', n_before=999, oldest_age_ns=0, ewma_seconds=None,
                              fast_seconds=.01, slow_seconds=.01, peak_seconds=None, score_seconds=999,
                              hypothetical_score_seconds=999)
            trace = dict(schema_version=1, protocol_version=2, run_id=clients[0]['run_id'],
                          request_id=clients[0]['request_id'], candidates=[candidate, candidate | {'replica_id': 'replica-2'}],
                          winner='replica-1', hypothetical_winner='replica-1', selected_reason='policy', observation_seed=401001)
            (root/'policy-traces.jsonl').write_text(json.dumps(trace)+'\n', 'utf-8'); resign(root)
            self.assertEqual(verify_run(root)['gates']['events']['status'], 'fail')

    def test_general_report_retains_independent_unknown_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; run_fixture(root)
            report = verify_run(root)
            self.assertEqual(report['gates']['integrity']['status'], 'pass')
            self.assertEqual(report['gates']['events']['status'], 'pass')
            self.assertEqual(report['gates']['physical']['status'], 'pass')
            self.assertEqual(report['gates']['timeline']['status'], 'fail')
            for key in ['source', 'runtime', 'precision', 'measurement_completion']:
                self.assertEqual(report['gates'][key]['status'], 'unknown')
            self.assertFalse(report['research_results'])

    def test_raw_or_config_change_is_detected_even_after_receipt_rehash(self):
        for change in ['raw', 'config']:
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / 'run'; run_fixture(root)
                if change == 'raw': (root / 'k6.stdout').write_text('ARR_SUMMARY {}\n', 'utf-8')
                else:
                    path = root / 'load-plan.json'; value = json.loads(path.read_text('utf-8'))
                    value['workload_seed'] = '999'; path.write_text(json.dumps(value)+'\n', 'utf-8')
                resign(root)
                report = verify_run(root)
                key = 'generator' if change == 'raw' else 'configuration'
                self.assertEqual(report['gates'][key]['status'], 'fail')

    def test_corrupted_payload_is_an_integrity_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; run_fixture(root)
            (root / 'client-events.jsonl').write_bytes(b'changed\n')
            report = verify_run(root)
            self.assertEqual(report['gates']['integrity']['status'], 'fail')

    def test_mutually_consistent_load_files_must_still_match_config_projection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; run_fixture(root)
            load_path, resolution_path = root / 'load-plan.json', root / 'resolution.json'
            load = json.loads(load_path.read_text('utf-8'))
            resolution = json.loads(resolution_path.read_text('utf-8'))
            load['stages'][0]['target_rate_rps'] = 9
            resolution['load_plan'] = load
            load_path.write_text(json.dumps(load)+'\n', 'utf-8')
            resolution_path.write_text(json.dumps(resolution)+'\n', 'utf-8')
            resign(root)
            self.assertEqual(verify_run(root)['gates']['configuration']['status'], 'fail')

    def test_fractional_planned_area_uses_executor_floor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'; run_fixture(root)
            config = json.loads((root/'resolved-config.json').read_text('utf-8'))
            load = json.loads((root/'load-plan.json').read_text('utf-8'))
            resolution = json.loads((root/'resolution.json').read_text('utf-8'))
            receipt = json.loads((root/'execution-receipt.json').read_text('utf-8'))
            config['arrivals'].update(start_rate_rps=2, stages=[dict(duration_s=.5, rate_rps=5, transition='ramp')])
            load.update(start_rate_rps=2, stages=[dict(duration_ms=500, target_rate_rps=5)])
            resolution.update(config=config, load_plan=load, measurement_end_offset_ms=500)
            receipt['measurement_duration_ms'] = 500
            for name, value in [('resolved-config.json', config), ('load-plan.json', load),
                                ('resolution.json', resolution), ('execution-receipt.json', receipt)]:
                (root/name).write_text(json.dumps(value)+'\n', 'utf-8')
            resign(root)
            self.assertEqual(verify_run(root)['gates']['generator']['status'], 'pass')

    def test_complete_observed_relations_never_imply_scientific_eligibility(self):
        result = reconcile_events(*fixture(), run_id='synthetic_test_fixture')
        self.assertEqual(result['reconciliation']['status'], 'pass')
        self.assertEqual(result['physical']['status'], 'pass')
        self.assertEqual(result['counts']['attempts'], 1)
        self.assertFalse(result['research_results'])
        self.assertFalse(result['h1_eligible'])
        self.assertFalse(result['h2_eligible'])

    def test_unclosed_boot_keeps_unknown_tail(self):
        clients, routers, physical = fixture()
        physical['replica-1'].pop()
        result = reconcile_events(clients, routers, physical, run_id='synthetic_test_fixture')
        self.assertEqual(result['physical']['status'], 'unknown')
        self.assertIsNone(result['replicas']['replica-1']['boots'][0]['tail_loss_count'])

    def test_missing_success_terminal_with_closed_boot_fails(self):
        clients, routers, physical = fixture()
        physical['replica-1'].pop(1)
        physical['replica-1'][-1]['terminal_count'] = 0
        result = reconcile_events(clients, routers, physical, run_id='synthetic_test_fixture')
        self.assertEqual(result['reconciliation']['status'], 'fail')
        self.assertEqual(result['differences']['successful_router_without_physical']['count'], 1)

    def test_duplicates_foreign_and_cross_replica_attempts_rejected(self):
        for change in ['client_duplicate', 'router_duplicate', 'foreign', 'physical_duplicate', 'wrong_replica']:
            clients, routers, physical = fixture()
            if change == 'client_duplicate': clients.append(copy.deepcopy(clients[0]))
            elif change == 'router_duplicate': routers.append(copy.deepcopy(routers[0]))
            elif change == 'foreign': clients[0]['run_id'] = 'foreign'
            elif change == 'wrong_replica': routers[0]['replica_id'] = 'replica-2'
            else:
                physical['replica-2'] = [r | {'replica_id': 'replica-2'} for r in physical['replica-1']]
            with self.subTest(change=change), self.assertRaises(ValueError):
                reconcile_events(clients, routers, physical, run_id='synthetic_test_fixture')

    def test_transport_before_router_is_retained_as_difference(self):
        clients, routers, physical = fixture()
        extra = clients[0] | dict(request_id='transport:2', work_index=2, status=None,
                                  outcome='transport_error', error_code=None, replica_id=None)
        clients.append(extra)
        result = reconcile_events(clients, routers, physical, run_id='synthetic_test_fixture')
        self.assertEqual(result['differences']['client_without_router']['count'], 1)
        self.assertEqual(result['reconciliation']['status'], 'unknown')

    def test_line_and_event_limits_and_unterminated_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'rows.jsonl'
            for content, options in [(b'{}\n{}\n', {'max_events': 1}),
                                     (b'{"x":123}\n', {'max_line_bytes': 5}),
                                     (b'{}', {})]:
                path.write_bytes(content)
                with self.subTest(content=content), self.assertRaises(ValueError):
                    list(bounded_rows(path, **options))
