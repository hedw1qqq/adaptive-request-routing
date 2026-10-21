"""Production Go resolver to Python comparison metadata; no workloads or source attestation."""
import argparse
import json
from pathlib import Path

from analysis.contrasts import check_pair_configurations
from analysis.contrasts import paired_effects
from analysis.run_inputs import analyze_run
from scripts.build_provenance import bounded_command,save_document
from scripts.validate_contracts import validate_document,require
from scripts.verify_run import parse_document
from tests.primary_raw_fixture import primary_raw

ROOT=Path(__file__).resolve().parents[1]


def check(executable,output):
    executable=Path(executable).absolute();output=Path(output).absolute();output.mkdir(mode=0o700,exist_ok=False)
    resolved={}
    # Low-rate synthetic raw remains small; this is not C_ref calibration.
    template=parse_document((ROOT/'tests/fixtures/contracts/config-valid.json').read_text('utf-8'))
    template['arrivals']['reference_capacity_rps']=2
    save_document(output/'synthetic-template.json',template)
    keys=[('E01','p2c_dae','default'),('E01','p2c_dae','no_age'),('E05a','p2c_dae','default'),
          ('E05a','p2c_dae','no_age'),('E05a','p2c_peak_ewma','default')]
    for index,(scenario,algorithm,variant) in enumerate(keys):
        args=[str(executable),'resolve-job','--config',str(output/'synthetic-template.json'),
            '--plan-key',f'delay/{scenario}/2001/{algorithm}/{variant}','--run-id','synthetic_contrast_'+str(index),
            '--endpoint','http://router:8080/v1/work']
        stdout,stderr=bounded_command(args,timeout=30,max_stdout=2<<20,max_stderr=65536,evidence_prefix=output/('job-'+str(index)))
        require(not stderr,'successful resolver wrote stderr')
        value=parse_document(stdout.decode('utf-8'));validate_document('job-resolution',value)
        require(value['research_results'] is False and value['h2_eligible'] is False,'resolver promoted science')
        resolved[(scenario,algorithm,variant)]=value
    checks={}
    for hypothesis in ('H1','H2','H3'):
        scenario='E01' if hypothesis=='H2' else 'E05a'
        comparator=('p2c_peak_ewma','default') if hypothesis=='H3' else ('p2c_dae','no_age')
        treatment=resolved[(scenario,'p2c_dae','default')];control=resolved[(scenario,*comparator)]
        require(treatment['job']['block']==control['job']['block'] and treatment['plan']==control['plan'] and
            treatment['template_config_sha256']==control['template_config_sha256'],'resolver pair metadata drift')
        checks[hypothesis]=check_pair_configurations(hypothesis,treatment['config'],control['config'])
    analyses={}
    for index,(key,resolution) in enumerate(resolved.items()):
        raw=output/('synthetic-raw-'+str(index));primary_raw(raw,resolution=resolution)
        observed=analyze_run(raw)
        require(observed['status']=='descriptive_calculated' and observed['measurement']['counts']['sent']==300,
                'fresh synthetic raw is not a closed 300-request measurement')
        require(all(observed['verification']['gates'][name]['status']=='pass' for name in
            ('integrity','configuration','events','generator','timeline','physical','clock_binding')),'synthetic raw audit failed')
        analyses[key]=observed
    pairs={}
    for hypothesis in ('H1','H2','H3'):
        scenario='E01' if hypothesis=='H2' else 'E05a'
        comparator=('p2c_peak_ewma','default') if hypothesis=='H3' else ('p2c_dae','no_age')
        treatment=analyses[(scenario,'p2c_dae','default')]['primary'][hypothesis]
        control=analyses[(scenario,*comparator)]['primary'][hypothesis]
        require(treatment['variants'] is not None and set(treatment['variants'])==set(control['variants']),
                'primary synthetic variants disagree')
        pairs[hypothesis]={name:paired_effects(2001,value,control['variants'][name]) for name,value in treatment['variants'].items()}
        expected=300 if hypothesis=='H2' else 5 if hypothesis=='H1' else 60
        require(all(v['counts']['sent']==expected for v in treatment['variants'].values()),'wrong primary synthetic window')
    require(pairs['H1']['conditional_left_quantization']['block']['effects']['violation_difference']['value']==.2,
            'known worst-case quantization effect drift')
    require(pairs['H2']['nominal']['block']['effects']['log_native_conservative_ratio']['value'] is None,
            'unknown native error bound became a measured value')
    save_document(output/'primary-run-inputs.json',dict(fixture_kind='synthetic_test_fixture',research_results=False,
        runs=list(analyses.values()),paired_calculations=pairs))
    summary=dict(kind='functional_contrast_configuration_check',source_verified=False,research_results=False,
                 resolved_jobs=len(resolved),comparisons=checks,closed_synthetic_raw_runs=len(analyses),
                 primary_paired_variants=sum(len(v) for v in pairs.values()))
    save_document(output/'summary.json',summary)
    print(json.dumps(dict(resolved_jobs=len(resolved),comparisons=list(checks),
        closed_synthetic_raw_runs=len(analyses),primary_paired_variants=sum(len(v) for v in pairs.values()),research_results=False),sort_keys=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();check(args.experiment,args.output)
