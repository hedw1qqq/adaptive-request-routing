"""Explicit retained SDK evidence, bound to run identity and app committed inputs."""
from pathlib import Path
import tarfile

from scripts.artifact_retention import require
from scripts.build_provenance import bounded_document
from scripts.source_options import validate_sdk
from scripts import sdk_dependency, sdk_build_proof


def evidence_state(evidence):
    validate_sdk(evidence)
    root, source, dependency = (Path(evidence[name]).absolute()
                               for name in ('rebuild_root', 'source_root', 'dependency_root'))
    require(not any(path.is_symlink() or path.exists() and not path.is_dir()
                    for path in (root, source, dependency)), 'SDK evidence root is not a regular directory')
    report = root / 'report.json'
    if report.exists():
        value = bounded_document(report)
        require(isinstance(value, dict) and value.get('kind') == 'committed_sdk_rebuild_probe',
                'invalid SDK rebuild evidence')
        if value.get('status') == 'failed':
            return dict(status='fail', reason='failed_sdk_build')
        require(value.get('status') == 'rebuild_observed', 'SDK rebuild is incomplete/unsupported')
    required = [report, root / 'repository/snapshot-provenance.json',
                root / 'sdk-files-before.json', root / 'sdk-files-after.json',
                source / 'sdk-source.tar.gz', source / 'sdk-commit.raw']
    require(not any(path.is_symlink() for path in required), 'SDK evidence marker is a symlink')
    if any(not path.exists() for path in required) or not dependency.exists():
        return dict(status='unknown', reason='missing_sdk_source_evidence')
    return None


def verify_sdk_binding(repo, evidence, reference, build, *, go='go'):
    require(evidence_state(evidence) is None, 'SDK source evidence is unavailable')
    try:
        report = sdk_build_proof.verify(repo, evidence['rebuild_root'], evidence['source_root'],
                                        evidence['dependency_root'], go=go)
    except tarfile.TarError as error:
        raise ValueError('invalid SDK source archive') from error
    retained = sdk_dependency.verify(evidence['dependency_root'], reference)
    require(report['status'] == 'pass' and report['sdk_build_verified'] is True and
            report['binary_sha256'] == retained['sha256'] and
            report['descriptor_sha256'] == retained['descriptor_sha256'], 'SDK build/run identity mismatch')
    entries = {row['path']: row for row in build['source_files']}
    for name, record in report['committed_inputs'].items():
        require(name in entries and record == {key: entries[name][key] for key in ('bytes', 'sha256')},
                'SDK build inputs differ from app committed source')
    return report
