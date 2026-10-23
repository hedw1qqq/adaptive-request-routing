"""Actual direct SDK HTTP/raw contract check; never scientific qualification."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from scripts.calibration_direct import direct_summary
from scripts.monotonic_direct import CLOCK_SOURCE,parse_stream,recheck


def check(root):
    root=Path(root)
    for line in (root/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split('  ',1);h=hashlib.sha256()
        with (root/name).open('rb') as f:
            for chunk in iter(lambda:f.read(65536),b''):h.update(chunk)
        assert h.hexdigest()==expected,name
    clients,summary,anchor=parse_stream((root/'k6.stdout').read_bytes())
    report=json.loads((root/'report.json').read_text());inputs=json.loads((root/'inputs.json').read_text())
    physical=[json.loads(line) for line in (root/'replica.stdout').read_text().splitlines() if line.strip()]
    assert anchor==json.loads((root/'producer-monotonic-origin.json').read_text())
    assert summary==json.loads((root/'generator-summary.json').read_text())
    assert clients==[json.loads(line) for line in (root/'client-events.jsonl').read_text().splitlines()]
    fresh=direct_summary(clients,physical,summary,run_id=report['run_id'],replica=inputs['replica'],
        warmup=inputs['warmup'],seconds=inputs['seconds'],include_spans=inputs['target_mode']=='fast',clock_source=CLOCK_SOURCE)
    assert all(report[k]==v for k,v in fresh.items())
    assert report['clock_source']==CLOCK_SOURCE and report['status']=='observed' and report['quality_verified']
    assert report['source_verified'] is False and report['precision_verified'] is False and report['research_results'] is False
    assert report['provisional_C_ref_rps'] is None and report['native_error_bound_ns'] is None
    recheck(report['producer_reference'])
    owner=json.loads((root/'owner.json').read_text());project=owner['project']
    for args in [['docker','ps','-aq','--filter','label=com.docker.compose.project='+project],
        ['docker','network','ls','-q','--filter','label=com.docker.compose.project='+project]]:
        assert not subprocess.check_output(args,timeout=15).strip()
    print(summary['actual'],'direct SDK client/physical/source records validated; accuracy/source/science remain unverified')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True)
    check(p.parse_args().input)
