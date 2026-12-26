#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pinned n3r resource experiments; no BIN generation, no checkout edits.
Run inside WSL2/Linux with the already installed Quartus and Verilator.
"""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from quartus_resources import collect, confirmed_fitted_resources
from compare_p2_reports import timing_valid

BASE = '0ee4cddb862c1b9c668a69cb9e2492edcf4d4bcb'
DRIVER_BLOB = 'cba300cda6b263b0b7fe6889946a440907b5d43d'
RTL_BLOB = '2b37d236362e6102652cb92267809659dcc19509'
ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / 'P4_scanlines_masks.patch'
PATCH_SHA256 = '60aa6a2ec7afa96edfd01e4c9fd773881c88ba9683231fe9fd8cedfbe845ba64'
VARIANTS = {'reference': (False, False), 'gamma': (True, False),
            'p4': (False, True), 'gamma-p4': (True, True)}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def blob(data):
    return hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True)


def verify(repo):
    require(git(repo, 'rev-parse', 'HEAD').strip() == BASE, 'Checkout must be exactly ' + BASE)
    require(not git(repo, 'status', '--porcelain', '--untracked-files=all', '--ignore-submodules=none').strip(), 'Checkout/submodules are not clean')
    mods = git(repo, 'submodule', 'status', '--recursive').splitlines()
    require(mods and all(line.startswith(' ') for line in mods), 'Submodules missing or at wrong commits')
    for path in ('ip/ibex_qsys', 'ip/ibex_qsys/ibex', 'ip/ibex_qsys/riscv-dbg'):
        require(any(line.split()[1] == path for line in mods), 'Missing submodule ' + path)
    require(blob((repo/'tools/build_custom_firmware.py').read_bytes()) == DRIVER_BLOB, 'Compiler driver differs')
    require(blob((repo/'rtl/scanconverter.v').read_bytes()) == RTL_BLOB, 'Scaler differs')
    return {'source_commit': BASE, 'submodule_status': mods,
            'driver_blob': DRIVER_BLOB, 'scaler_blob': RTL_BLOB,
            'qsf_sha256': sha((repo/'ossc.qsf').read_bytes()),
            'sdc_sha256': sha((repo/'ossc.sdc').read_bytes())}


def once(source, old, new):
    require(source.count(old) == 1, 'Compiler anchor absent or ambiguous: ' + old[:80])
    return source.replace(old, new)


def study_driver(source, variant):
    """Derive a separate compiler. Physically remove its assembly/boot tail."""
    require(variant in VARIANTS, 'Unknown variant')
    gamma, p4 = VARIANTS[variant]
    source = once(source, '    run.stage("Préparer les sources et les outils")',
        f'    run.data.update(experiment={variant!r}, source_commit={BASE!r}, image_generation_disabled=True)\n'
        '    run.stage("Préparer les sources et les outils")')
    source = once(source, '    snapshot(source, project)\n',
        '    snapshot(source, project)\n    run.data["matrix_input_tree_sha256"] = source_digest(project)\n    run.save()\n')
    # The original gamma mode writes a different experiment label; preserve matrix label.
    source = once(source, "        run.data['experiment'] = 'gamma-rom-study'\n", '')
    end = '    run.data["worst_slack_ns"] = timing_result(outputs / "ossc.fit.summary", compile_log)\n'
    require(source.count(end) == 1 and source.count('\ndef main(argv=None):') == 1, 'Compiler study boundary not unique')
    start = source.index(end) + len(end)
    stop = source.index('\ndef main(argv=None):', start)
    require('create_fw_img' in source[start:stop] and 'image.replace(candidate)' in source[start:stop], 'Assembly boundary changed')
    source = source[:start] + ('    run.data.update(status="study_complete", hardware_qualified=False, flash_release_allowed=False)\n'
        '    run.save()\n    print("[100%] Resource study complete — NO BIN", flush=True)\n    return\n\n') + source[stop:]
    source = once(source, '    if args.gamma_rom_study and (args.patch or args.verify_boot or args.emulator_cache):\n'
        "        parser.error('--gamma-rom-study est incompatible avec --patch et les options émulateur.')",
        f'    if args.verify_boot or args.emulator_cache or bool(args.patch) != {p4!r} or args.gamma_rom_study != {gamma!r}:\n'
        "        parser.error('Invalid arguments for fixed no-BIN matrix variant')")
    source = once(source, '5 if args.gamma_rom_study else 6 + int(args.verify_boot)', '5')
    tree = ast.parse(source)
    build = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'build')
    strings = [n.value for n in ast.walk(build) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    require(not any(x in s for s in strings for x in ('create_fw_img', 'candidat.bin', 'Assembler le BIN', '--verifier-rom')), 'BIN/boot path still in build')
    return source


def report_variant(path, variant, provenance):
    b = json.loads((path/'build.json').read_text(encoding='utf-8'))
    require(b.get('source_commit') == provenance['source_commit'] and b.get('experiment') == variant, 'Variant/commit mismatch')
    require(b.get('image_generation_disabled') is True and not b.get('image') and b.get('hardware_qualified') is False and b.get('flash_release_allowed') is False, 'Unexpected image/qualification state')
    require(not any(path.glob('*.bin')), 'Unexpected BIN in experiment root')
    require(b.get('device') == 'EP4CE15E22C8' and b.get('pcb') == 'classic-1.8', 'Wrong target')
    require(b.get('firmware') in (None, '1.22n3r'), 'Wrong firmware')
    gamma, p4 = VARIANTS[variant]
    if p4 and b.get('patch_sha256'):
        require(b['patch_sha256'] == PATCH_SHA256, 'P4 patch mismatch')
    if not p4:
        require(not b.get('patch_sha256'), 'Unexpected patch')
    logs = list((path/'logs').glob('*-quartus.log'))
    require(len(logs) <= 1, 'Ambiguous Quartus log')
    log = logs[0] if logs else None
    if not b.get('quartus_resources'):
        require(b.get('status') != 'study_complete', 'Successful study missing resources')
        return {'status': 'incomplete', 'build_status': b.get('status'), 'error': b.get('error'), 'resources': {}, 'timing_valid': False}
    outputs = path/'sources/output_files'
    evidence = collect(outputs, log)
    require(evidence == b['quartus_resources'], 'Raw reports differ from build evidence')
    valid = (b.get('status') == 'study_complete' and evidence['fitter_status'] == 'successful'
             and evidence['device'] == 'EP4CE15E22C8' and timing_valid(b, log)
             and b.get('firmware') == '1.22n3r'
             and isinstance(b.get('quartus_version'),str) and b['quartus_version'].startswith('24.1std.0')
             and (not p4 or b.get('patch_sha256') == PATCH_SHA256)
             and all(isinstance(v,str) and len(v)==64 and all(c in '0123456789abcdef' for c in v)
                     for v in (b.get('matrix_input_tree_sha256'), b.get('source_tree_sha256'), b.get('cpu',{}).get('sha256'))))
    return {'status': 'measured' if valid else 'incomplete', 'build_status': b.get('status'),
            'fitter_status': evidence['fitter_status'], 'failed_lab_demands': evidence['failed_lab_demands'],
            'resources': confirmed_fitted_resources(outputs, evidence) if valid else {},
            'timing_valid': valid, 'slack_ns': b.get('worst_slack_ns') if valid else None,
            'quartus_version': b.get('quartus_version'), 'source_tree_sha256': b.get('source_tree_sha256'),
            'matrix_input_tree_sha256': b.get('matrix_input_tree_sha256'), 'cpu_sha256': b.get('cpu',{}).get('sha256'),
            'error': b.get('error')}


def compare(results):
    base = results.get('reference', {})
    output = {}
    for key, candidate in results.items():
        if key == 'reference':
            continue
        if (base.get('status') != 'measured' or candidate.get('status') != 'measured'
                or any(not base.get(k) or base.get(k) != candidate.get(k) for k in ('quartus_version','matrix_input_tree_sha256','cpu_sha256'))):
            output[key] = {'status': 'not_comparable'}
            continue
        delta = {}
        for metric in sorted(base['resources'].keys() & candidate['resources'].keys()):
            a, b = base['resources'][metric], candidate['resources'][metric]
            cap = a['capacity']
            require(cap == b['capacity'], 'Capacity mismatch: ' + metric)
            x, y = a['used'], b['used']
            require(type(x) is int and type(y) is int and min(x,y) >= 0 and
                    (cap is None or (type(cap) is int and cap > 0 and max(x,y) <= cap)), 'Invalid resources: ' + metric)
            delta[metric] = {'reference': x, 'study': y, 'delta': y-x, 'capacity': cap}
        labs = delta.get('labs', {})
        output[key] = {'status': 'measured' if labs.get('capacity') == 963 else 'partial_no_lab_total',
                       'deltas': delta, 'target_80_percent': labs['study']*100 <= 80*963 if labs.get('capacity') == 963 else None,
                       'slack_deltas_ns': {k: round(candidate['slack_ns'][k]-base['slack_ns'][k],6) for k in base['slack_ns'].keys() & candidate['slack_ns'].keys()}}
    return output



def fit_target(result, limit=962):
    """Absolute gate, independent of whether the reference was able to fit.

    report_variant already rechecks hashes, timing, target and study flags.
    No result from a failed fit or an unconfirmed LAB capacity may pass.
    """
    require(type(limit) is int and 1 <= limit <= 962, 'Invalid strict LAB target')
    if (result.get('status') != 'measured' or result.get('fitter_status') != 'successful'
            or result.get('timing_valid') is not True or result.get('exit_code') != 0):
        return {'status': 'not_qualified', 'target_labs': limit}
    resources = result.get('resources', {})
    labs = resources.get('labs', {})
    used, capacity = labs.get('used'), labs.get('capacity')
    if type(used) is not int or type(capacity) is not int or capacity != 963 or not 0 <= used <= capacity:
        return {'status': 'missing_or_invalid_lab_evidence', 'target_labs': limit}
    for key, value in resources.items():
        n, cap = value.get('used'), value.get('capacity')
        if type(n) is not int or n < 0 or (cap is not None and (type(cap) is not int or cap <= 0 or n > cap)):
            return {'status': 'invalid_resource_evidence', 'target_labs': limit, 'metric': key}
    return {'status': 'target_met' if used <= limit else 'above_target',
            'target_labs': limit, 'used_labs': used, 'capacity_labs': capacity,
            'free_labs': capacity-used, 'percent_labs': round(100*used/capacity, 4),
            'stabilization_below_95_percent': used <= 914,
            'future_below_80_percent': used <= 770}


def run_p4_gate(repo, out):
    # P4 must pass both real scaler simulations before entering Quartus.
    with (out/'p4-hdl.log').open('w', encoding='utf-8') as stream:
        subprocess.run([sys.executable,'-B',str(ROOT/'tests/run_p4_hdl.py'),'--repo',str(repo)],
                       stdout=stream,stderr=subprocess.STDOUT,check=True)


def export_report(path, destination):
    destination.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(path/'build.json', destination/'build.json')
    for folder, source in [('logs',path/'logs'), ('timing',path/'sources/output_files')]:
        if source.is_dir():
            (destination/folder).mkdir()
            for file in sorted(source.iterdir()):
                if file.is_file() and not file.is_symlink() and file.suffix in ('.log','.rpt','.summary'):
                    shutil.copyfile(file, destination/folder/file.name)


def write_json(path, obj):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(obj, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    temp.replace(path)


def run(args):
    repo, out = args.repo.resolve(), args.output.resolve()
    require(sys.platform.startswith('linux'), 'Use WSL2/Linux')
    require(not out.is_relative_to(repo) and not any(c.isspace() for c in str(out)), 'Output must be outside checkout and without spaces')
    require(not out.exists(), 'Choose a new output directory')
    require(sha(PATCH.read_bytes()) == PATCH_SHA256, 'P4 patch was altered')
    provenance = verify(repo)
    subprocess.run(['git','-C',str(repo),'apply','--check',str(PATCH)], check=True)
    out.mkdir(parents=True)
    first_fit = getattr(args, 'first_fit', False)
    limit = getattr(args, 'target_labs', 962)
    require(type(limit) is int and 1 <= limit <= 962, 'Invalid strict LAB target')
    report = dict(provenance, hardware_qualified=False, flash_release_allowed=False,
                  patch_sha256=sha(PATCH.read_bytes()), results={}, comparisons={}, status='hdl_gate_pending',
                  first_fit=first_fit, target_labs=limit, fit_targets={}, selected_variant=None,
                  p4_hdl_status='not_run')
    write_json(out/'matrix.json',report)
    try:
        # Full comparison retains the previous HDL gate. First-fit searches the
        # already-tested reference and gamma before needing the new P4 HDL tests.
        if not first_fit:
            run_p4_gate(repo, out)
            report['p4_hdl_status']='passed'
        report['status']='building';write_json(out/'matrix.json',report)
        source = (repo/'tools/build_custom_firmware.py').read_text(encoding='utf-8')
        for variant,(gamma,p4) in VARIANTS.items():
            require(verify(repo) == provenance and sha(PATCH.read_bytes()) == PATCH_SHA256, 'Source or patch changed during matrix')
            if p4 and report['p4_hdl_status'] != 'passed':
                report['p4_hdl_status']='running';write_json(out/'matrix.json',report)
                try:
                    run_p4_gate(repo,out)
                except (OSError,subprocess.CalledProcessError):
                    report['p4_hdl_status']='failed'
                    raise
                report['p4_hdl_status']='passed'
            variant_out=out/variant;variant_out.mkdir()
            print('Resource study:', variant,flush=True)
            with tempfile.TemporaryDirectory(prefix='neoossc-matrix-driver-') as td:
                driver=Path(td)/'study_driver.py'
                driver.write_text(study_driver(source,variant),encoding='utf-8')
                cmd=[sys.executable,'-B',str(driver),'--sources',str(repo),'--suffix','n3r','--quartus-root',str(args.quartus_root.resolve()),'--jobs',str(args.jobs),'--output',str(variant_out)]
                if args.picolibc:cmd+=['--picolibc',str(args.picolibc.resolve())]
                if gamma:cmd+=['--gamma-rom-study']
                if p4:cmd+=['--patch',str(PATCH)]
                env=dict(os.environ,PYTHONPATH=str(repo/'tools'),PYTHONNOUSERSITE='1')
                env.pop('PYTHONHOME',None)
                status=subprocess.run(cmd,env=env).returncode
            builds=list(variant_out.glob('build-*/build.json'))
            require(len(builds)==1, f'{variant}: missing or ambiguous report (exit {status})')
            path=builds[0].parent
            export_report(path,out/'reports'/variant)
            result=report_variant(path,variant,provenance)
            if status != 0:
                require(result['status'] != 'measured', 'Nonzero exit with successful report')
            result['exit_code']=status
            if first_fit and variant != 'reference' and result.get('status')=='measured':
                baseline=report['results']['reference']
                for key in ('quartus_version','matrix_input_tree_sha256','cpu_sha256'):
                    if baseline.get(key) and baseline[key] != result.get(key):
                        raise ValueError(f'{variant}: non-comparable {key}')
            report['results'][variant]=result
            report['comparisons']=compare(report['results'])
            gate=fit_target(result,limit)
            report['fit_targets'][variant]=gate
            write_json(out/'matrix.json',report)
            if first_fit:
                if gate['status']=='target_met':
                    # No delta against a failed reference is fabricated.
                    report['selected_variant']=variant
                    break
                if gate['status'] in ('missing_or_invalid_lab_evidence','invalid_resource_evidence'):
                    raise ValueError(f'{variant}: verify raw Fitter resource report before more builds')
                if result.get('fitter_status') not in ('successful','failed'):
                    raise ValueError(f'{variant}: diagnose tool/source failure before more builds')
        require(verify(repo)==provenance,'Source changed during matrix')
        if first_fit:
            report['status']='target_met' if report['selected_variant'] else 'target_not_met'
            report['skipped_variants']=[v for v in VARIANTS if v not in report['results']]
        else:
            report['status']='measured' if all(x['status']=='measured' for x in report['comparisons'].values()) else 'incomplete'
    except (ValueError,OSError,subprocess.CalledProcessError,KeyboardInterrupt) as exc:
        report['status']='blocked';report['error']=str(exc) or 'Interrupted'
        raise
    finally:
        write_json(out/'matrix.json',report)
    return 0 if report['status'] in ('measured','target_met') else 1


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,required=True)
    p.add_argument('--quartus-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--picolibc',type=Path)
    p.add_argument('--jobs',type=int,default=4)
    p.add_argument('--first-fit',action='store_true',help='Stop at first validated variant within strict LAB target')
    p.add_argument('--target-labs',type=int,default=962,help='Absolute target: 1..962 LAB (default 962)')
    a=p.parse_args()
    if a.jobs<1:p.error('--jobs must be positive')
    if not 1<=a.target_labs<=962:p.error('--target-labs must be 1..962')
    try:raise SystemExit(run(a))
    except (OSError,ValueError,subprocess.CalledProcessError) as e:p.exit(2,f'Blocked: {e}\n')
