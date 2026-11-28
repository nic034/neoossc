#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two complete v1.1.9 report directories, not hardware qualification."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re

from quartus_resources import collect, confirmed_fitted_resources

DEVICE = 'EP4CE15E22C8'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    with path.open(encoding='utf-8-sig') as f:
        result = json.load(f)
    require(isinstance(result, dict), f'{path}: expected JSON object')
    return result


def sha(s):
    return isinstance(s,str) and re.fullmatch('[a-f0-9]{40}', s) is not None


def timing_valid(build, log):
    slack = build.get('worst_slack_ns')
    if not (isinstance(slack,dict) and {'setup','hold'} <= slack.keys()
            and all(type(x) in (int,float) and math.isfinite(x) and x >= 0
                    for x in slack.values())):
        return False
    if log is None:
        return False
    text=log.read_text(encoding='utf-8',errors='replace')
    analyzer=re.search(r'(?m)^Info:\s+Running Quartus Prime (?:TimeQuest )?Timing Analyzer\b',text)
    if analyzer:text=text[analyzer.start():]
    actual={}
    for key,value in re.findall(r'Worst-case (setup|hold|recovery|removal|minimum pulse width) slack is\s+([+-]?\d+(?:\.\d+)?)',text):
        value=float(value)
        actual[key]=min(actual.get(key,value),value)
    return (actual==slack and not re.search(r'(?m)^Critical Warning \(332148\):',text)
            and all(v>=0 for v in actual.values()))


def load_report(directory, study):
    root = Path(directory).resolve()
    host = read_json(root/'host.json')
    matches = list(root.glob('build-*/build.json'))
    require(len(matches)==1, f'{root}: exactly one build.json required')
    path = matches[0]
    build = read_json(path)
    commit = host.get('source_commit')
    require(sha(commit) and host.get('remote_verified') is True
            and host.get('remote_main_commit') == commit and host.get('bench_commit') == commit
            and host.get('source_policy') == 'latest_main', 'source commit not verified')
    require(host.get('target_firmware') == build.get('firmware') == '1.22n3r', 'not n3r')
    require(build.get('device')==DEVICE and build.get('pcb')=='classic-1.8','wrong target')
    require(isinstance(build.get('quartus_version'),str) and build['quartus_version'].startswith('24.1std.0'), 'wrong Quartus version')
    for key in ('github_blobs','github_submodules'):
        value=host.get(key)
        require(isinstance(value,dict) and bool(value) and all(sha(x) for x in value.values()), f'missing {key}')
    for report in (host,build):
        require(report.get('hardware_qualified') is False and report.get('flash_release_allowed') is False,'unexpected qualification flags')
    require(not build.get('patch_sha256'), 'private patch not comparable')
    if study:
        require(build.get('experiment')=='gamma-rom-study' and build.get('image_generation_disabled') is True
                and host.get('experiment')=='gamma-rom-study' and not build.get('image')
                and not list(path.parent.glob('*.bin')), 'not an isolated P2 study')
    else:
        require(not build.get('experiment') and not host.get('experiment') and not build.get('image_generation_disabled'),'not normal build')
    evidence = build.get('quartus_resources')
    require(isinstance(evidence,dict), 'no Quartus resource evidence')
    raw=evidence.get('evidence')
    require(isinstance(raw,dict) and bool(raw), 'no raw report hashes')
    quartus_log=None
    for name,item in raw.items():
        require(name in {'ossc.fit.summary','ossc.fit.rpt','ossc.map.summary','ossc.map.rpt','ossc.sta.rpt','ossc.sta.summary','quartus.log'},f'unexpected evidence file {name}')
        if name=='quartus.log':
            logs=list((path.parent/'logs').glob('*-quartus.log'))
            require(len(logs)==1,'missing or ambiguous quartus.log')
            report_path=quartus_log=logs[0]
        else:
            report_path=path.parent/'timing'/name
        data=report_path.read_bytes()
        require(isinstance(item,dict) and item.get('bytes')==len(data)
                and item.get('sha256')==hashlib.sha256(data).hexdigest(),f'evidence changed: {name}')
    outputs = path.parent/'timing'
    recorded_format = collect(outputs, quartus_log)
    fitted = confirmed_fitted_resources(outputs, recorded_format)
    confirmed_format = dict(recorded_format, fitted_resources=fitted)
    require(evidence in (recorded_format, confirmed_format), 'resource values do not match raw reports (or parser version differs)')
    status=evidence.get('fitter_status')
    require(status in {'successful','failed','unknown'}, 'invalid Fitter status')
    if status=='successful':
        require(evidence.get('device')==DEVICE and 'ossc.fit.summary' in raw and 'quartus.log' in raw
                and not evidence.get('failed_lab_demands'),'inconsistent successful Fitter')
    return host,build,confirmed_format,timing_valid(build,quartus_log)


def compare(normal, study):
    h0,b0,r0,t0=load_report(normal,False)
    h1,b1,r1,t1=load_report(study,True)
    require(h0.get('run') != h1.get('run') and h0.get('run') and h1.get('run'),'same or missing run identifier')
    for k in ('source_commit','github_blobs','github_submodules'):
        require(h0[k]==h1[k],f'non-comparable {k}')
    require(b0['quartus_version']==b1['quartus_version'],'different Quartus builds')
    result={'source_commit':h0['source_commit'],'quartus_version':b0['quartus_version'],
            'normal_run':h0['run'],'study_run':h1['run'],
            'normal_fitter':r0['fitter_status'],'study_fitter':r1['fitter_status'],
            'normal_timing_valid':t0,'study_timing_valid':t1,
            'normal_failed_lab_demands':r0.get('failed_lab_demands',[]),
            'study_failed_lab_demands':r1.get('failed_lab_demands',[]),
            'resource_deltas':{},'slack_deltas_ns':{},'hardware_qualified':False,'flash_release_allowed':False}
    if not (r0['fitter_status']==r1['fitter_status']=='successful' and t0 and t1):
        result['status']='incomplete_or_failed_fit_or_timing'
        return result
    resources0=r0.get('fitted_resources',{})
    resources1=r1.get('fitted_resources',{})
    for key in sorted(resources0.keys() & resources1.keys()):
        a,b=resources0[key],resources1[key]
        u,v=a.get('used'),b.get('used')
        cap=a.get('capacity')
        require(cap==b.get('capacity'),f'{key}: different capacities')
        require(type(u) is int and type(v) is int and min(u,v)>=0
                and (cap is None or (type(cap) is int and cap>0 and max(u,v)<=cap)),f'{key}: invalid resource values')
        result['resource_deltas'][key]={'normal':u,'study':v,'delta':v-u,'capacity':cap}
    for k in sorted(b0['worst_slack_ns'].keys() & b1['worst_slack_ns'].keys()):
        a,b=b0['worst_slack_ns'][k],b1['worst_slack_ns'][k]
        result['slack_deltas_ns'][k]=round(b-a,6)
    labs=result['resource_deltas'].get('labs')
    result['status']='measured_comparison' if labs and labs['capacity']==963 else 'partial_measurement_no_confirmed_lab_total'
    result['study_lab_target_80_percent']=labs['study']*100 <= 80*963 if labs and labs['capacity']==963 else None
    result['scope']='Same verified source commit and Quartus version; reports and timing only. Hardware, clock-domain crossing, and flash migration not qualified.'
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('normal',type=Path);p.add_argument('study',type=Path)
    p.add_argument('--json',type=Path)
    a=p.parse_args()
    try:
        report=compare(a.normal,a.study)
    except (ValueError,OSError,KeyError,TypeError) as e:
        p.exit(2,f'Comparison refused: {e}\n')
    output=json.dumps(report,indent=2,ensure_ascii=False)+'\n'
    if a.json:a.json.write_text(output,encoding='utf-8')
    print(output,end='')
    raise SystemExit(0 if report['status']=='measured_comparison' else 1)
