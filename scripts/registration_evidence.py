"""Bounded E09 referenced-file integrity; no pilot quality or compiler claim."""
import hashlib
import os
from pathlib import Path
import stat

from scripts.artifact_retention import path_set,safe_path,source_file,index_bytes,limits,regular
from scripts.validate_contracts import require,validate_document
from scripts.verify_run import parse_document,gate


def directory(info):
    return stat.S_ISDIR(info.st_mode) and not getattr(info,'st_file_attributes',0)&0x400


def reference_path(root,name):
    path=root;parents=[]
    for part in safe_path(name).parts[:-1]:
        path=path/part;info=path.lstat()
        require(directory(info),'unsafe registration evidence directory')
        parents.append((path,info))
    return root.joinpath(*safe_path(name).parts),parents


def audit_registration_references(registration,root=None,*,max_files=10000,max_bytes=1<<30):
    limits(max_files,max_bytes)
    observation=dict(schema_version=1,protocol_version=2,kind='registration_reference_integrity',
                     scope='referenced_file_integrity_only',files=[],missing=[],total_bytes=0,
                     inventory_sha256=None,research_results=False)
    if registration is None:
        require(root is None,'registration evidence supplied without captured registration')
        return gate('unknown','registration_not_captured'),observation
    raw=registration['registration_json'].encode('utf-8')
    require(len(raw)<=65536,'registration metadata bound')
    config=parse_document(raw.decode('utf-8'));validate_document('plan-registration',config)
    observation['registration_sha256']=hashlib.sha256(raw).hexdigest()
    source=config['e09_source']
    if source is None:
        require(registration['pilot_selection_json'] is None,'unexpected pilot selection')
        observation['scope']='no_external_references'
        return gate('pass'),observation
    selection_raw=registration['pilot_selection_json']
    require(isinstance(selection_raw,str) and len(selection_raw.encode('utf-8'))<=65536,'missing/oversized pilot selection')
    selection=parse_document(selection_raw);validate_document('e09-pilot-selection',selection)
    require(selection['e09_rates']==config['e09_rates'],'pilot rates differ')
    references=[source]+selection['inputs']
    require(len(references)<=max_files,'registration evidence file budget exceeded')
    path_set([r['path'] for r in references])
    require(hashlib.sha256(selection_raw.encode('utf-8')).hexdigest()==source['sha256'],'captured selection hash mismatch')
    if root is None: return gate('unknown','registration_evidence_root_not_supplied'),observation
    root=Path(root).absolute()
    try: root_info=root.lstat()
    except FileNotFoundError: return gate('unknown','registration_evidence_root_missing'),observation
    require(directory(root_info),'unsafe registration evidence root')
    observed=[];directories={root:root_info}
    for reference in sorted(references,key=lambda r:r['path']):
        name=reference['path'];opened=False
        try:
            path,parents=reference_path(root,name)
            for parent,info in parents:
                require(parent not in directories or os.path.samestat(directories[parent],info),'registration evidence parent changed')
                directories.setdefault(parent,info)
            initial=path.lstat()
            with source_file(path) as stream:
                opened=True
                require(stream.seek(0,2)<=max_bytes-observation['total_bytes'],'registration evidence byte budget exceeded')
                stream.seek(0);digest=hashlib.sha256();size=0
                while chunk:=stream.read(128<<10):
                    size+=len(chunk)
                    require(size<=max_bytes-observation['total_bytes'],'registration evidence byte budget exceeded')
                    digest.update(chunk)
            require(digest.hexdigest()==reference['sha256'],'referenced pilot evidence hash mismatch')
            observation['files'].append(dict(path=name,bytes=size,sha256=digest.hexdigest()))
            observation['total_bytes']+=size
            observed.append((path,initial))
        except FileNotFoundError:
            require(not opened,'registration evidence disappeared after reading')
            observation['missing'].append(name)
    for path,initial in observed:
        try: current=path.lstat()
        except FileNotFoundError as error: raise ValueError('registration evidence disappeared after reading') from error
        require(regular(current) and os.path.samestat(initial,current) and initial.st_size==current.st_size and
                initial.st_mtime_ns==current.st_mtime_ns,'registration evidence changed during audit')
    for parent,initial in directories.items():
        current=parent.lstat()
        require(directory(current) and os.path.samestat(current,initial),'registration evidence parent/root changed')
    observation['inventory_sha256']=hashlib.sha256(index_bytes(observation['files'])).hexdigest()
    return (gate('unknown','referenced_pilot_files_missing') if observation['missing'] else gate('pass')),observation
