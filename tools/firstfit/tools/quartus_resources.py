#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Conservative Quartus resource evidence: never treat a failed fit as utilization."""
import argparse
import hashlib
import json
from pathlib import Path
import re

METRICS = {
    'Total logic elements': 'logic_elements',
    'Total registers': 'registers',
    'Total memory bits': 'memory_bits',
    'Total block memory bits': 'memory_bits',
    'Total LABs': 'labs',
    'Logic array blocks': 'labs',
    'Total logic array blocks': 'labs',
    'M9Ks': 'm9k',
    'M9K blocks': 'm9k',
    'Total M9K blocks': 'm9k',
    'Embedded Multiplier 9-bit elements': 'multiplier_9bit',
    'Embedded Multiplier 18-bit elements': 'multiplier_18bit',
    'Total PLLs': 'plls',
}
NUMBER = r'[0-9][0-9,]*'
LAB_PANEL_LABEL = 'Total LABs: partially or completely used'

def integer(s):
    return int(s.replace(',', ''))

def metric_rows(text):
    out = {}
    for line in text.splitlines():
        # Quartus .summary uses colons; .rpt resource summary uses semicolons.
        cols = line.strip().strip(';').split(';') if ';' in line else line.split(':', 1)
        if len(cols) < 2:
            continue
        label, value = (x.strip() for x in cols[:2])
        if label not in METRICS:
            continue
        match = re.fullmatch(rf'({NUMBER})(?:\s*/\s*({NUMBER})(?:\s*\(\s*[<>]?\s*\d+(?:\.\d+)?\s*%\s*\))?)?', value)
        if not match:
            continue
        used, total = integer(match[1]), integer(match[2]) if match[2] else None
        item = {'used': used, 'capacity': total, 'percent': round(100*used/total, 4) if total else None, 'label': label}
        key = METRICS[label]
        if key not in out or (out[key]['capacity'] is None and total):
            out[key] = item
    return out

def fitter_resource_panel(fit):
    panel = re.search(r'(?im)^\s*;\s*Fitter Resource Usage Summary\s*;[^\n]*\n', fit)
    if not panel:
        return []
    rows = []
    for line in fit[panel.end():].splitlines()[:120]:
        if re.fullmatch(r'\s*;[^;]+;\s*', line):
            break
        rows.append(line)
    return rows

def analyze(summary='', fit='', quartus_log='', map_summary=''):
    status = re.search(r'(?mi)^\s*Fitter Status\s*:\s*(Successful|Failed|Unsuccessful)\b', summary)
    device = re.search(r'(?mi)^\s*Device\s*:\s*(\S+)', summary)
    fit_ok = bool(status and status[1].lower() == 'successful')
    # Never infer a successful fit from the existence of a report.
    demands = sorted({(integer(a), integer(b)) for a,b in re.findall(
        rf'Fitter requires ({NUMBER}) LABs to implement the design, but the device contains only ({NUMBER}) LABs', quartus_log + '\n' + fit)})
    if demands:
        fit_ok = False
    resources = metric_rows(summary)
    # Restrict .rpt parsing to its explicitly labelled Resource Usage Summary panel.
    for k,v in metric_rows('\n'.join(fitter_resource_panel(fit))).items():
        resources.setdefault(k,v)
    return {'fitter_status': 'successful' if fit_ok else ('failed' if demands or status else 'unknown'),
            'device': device[1] if device else None,
            'fitted_resources': resources if fit_ok else {},
            'unqualified_fit_report_values': {} if fit_ok else resources,
            'map_estimates': metric_rows(map_summary),
            'failed_lab_demands': [{'required':a,'capacity':b,'excess':a-b} for a,b in demands],
            'hardware_qualified':False,'flash_release_allowed':False}

def collect(outputs, log, *, confirm_labs=False):
    outputs = Path(outputs)
    paths = {name:outputs/name for name in ('ossc.fit.summary','ossc.fit.rpt','ossc.map.summary','ossc.map.rpt','ossc.sta.rpt','ossc.sta.summary')}
    paths['quartus.log'] = Path(log) if log else None
    data, evidence = {}, {}
    for name,p in paths.items():
        if p is not None and p.is_file():
            raw = p.read_bytes()
            evidence[name] = {'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
            data[name] = raw.decode('utf-8',errors='replace')
    report = analyze(data.get('ossc.fit.summary',''),data.get('ossc.fit.rpt',''),data.get('quartus.log',''),data.get('ossc.map.summary',''))
    report['evidence'] = evidence
    report['hierarchy_report_available'] = 'ossc.fit.rpt' in evidence or 'ossc.map.rpt' in evidence
    if confirm_labs:
        report['fitted_resources'] = confirmed_fitted_resources(outputs, report)
    return report

def confirmed_fitted_resources(outputs, report):
    """Read Cyclone IV LAB totals from the same verified Fitter reports."""
    if report['fitter_status'] != 'successful':
        return {}
    resources = dict(report['fitted_resources'])
    reports = {}
    for name in ('ossc.fit.summary', 'ossc.fit.rpt'):
        if name not in report['evidence']:
            continue
        data = (Path(outputs) / name).read_bytes()
        evidence = {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
        if evidence != report['evidence'][name]:
            raise ValueError(f'Fitter report changed: {name}')
        reports[name] = data.decode('utf-8', errors='replace')
    rows = reports.get('ossc.fit.summary', '').splitlines()
    rows += fitter_resource_panel(reports.get('ossc.fit.rpt', ''))
    labs = []
    for line in rows:
        item = metric_rows(line.replace(LAB_PANEL_LABEL, 'Total LABs')).get('labs')
        if item is not None:
            labs.append(item)
    used_values = {row['used'] for row in labs}
    capacities = {row['capacity'] for row in labs if row['capacity'] is not None}
    if len(used_values) > 1 or len(capacities) > 1:
        raise ValueError('Conflicting fitted LAB totals')
    if labs:
        resources['labs'] = next((row for row in labs if row['capacity'] is not None), labs[0])
    return resources

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reports',type=Path,required=True)
    p.add_argument('--quartus-log',type=Path)
    p.add_argument('--json',type=Path)
    a=p.parse_args()
    r=collect(a.reports,a.quartus_log,confirm_labs=True)
    result=json.dumps(r,indent=2)+'\n'
    if a.json: a.json.write_text(result,encoding='utf-8')
    print(result,end='')

if __name__=='__main__': main()
