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
            subprocess.run(['bash','-c',m.COLLECT,'collect',str(src),str(dst)],check=True)
            self.assertEqual((dst/'build-1/timing/ossc.sta.rpt').read_text(),'negative slack')
    def test_invalid_candidate(self):
        self.assertFalse(m.candidate_ok({})); self.assertFalse(m.candidate_ok(None))
        good={'status':'candidate','firmware':'1.22n3','device':'EP4CE15E22C8','emulated_boot':'passed','flash_release_allowed':False,'hardware_qualified':False,'worst_slack_ns':{'setup':0,'hold':0}}
        self.assertTrue(m.candidate_ok(good))
        for slack in [-1,float('nan'),float('inf'),True]:self.assertFalse(m.candidate_ok(dict(good,worst_slack_ns={'setup':slack,'hold':0})))

class GitHubImportTests(unittest.TestCase):
    def test_startup_always_uses_published_target(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            config=m.startup_settings(root,{'target':m.LOCAL_TARGET,'patch':'old.patch','jobs':'3'})
            self.assertEqual(config['target'],m.GITHUB_TARGET)
            self.assertEqual(config['jobs'],'3')
            self.assertEqual(config['patch'],'old.patch')
            effective=m.effective_config(config,'build')
            self.assertEqual(effective['patch'],'')
            self.assertEqual(config['patch'],'old.patch')
    def test_explicit_private_target_requires_source(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); config=m.startup_settings(root,{})
            config['target']=m.LOCAL_TARGET
            for mode in ('build','check'):
                with self.assertRaisesRegex(ValueError,'Sources 1.22n3 absentes'):
                    m.effective_config(config,mode)
            self.assertEqual(m.effective_config(config,'import')['target'],m.LOCAL_TARGET)
            patch=root/'exact.patch'; patch.write_text('fixture')
            config['patch']=str(patch)
            self.assertEqual(m.effective_config(config,'build')['target'],m.LOCAL_TARGET)

    def test_target_identity(self):
        self.assertEqual(m.target_suffix(m.GITHUB_TARGET),'n3r')
        self.assertEqual(m.target_suffix(m.NG03_TARGET),'ng03')
        self.assertEqual(m.target_suffix(m.LOCAL_TARGET),'n3')
        header='#define FW_VER_MAJOR 1\n#define FW_VER_MINOR 22\n#define FW_SUFFIX "ng03j"\n#define FW_SUFFIX "ng03"\n'
        self.assertEqual(m.check_source_header(header,'ng03'),['ng03j','ng03'])
        for suffix in ('n3','n1'):
            with self.assertRaises(m.Blocked): m.check_source_header(header,suffix)
        good={'status':'candidate','firmware':'1.22ng03','device':'EP4CE15E22C8','emulated_boot':'passed','flash_release_allowed':False,'hardware_qualified':False,'worst_slack_ns':{'setup':0,'hold':0}}
        self.assertTrue(m.candidate_ok(good,'ng03')); self.assertFalse(m.candidate_ok(good,'n3'))
    def test_manifest_and_selection(self):
        manifest=json.loads(path.with_name('github-source-manifest.json').read_text())
        self.assertEqual(manifest['default'],'n3r')
        for target, suffix, sha, blobs in ((m.GITHUB_TARGET,'n3r',m.N3R_COMMIT,m.N3R_BLOBS),(m.NG03_TARGET,'ng03',m.GITHUB_COMMIT,m.GITHUB_BLOBS),(m.LOCAL_TARGET,'ng03',m.GITHUB_COMMIT,m.GITHUB_BLOBS)):
            with tempfile.TemporaryDirectory() as td:
                b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':target})
                self.assertEqual((b.github_suffix,b.github_commit,b.github_blobs),(suffix,sha,blobs))
                self.assertEqual(manifest['targets'][suffix]['commit'],sha)
                self.assertEqual(manifest['targets'][suffix]['blobs'],blobs)
        self.assertEqual(manifest['submodules'],m.GITHUB_SUBMODULES)
        self.assertFalse(manifest['flash_release_allowed'])
        self.assertNotEqual(m.N3R_BLOBS['software/sys_controller/inc/firmware.h'],m.GITHUB_BLOBS['software/sys_controller/inc/firmware.h'])

    def test_n3r_verification_and_cross_version_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.GITHUB_TARGET})
            sub='\n'.join(' '+sha+' '+name for name,sha in m.GITHUB_SUBMODULES.items())
            header='#define FW_VER_MAJOR 1\n#define FW_VER_MINOR 22\n#define FW_SUFFIX "n3r"\n'
            def wsl(*args,**kw):
                if args[0]=='cat': return 0,header
                if 'rev-parse' in args: return 0,m.N3R_COMMIT
                if 'status' in args: return 0,sub if 'submodule' in args else ''
                if 'hash-object' in args: return 0,m.N3R_BLOBS[args[-1]]
                raise AssertionError(args)
            with patch.object(b,'wsl',side_effect=wsl):
                b.verify_github_source('/fixture')
            self.assertEqual(b.state['source_commit'],m.N3R_COMMIT)
            self.assertEqual(b.state['github_blobs'],m.N3R_BLOBS)
            with patch.object(b,'wsl',return_value=(0,m.GITHUB_COMMIT)):
                with self.assertRaises(m.Blocked): b.verify_github_source('/fixture')
            with self.assertRaises(m.Blocked): m.check_source_header(header,'n3')

    def test_import_default_n3r(self):
        with tempfile.TemporaryDirectory() as td:
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.GITHUB_TARGET})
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
            b=m.Bench(Path(td),lambda *x:None,threading.Event(),{'target':m.LOCAL_TARGET})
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
