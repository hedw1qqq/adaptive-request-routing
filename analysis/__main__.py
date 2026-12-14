"""Offline descriptive analysis, fresh publication and storage-only verification."""
import argparse
import json
from pathlib import Path
import sys

from analysis.artifacts import publish_analysis,publish_calibrations,publish_overheads,verify_analysis,DEFAULTS,CALIBRATION_DEFAULTS,OVERHEAD_DEFAULTS,OUTPUT_BYTES
from scripts.artifact_retention import source_file
from scripts.validate_contracts import require
from scripts.verify_run import parse_document


def load_inputs(path,*,calibrations=False,overheads=False):
    path=Path(path).absolute()
    with source_file(path) as stream: raw=stream.read(65537)
    require(len(raw)<=65536,'analysis descriptors exceed 64KiB');value=parse_document(raw.decode('utf-8'))
    require(not (calibrations and overheads),'choose one descriptor kind')
    name='overheads' if overheads else 'calibrations' if calibrations else 'batches'
    require(isinstance(value,dict) and set(value)=={name} and isinstance(value[name],list) and
        1<=len(value[name])<=(16 if overheads else 32 if calibrations else 128),'expected raw descriptors, not cached reports')
    def absolute(text):
        require(isinstance(text,str) and text,'invalid descriptor path')
        return str((path.parent/Path(text)).absolute())
    for item in value[name]:
        if calibrations or overheads:require(isinstance(item,dict) and set(item)=={'root'},'expected raw component root only')
        require(isinstance(item,dict) and 'root' in item,'invalid batch descriptor');item['root']=absolute(item['root'])
        if item.get('registration_evidence_root') is not None: item['registration_evidence_root']=absolute(item['registration_evidence_root'])
        for evidence_name,keys in (('source_evidence',('repo','build_root','binary_root','runner_root')),
            ('compiler_evidence',('repo','build_root','runner_root','output'))):
            if item.get(evidence_name) is not None:
                require(isinstance(item[evidence_name],dict),'invalid descriptor evidence')
                for key in keys:
                    if key in item[evidence_name]: item[evidence_name][key]=absolute(item[evidence_name][key])
    return value[name]


def main():
    parser=argparse.ArgumentParser(description=__doc__);commands=parser.add_subparsers(dest='command',required=True)
    analyze=commands.add_parser('analyze');analyze.add_argument('--inputs',required=True,type=Path);analyze.add_argument('--output',required=True,type=Path)
    for key,default in DEFAULTS.items(): analyze.add_argument('--'+key.replace('_','-'),type=int,default=default)
    analyze.add_argument('--max-output-bytes',type=int,default=OUTPUT_BYTES)
    calibration=commands.add_parser('calibrations');calibration.add_argument('--inputs',required=True,type=Path)
    calibration.add_argument('--output',required=True,type=Path);calibration.add_argument('--max-output-bytes',type=int,default=OUTPUT_BYTES)
    for key,default in CALIBRATION_DEFAULTS.items():calibration.add_argument('--'+key.replace('_','-'),type=int,default=default)
    overhead=commands.add_parser('overheads');overhead.add_argument('--inputs',required=True,type=Path)
    overhead.add_argument('--output',required=True,type=Path);overhead.add_argument('--max-output-bytes',type=int,default=OUTPUT_BYTES)
    for key,default in OVERHEAD_DEFAULTS.items():overhead.add_argument('--'+key.replace('_','-'),type=int,default=default)
    verify=commands.add_parser('verify');verify.add_argument('--input',required=True,type=Path);verify.add_argument('--max-bytes',type=int,default=OUTPUT_BYTES)
    figures=commands.add_parser('figures');figures.add_argument('--input',required=True,type=Path);figures.add_argument('--output',required=True,type=Path)
    figures.add_argument('--data-label',default='DESCRIPTIVE DATA');figures.add_argument('--max-input-bytes',type=int,default=64<<20)
    figures.add_argument('--max-output-bytes',type=int,default=64<<20)
    stored=commands.add_parser('verify-figures');stored.add_argument('--input',required=True,type=Path);stored.add_argument('--max-bytes',type=int,default=64<<20)
    args=parser.parse_args()
    try:
        if args.command=='verify': result=verify_analysis(args.input,max_bytes=args.max_bytes)
        elif args.command=='verify-figures':
            from analysis.figures import verify_figures
            result=verify_figures(args.input,max_bytes=args.max_bytes)
        elif args.command=='figures':
            from analysis.figures import render_figures
            catalog=render_figures(args.input,args.output,data_label=args.data_label,max_input_bytes=args.max_input_bytes,max_output_bytes=args.max_output_bytes)
            result=dict(status='descriptive_figures_published',research_results=False,
                rendered_ids=[e['id'] for e in catalog['entries'] if e['status']=='rendered'],
                pending_ids=[e['id'] for e in catalog['entries'] if e['status']=='not_implemented'])
        elif args.command=='overheads':
            report=publish_overheads(load_inputs(args.inputs,overheads=True),args.output,max_output_bytes=args.max_output_bytes,
                **{key:getattr(args,key) for key in OVERHEAD_DEFAULTS})
            result=dict(status='descriptive_overheads_published',research_results=False,collections=len(report['overheads']),output=str(args.output.absolute()))
        elif args.command=='calibrations':
            report=publish_calibrations(load_inputs(args.inputs,calibrations=True),args.output,max_output_bytes=args.max_output_bytes,
                **{key:getattr(args,key) for key in CALIBRATION_DEFAULTS})
            result=dict(status='descriptive_calibrations_published',research_results=False,runs=len(report['calibrations']),
                output=str(args.output.absolute()))
        else:
            report=publish_analysis(load_inputs(args.inputs),args.output,max_output_bytes=args.max_output_bytes,
                **{key:getattr(args,key) for key in DEFAULTS})
            result=dict(status='descriptive_published',research_results=False,batches=len(report['batches']),
                comparisons=len(report['comparisons']),output=str(args.output.absolute()))
        print(json.dumps(result,sort_keys=True,allow_nan=False));return 0
    except (OSError,ValueError,KeyError,TypeError,ImportError,ArithmeticError) as error:
        print('analysis: '+str(error),file=sys.stderr);return 2


if __name__=='__main__': sys.exit(main())
