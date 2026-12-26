import importlib.machinery
import importlib.util
import json
import os
import subprocess
import shutil
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

path=Path(__file__).with_name('NeoOSSC_Bench.pyw')
loader=importlib.machinery.SourceFileLoader('bench',str(path))
spec=importlib.util.spec_from_loader(loader.name,loader)
m=importlib.util.module_from_spec(spec); loader.exec_module(m)

class BenchTests(unittest.TestCase):
    def test_failed_stage(self):
        with tempfile.TemporaryDirectory() as td:
            events=[]; b=m.Bench(Path(td),lambda *x:events.append(x),threading.Event(),{})
            with patch.object(b,'install_wsl',side_effect=m.Blocked('WSL absent')):
                b.execute('build')
            report=json.loads((b.report/'host.json').read_text())
            self.assertEqual(report['status'],'blocked'); self.assertFalse(report['flash_release_allowed'])
            self.assertEqual(events[-1][0],'done'); self.assertFalse(list((Path(td)/'candidates').iterdir()))
    def test_setup_stops_before_build(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{})
            with patch.object(b,'install_wsl'),patch.object(b,'packages'),patch.object(b,'install_quartus'),patch.object(b,'sources') as src:
                b.execute('setup'); src.assert_not_called()
            self.assertEqual(b.state['status'],'tools_installed')
    def test_check_stops_before_build(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{})
            with patch.object(b,'install_wsl'),patch.object(b,'packages'),patch.object(b,'install_quartus'),patch.object(b,'sources'),patch.object(b,'preflight'),patch.object(b,'wsl') as wsl:
                b.execute('check'); wsl.assert_not_called()
            self.assertEqual(b.state['status'],'preflight_passed')
    def test_cancel_before_install(self):
        with tempfile.TemporaryDirectory() as td:
            event=threading.Event(); event.set(); b=m.Bench(Path(td),lambda *x:None,event,{})
            with patch.object(b,'install_wsl') as install:b.execute('build'); install.assert_not_called()
            self.assertEqual(b.state['status'],'cancelled')
    def test_copy_reports(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            src=Path(td)/'src'; dst=Path(td)/'dst'; dst.mkdir()
            build=src/'builds/build-1'; rpt=build/'sources/output_files'; rpt.mkdir(parents=True)
            (rpt/'ossc.sta.rpt').write_text('negative slack'); (build/'build.json').write_text('{"status":"failed"}')
            logs=build/'logs'; logs.mkdir(); (logs/'03-cpu.log').write_text('compiler error')
            os.utime(logs/'03-cpu.log',(1000000000,1000000000))
            subprocess.run(['bash','-c',m.COLLECT,'collect',str(src),str(dst)],check=True)
            self.assertEqual((dst/'build-1/timing/ossc.sta.rpt').read_text(),'negative slack')
            copied=dst/'build-1/logs/03-cpu.log'
            self.assertEqual(copied.read_text(),'compiler error')
            self.assertNotEqual(copied.stat().st_mtime,1000000000)
    def test_report_export_uses_no_metadata_operations(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); src=root/'src'; dst=root/'dst'; dst.mkdir()
            logs=src/'builds/build-1/logs'; logs.mkdir(parents=True)
            (logs/'nested').mkdir(); (logs/'nested/detail.log').write_bytes(b'\x00\xff')
            (logs/'.hidden').write_text('hidden')
            (logs/'03-cpu.log').write_text('new log')
            out=dst/'build-1/logs'; out.mkdir(parents=True)
            old=out/'03-cpu.log'; old.write_text('old log'); old.chmod(0o640)
            (src/'preflight.json').write_text('{}')
            binpath=src/'builds/build-1/20260129-143025Z_NeoOSSC_1.22-n3r_PCB18_candidat.bin'
            binpath.write_bytes(bytes(range(256)))
            tools=root/'tools'; tools.mkdir()
            for name in ('cp','chmod','chown','touch','install'):
                tool=tools/name; tool.write_text('#!/bin/sh\nexit 98\n'); tool.chmod(0o755)
            env=dict(os.environ,PATH=str(tools)+os.pathsep+os.environ['PATH'])
            subprocess.run(['bash','-c',m.COLLECT,'collect',str(src),str(dst)],check=True,env=env)
            self.assertEqual(old.read_text(),'new log')
            self.assertEqual(old.stat().st_mode & 0o777,0o640)
            self.assertEqual((out/'nested/detail.log').read_bytes(),b'\x00\xff')
            self.assertEqual((out/'.hidden').read_text(),'hidden')
            self.assertEqual((dst/'build-1'/binpath.name).read_bytes(),binpath.read_bytes())
            self.assertEqual((dst/'preflight.json').read_text(),'{}')
    def test_copy_reports_failure_is_not_masked(self):
        with tempfile.TemporaryDirectory() as td:
            src=Path(td)/'src'; src.mkdir(); (src/'preflight.json').write_text('{}')
            dst=Path(td)/'not-a-directory'; dst.write_text('blocked')
            result=subprocess.run(['bash','-c',m.COLLECT,'collect',str(src),str(dst)],capture_output=True)
            self.assertNotEqual(result.returncode,0)
    def test_invalid_candidate(self):
        self.assertFalse(m.candidate_ok({})); self.assertFalse(m.candidate_ok(None))
        good={'status':'candidate','firmware':'1.22n3r','device':'EP4CE15E22C8','emulated_boot':'passed','flash_release_allowed':False,'hardware_qualified':False,'worst_slack_ns':{'setup':0,'hold':0}}
        self.assertTrue(m.candidate_ok(good))
        for slack in [-1,float('nan'),float('inf'),True]:self.assertFalse(m.candidate_ok(dict(good,worst_slack_ns={'setup':slack,'hold':0})))

    def test_candidate_name_handles_current_and_archived_builds(self):
        legacy = 'NeoOSSC_1.22n4syncu_PCB18_candidat.bin'
        dated = '20260129-143025Z_NeoOSSC_1.22-n4syncu_PCB18_candidat.bin'
        for name in (legacy, dated):
            self.assertTrue(m.candidate_name_ok(name, 'n4syncu'))
            self.assertFalse(m.candidate_name_ok(name, 'n3r'))
            self.assertFalse(m.candidate_name_ok('../' + name, 'n4syncu'))

    def test_study_gate(self):
        good={'status':'study_complete','firmware':'1.22n3r','device':'EP4CE15E22C8','experiment':'gamma-rom-study','image_generation_disabled':True,'hardware_qualified':False,'flash_release_allowed':False,'worst_slack_ns':{'setup':0,'hold':0}}
        self.assertTrue(m.study_ok(good))
        self.assertFalse(m.candidate_ok(good))
        self.assertFalse(m.study_ok(good,'ng03'))
        for bad in (dict(good,image='unexpected.bin'),dict(good,experiment='other'),dict(good,image_generation_disabled=False),dict(good,worst_slack_ns={'setup':-1,'hold':0}),dict(good,status='candidate')):
            self.assertFalse(m.study_ok(bad))
        candidate=dict(good,status='candidate',emulated_boot='passed')
        self.assertFalse(m.candidate_ok(candidate))

    def test_study_dispatch_no_export(self):
        good={'status':'study_complete','firmware':'1.22n3r','device':'EP4CE15E22C8','experiment':'gamma-rom-study','image_generation_disabled':True,'hardware_qualified':False,'flash_release_allowed':False,'worst_slack_ns':{'setup':0,'hold':0},'quartus_resources':{'fitter_status':'successful'}}
        for unexpected_bin in (False,True):
            with tempfile.TemporaryDirectory() as td:
                b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'jobs':2})
                def source():b.suffix='n3r';b.repo='/repo';b.src='/repo'
                def collect():
                    out=b.report/'build-1';out.mkdir(exist_ok=True)
                    (out/'build.json').write_text(json.dumps(good))
                    if unexpected_bin:(out/'unexpected.bin').write_bytes(b'bad')
                with patch.object(b,'install_wsl'),patch.object(b,'packages'),patch.object(b,'install_quartus'),patch.object(b,'sources',side_effect=source),patch.object(b,'preflight'),patch.object(b,'collect',side_effect=collect),patch.object(b,'wsl') as wsl:
                    b.execute('gamma-study')
                self.assertEqual(b.state['status'],'blocked' if unexpected_bin else 'study_complete')
                args=wsl.call_args.args
                self.assertIn('--gamma-rom-study',args)
                self.assertNotIn('--verify-boot',args)
                self.assertNotIn('--emulator-cache',args)
                self.assertFalse(list((Path(td)/'candidates').iterdir()))
                self.assertFalse(b.state['flash_release_allowed'])
                if not unexpected_bin:self.assertEqual(b.state['quartus_resources']['fitter_status'],'successful')

    def test_study_rejects_pinned_reference(self):
        with self.assertRaises(ValueError):m.effective_config({'target':m.NG03_TARGET},'gamma-study')
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.NG03_TARGET})
            with patch.object(b,'install_wsl') as setup:
                b.execute('gamma-study');setup.assert_not_called()
            self.assertEqual(b.state['status'],'blocked')

    def test_preflight_dynamic_suffix(self):
        import sys
        with tempfile.TemporaryDirectory() as td:
            script=Path(td)/'preflight.py';script.write_text(m.PREFLIGHT)
            for suffix in ('n3r','ng03','n4'):
                code=subprocess.run([sys.executable,str(script),'--sources',td,'--suffix',suffix],capture_output=True,text=True)
                # Missing fake toolchain is a normal preflight failure, not argparse rejection.
                self.assertEqual(code.returncode,1,code.stderr)
                self.assertIn('blocked',code.stdout)
            for suffix in ('n3','n4j','bad'):
                code=subprocess.run([sys.executable,str(script),'--sources',td,'--suffix',suffix],capture_output=True,text=True)
                self.assertEqual(code.returncode,2)

class GitHubImportTests(unittest.TestCase):
    def test_github_url_validation_and_live_remote(self):
        url = 'https://github.com/Example/neoossc-fork.git'
        for value in ('Example/neoossc-fork', 'https://github.com/Example/neoossc-fork/', url):
            self.assertEqual(m.github_repository(value), url)
        for value in ('', 'https://github.com@elsewhere.test/owner/neoossc',
                      'https://github.com/owner/neoossc/tree/main', 'file:///tmp/repo',
                      'https://github.com/owner/..', 'https://user:token@github.com/owner/repo'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                m.github_repository(value)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = m.startup_settings(root, {'github_url': 'Example/neoossc-fork'})
            config = m.effective_config(settings, 'build')
            b = m.Bench(root, lambda *args: None, threading.Event(), config)
            with patch.object(b, 'windows_git', return_value='git'), patch.object(
                b, 'cmd', return_value=(0, 'a'*40+'\trefs/heads/main')
            ) as cmd:
                b.resolve_latest()
                cmd.assert_called_once_with(
                    ['git', 'ls-remote', '--exit-code', '--refs', url, 'refs/heads/main'],
                    capture=True,
                )
            self.assertEqual(b.state['github_url'], url)
            self.assertEqual(b.state['remote_main_commit'], 'a'*40)
            pinned = m.Bench(root, lambda *args: None, threading.Event(),
                             dict(config, target=m.NG03_TARGET))
            self.assertEqual(pinned.remote_url, m.REPO)

    def test_startup_always_uses_published_target(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            old=root/'sources-n3'; old.mkdir(); (old/'keep.txt').write_text('keep')
            config=m.startup_settings(root,{'target':'Sources privées — 1.22n3','source':str(old),'patch':'old.patch','jobs':'3'})
            self.assertEqual(config['target'],m.GITHUB_TARGET)
            self.assertEqual(config['jobs'],'3')
            self.assertNotIn('source',config); self.assertNotIn('patch',config)
            m.dirs(root); self.assertTrue((old/'keep.txt').exists())
            self.assertEqual(m.effective_config(config,'build'),config)
    def test_retired_target_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); config=m.startup_settings(root,{})
            config['target']='Sources privées — 1.22n3'
            for mode in ('build','check','import','setup'):
                with self.assertRaisesRegex(ValueError,'Cible de compilation inconnue'):
                    m.effective_config(config,mode)
            with self.assertRaises(ValueError):
                m.Bench(root,lambda *x:None,threading.Event(),config)
    def test_legacy_paths_removed(self):
        for target in (m.GITHUB_TARGET,m.NG03_TARGET):
            cfg=m.effective_config({'target':target,'source':'old','patch':'old.patch'},'build')
            self.assertEqual(cfg,{'target':target})

    def test_target_identity(self):
        self.assertIsNone(m.target_suffix(m.GITHUB_TARGET))
        self.assertEqual(m.target_suffix(m.NG03_TARGET),'ng03')
        header='#define FW_VER_MAJOR 1\n#define FW_VER_MINOR 22\n#define FW_SUFFIX "ng03j"\n#define FW_SUFFIX "ng03"\n'
        self.assertEqual(m.check_source_header(header,'ng03'),['ng03j','ng03'])
        for suffix in ('n3','n1'):
            with self.assertRaises(m.Blocked): m.check_source_header(header,suffix)
        good={'status':'candidate','firmware':'1.22ng03','device':'EP4CE15E22C8','emulated_boot':'passed','flash_release_allowed':False,'hardware_qualified':False,'worst_slack_ns':{'setup':0,'hold':0}}
        self.assertTrue(m.candidate_ok(good,'ng03')); self.assertFalse(m.candidate_ok(good,'n3'))
    def test_manifest_and_selection(self):
        manifest=json.loads(path.with_name('github-source-manifest.json').read_text())
        self.assertEqual(manifest['default'],'latest_main')
        self.assertEqual(set(manifest['targets']),{'latest_main','ng03'})
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.GITHUB_TARGET})
            self.assertTrue(b.latest)
            with self.assertRaises(m.Blocked): _=b.github_commit
            self.assertEqual(manifest['targets']['latest_main']['required_paths'], sorted(m.N3R_BLOBS))
            self.assertEqual(manifest['targets']['latest_main']['gamma_p2_paths_n3r'], sorted(m.P2_BLOBS))
            self.assertEqual(manifest['targets']['latest_main']['baseline_commit'],m.N3R_COMMIT)
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.NG03_TARGET})
            self.assertEqual((b.github_suffix,b.github_commit),('ng03',m.GITHUB_COMMIT))
            self.assertEqual(manifest['targets']['ng03']['blobs'],m.GITHUB_BLOBS)
        self.assertEqual(manifest['submodules'],m.GITHUB_SUBMODULES)
        self.assertFalse(manifest['flash_release_allowed'])
        self.assertNotEqual(m.N3R_BLOBS['software/sys_controller/inc/firmware.h'],m.GITHUB_BLOBS['software/sys_controller/inc/firmware.h'])

    def test_n3r_verification_and_cross_version_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.GITHUB_TARGET})
            b.resolved_commit=m.N3R_COMMIT
            expected_blobs = m.N3R_BLOBS | m.P2_BLOBS
            sub='\n'.join(' '+sha+' '+name for name,sha in m.GITHUB_SUBMODULES.items())
            header='#define FW_VER_MAJOR 1\n#define FW_VER_MINOR 22\n#define FW_SUFFIX "n3r"\n'
            def wsl(*args,**kw):
                if args[0]=='cat': return 0,header
                if 'rev-parse' in args:
                    if args[-1].startswith('HEAD:'): return 0,expected_blobs[args[-1][5:]]
                    return 0,m.N3R_COMMIT
                if 'status' in args: return 0,sub if 'submodule' in args else ''
                if 'hash-object' in args: return 0,expected_blobs[args[-1]]
                raise AssertionError(args)
            with patch.object(b,'wsl',side_effect=wsl):
                b.verify_github_source('/fixture')
            self.assertEqual(b.state['source_commit'],m.N3R_COMMIT)
            self.assertEqual(b.state['github_blobs'],expected_blobs)
            self.assertEqual(b.state['bench_version'], m.VERSION)
            def altered_gamma(*args, **kwargs):
                if 'hash-object' in args and args[-1] == 'tests/optimization/gamma/gamma.hex':
                    return 0, '0' * 40
                return wsl(*args, **kwargs)
            with patch.object(b, 'wsl', side_effect=altered_gamma):
                with self.assertRaisesRegex(m.Blocked, 'gamma.hex'):
                    b.verify_github_source('/fixture')
            with patch.object(b,'wsl',return_value=(0,m.GITHUB_COMMIT)):
                with self.assertRaises(m.Blocked): b.verify_github_source('/fixture')
            with self.assertRaises(m.Blocked): m.check_source_header(header,'n3')

    def test_import_default_n3r(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.GITHUB_TARGET})
            b.suffix='n3r'  # result of a successful mocked import
            with patch.object(b,'install_wsl'),patch.object(b,'packages'),patch.object(b,'import_github'),patch.object(b,'install_quartus') as quartus:
                b.execute('import'); quartus.assert_not_called()
            self.assertEqual(b.state['imported_firmware'],'1.22n3r')

    def test_submodule_status(self):
        text='\n'.join(' '+sha+' '+path+' (heads/main)' for path,sha in m.GITHUB_SUBMODULES.items())
        self.assertEqual(m.validate_submodules(text,m.GITHUB_SUBMODULES),m.GITHUB_SUBMODULES)
        for bad in ('-'+text[1:],'+'+text[1:],text.replace(next(iter(m.GITHUB_SUBMODULES.values())),'0'*40),''):
            with self.assertRaises(m.Blocked): m.validate_submodules(bad,m.GITHUB_SUBMODULES)
    def test_import_only(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.NG03_TARGET})
            with patch.object(b,'install_wsl'),patch.object(b,'packages'),patch.object(b,'install_quartus') as quartus,patch.object(b,'import_github') as imp,patch.object(b,'sources') as source:
                b.execute('import'); imp.assert_called_once(); quartus.assert_not_called(); source.assert_not_called()
            self.assertEqual(b.state['status'],'sources_imported'); self.assertEqual(b.state['imported_firmware'],'1.22ng03')
    def test_github_no_patch_substitution(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'patch':'old.patch','target':m.GITHUB_TARGET})
            with patch.object(b,'import_github') as imp:
                with self.assertRaises(m.Blocked): b.sources()
                imp.assert_not_called()
    def test_bundle_cross_owner(self):
        # Reproduce Windows/WSL ownership mismatch with two real Unix users.
        if os.name != 'posix' or not hasattr(os,'geteuid') or os.geteuid()!=0 or not shutil.which('runuser'):
            self.skipTest('requires root and runuser for cross-owner reproduction')
        with tempfile.TemporaryDirectory() as td:
            base=Path(td); base.chmod(0o755)
            repo=base/'Windows repo'; repo.mkdir()
            linux=base/'Linux repo'; linux.mkdir()
            subprocess.run(['chown','nobody',str(linux)],check=True)
            env=dict(os.environ,GIT_AUTHOR_NAME='Test',GIT_AUTHOR_EMAIL='test@example.invalid',GIT_COMMITTER_NAME='Test',GIT_COMMITTER_EMAIL='test@example.invalid')
            def run(args,check=True):
                return subprocess.run(list(map(str,args)),env=env,capture_output=True,text=True,check=check)
            run(['git','-C',repo,'init','-b','main']); (repo/'source.txt').write_text('original')
            run(['git','-C',repo,'add','source.txt']); run(['git','-C',repo,'commit','-m','fixture'])
            sha=run(['git','-C',repo,'rev-parse','HEAD']).stdout.strip()
            original=run(['runuser','-u','nobody','--','git','clone','--no-local','--no-checkout','--',repo,linux/'old'],False)
            self.assertNotEqual(original.returncode,0); self.assertIn('dubious ownership',original.stderr)
            root=base/'kit'; root.mkdir(); root.chmod(0o755)
            b=m.Bench(root,lambda *x:None,threading.Event(),{'target':m.NG03_TARGET}); temporary=str(linux/'new')
            def command(argv,**kw):
                r=run(argv,False)
                if r.returncode and kw.get('check',True): raise m.Blocked(r.stderr)
                return r.returncode,r.stdout.strip() if kw.get('capture',False) else ''
            def wsl(*argv,**kw): return command(['runuser','-u','nobody','--',*argv],**kw)
            with patch.multiple(m,GITHUB_COMMIT=sha,REPO=str(repo)),patch.object(b,'cmd',side_effect=command),patch.object(b,'wsl',side_effect=wsl),patch.object(b,'linux_path',side_effect=str):
                b.transfer_windows_repo('git',repo,temporary)
                wsl('git','-C',temporary,'checkout','--detach',sha)
            self.assertEqual((Path(temporary)/'source.txt').read_text(),'original')
            self.assertEqual(run(['git','-C',repo,'rev-parse','HEAD']).stdout.strip(),sha)
            self.assertFalse(list((root/'downloads').glob('*.bundle')))
            # A second direct clone must still fail: no global safety exception.
            after=run(['runuser','-u','nobody','--','git','clone','--no-local','--no-checkout','--',repo,linux/'still-blocked'],False)
            self.assertIn('dubious ownership',after.stderr)
    def test_bundle_non_ancestor(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td); repo=base/'repo'; repo.mkdir(); root=base/'kit'; root.mkdir()
            env=dict(os.environ,GIT_AUTHOR_NAME='Test',GIT_AUTHOR_EMAIL='test@example.invalid',GIT_COMMITTER_NAME='Test',GIT_COMMITTER_EMAIL='test@example.invalid')
            def run(argv,**kw):
                r=subprocess.run(list(map(str,argv)),env=env,capture_output=True,text=True)
                if r.returncode and kw.get('check',True): raise m.Blocked(r.stderr)
                return r.returncode,r.stdout.strip()
            def git(*args):return run(['git','-C',repo,*args])[1]
            git('init','-b','main');git('commit','--allow-empty','-m','base');git('checkout','-b','other');git('commit','--allow-empty','-m','pinned');sha=git('rev-parse','HEAD');git('checkout','main');git('commit','--allow-empty','-m','main');head=git('rev-parse','HEAD')
            b=m.Bench(root,lambda *x:None,threading.Event(),{'target':m.NG03_TARGET}); temporary=str(base/'linux')
            with patch.multiple(m,GITHUB_COMMIT=sha,REPO=str(repo)),patch.object(b,'cmd',side_effect=run),patch.object(b,'wsl',side_effect=lambda *args,**kw:run(args,**kw)),patch.object(b,'linux_path',side_effect=str):
                b.transfer_windows_repo('git',repo,temporary)
            self.assertEqual(run(['git','-C',temporary,'cat-file','-t',sha])[1],'commit')
            self.assertEqual(git('rev-parse','HEAD'),head);self.assertEqual(git('branch','--show-current'),'main')
            self.assertFalse(list((root/'downloads').glob('*.bundle')))
    def test_latest_suffix_detection(self):
        def hdr(suffixes,minor=22):
            return '#define FW_VER_MAJOR 1\n#define FW_VER_MINOR '+str(minor)+'\n'+''.join('#define FW_SUFFIX "'+x+'"\n' for x in suffixes)
        for suffix in ('n3r','n4','n5beta'):
            self.assertEqual(m.latest_suffix(hdr([suffix+'j',suffix])),suffix)
        for header in (hdr(['n3']),hdr(['ng03']),hdr(['n1']),hdr(['n4','n5']),hdr(['n4j']),hdr(['n4'],23),hdr(['n4','n5j'])):
            with self.assertRaises(m.Blocked): m.latest_suffix(header)
        self.assertEqual(m.parse_main_ref('info\n'+'1'*40+'\trefs/heads/main\n'),'1'*40)
        for out in ('','0'*40+'\trefs/heads/main','1'*40+'\trefs/heads/other','1'*40+'\trefs/heads/main\n'+'2'*40+'\trefs/heads/main'):
            with self.assertRaises(m.Blocked): m.parse_main_ref(out)
    def test_latest_requires_remote_before_cache(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.GITHUB_TARGET})
            with patch.object(b,'windows_git',return_value='git'),patch.object(b,'cmd',side_effect=m.Blocked('authentication failed')),patch.object(b,'exists') as exists:
                with self.assertRaises(m.Blocked): b.import_github()
                exists.assert_not_called()
            with patch.object(b,'windows_git',return_value='git'),patch.object(b,'cmd',return_value=(0,'a'*40+'\trefs/heads/main')),patch.object(b,'exists',return_value=True),patch.object(b,'verify_github_source') as verify:
                b.import_github(); self.assertTrue(b.state['remote_verified']); self.assertEqual(b.github_commit,'a'*40)
                verify.assert_called_once_with(m.LINUX+'/sources/'+'a'*40)
    def test_latest_revision_changes_real_git(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); repo=root/'origin'; repo.mkdir(); kit=root/'kit'; kit.mkdir()
            env=dict(os.environ,GIT_AUTHOR_NAME='Test',GIT_AUTHOR_EMAIL='test@example.invalid',GIT_COMMITTER_NAME='Test',GIT_COMMITTER_EMAIL='test@example.invalid')
            def cmd(args,**kw):
                r=subprocess.run(list(map(str,args)),env=env,capture_output=True,text=True)
                if r.returncode and kw.get('check',True): raise m.Blocked(r.stderr)
                return r.returncode,r.stdout.strip()
            def git(*args): return cmd(['git','-C',repo,*args])[1]
            git('init','-b','main'); git('commit','--allow-empty','-m','n3r'); old=git('rev-parse','HEAD')
            b=m.Bench(kit,lambda *x:None,threading.Event(),{})
            with patch.multiple(m,REPO=str(repo)),patch.object(b,'cmd',side_effect=cmd),patch.object(b,'windows_git',return_value='git'):
                b.resolve_latest(); self.assertEqual(b.github_commit,old)
                git('commit','--allow-empty','-m','n4'); new=git('rev-parse','HEAD')
                b.resolve_latest(); self.assertEqual(b.github_commit,new); self.assertNotEqual(old,new)
    def test_latest_verifies_dynamic_blobs(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{})
            b.resolved_commit='a'*40
            sub='\n'.join(' '+sha+' '+name for name,sha in m.GITHUB_SUBMODULES.items())
            header='#define FW_VER_MAJOR 1\n#define FW_VER_MINOR 22\n#define FW_SUFFIX "n4j"\n#define FW_SUFFIX "n4"\n'
            def wsl(*args,**kw):
                if args[0]=='cat': return 0,header
                if 'rev-parse' in args: return (0,'b'*40) if args[-1].startswith('HEAD:') else (0,'a'*40)
                if 'status' in args: return 0,sub if 'submodule' in args else ''
                if 'hash-object' in args: return 0,'b'*40
                raise AssertionError(args)
            with patch.object(b,'wsl',side_effect=wsl): b.verify_github_source('/fixture')
            self.assertEqual(b.suffix,'n4'); self.assertEqual(b.state['target_firmware'],'1.22n4'); self.assertEqual(set(b.state['github_blobs'].values()),{'b'*40})
            self.assertEqual(set(b.state['github_blobs']), set(m.N3R_BLOBS))
            def tampered(*args,**kw):
                if 'hash-object' in args: return 0,'c'*40
                return wsl(*args,**kw)
            with patch.object(b,'wsl',side_effect=tampered):
                with self.assertRaises(m.Blocked): b.verify_github_source('/fixture')

    def test_public_submodule_rewrite(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{})
            with patch.object(b,'wsl') as wsl:
                b.update_submodules(td)
            args=list(wsl.call_args.args)
            self.assertIn('GIT_TERMINAL_PROMPT=0',args)
            self.assertIn('GIT_SSH_COMMAND=ssh -o BatchMode=yes -o ConnectTimeout=15',args)
            self.assertNotIn('--global',args)
            git_args=args[args.index('git'):args.index('submodule')]
            for url,expected in [('git@github.com:marqs85/ibex.git','https://github.com/marqs85/ibex.git'),
                                 ('ssh://git@github.com/marqs85/riscv-dbg.git','https://github.com/marqs85/riscv-dbg.git'),
                                 ('git@github.com:other/private.git','git@github.com:other/private.git')]:
                result=subprocess.run(git_args+['ls-remote','--get-url',url],check=True,capture_output=True,text=True)
                self.assertEqual(result.stdout.strip(),expected)
    def test_local_git_integration(self):
        # Real git clone and recursive submodule checkout using an isolated local fixture.
        with tempfile.TemporaryDirectory() as td:
            base=Path(td); env=dict(os.environ,GIT_ALLOW_PROTOCOL='file',GIT_AUTHOR_NAME='Test',GIT_AUTHOR_EMAIL='test@example.invalid',GIT_COMMITTER_NAME='Test',GIT_COMMITTER_EMAIL='test@example.invalid')
            def git(cwd,*args):
                return subprocess.run(['git','-C',str(cwd),*map(str,args)],env=env,check=True,capture_output=True,text=True).stdout.rstrip('\r\n')
            def init(name):
                p=base/name; p.mkdir(); git(p,'init','-b','main'); return p
            def commit(p):
                git(p,'add','--all'); git(p,'commit','-m','fixture'); return git(p,'rev-parse','HEAD')
            ibex=init('ibex'); (ibex/'rtl').mkdir(); (ibex/'rtl/ibex_top.sv').write_text('module ibex_top; endmodule\n'); sha1=commit(ibex)
            dbg=init('dbg'); (dbg/'src').mkdir(); (dbg/'src/dm_top.sv').write_text('module dm_top; endmodule\n'); sha2=commit(dbg)
            qsys=init('qsys'); git(qsys,'submodule','add',ibex,'ibex'); git(qsys,'submodule','add',dbg,'riscv-dbg'); git(qsys,'config','-f','.gitmodules','submodule.ibex.url','git@github.com:marqs85/ibex'); git(qsys,'config','-f','.gitmodules','submodule.riscv-dbg.url','ssh://git@github.com/marqs85/dbg'); sha0=commit(qsys)
            origin=init('origin'); header=origin/'software/sys_controller/inc/firmware.h'; header.parent.mkdir(parents=True); header.write_text('#define FW_VER_MAJOR 1\n#define FW_VER_MINOR 22\n#define FW_SUFFIX "ng03"\n'); (origin/'ossc.qpf').write_text('project\n'); git(origin,'submodule','add',qsys,'ip/ibex_qsys'); ref=commit(origin)
            blobs={str(p.relative_to(origin)):m.git_blob_id(p.read_bytes()) for p in (header,origin/'ossc.qpf')}
            subs={'ip/ibex_qsys':sha0,'ip/ibex_qsys/ibex':sha1,'ip/ibex_qsys/riscv-dbg':sha2}
            linux=base/'linux'; (linux/'sources').mkdir(parents=True); work=base/'work'; work.mkdir(); root=base/'kit'; root.mkdir()
            b=m.Bench(root,lambda *x:None,threading.Event(),{'repo':str(root/'neoossc'),'target':m.NG03_TARGET,'patch':''}); b.work=str(work)
            def command(argv,**kw):
                r=subprocess.run(list(map(str,argv)),env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
                if r.returncode and kw.get('check',True): raise m.Blocked(r.stdout)
                return r.returncode,r.stdout.rstrip('\r\n') if kw.get('capture',False) else ''
            def wsl(*argv,**kw):
                return command(argv,**kw)
            with patch.multiple(m,LINUX=str(linux),REPO=str(origin),GITHUB_COMMIT=ref,GITHUB_BLOBS=blobs,GITHUB_SUBMODULES=subs,PUBLIC_SUBMODULE_BASE=base.as_uri()+'/'),patch.object(b,'windows_git',return_value='git'),patch.object(b,'cmd',side_effect=command),patch.object(b,'wsl',side_effect=wsl),patch.object(b,'linux_path',side_effect=str):
                b.sources(); cache=Path(b.src); self.assertEqual(cache,linux/'sources'/ref)
                self.assertTrue((cache/'ip/ibex_qsys/ibex/rtl/ibex_top.sv').is_file()); self.assertTrue((cache/'ip/ibex_qsys/riscv-dbg/src/dm_top.sv').is_file()); self.assertEqual(b.state['source_commit'],ref)
                self.assertIn('git@github.com:marqs85/ibex',(cache/'ip/ibex_qsys/.gitmodules').read_text())
                self.assertEqual(git(cache,'status','--porcelain'),'')
                self.assertEqual(b.import_github(),str(cache))
                (cache/'ossc.qpf').write_text('changed\n')
                with self.assertRaises(m.Blocked): b.import_github()

if __name__=='__main__': unittest.main(verbosity=2)
