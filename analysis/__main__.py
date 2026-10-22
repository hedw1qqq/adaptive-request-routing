"""Offline descriptive analysis, fresh publication and storage-only verification."""
import argparse
import json
from pathlib import Path
import sys

from analysis.artifacts import publish_analysis,verify_analysis,DEFAULTS,OUTPUT_BYTES
from scripts.artifact_retention import source_file
from scripts.validate_contracts import require
from scripts.verify_run import parse_document


def load_inputs(path):
    path=Path(path).absolute()
    with source_file(path) as stream: raw=stream.read(65537)
    require(len(raw)<=65536,'analysis descriptors exceed 64KiB');value=parse_document(raw.decode('utf-8'))
    require(isinstance(value,dict) and set(value)=={'batches'} and isinstance(value['batches'],list) and
        1<=len(value['batches'])<=128,'expected batches descriptors, not cached reports')
    def absolute(text):
        require(isinstance(text,str) and text,'invalid descriptor path')
        return str((path.parent/Path(text)).absolute())
    for item in value['batches']:
        require(isinstance(item,dict) and 'root' in item,'invalid batch descriptor');item['root']=absolute(item['root'])
        if item.get('registration_evidence_root') is not None: item['registration_evidence_root']=absolute(item['registration_evidence_root'])
        for name,keys in (('source_evidence',('repo','build_root','binary_root','runner_root')),
            ('compiler_evidence',('repo','build_root','runner_root','output'))):
            if item.get(name) is not None:
                require(isinstance(item[name],dict),'invalid descriptor evidence')
                for key in keys:
                    if key in item[name]: item[name][key]=absolute(item[name][key])
    return value['batches']


def main():
    parser=argparse.ArgumentParser(description=__doc__);commands=parser.add_subparsers(dest='command',required=True)
    analyze=commands.add_parser('analyze');analyze.add_argument('--inputs',required=True,type=Path);analyze.add_argument('--output',required=True,type=Path)
    for key,default in DEFAULTS.items(): analyze.add_argument('--'+key.replace('_','-'),type=int,default=default)
    analyze.add_argument('--max-output-bytes',type=int,default=OUTPUT_BYTES)
    verify=commands.add_parser('verify');verify.add_argument('--input',required=True,type=Path);verify.add_argument('--max-bytes',type=int,default=OUTPUT_BYTES)
    args=parser.parse_args()
    try:
        if args.command=='verify': result=verify_analysis(args.input,max_bytes=args.max_bytes)
        else:
            report=publish_analysis(load_inputs(args.inputs),args.output,max_output_bytes=args.max_output_bytes,
                **{key:getattr(args,key) for key in DEFAULTS})
            result=dict(status='descriptive_published',research_results=False,batches=len(report['batches']),
                comparisons=len(report['comparisons']),output=str(args.output.absolute()))
        print(json.dumps(result,sort_keys=True,allow_nan=False));return 0
    except (OSError,ValueError,KeyError,TypeError) as error:
        print('analysis: '+str(error),file=sys.stderr);return 2


if __name__=='__main__': sys.exit(main())
