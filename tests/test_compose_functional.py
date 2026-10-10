"""Owned Compose functional fixtures, not scientific data."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.compose_functional import validate_project, validate_owned_containers, parse_generator_output, reconcile, cleanup
from scripts.compose_functional import captured_environment


class ComposeFunctionalTests(unittest.TestCase):
    def test_owner_captures_only_consumed_nonsecret_settings(self):
        env = {'ARR_RUN_ID': 'functional_safe', 'ARR_GO_IMAGE': 'pinned',
               'ARR_REPLICA_4_ADMIN_PORT': '5004', 'ARR_SECRET': 'synthetic_secret',
               'DOCKER_HOST': 'private_endpoint', 'UNRELATED': 'value'}
        self.assertEqual(captured_environment(env), {k: env[k] for k in (
            'ARR_RUN_ID', 'ARR_GO_IMAGE', 'ARR_REPLICA_4_ADMIN_PORT')})

    def test_cleanup_removes_owned_stopped_oneoff_before_network_down(self):
        project = 'arr-functional-0123456789ab'
        oneoff = {'Id': 'owned-generator', 'Config': {'Labels': {'com.docker.compose.project': project,
                  'com.docker.compose.service': 'generator', 'com.docker.compose.oneoff': 'True'}}, 'State': {'Status': 'exited'}}
        with patch('scripts.compose_functional.inspect_project', side_effect=[[oneoff], []]), patch('scripts.compose_functional.command') as invoke:
            cleanup(project, {})
            operations = [call.args[0] for call in invoke.call_args_list]
            self.assertIn(['docker', 'rm', 'owned-generator'], operations)
            self.assertEqual(operations[0], ['docker', 'rm', 'owned-generator'])

    def test_unknown_oneoff_service_stops_cleanup_before_mutation(self):
        project = 'arr-functional-0123456789ab'
        other = {'Id': 'unknown', 'Config': {'Labels': {'com.docker.compose.project': project,
                 'com.docker.compose.service': 'foreign', 'com.docker.compose.oneoff': 'True'}}}
        with patch('scripts.compose_functional.inspect_project', return_value=[other]), patch('scripts.compose_functional.command') as invoke:
            with self.assertRaises(ValueError):
                cleanup(project, {})
            invoke.assert_not_called()

    def test_cleanup_rejects_foreign_or_empty_ownership(self):
        project = 'arr-functional-0123456789ab'
        validate_project(project)
        owned = [{'Id': 'id1', 'Config': {'Labels': {'com.docker.compose.project': project}}}]
        validate_owned_containers(project, owned)
        for name in ('main', 'arr-functional-', 'arr-functional-../../other', 'other-0123456789ab'):
            with self.assertRaises(ValueError):
                validate_project(name)
        for containers in ([{'Id': 'id1', 'Config': {'Labels': {'com.docker.compose.project': 'other'}}}],
                           [{'Id': 'id1', 'Config': {'Labels': {}}}]):
            with self.assertRaises(ValueError):
                validate_owned_containers(project, containers)

    def test_generator_parser_rejects_hidden_errors_and_missing_summary(self):
        event = {'request_id': 'fixture:0'}
        summary = {'actual': 1, 'terminal': 1, 'iterations': 1, 'dropped_iterations': 0}
        record = json.dumps({'level': 'info', 'msg': 'ARR_EVENT ' + json.dumps(event)})
        line = 'ARR_SUMMARY ' + json.dumps(summary)
        events, parsed = parse_generator_output((record + '\n' + line + '\n').encode())
        self.assertEqual(events, [event])
        self.assertEqual(parsed, summary)
        for data in (record, line + '\n' + line, record + '\n' + line + '\n' + json.dumps({'level': 'error', 'msg': 'lost'})):
            with self.assertRaises(ValueError):
                parse_generator_output(data.encode())

    def test_reconciliation_catches_missing_duplicate_and_failed_terminals(self):
        clients = [{'request_id': 'fixture:0', 'outcome': 'success', 'replica_id': 'a'}]
        routers = [{'request_id': 'fixture:0', 'outcome': 'success', 'replica_id': 'a'}]
        replicas = [{'request_id': 'fixture:0', 'outcome': 'success', 'replica_id': 'a'}]
        summary = {'actual': 1, 'terminal': 1, 'iterations': 1, 'dropped_iterations': 0}
        reconcile(clients, routers, replicas, summary)
        for c, r, p, s in ((clients, [], replicas, summary), (clients, routers * 2, replicas, summary),
                           (clients, routers, replicas, summary | {'dropped_iterations': 1}),
                           ([clients[0] | {'outcome': 'deadline'}], routers, replicas, summary),
                           (clients, routers, [replicas[0] | {'replica_id': 'b'}], summary)):
            with self.assertRaises(ValueError):
                reconcile(c, r, p, s)
