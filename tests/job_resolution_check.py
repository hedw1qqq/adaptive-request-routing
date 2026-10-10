"""Go CLI -> Python schemas -> pinned k6 plan checks. No HTTP load or research data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from scripts.validate_contracts import validate_document

ROOT = Path(__file__).resolve().parents[1]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write_new(path, document):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2)


def command(binary, args):
    completed = subprocess.run([str(binary), *args], cwd=ROOT, text=True,
                               encoding='utf-8', capture_output=True, timeout=30)
    require(completed.returncode == 0, f'CLI failed: {completed.stderr}')
    return json.loads(completed.stdout)


def check(experiment, k6, output, prepare_only=False):
    output.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix='arr-job-fixture-', dir=output)).resolve()
    common = json.loads((ROOT / 'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
    cpu = json.loads(json.dumps(common))
    cpu['workload'].update(profile='cpu', cpu_iterations=1000)
    cpu['arrivals']['reference_capacity_rps'] = 500  # synthetic, separate reference
    templates = {'delay': directory / 'delay.json', 'cpu': directory / 'cpu.json'}
    write_new(templates['delay'], common)
    write_new(templates['cpu'], cpu)
    plan = command(experiment, ['plan'])
    require(plan['workload_runs'] == 468, 'plan matrix mismatch')
    # One block from every unique profile/scenario/rate/method/variant cell.
    jobs = [j for j in plan['jobs'] if j['block'] == 2001]
    golden = {'E01': 189000, 'E02': 294000, 'E03': 174000, 'E04': 189000,
              'E05a': 261000, 'E05b': 189000, 'E06b': 189000, 'E07': 219000,
              'E08': 315000, 'E11': 261000, 'E11b': 261000}
    cases = []
    for index, job in enumerate(jobs):
        args = ['resolve-job', '--config', str(templates[job['profile']]), '--plan-key', job['plan_key'],
                '--run-id', f'synthetic_job_{index}', '--endpoint', 'http://router:8080/v1/work']
        resolved = command(experiment, args)
        validate_document('job-resolution', resolved)
        validate_document('config', resolved['config'])
        validate_document('load-plan', resolved['load_plan'])
        require(resolved['job'] == job and not resolved['research_results'] and not resolved['h2_eligible'],
                'job binding/eligibility mismatch')
        require(resolved['config']['observations']['seed'] == 402001, 'observation seed mismatch')
        require(resolved['config']['arrivals']['reference_capacity_rps'] == (500 if job['profile'] == 'cpu' else 1000),
                'reference capacity changed by scenario')
        write_new(directory / f'resolution-{index}.json', resolved)
        if job['scenario'] == 'E09':
            expected = {0.8: 297000, 1.0: 369000, 1.2: 441000}[job['e09_alpha']]
        else:
            expected = golden[job['scenario']]
        if job['profile'] == 'cpu':
            expected //= 2
        cases.append(dict(plan=resolved['load_plan'], expected_iterations=expected))

    # Integrity fixtures exercise nondefault registered E09 through the actual CLI.
    raw = directory / 'pilot-synthetic.jsonl'
    raw.write_bytes(b'synthetic_test_fixture; research_results:false\n')
    selection = dict(schema_version=1, protocol_version=2, kind='e09_pilot_selection',
                     pilot_block_ids=[1001, 1002, 1003], e09_rates=[.65, .85, 1.05],
                     inputs=[dict(path=raw.name, sha256=hashlib.sha256(raw.read_bytes()).hexdigest())])
    selection_path = directory / 'selection.json'
    write_new(selection_path, selection)
    source = dict(path=selection_path.name, sha256=hashlib.sha256(selection_path.read_bytes()).hexdigest())
    registration = dict(schema_version=1, protocol_version=2, kind='protocol2_plan_registration',
                        primary_blocks=10, warmup_seconds=90, drain_seconds=5, cooldown_seconds=30,
                        schedule_order_seed=300000, e09_rates=selection['e09_rates'], e09_source=source)
    registration_path = directory / 'registration.json'
    write_new(registration_path, registration)
    for alpha, expected in ((.65, 243000), (.85, 315000), (1.05, 387000)):
        resolved = command(experiment, ['resolve-job', '--config', str(templates['delay']),
                            '--plan-key', f'delay/E09/alpha-{alpha}/2001/p2c_dae/default',
                            '--run-id', f'synthetic_registered_{alpha}', '--endpoint', 'http://router/v1/work',
                            '--mode', 'registered', '--registration', str(registration_path)])
        validate_document('job-resolution', resolved)
        validate_document('config', resolved['config'])
        validate_document('load-plan', resolved['load_plan'])
        require(resolved['plan']['e09_rates'] == selection['e09_rates'] and resolved['plan']['e09_source'] == source,
                'registered E09 source/rates lost')
        require(resolved['plan']['registration_sha256'] == hashlib.sha256(registration_path.read_bytes()).hexdigest()
                and not resolved['h2_eligible'] and not resolved['research_results'], 'registration hash/eligibility')
        cases.append(dict(plan=resolved['load_plan'], expected_iterations=expected))
        write_new(directory / f'registered-{alpha}.json', resolved)

    write_new(directory / 'cases.json', cases)
    script = directory / 'check.mjs'
    core_import = os.path.relpath(ROOT / 'load/core.mjs', directory).replace('\\', '/')
    script.write_text('import {validatePlan, plannedIterations, buildOptions} from '
                      + json.dumps(core_import) + ';\n'
                      + 'const cases = JSON.parse(open("./cases.json"));\n'
                      + 'for (const c of cases) { validatePlan(c.plan); buildOptions(c.plan); '
                        'if (plannedIterations(c.plan) !== c.expected_iterations) throw new Error("golden area mismatch"); }\n'
                      + 'export const options = {vus:1, iterations:1};\n'
                      + 'export default function() { console.log("ARR_JOB_RESOLUTION " + cases.length + " passed research_results=false"); }\n',
                      encoding='utf-8')
    if prepare_only:
        print(f'{len(cases)} Go CLI/Python fixtures prepared; k6_pending=true; research_results=false; script={script}')
        return directory
    result = subprocess.run([str(k6), 'run', '--quiet', '--no-usage-report', '--summary-mode', 'disabled', str(script)],
                            cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=30)
    log = result.stdout + result.stderr
    (directory / 'k6-validation.log').write_text(log, encoding='utf-8')
    require(result.returncode == 0 and f'ARR_JOB_RESOLUTION {len(cases)} passed' in log, 'k6 validation failed: ' + log)
    print(f'{len(cases)} Go CLI/Python schema/k6 fixtures passed; research_results=false; artifacts={directory}')
    return directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', required=True, type=Path)
    parser.add_argument('--k6', type=Path)
    parser.add_argument('--prepare-only', action='store_true', help='prepare on Windows, then run check.mjs with native Linux k6; never reports k6 passed')
    parser.add_argument('--output', default=ROOT / 'tmp', type=Path)
    args = parser.parse_args()
    if not args.prepare_only and args.k6 is None:
        parser.error('--k6 required unless --prepare-only')
    check(args.experiment.resolve(), args.k6.resolve() if args.k6 else None, args.output, args.prepare_only)


if __name__ == '__main__':
    main()
