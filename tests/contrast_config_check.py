"""Production Go resolver to Python comparison metadata; no workloads or source attestation."""
import argparse
import json
from pathlib import Path

from analysis.contrasts import check_pair_configurations
from scripts.build_provenance import bounded_command,save_document
from scripts.validate_contracts import validate_document,require
from scripts.verify_run import parse_document

ROOT=Path(__file__).resolve().parents[1]


def check(executable,output):
    executable=Path(executable).absolute();output=Path(output).absolute();output.mkdir(mode=0o700,exist_ok=False)
    resolved={}
    keys=[('E01','p2c_dae','default'),('E01','p2c_dae','no_age'),('E05a','p2c_dae','default'),
          ('E05a','p2c_dae','no_age'),('E05a','p2c_peak_ewma','default')]
    for index,(scenario,algorithm,variant) in enumerate(keys):
        args=[str(executable),'resolve-job','--config',str(ROOT/'tests/fixtures/contracts/config-valid.json'),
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
    summary=dict(kind='functional_contrast_configuration_check',source_verified=False,research_results=False,
                 resolved_jobs=len(resolved),comparisons=checks)
    save_document(output/'summary.json',summary)
    print(json.dumps(dict(resolved_jobs=len(resolved),comparisons=list(checks),research_results=False),sort_keys=True))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();check(args.experiment,args.output)
