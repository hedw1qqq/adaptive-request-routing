"""Descriptive static figure artifacts derived from immutable analysis files."""
import csv
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import statistics
import tempfile
import textwrap

from analysis.artifacts import ROOT,_directory,_disjoint,_sources,_write_json,verify_analysis
from analysis.figure_data import extract_tables,SUPPORTED,PENDING
from scripts.artifact_retention import source_file,sync_directory,publish_directory
from scripts.validate_contracts import require
from scripts.verify_run import parse_document

LIMIT=64<<20


def _read(path,bound):
    with source_file(path) as stream: raw=stream.read(bound+1)
    require(len(raw)<=bound,'figure input byte bound');return raw


def _pins():
    pins={}
    for line in (ROOT/'requirements/analysis.lock').read_text('utf-8').splitlines():
        if '==' in line:
            name,expected=line.split('==');actual=version(name);require(actual==expected,'install exact requirements/analysis.lock')
            pins[name]=actual
    return pins


def _context(data,cell=None):
    rows=[r for r in data['contexts'] if cell is None or r.get('profile','')+'/'+r.get('scenario','')==cell]
    return rows


def _caption(contexts):
    values=lambda k:','.join(str(v) for v in sorted({r[k] for r in contexts if k in r and r[k] is not None}))
    return ('profile='+values('profile')+'; N='+values('N')+'; C_ref='+values('reference_capacity_rps')+
        '; rounded start rate/C_ref='+values('rounded_start_rate_over_Cref')+
        '; config/raw hashes and exact run IDs: embedded SVG metadata and tables.json')


def _render(stage,data,source_hash,label,output_bound):
    import matplotlib as mpl
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.font_manager import FontProperties
    from matplotlib.text import Text
    pins=_pins();font=Path(mpl.get_data_path())/'fonts/ttf/DejaVuSans.ttf'
    renderer=dict(backend='FigureCanvasAgg',packages=pins,font_sha256=hashlib.sha256(_read(font,2<<20)).hexdigest())
    images={i:[] for i in SUPPORTED};created=0
    def save(fig,name,vid,caption,contexts):
        nonlocal created
        require(created<128,'figure count bound');created+=1
        fig.text(.015,.015,'\n'.join(textwrap.wrap(label+' | DESCRIPTIVE: scientific prerequisites unverified. '+caption,150))+
            '\nanalysis SHA256 '+source_hash,fontsize=8,va='bottom')
        for obj in fig.findobj(match=Text):
            properties=FontProperties(fname=str(font),size=obj.get_fontsize());obj.set_fontproperties(properties);obj.set_parse_math(False)
        desc=json.dumps(dict(data_label=label,analysis_sha256=source_hash,contexts=contexts,research_results=False),sort_keys=True,allow_nan=False)
        with mpl.rc_context({'svg.hashsalt':'arr-figures-v1:'+name,'svg.fonttype':'path','text.usetex':False,'text.parse_math':False}):
            for ext in ('svg','png'):
                filename=name+'.'+ext
                with (stage/filename).open('xb') as stream:
                    fig.savefig(stream,format=ext,dpi=140,facecolor='white',metadata=
                        dict(Date=None,Creator='adaptive-request-routing figures/1',Description=desc) if ext=='svg' else
                        dict(Software='adaptive-request-routing figures/1',Description=desc))
                    stream.flush();os.fsync(stream.fileno())
                images[vid].append(filename)
        fig.clear();require(sum(p.stat().st_size for p in stage.iterdir())<=output_bound,'figure output byte bound')
    def figure(width,height):
        fig=Figure(figsize=(width,height));FigureCanvasAgg(fig);return fig
    with mpl.rc_context({'font.family':'DejaVu Sans','axes.spines.top':False,'axes.spines.right':False,'text.usetex':False,'text.parse_math':False}):
        rows=data['tables']['V02']
        for hypothesis in sorted({r['hypothesis'] for r in rows}):
            selected=[r for r in rows if r['hypothesis']==hypothesis];variants=list(dict.fromkeys(r['variant'] for r in selected))
            if not any(r['value'] is not None for r in selected): continue
            endpoints=list(dict.fromkeys(r['endpoint'] for r in selected));fig=figure(17,max(5.5,2.8+.48*len(variants)))
            axes=fig.subplots(1,len(endpoints),squeeze=False).flat
            for ax,endpoint in zip(axes,endpoints):
                ratio=endpoint.startswith('log_');factor=1 if ratio else 100
                for y,variant in enumerate(variants):
                    group=[r for r in selected if r['endpoint']==endpoint and r['variant']==variant]
                    points=[r['value'] for r in group if r['kind']=='paired_block' and r['value'] is not None]
                    for j,point in enumerate(points): ax.plot(point*factor,y+.045*(j-(len(points)-1)/2),'o',color='#0072B2',ms=4,alpha=.55)
                    aggregate=next(r for r in group if r['kind']=='aggregate')
                    if aggregate['value'] is not None: ax.plot(aggregate['value']*factor,y,'D',color='black',ms=5)
                    if aggregate['ci_lower'] is not None:
                        ax.hlines(y,aggregate['ci_lower']*factor,aggregate['ci_upper']*factor,color='black',linewidth=1.4)
                    elif not points: ax.text(.02,y,'unavailable',transform=ax.get_yaxis_transform(),fontsize=8)
                ax.axvline(1 if ratio else 0,color='.5',ls='--',lw=.8)
                ax.set_yticks(range(len(variants)),variants);ax.invert_yaxis();ax.set_xlabel('ratio' if ratio else 'difference, percentage points')
                ax.set_title(endpoint.replace('log_','').replace('_',' '),fontsize=11);ax.grid(axis='x',alpha=.2)
            first=selected[0];ctx=_context(data,first['cell_key']);has_ci=any(r['ci_lower'] is not None for r in selected)
            fig.suptitle(f"V02 {hypothesis} | {first['cell_key']} | primary {first['interval_name']} | {first['window_s']} s",fontsize=13)
            fig.subplots_adjust(left=.14,right=.98,top=.83,bottom=.25,wspace=.65)
            caption=f"paired blocks {first['available_n']}/{first['nominal_n']}; blue: block points; black: aggregate and95% percentile CI. "+(
                'Family decisions use separate one-sided bounds/guards. ' if has_ci else 'Aggregate CI unavailable; no subset inference. ')+_caption(ctx)
            save(fig,'V02-'+hypothesis,'V02',caption,ctx)
        rows=[r for r in data['tables']['V07'] if r['selected'] and (r['status']=='observed' and r['adaptation_s'] is not None or
            r['status']=='right_censored' and r['horizon_s'] is not None)]
        for start in range(0,len(rows),32):
            page=rows[start:start+32];fig=figure(12,max(4,2+.28*len(page)));ax=fig.subplots()
            for y,row in enumerate(page):
                value=row['adaptation_s'] if row['status']=='observed' else row['horizon_s']
                ax.plot(value,y,'o' if row['status']=='observed' else '>',color='#0072B2' if row['status']=='observed' else '#D55E00')
            labels=[f"{start+i+1}: {r['run_id'][-8:]} {r['event_id']} {r['variant_boundary']}" for i,r in enumerate(page)]
            ax.set_yticks(range(len(page)),labels,fontsize=8);ax.invert_yaxis();ax.set_xlabel('seconds after conditional event boundary')
            ax.set_title('V07 operational stabilization: circles observed; triangles censor horizons')
            fig.subplots_adjust(left=.4,right=.97,top=.87,bottom=.26)
            ids={r['run_id'] for r in page};ctx=[r for r in data['contexts'] if r['run_id'] in ids]
            save(fig,f'V07-page-{start//32+1:03}','V07',f'{len(ids)} distinct runs on page; variants/events are not independent replicates. Unavailable rows retained in CSV; horizon is not observed time. '+_caption(ctx),ctx)
        rows=[r for r in data['tables']['V10'] if r['selected']]
        for cell in sorted({r['profile']+'/'+r['scenario'] for r in rows}):
            group=[r for r in rows if r['profile']+'/'+r['scenario']==cell];methods=sorted({r['algorithm']+'/'+r['variant'] for r in group})
            require(len(methods)<=64,'figure method count bound');fig=figure(max(12,.65*len(methods)),8.5);axes=list(fig.subplots(2,3).flat)
            for ax,endpoint in zip(axes,('full_call_p99_ms','native_http_p99_ms','goodput_rps','error_fraction','slo_violation_fraction')):
                for x,method in enumerate(methods):
                    values=[r['value'] for r in group if r['algorithm']+'/'+r['variant']==method and r['endpoint']==endpoint and r['value'] is not None]
                    for j,value in enumerate(values): ax.plot(x+.035*(j-(len(values)-1)/2),value,'o',ms=4,color='#0072B2',alpha=.65)
                    if values: ax.hlines(statistics.median(values),x-.17,x+.17,color='black',lw=1.5)
                ax.set_xticks(range(len(methods)),methods,rotation=25,ha='right',fontsize=8);ax.set_title(endpoint,fontsize=11);ax.grid(axis='y',alpha=.2)
                ax.set_ylim(bottom=0)
                if endpoint.endswith('fraction'): ax.set_ylim(top=min(1,max(.01,ax.get_ylim()[1])))
            axes[-1].axis('off');counts={m:len({r['run_id'] for r in group if r['algorithm']+'/'+r['variant']==m}) for m in methods}
            axes[-1].text(0,1,'Independent observed runs:\n'+'\n'.join(m+': '+str(n) for m,n in counts.items()),va='top',fontsize=9)
            fig.suptitle('V10 '+cell+' | per-run points and medians; no request-level CI',fontsize=13)
            fig.subplots_adjust(left=.07,right=.98,top=.88,bottom=.27,hspace=.95,wspace=.35);ctx=_context(data,cell)
            save(fig,'V10-'+hashlib.sha256(cell.encode()).hexdigest()[:12],'V10',_caption(ctx),ctx)
        if data['tables']['V11']:
            counts=data['validity_counts'];keys=('nominal_slots','assigned_runs','core_pass','core_fail','core_unavailable')
            keys=[k for k in keys if counts[k] is not None];fig=figure(11,5.5);ax=fig.subplots()
            ax.bar(range(len(keys)),[counts[k] for k in keys],color='#0072B2',hatch='//',alpha=.75)
            ax.set_xticks(range(len(keys)),[k.replace('_',' ') for k in keys],rotation=15,ha='right');ax.set_ylabel('counts (different denominators)')
            ax.set_title('V11 schedule slots / unique assigned runs / audited CORE quality')
            for i,k in enumerate(keys): ax.text(i,counts[k],str(counts[k]),ha='center',va='bottom')
            ax.margins(y=.15);fig.subplots_adjust(left=.08,right=.97,top=.85,bottom=.3)
            save(fig,'V11-quality','V11','CORE pass is not scientific-valid. Attempt slots '+str(counts['attempt_slots'])+'; all attempts/invalid/unknown rows in V11.csv. '+_caption(data['contexts']),data['contexts'])
        if data['tables']['V12']:
            rows=data['tables']['V12'];fig=figure(14,5);ax=fig.subplots();ax.axis('off')
            cells=[[r['hypothesis'],r['cell_key'],str(r['available_n'])+'/'+str(r['nominal_n']),
                'null' if r['effect'] is None else f"{r['effect']:.5g}",
                'unknown' if r['numeric_rule'] is None else str(r['numeric_rule']), 'not verified'] for r in rows]
            table=ax.table(cellText=cells,colLabels=['Hypothesis','Scenario','blocks n/N','nominal effect','numeric rule','scientific decision'],loc='center',cellLoc='left')
            table.auto_set_font_size(False);table.set_fontsize(10);table.scale(1,2)
            ax.set_title('V12 evidence matrix | full blockers /95% CI / sources retained in V12.csv')
            fig.subplots_adjust(left=.02,right=.98,top=.8,bottom=.3)
            save(fig,'V12-evidence','V12','Unavailable is not rejection/equivalence. '+_caption(data['contexts']),data['contexts'])
    return images,renderer


def render_figures(source,destination,*,data_label='DESCRIPTIVE DATA',max_input_bytes=LIMIT,max_output_bytes=LIMIT):
    require(isinstance(data_label,str) and 1<=len(data_label)<=128 and '\n' not in data_label,'invalid data label')
    require(all(type(v) is int and 1<=v<=256<<20 for v in (max_input_bytes,max_output_bytes)),'invalid figure byte bounds')
    source=Path(source).absolute();destination=Path(destination).absolute()
    require(not destination.exists() and not destination.is_symlink(),'figure destination must be fresh')
    require(_disjoint(source,destination) and _disjoint(source.resolve(),destination.resolve()),'figure destination overlaps analysis')
    for parent in (destination.parent,*destination.parent.parents): _directory(parent)
    verified=verify_analysis(source,max_bytes=max_input_bytes);raw=_read(source/'analysis.json',max_input_bytes)
    require(hashlib.sha256(raw).hexdigest()==verified['analysis_sha256'],'analysis changed while reading figures')
    input_raw=_read(source/'inputs.json',max_input_bytes);input_hash=hashlib.sha256(input_raw).hexdigest()
    require(input_hash==verified['inputs_sha256'],'analysis inputs changed while reading figures');sources=_sources()
    data=extract_tables(parse_document(raw.decode('utf-8')))
    with tempfile.TemporaryDirectory(prefix='.arr-figures-',dir=destination.parent) as tmp:
        stage=Path(tmp)/'figures';stage.mkdir(mode=0o700)
        _write_json(stage/'tables.json',data,max_output_bytes)
        for vid,rows in data['tables'].items():
            if not rows: continue
            columns=sorted({k for row in rows for k in row})
            with (stage/(vid+'.csv')).open('x',encoding='utf-8',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=columns);writer.writeheader()
                for row in rows: writer.writerow({k:'null' if v is None else json.dumps(v,sort_keys=True) if isinstance(v,(dict,list)) else v for k,v in row.items()})
                stream.flush();os.fsync(stream.fileno())
        images,renderer=_render(stage,data,verified['analysis_sha256'],data_label,max_output_bytes)
        entries=[]
        for i in range(1,13):
            vid=f'V{i:02}'
            if vid in PENDING: entries.append(dict(id=vid,status='not_implemented',null_reason=PENDING[vid],files=[]));continue
            rows=data['tables'][vid];status='rendered' if images[vid] else 'table_only' if rows else 'unavailable'
            entries.append(dict(id=vid,status=status,null_reason=None if images[vid] else 'no_numeric_display_points' if rows else 'no_source_rows',
                rows=len(rows),files=images[vid]+([vid+'.csv'] if rows else [])))
        catalog=dict(schema_version=1,protocol_version=2,kind='descriptive_figure_artifact',research_results=False,
            scientific_eligibility_verified=False,data_label=data_label,analysis_sha256=verified['analysis_sha256'],inputs_sha256=input_hash,
            renderer=renderer,analyzer=sources,entries=entries)
        _write_json(stage/'figures.json',catalog,max_output_bytes)
        payloads=sorted(stage.iterdir());total=sum(p.stat().st_size for p in payloads)
        checksum=''.join(hashlib.sha256(_read(p,max_output_bytes)).hexdigest()+'  '+p.name+'\n' for p in payloads).encode('ascii')
        require(total+len(checksum)<=max_output_bytes,'aggregate figure output byte bound')
        with (stage/'checksums.sha256').open('xb') as stream: stream.write(checksum);stream.flush();os.fsync(stream.fileno())
        verify_figures(stage,max_bytes=max_output_bytes);sync_directory(stage)
        require(verify_analysis(source,max_bytes=max_input_bytes)==verified and hashlib.sha256(_read(source/'inputs.json',max_input_bytes)).hexdigest()==input_hash,
            'analysis artifact changed before figure publication')
        require(_sources()==sources,'renderer sources changed before publication')
        publish_directory(stage,destination);sync_directory(destination.parent)
    return catalog


def verify_figures(root,*,max_bytes=LIMIT):
    require(type(max_bytes) is int and 1<=max_bytes<=256<<20,'invalid figure storage bound')
    root=Path(root).absolute();_directory(root);files=sorted(root.iterdir())
    require(3<=len(files)<=512 and all(p.is_file() for p in files),'invalid figure file set')
    total=0;checks=[]
    for path in files:
        raw=_read(path,max_bytes-total);total+=len(raw)
        if path.name!='checksums.sha256': checks.append(hashlib.sha256(raw).hexdigest()+'  '+path.name+'\n')
    require(_read(root/'checksums.sha256',65536)==''.join(checks).encode('ascii'),'figure checksum mismatch')
    value=parse_document(_read(root/'figures.json',max_bytes).decode('utf-8'))
    require(type(value['schema_version']) is int and value['schema_version']==1 and
        type(value['protocol_version']) is int and value['protocol_version']==2 and
        value['kind']=='descriptive_figure_artifact' and value['research_results'] is False and
        value['scientific_eligibility_verified'] is False and [e['id'] for e in value['entries']]==[f'V{i:02}' for i in range(1,13)],'invalid figure catalog')
    expected={'checksums.sha256','figures.json','tables.json'}
    for entry in value['entries']:
        require(entry['status'] in ('rendered','table_only','unavailable','not_implemented'),'invalid figure status')
        for name in entry['files']:
            require(isinstance(name,str) and '/' not in name and '\\' not in name and name.startswith(entry['id']) and
                Path(name).suffix in ('.csv','.svg','.png'),'invalid figure payload name');expected.add(name)
    require({p.name for p in files}==expected,'figure catalog/member mismatch')
    return dict(status='storage_only',research_results=False,scientific_eligibility_verified=False,bytes=total,
        catalog_sha256=hashlib.sha256(_read(root/'figures.json',max_bytes)).hexdigest())
