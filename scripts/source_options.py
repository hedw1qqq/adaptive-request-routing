"""Shared explicit source evidence shape and optional SDK CLI group."""
from pathlib import Path

from scripts.artifact_retention import require

SDK_ROOTS = ('rebuild_root', 'source_root', 'dependency_root')


def validate_sdk(value):
    require(isinstance(value, dict) and value.keys() == set(SDK_ROOTS) and
            all(isinstance(v, (str, Path)) and str(v) for v in value.values()),
            'invalid SDK source evidence options')
    return value


def validate_evidence(value):
    require(value is None or isinstance(value, dict) and
            {'repo', 'build_root', 'binary_root', 'runner_root'} <= value.keys() <=
            {'repo', 'build_root', 'binary_root', 'runner_root', 'go', 'sdk_evidence'},
            'invalid source evidence options')
    if value is not None and 'sdk_evidence' in value:
        validate_sdk(value['sdk_evidence'])
    return value


def add_sdk_arguments(parser):
    for name in SDK_ROOTS:
        parser.add_argument('--sdk-' + name.replace('_', '-'), type=Path)


def sdk_from_args(args, parser):
    values = {name: getattr(args, 'sdk_' + name) for name in SDK_ROOTS}
    if not any(v is not None for v in values.values()):
        return None
    if not all(v is not None for v in values.values()):
        parser.error('all three SDK source roots are required together')
    return validate_sdk(values)


def attach_sdk(args, parser, evidence):
    sdk = sdk_from_args(args, parser)
    if sdk is not None:
        if evidence is None:
            parser.error('SDK source roots require app/binary/runner source evidence')
        evidence = evidence | dict(sdk_evidence=sdk)
    return validate_evidence(evidence)
