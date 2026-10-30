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
        require(created<512,'figure count bound');created+=1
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
        _capacity_figures(data,figure,save)
        _overhead_figures(data,figure,save)
        _event_figures(data,figure,save)
        _secondary_figures(data,figure,save)
        _class_figures(data,figure,save)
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
            if vid in data.get('coverage',{}):entries[-1]['coverage']=data['coverage'][vid]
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
    require(3<=len(files)<=2048 and all(p.is_file() for p in files),'invalid figure file set')
    total=0;checks=[]
    for path in files:
        raw=_read(path,max_bytes-total);total+=len(raw)
        if path.name!='checksums.sha256': checks.append(hashlib.sha256(raw).hexdigest()+'  '+path.name+'\n')
    require(_read(root/'checksums.sha256',1<<20)==''.join(checks).encode('ascii'),'figure checksum mismatch')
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


def _overhead_figures(data,figure,save):
    rows=[r for r in data['tables']['V08'] if r['section'] in ('microbenchmark','lean_reference') and r['plottable']]
    groups=sorted({(r['section'],r['series_key'],r['concurrency']) for r in rows})
    metrics=(('elapsed_ns_per_op','Elapsed ns/op'),('process_cpu_ns_per_op','process CPU ns/op'),
        ('allocated_bytes_per_op','Allocated B/op'),('allocations_per_op','Allocs/op'),('pick_wait_ns_per_op','Pick wait ns/op'))
    styles=(('p2c_lif','#0072B2','o'),('p2c_peak_ewma','#D55E00','s'),('p2c_dae','#009E73','^'))
    for section,key,c in groups:
        selected=[r for r in rows if r['section']==section and r['series_key']==key and r['concurrency']==c]
        accounting=section=='lean_reference'
        group_styles=(('full','#0072B2','o'),('lean','#D55E00','s')) if accounting else styles
        contexts=[r for r in data['contexts'] if r['series_key']==key];label=selected[0]['mode_label']
        fig=figure(18,9);axes=fig.subplots(2,3).flat
        for ax,(field,ylabel) in zip(axes,metrics):
            for policy,color,marker in group_styles:
                points=[r for r in selected if r['control' if accounting else 'algorithm']==policy and r[field] is not None]
                if points:ax.plot([r['N'] for r in points],[r[field] for r in points],linestyle='none',marker=marker,color=color,label=policy,alpha=.75)
            values=[r[field] for r in selected if r[field] is not None]
            ax.set_xticks([4,32,128]);ax.set_xlabel('Replicas N');ax.set_ylabel(ylabel)
            # With a zero baseline, range-based autoscale can clip markers when
            # full/lean are close: reserve headroom from the absolute maximum.
            ax.set_ylim(0,max(values,default=0)*1.08 or 1);ax.grid(alpha=.18)
        axes[0].legend(fontsize=8);axes[5].axis('off')
        coverage='Static P2C-LIF full / lean\nWhole tracking path control' if accounting else 'G3 policy microbenchmark\nAccounting controls: separate panels'
        axes[5].text(.05,.75,coverage+'\nFast HTTP: not collected\nNo CPU ratio / H5 decision',va='top',fontsize=12)
        fig.suptitle('V08 '+('ACCOUNTING' if accounting else 'G3')+' | '+label+f' | workers C={c} | n={len(selected)} separate processes',fontsize=13)
        fig.subplots_adjust(left=.06,right=.98,top=.89,bottom=.24,hspace=.35,wspace=.3)
        save(fig,('V08-lean-' if accounting else 'V08-micro-')+key+'-C'+str(c),'V08',
            label+'; each point one process; no pooled statistics/CI. process CPU includes runtime/GC/harness; Pick wait excludes Complete. Fast HTTP unavailable; controls are not H5.',contexts)


def _capacity_figures(data,figure,save):
    rows=data['tables']['V01']
    for key in sorted({r['series_key'] for r in rows if r['plottable']}):
        selected=sorted([r for r in rows if r['series_key']==key and r['plottable']],key=lambda r:(r['offered_rps'],r['run_id']))
        fig=figure(16,5.5);axes=fig.subplots(1,3);x=[r['offered_rps'] for r in selected]
        for ax,name,label in zip(axes,('goodput_rps','full_call_p99_ms','error_fraction'),
            ('Successful cohort goodput, rps','Success full-call p99, ms','Errors, percent')):
            points=[r for r in selected if r[name] is not None]
            if points:ax.plot([r['offered_rps'] for r in points],[r[name]*(100 if name=='error_fraction' else 1) for r in points],'o',color='#0072B2')
            else:ax.text(.5,.5,'No successful latency sample',ha='center',transform=ax.transAxes)
            ax.set_xlabel('Offered measurement requests/s');ax.set_ylabel(label);ax.grid(alpha=.2)
            heights=[r[name]*(100 if name=='error_fraction' else 1) for r in points]
            if name=='goodput_rps':heights.extend(x)
            ax.set_ylim(0,max(heights,default=0)*1.08 or 1)
        axes[0].plot(x,x,'--',color='gray',label='offered reference');axes[0].legend(fontsize=8)
        contexts=[c for c in data['contexts'] if c['run_id'] in {r['run_id'] for r in selected}]
        path=selected[0]['path_kind'];methods=','.join(sorted({c.get('algorithm','')+'/'+c.get('variant','default') for c in contexts}))
        targets=','.join(sorted({r['target_label'] for r in selected}))
        fig.suptitle(f'V01 {path} | {methods} | {targets} | separate run markers | n={len(selected)}')
        fig.tight_layout(rect=(0,.22,1,.94))
        profiles=','.join(sorted({r['profile'] for r in selected}));sizes=','.join(str(n) for n in sorted({r['N'] for r in selected}))
        save(fig,'V01-capacity-'+key,'V01','Path='+path+'; profile='+profiles+'; N='+sizes+'; controlled series '+key+
            '. No interpolation, pooled p99, CI, onset or qualified C_ref. Exact run IDs/config/raw hashes: SVG metadata and tables.json.',contexts)


def _event_figures(data,figure,save):
    import numpy as np
    import matplotlib as mpl
    from matplotlib.lines import Line2D
    key=lambda r:r['profile']+'/'+r['scenario']+' | '+r['algorithm']+'/'+r['variant']
    grouped=lambda vid:{k:[r for r in data['tables'][vid] if r['selected'] and key(r)==k]
        for k in sorted({key(r) for r in data['tables'][vid] if r['selected']})}
    for group,rows in grouped('V03').items():
        bins=[r for r in rows if r['kind']=='bin']
        if not bins: continue
        ids=sorted({r['run_id'] for r in bins});fig=figure(15,9);axes=list(fig.subplots(2,2).flat)
        styles=(('target_mean_rps','#000000','--'),('actual_send_rate_rps','#0072B2','-'),('cohort_goodput_rps','#009E73',':'),('completion_throughput_rps','#CC79A7','-.'))
        for i,run in enumerate(ids):
            points=sorted((r for r in bins if r['run_id']==run),key=lambda r:r['start_s']);x=[r['center_s'] for r in points]
            for metric,color,style in styles: axes[0].plot(x,[r[metric] for r in points],color=color,ls=style,lw=1,alpha=.55,label=metric if i==0 else None)
            for metric,color,style in (('full_call_p95_ms','#0072B2','-'),('full_call_p99_ms','#D55E00','--')):
                if any(r[metric] is not None for r in points):
                    labels=axes[1].get_legend_handles_labels()[1]
                    axes[1].plot(x,[r[metric] for r in points],color=color,ls=style,lw=1,alpha=.55,label=metric if metric not in labels else None)
            for metric,color,style in (('error_fraction','#D55E00','-'),('slo_violation_fraction','#0072B2','--')):
                axes[2].plot(x,[r[metric] for r in points],color=color,ls=style,lw=1,alpha=.55,label=metric if i==0 else None)
        for row in rows:
            if row['kind'] in ('conditional_event_band','conditional_age_band'):
                for ax in axes[:3]:
                    color='.5' if row['kind']=='conditional_event_band' else '#CC79A7'
                    ax.axvspan(row['lower_s'],row['upper_s'],color=color,alpha=.1)
                    ax.axvline((row['lower_s']+row['upper_s'])/2,color=color,alpha=.25,lw=.7)
        early=[r for r in rows if r['kind']=='early_window'];categories=sorted({(r['event_id'],r['from_t0_s'],r['to_t0_s']) for r in early})
        for i,category in enumerate(categories):
            values=[r['slo_violation_fraction'] for r in early if (r['event_id'],r['from_t0_s'],r['to_t0_s'])==category and r['slo_violation_fraction'] is not None]
            for j,value in enumerate(values): axes[3].plot(i+.03*(j-(len(values)-1)/2),value,'o',ms=4,color='#0072B2',alpha=.6)
        if categories:
            axes[3].set_xticks(range(len(categories)),[f'{e[-22:]}\n{a}–{b}s' for e,a,b in categories],rotation=25,ha='right',fontsize=8)
            axes[3].set_ylabel('early-window SLO fraction');axes[3].set_ylim(0,1)
            if not any(r['slo_violation_fraction'] is not None for r in early):
                axes[3].text(.5,.5,'No observed early-window values; reasons in CSV',transform=axes[3].transAxes,ha='center',fontsize=8)
        else: axes[3].axis('off');axes[3].text(.05,.6,'No canonical early-window inputs',transform=axes[3].transAxes)
        for ax,title,unit in zip(axes[:3],('send cohorts / target / completions','empirical success tails','errors / SLO violations'),('rps','full-call ms','fraction')):
            ax.set_title(title);ax.set_xlabel('seconds since client measurement start');ax.set_ylabel(unit);ax.set_ylim(bottom=0);ax.grid(alpha=.2)
            handles,labels=ax.get_legend_handles_labels()
            if handles: ax.legend(fontsize=8)
        if not any(r['full_call_p95_ms'] is not None for r in bins):
            axes[1].text(.5,.5,'No successful latency observations',transform=axes[1].transAxes,ha='center')
        axes[2].set_ylim(0,1);fig.suptitle('V03 '+group,fontsize=13);fig.subplots_adjust(left=.07,right=.98,top=.9,bottom=.25,wspace=.25,hspace=.55)
        ctx=[r for r in data['contexts'] if r['run_id'] in ids]
        save(fig,'V03-'+hashlib.sha256(group.encode()).hexdigest()[:12],'V03',
            f'{len(ids)} distinct runs; per-bin quantiles are not averaged. Gray applied bands / purple same-pair age bands are conditional, not accuracy proof. Early windows/counts in CSV. '+_caption(ctx),ctx)
    metrics=(('selection_share','all-reservation share'),('selected_n_before_mean','inflight before selected calls'),
        ('candidate_inflight_mean','sampled-candidate inflight'),('candidate_oldest_age_mean_ms','sampled-candidate oldest age, ms'))
    all_rows=[r for r in data['tables']['V04'] if r['selected']]
    maxima={m:max((r[m] for r in all_rows if r[m] is not None),default=None) for m,title in metrics}
    for group,rows in grouped('V04').items():
        ids=sorted({r['run_id'] for r in rows})
        for offset in range(0,len(ids),3):
            page=ids[offset:offset+3];current=[r for r in rows if r['run_id'] in page]
            if not any(r[m] is not None for r in current for m,t in metrics): continue
            fig=figure(18,3.2*len(page)+2.5);axes=fig.subplots(len(page),4,squeeze=False)
            for i,run in enumerate(page):
                points=[r for r in current if r['run_id']==run];replicas=sorted({r['replica_id'] for r in points})
                windows=sorted({(r['start_s'],r['end_s']) for r in points});positions={w:j for j,w in enumerate(windows)}
                edges=[w[0] for w in windows]+[windows[-1][1]];rpositions={r:j for j,r in enumerate(replicas)}
                for column,(metric,title) in enumerate(metrics):
                    ax=axes[i,column];ax.set_title(title+'\n'+run[-12:],fontsize=10)
                    if maxima[metric] is None:
                        ax.axis('off');ax.text(.5,.5,'No observations',transform=ax.transAxes,ha='center');continue
                    matrix=np.full((len(replicas),len(windows)),np.nan)
                    for r in points:
                        if r[metric] is not None: matrix[rpositions[r['replica_id']],positions[(r['start_s'],r['end_s'])]]=r[metric]
                    cmap=mpl.colormaps['viridis'].with_extremes(bad='#d9d9d9')
                    vmax=1 if metric=='selection_share' else max(1,maxima[metric])
                    mesh=ax.pcolormesh(edges,np.arange(len(replicas)+1),np.ma.masked_invalid(matrix),cmap=cmap,vmin=0,vmax=vmax,shading='flat')
                    tick=list(range(0,len(replicas),max(1,len(replicas)//8)));ax.set_yticks([j+.5 for j in tick],[replicas[j] for j in tick],fontsize=8)
                    ax.set_xlabel('client measurement seconds');fig.colorbar(mesh,ax=ax,shrink=.8)
            fig.suptitle('V04 '+group+' | global scales per metric',fontsize=13)
            fig.subplots_adjust(left=.07,right=.98,top=.88,bottom=.2,hspace=.6,wspace=.5);ctx=[r for r in data['contexts'] if r['run_id'] in page]
            save(fig,'V04-'+hashlib.sha256(group.encode()).hexdigest()[:12]+f'-{offset//3+1:03}','V04',
                'Gray=unobserved, observed zero stays zero. Candidate means are decision samples, not uniform-time samples or server queue. All-receipt age counts / snapshot counts in CSV. '+_caption(ctx),ctx)
    rows=[r for r in data['tables']['V05'] if r['selected'] and r['show_class']]
    cells=sorted({(r['profile']+'/'+r['scenario'],r['work_class']) for r in rows})
    colors=('#0072B2','#D55E00','#009E73','#CC79A7','#56B4E9','#E69F00','#000000','#999999')
    for cell,work_class in cells:
        group=[r for r in rows if r['profile']+'/'+r['scenario']==cell and r['work_class']==work_class]
        if not any(r['duration_ns'] is not None for r in group): continue
        fig=figure(15,6.5);axes=fig.subplots(1,2);methods=sorted({r['algorithm']+'/'+r['variant'] for r in group})
        positive=[r['duration_ns'] for r in group if r['duration_ns'] is not None];logx=min(positive)>0 and max(positive)/min(positive)>=100
        for i,method in enumerate(methods):
            points=[r for r in group if r['algorithm']+'/'+r['variant']==method];ids=sorted({r['run_id'] for r in points})
            errors={r['run_id']:r['error_fraction'] for r in points};known=[v for v in errors.values() if v is not None]
            err='unknown' if not known else f'{min(known):.3g}–{max(known):.3g}'
            label=f'{method}; runs={len(ids)}, error fraction={err}';plotted=False
            for run in ids:
                curve=sorted((r for r in points if r['run_id']==run and r['duration_ns'] is not None),key=lambda r:r['duration_ns'])
                if not curve: continue
                x=[curve[0]['duration_ns']/1000000]+[r['duration_ns']/1000000 for r in curve]
                for ax,name,initial in zip(axes,('ecdf','ccdf'),(0,1)):
                    ax.step(x,[initial]+[r[name] for r in curve],where='post',color=colors[i%len(colors)],ls=('-','--',':','-.')[(i//8)%4],
                        alpha=.45,lw=1,label=label if not plotted else None)
                plotted=True
            if not plotted:
                for ax in axes: ax.add_line(Line2D([],[],color=colors[i%len(colors)],label=label+'; no successes'))
        for ax,title in zip(axes,('ECDF P(X ≤ x) | successes','CCDF P(X > x) | successes')):
            ax.set_title(title);ax.set_xlabel('full-call duration, ms');ax.set_ylabel('conditional probability');ax.set_ylim(0,1);ax.grid(alpha=.2);ax.legend(fontsize=7)
            if logx: ax.set_xscale('log')
            else: ax.set_xlim(left=0)
        fig.suptitle('V05 '+cell+' | work_class='+work_class,fontsize=13);fig.subplots_adjust(left=.07,right=.98,top=.85,bottom=.25,wspace=.25)
        ctx=_context(data,cell);name=cell+'|'+work_class
        save(fig,'V05-'+hashlib.sha256(name.encode()).hexdigest()[:12],'V05',
            'Each line is one run; no pooled requests/CI. Error mass includes all outcomes and is not treated as success latency. '+_caption(ctx),ctx)


def _secondary_figures(data,figure,save):
    colors=('#0072B2','#D55E00','#009E73','#CC79A7','#56B4E9','#E69F00')
    saturation=[r for r in data['tables']['V06'] if r['selected'] and r['status']=='calculated']
    if saturation:
        fig=figure(15,9);axes=list(fig.subplots(2,2).flat);methods=sorted({r['algorithm']+'/'+r['variant'] for r in saturation})
        metrics=(('full_call_p99_ms','full-call success p99, ms'),('goodput_rps','send-cohort goodput, rps'),
            ('slo_violation_fraction','SLO violation fraction'),('error_fraction','error fraction'))
        for i,method in enumerate(methods):
            rows=[r for r in saturation if r['algorithm']+'/'+r['variant']==method]
            for ax,(metric,title) in zip(axes,metrics):
                points=[r for r in rows if r[metric] is not None]
                if points: ax.scatter([r['intended_alpha'] for r in points],[r[metric] for r in points],
                    color=colors[i%len(colors)],marker=('o','s','^','D')[i%4],alpha=.55,s=20,label=method+f'; runs={len(points)}')
        grid=sorted({a for r in saturation for a in r['e09_rates']})
        for ax,(metric,title) in zip(axes,metrics):
            ax.set_title(title);ax.set_xlabel('intended α from declared E09 grid');ax.set_ylim(bottom=0);ax.grid(alpha=.2)
            ax.set_xticks(grid)
            if metric.endswith('fraction'): ax.set_ylim(0,1)
            handles,_=ax.get_legend_handles_labels()
            if handles: ax.legend(fontsize=8)
            else: ax.text(.5,.5,'No successful latency observations',transform=ax.transAxes,ha='center')
        fig.suptitle('V06 exploratory saturation | distinct run points',fontsize=13)
        fig.subplots_adjust(left=.07,right=.98,top=.9,bottom=.24,hspace=.5,wspace=.25)
        ids={r['run_id'] for r in saturation};ctx=[r for r in data['contexts'] if r['run_id'] in ids]
        save(fig,'V06-saturation','V06','Declared grid, actual measurement rps/C_ref, per-rate block counts and registration references in CSV. Start rate in generic context may be warmup. No onset estimate or pooled p99/CI; α=1 is not certified capacity. '+_caption(ctx),ctx)
    rows=data['tables']['V09']
    for cell in sorted({r['cell_key'] for r in rows}):
        selected=[r for r in rows if r['cell_key']==cell]
        if not any(r['value'] is not None for r in selected): continue
        contrasts=sorted({r['contrast'] for r in selected});endpoints=list(dict.fromkeys(r['endpoint'] for r in selected))
        fig=figure(18,max(6,3.7+.65*len(contrasts)));axes=list(fig.subplots(1,len(endpoints),squeeze=False).flat)
        for ax,endpoint in zip(axes,endpoints):
            ratio=endpoint.startswith('log_');factor=1 if ratio else 100;labels=[]
            for y,contrast in enumerate(contrasts):
                group=[r for r in selected if r['endpoint']==endpoint and r['contrast']==contrast]
                aggregate=next(r for r in group if r['kind']=='aggregate');labels.append(contrast+f" [{aggregate['available_n']}/{aggregate['nominal_n']}]")
                points=[r['value'] for r in group if r['kind']=='paired_block' and r['value'] is not None]
                for j,value in enumerate(points): ax.plot(value*factor,y+.04*(j-(len(points)-1)/2),'o',color='#0072B2',ms=4,alpha=.55)
                if aggregate['value'] is not None: ax.plot(aggregate['value']*factor,y,'D',color='black',ms=5)
                if aggregate['ci_lower'] is not None: ax.plot([aggregate['ci_lower']*factor,aggregate['ci_upper']*factor],[y,y],color='black',lw=1.5)
            ax.set_yticks(range(len(contrasts)),labels if ax is axes[0] else ['']*len(labels),fontsize=8)
            ax.axvline(1 if ratio else 0,color='.5',ls='--',lw=.8)
            ax.set_title(endpoint.replace('log_',''),fontsize=10);ax.set_xlabel('ratio' if ratio else 'percentage-point difference');ax.grid(axis='x',alpha=.2)
            ax.invert_yaxis()
        fig.suptitle('V09 EXPLORATORY | '+cell+' | whole-measurement pairs',fontsize=13)
        fig.subplots_adjust(left=.14,right=.98,top=.85,bottom=.27,wspace=.85);ctx=_context(data,cell)
        save(fig,'V09-'+hashlib.sha256(cell.encode()).hexdigest()[:12],'V09',
            'Blue=paired block; black=complete nominal set / exploratory 95% CI. Missing blocks forbid subset aggregate. Baseline reuse/parameters/counts/windows in CSV; no hypothesis decision. '+_caption(ctx),ctx)


def _class_figures(data,figure,save):
    rows=[r for r in data['tables']['V05'] if r.get('kind')=='physical_class' and r['selected'] and r['status']=='calculated']
    for cell in sorted({r['profile']+'/'+r['scenario'] for r in rows}):
        current=[r for r in rows if r['profile']+'/'+r['scenario']==cell]
        if not any(r['client_sent'] for r in current): continue
        methods=sorted({r['algorithm']+'/'+r['variant'] for r in current});fig=figure(17,7);axes=fig.subplots(1,3)
        for i,method in enumerate(methods):
            group=[r for r in current if r['algorithm']+'/'+r['variant']==method]
            for name,color,offset in (('short','#0072B2',-.08),('long','#D55E00',.08)):
                points=[r['queue_p99_ms'] for r in group if r['work_class']==name and r['queue_p99_ms'] is not None]
                for j,value in enumerate(points): axes[0].plot(i+offset,value,'o',color=color,alpha=.55,ms=4,label=name if i==0 and j==0 else None)
            long=[r for r in group if r['work_class']=='long']
            for r in long:
                if r['cohort_service_time_share'] is not None: axes[1].plot(i,r['cohort_service_time_share'],'o',color='#D55E00',alpha=.55,ms=4)
            for metric,label,color,marker,offset in (
                ('overall_slo_violation_fraction','client SLO fraction','#0072B2','o',-.12),
                ('overall_error_fraction','client error fraction','#D55E00','x',-.04),
                ('nominal_observed_exposure_fraction','observed nominal service>L','#009E73','s',.04),
                ('nominal_target_exposure_fraction','configured target exposure','#000000','_',.12)):
                for j,r in enumerate(long):
                    if r[metric] is not None: axes[2].plot(i+offset,r[metric],marker,color=color,alpha=.55,ms=5,label=label if i==0 and j==0 else None)
        labels=[method+f" (n={len({r['run_id'] for r in current if r['algorithm']+'/'+r['variant']==method})})" for method in methods]
        for ax,title,unit in zip(axes,('started-attempt queue p99','long cohort service-time share','client outcomes / nominal exposure'),('replica-local ms','fraction of recorded service time','fraction of client send cohort')):
            ax.set_title(title,fontsize=11);ax.set_ylabel(unit);ax.set_xticks(range(len(methods)),labels,rotation=25,ha='right',fontsize=8)
            ax.set_xlim(-.5,len(methods)-.5)
            ax.grid(axis='y',alpha=.2);ax.set_ylim(bottom=0)
            handles,_=ax.get_legend_handles_labels()
            if handles: ax.legend(fontsize=7)
            if not ax.get_lines(): ax.text(.5,.5,'No observed samples',transform=ax.transAxes,ha='center')
        axes[1].set_ylim(0,1);axes[2].set_ylim(0,1);ctx=_context(data,cell)
        fig.suptitle('V05 physical class diagnostics | '+cell,fontsize=13)
        fig.subplots_adjust(left=.07,right=.98,top=.87,bottom=.31,wspace=.35)
        save(fig,'V05-physical-'+hashlib.sha256(cell.encode()).hexdigest()[:12],'V05',
            'One point per run; no request-level CI. Started errors contribute service time; non-started stages stay null. Cohort share is not time-window utilization or CPU time. Nominal exposure is configured base service, not a measured SLO bound. '+_caption(ctx),ctx)
