"""Fresh descriptive analysis publication. Stored checksums are not scientific proof."""
import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import tempfile

from analysis.batches import analyze_batches
from analysis.evidence import OPTIONS,preflight,guard_batch_evidence
from scripts.artifact_retention import inventory,index_bytes,source_file,sync_directory,publish_directory
from scripts.validate_contracts import require
from scripts.verify_run import parse_document

ROOT=Path(__file__).resolve().parents[1]
OUTPUT_BYTES=256<<20
DEFAULTS=dict(max_events_per_batch=200000,max_files_per_batch=10000,max_bytes_per_batch=1<<30,
    max_total_bytes=16<<30,resamples=10000,seed=91001)
FILES=('analysis.json','inputs.json')
CALIBRATION_DEFAULTS=dict(max_bytes_per_run=1<<30,max_total_bytes=4<<30,max_records_per_run=1000000)
OVERHEAD_DEFAULTS=dict(max_bytes_per_collection=32<<20,max_total_bytes=256<<20)


def _disjoint(a,b): return not (a.is_relative_to(b) or b.is_relative_to(a))


def _directory(path):
    info=path.lstat()
    require(stat.S_ISDIR(info.st_mode) and not path.is_symlink() and not getattr(info,'st_file_attributes',0)&0x400,
        'invalid analysis directory')


def _inputs(values,destination):
    destination=Path(destination).absolute()
    require(not destination.exists() and not destination.is_symlink(),'analysis destination must be fresh')
    for parent in (destination.parent,*destination.parent.parents): _directory(parent)
    items=[];protected=[]
    for value in values:
        require(len(items)<128 and isinstance(value,dict) and {'root'}<=value.keys()<=({'root'}|OPTIONS),'invalid analysis descriptor')
        item=dict(value,root=Path(value['root']).absolute());items.append(item);protected.append(item['root'])
        for name,keys in (('source_evidence',('build_root','binary_root','runner_root')),
            ('compiler_evidence',('build_root','runner_root','output'))):
            evidence=item.get(name)
            if evidence is not None:
                require(isinstance(evidence,dict),'invalid evidence options')
                protected.extend(Path(evidence[k]).absolute() for k in keys if k in evidence)
        if item.get('registration_evidence_root') is not None: protected.append(Path(item['registration_evidence_root']).absolute())
    require(items,'empty analysis inputs')
    require(all(_disjoint(destination,p) and _disjoint(destination.resolve(),p.resolve()) for p in protected),
        'analysis destination overlaps raw/evidence')
    return preflight(items),destination


def _sources():
    files=sorted([*ROOT.glob('analysis/*.py'),*ROOT.glob('scripts/*.py'),*ROOT.glob('schemas/**/*.json'),*ROOT.glob('requirements/*.lock')])
    require(len(files)<=512,'analyzer source file bound');entries=[];total=0
    for path in files:
        digest=hashlib.sha256();size=0
        with source_file(path) as source:
            while chunk:=source.read(131072):
                size+=len(chunk);total+=len(chunk);require(total<=16<<20,'analyzer source byte bound');digest.update(chunk)
        entries.append(dict(path=path.relative_to(ROOT).as_posix(),size=size,sha256=digest.hexdigest()))
    return dict(scope='observed_files_not_loaded_code_attestation',source_verified=False,
        python_implementation=platform.python_implementation(),python_version=platform.python_version(),files=entries)


def _jsonable(value):
    if isinstance(value,Path): return str(value)
    if isinstance(value,dict): return {k:_jsonable(v) for k,v in value.items()}
    if isinstance(value,list): return [_jsonable(v) for v in value]
    return value


def _write_json(path,value,budget):
    digest=hashlib.sha256();size=0
    with path.open('xb') as stream:
        # Streaming encoding avoids a second complete serialized copy.
        for text in json.JSONEncoder(ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).iterencode(value):
            raw=text.encode('utf-8');size+=len(raw);require(size<=budget,'analysis output byte bound');digest.update(raw);stream.write(raw)
        require(size+1<=budget,'analysis output byte bound');stream.write(b'\n');digest.update(b'\n');size+=1
        stream.flush();os.fsync(stream.fileno())
    return size,digest.hexdigest()


def _guard_inputs(items,result,options):
    reports={b['input_root']:b['audit'] for b in result['batches']}
    require(len(reports)==len(items) and set(reports)=={str(i['root']) for i in items},'analysis input/report mismatch')
    for item in items:
        guard_batch_evidence(item['root'],reports[str(item['root'])],item,
            max_files=options['max_files_per_batch'],max_bytes=options['max_bytes_per_batch'])
    for item in items:
        current=inventory(item['root'],max_files=options['max_files_per_batch'],max_bytes=options['max_bytes_per_batch'],verify_receipts=False)
        require(hashlib.sha256(index_bytes(current)).hexdigest()==reports[str(item['root'])]['input_inventory_sha256'],
            'raw changed before analysis publication')


def publish_analysis(inputs,destination,*,max_output_bytes=OUTPUT_BYTES,**options):
    require(options.keys()<=DEFAULTS.keys(),'unknown analysis option')
    require(type(max_output_bytes) is int and 1<=max_output_bytes<=1<<30,'invalid output bound')
    options=DEFAULTS|options;items,destination=_inputs(inputs,destination);sources=_sources()
    result=analyze_batches(items,**options)
    provenance=dict(schema_version=1,protocol_version=2,kind='descriptive_analysis_inputs',research_results=False,
        batches=_jsonable(items),analysis_options=options,analyzer=sources)
    return _publish_result(result,provenance,destination,max_output_bytes,sources,lambda:_guard_inputs(items,result,options))


def _publish_result(result,provenance,destination,max_output_bytes,sources,guard):
    with tempfile.TemporaryDirectory(prefix='.arr-analysis-',dir=destination.parent) as temporary:
        stage=Path(temporary)/'artifact';stage.mkdir(mode=0o700);total=0;hashes=[]
        for name,value in zip(FILES,(result,provenance)):
            size,digest=_write_json(stage/name,value,max_output_bytes-total);total+=size;hashes.append(digest+'  '+name+'\n')
        checksums=''.join(hashes).encode('ascii');require(total+len(checksums)<=max_output_bytes,'aggregate output byte bound')
        with (stage/'checksums.sha256').open('xb') as stream:
            stream.write(checksums);stream.flush();os.fsync(stream.fileno())
        verify_analysis(stage,max_bytes=max_output_bytes);sync_directory(stage)
        guard()
        require(_sources()==sources,'analyzer sources changed before publication')
        publish_directory(stage,destination);sync_directory(destination.parent)
    return result


def publish_calibrations(inputs,destination,*,max_output_bytes=OUTPUT_BYTES,**options):
    from analysis.calibration_inputs import read_calibration,calibration_inventory
    require(isinstance(inputs,(list,tuple)) and 1<=len(inputs)<=32,'expected1-32calibration descriptors')
    require(options.keys()<=CALIBRATION_DEFAULTS.keys(),'unknown calibration analysis option')
    options=CALIBRATION_DEFAULTS|options
    require(all(type(v) is int and 1<=v<=CALIBRATION_DEFAULTS[k] for k,v in options.items()),'invalid calibration analysis bounds')
    require(type(max_output_bytes) is int and 1<=max_output_bytes<=1<<30,'invalid output bound')
    destination=Path(destination).absolute();require(not destination.exists() and not destination.is_symlink(),'analysis destination must be fresh')
    for parent in (destination.parent,*destination.parent.parents):_directory(parent)
    roots=[]
    for item in inputs:
        require(isinstance(item,dict) and set(item)=={'root'},'expected raw calibration root, not cached report')
        root=Path(item['root']).absolute()
        require(_disjoint(root,destination) and _disjoint(root.resolve(),destination.resolve()),'analysis destination overlaps calibration raw')
        roots.append(root)
    require(len(set(p.resolve() for p in roots))==len(roots),'duplicate calibration root')
    sources=_sources();records=[];total=0
    for root in roots:
        value=read_calibration(root,max_bytes=min(options['max_bytes_per_run'],options['max_total_bytes']-total),
            max_records=options['max_records_per_run'])
        total+=value['input_bytes'];require(total<=options['max_total_bytes'],'aggregate calibration byte bound')
        records.append(value)
    require(len({r['run_id'] for r in records})==len(records),'duplicate calibration run identity')
    result=dict(schema_version=1,protocol_version=2,kind='observed_calibration_calculation',scope='descriptive_calibration',
        research_results=False,h1_eligible=False,h2_eligible=False,h3_eligible=False,precision_evidence_verified=False,
        source_verified=False,qualified_capacity=False,scientific_conclusion=None,input_bytes=total,calibrations=records)
    provenance=dict(schema_version=1,protocol_version=2,kind='descriptive_analysis_inputs',research_results=False,
        calibrations=[dict(root=str(p)) for p in roots],analysis_options=options,analyzer=sources)
    def guard():
        for root,value in zip(roots,records):
            current=calibration_inventory(root,max_bytes=options['max_bytes_per_run'])
            require(hashlib.sha256(index_bytes(current)).hexdigest()==value['input_inventory_sha256'],
                'calibration raw changed before publication')
    return _publish_result(result,provenance,destination,max_output_bytes,sources,guard)


def publish_overheads(inputs,destination,*,max_output_bytes=OUTPUT_BYTES,**options):
    from analysis.overhead_inputs import read_overhead,overhead_inventory
    require(isinstance(inputs,(list,tuple)) and 1<=len(inputs)<=16,'expected1-16overhead descriptors')
    require(options.keys()<=OVERHEAD_DEFAULTS.keys(),'unknown overhead option');options=OVERHEAD_DEFAULTS|options
    require(all(type(v) is int and 1<=v<=OVERHEAD_DEFAULTS[k] for k,v in options.items()),'invalid overhead bounds')
    require(type(max_output_bytes) is int and 1<=max_output_bytes<=1<<30,'invalid output bound')
    destination=Path(destination).absolute();require(not destination.exists() and not destination.is_symlink(),'analysis destination must be fresh')
    for parent in (destination.parent,*destination.parent.parents):_directory(parent)
    roots=[]
    for item in inputs:
        require(isinstance(item,dict) and set(item)=={'root'},'expected overhead raw root')
        root=Path(item['root']).absolute()
        require(_disjoint(root,destination) and _disjoint(root.resolve(),destination.resolve()),'analysis overlaps overhead raw');roots.append(root)
    require(len({p.resolve() for p in roots})==len(roots),'duplicate overhead root')
    sources=_sources();records=[];total=0
    for root in roots:
        value=read_overhead(root,max_bytes=min(options['max_bytes_per_collection'],options['max_total_bytes']-total))
        total+=value['input_bytes'];records.append(value)
    require(len({r['collection_id'] for r in records})==len(records),'duplicate overhead evidence copy')
    result=dict(schema_version=1,protocol_version=2,kind='observed_overhead_calculation',scope='descriptive_overhead',
        research_results=False,h1_eligible=False,h2_eligible=False,h3_eligible=False,h5_eligible=False,precision_evidence_verified=False,
        source_verified=False,qualified_overhead=False,scientific_conclusion=None,input_bytes=total,overheads=records)
    provenance=dict(schema_version=1,protocol_version=2,kind='descriptive_analysis_inputs',research_results=False,
        overheads=[dict(root=str(p)) for p in roots],analysis_options=options,analyzer=sources)
    def guard():
        for root,record in zip(roots,records):
            current=overhead_inventory(root,max_bytes=options['max_bytes_per_collection'])
            require(hashlib.sha256(index_bytes(current)).hexdigest()==record['input_inventory_sha256'],'overhead raw changed before publication')
    return _publish_result(result,provenance,destination,max_output_bytes,sources,guard)


def verify_analysis(root,*,max_bytes=OUTPUT_BYTES):
    require(type(max_bytes) is int and 1<=max_bytes<=1<<30,'invalid stored analysis byte bound')
    root=Path(root).absolute();_directory(root)
    require({p.name for p in root.iterdir()}==set(FILES)|{'checksums.sha256'},'analysis member set mismatch')
    total=0;hashes=[];documents=[]
    for name in FILES:
        with source_file(root/name) as source: raw=source.read(max_bytes-total+1)
        total+=len(raw);require(total<=max_bytes,'stored analysis byte bound')
        documents.append(parse_document(raw.decode('utf-8')));hashes.append(hashlib.sha256(raw).hexdigest()+'  '+name+'\n')
    with source_file(root/'checksums.sha256') as source: checksum=source.read(257)
    require(total+len(checksum)<=max_bytes and checksum==''.join(hashes).encode('ascii'),'analysis checksums/bound mismatch')
    analysis,inputs=documents
    require(all(type(d[k]) is int for d in documents for k in ('schema_version','protocol_version')) and
        analysis['schema_version']==inputs['schema_version']==1 and analysis['protocol_version']==inputs['protocol_version']==2 and
        (analysis['kind'],analysis['scope']) in (('observed_primary_batch_calculation','descriptive_functional'),
            ('observed_calibration_calculation','descriptive_calibration'),('observed_overhead_calculation','descriptive_overhead')) and
        inputs['kind']=='descriptive_analysis_inputs' and inputs['research_results'] is False and
        all(analysis[k] is False for k in ('research_results','h1_eligible','h2_eligible','h3_eligible','precision_evidence_verified')) and
        analysis['scientific_conclusion'] is None,'invalid stored analysis header/science flags')
    calibration=analysis['kind']=='observed_calibration_calculation';overhead=analysis['kind']=='observed_overhead_calculation'
    name='overheads' if overhead else 'calibrations' if calibration else 'batches'
    require(isinstance(inputs[name],list) and 1<=len(inputs[name])<=(16 if overhead else 32 if calibration else 128) and
        set(inputs['analysis_options'])==set(OVERHEAD_DEFAULTS if overhead else CALIBRATION_DEFAULTS if calibration else DEFAULTS),'invalid stored inputs')
    if overhead:
        require(analysis['source_verified'] is analysis['qualified_overhead'] is analysis['h5_eligible'] is False and
            isinstance(analysis['overheads'],list) and len(analysis['overheads'])==len(inputs[name]),'invalid overhead flags/records')
        require(all(isinstance(r,dict) and all(r[k] is False for k in ('source_verified','precision_verified',
            'resource_enforcement_verified','qualified_overhead','research_results')) for r in analysis['overheads']),'invalid overhead approval flags')
    if calibration:
        require(analysis['source_verified'] is False and analysis['qualified_capacity'] is False and
            isinstance(analysis['calibrations'],list) and len(analysis['calibrations'])==len(inputs[name]),'invalid calibration analysis flags/records')
        require(all(isinstance(r,dict) and all(r[k] is False for k in ('source_verified','precision_verified',
            'resource_enforcement_verified','qualified_capacity','research_results')) for r in analysis['calibrations']),
            'invalid calibration record approval flags')
    return dict(status='storage_only',research_results=False,scientific_eligibility_verified=False,
        analysis_sha256=hashes[0].split()[0],inputs_sha256=hashes[1].split()[0],bytes=total+len(checksum))
