#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""NeoOSSC build bench: Windows GUI, isolated WSL2 build, no automatic flash."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import webbrowser

VERSION = '1.2.1'
ROOT = Path(__file__).resolve().parent
DISTRO = 'NeoOSSC-Bench'
LINUX = '/home/neoossc/bench'
QUARTUS = LINUX + '/tools/24.1std'
REPO = 'https://github.com/nic034/neoossc.git'
# Verified from GitHub main on 2026-11-24. This is NOT the n3 fixture.
GITHUB_COMMIT = '40c104f1b66edc7bf2bdcd83ffa39ad36345a045'
GITHUB_TARGET = 'GitHub main — dernier firmware custom'
NG03_TARGET = 'GitHub référence — 1.22ng03'
GITHUB_BLOBS = {
    '.gitmodules': 'a6d9c8431da44dadc16156c27c1bf33fd4b083d2',
    'NeoOSSC_Windows11.pyw': '2d67b5d147171af651c26e47cd3a90eb8de6f4b0',
    'ossc.qpf': '5dfcec857ad2d4368cc63662c81e8933b8a627ec',
    'ossc.qsf': '27478709ab2cabc044709ebefa74090d3aa8124c',
    'ossc.sdc': '099501daa47a056f98f817b65c459fe34efc021b',
    'rtl/neogeo_pixel.v': '3785f8711b465383ea69af519cd278d558dbceb7',
    'scripts/qsys.patch': '7f98a01b7e236aac42d1b94d53f2957eb9bbadda',
    'software/sys_controller/Makefile': '9a5d4e2c3fcb9ef76e5cc76722a7c438e6ee8f7f',
    'software/sys_controller/inc/firmware.h': 'f66dffd2f5df6b9b4204751d88a5cb880c2ed281',
    'software/sys_controller_bsp/Makefile': 'f848e4bc57002e94650450e916ae6a3320fd50ac',
    'sys.qsys': '63252c7e001e2a0a20a5811564aaa0a3fc5e120d',
    'tools/build_custom_firmware.py': '14c42313b5009a9a8924941b6e0e016b8c840ab2',
    'tools/check_update_image.py': 'f95b0d8e48ce535b367a8c26bdc13e2f72fe0fc6',
    'tools/create_fw_img.c': '9caaecd14dfa6f2a1f5f5f1dea709373e64ab8d0',
}
GITHUB_SUBMODULES = {
    'ip/ibex_qsys': '79c0da70116a3a10c73a14c91652e81acd3fc9a9',
    'ip/ibex_qsys/ibex': 'cf442cb77d99880d8e02fd7e8e5477a9899b81d5',
    'ip/ibex_qsys/riscv-dbg': '1f38f6a6163cca08953f26711fb547b1961a7439',
}

N3R_COMMIT = '19c83e571331af65e9903c03a476783fb1bb3584'
N3R_BLOBS = {
    '.gitmodules': 'a6d9c8431da44dadc16156c27c1bf33fd4b083d2',
    'NeoOSSC_Windows11.pyw': '2d67b5d147171af651c26e47cd3a90eb8de6f4b0',
    'ip/sc_config/inc/sc_config_regs.h': '08837088e3c01f0ced30f2e4c4663094b9ec0d49',
    'ip/sc_config/sc_config_hw.tcl': '0b69a6583340c0d5cb72272a3f1187f82c77e35c',
    'ip/sc_config/sc_config_top.sv': 'b69c3913a18de52ab34ccf23204aae05ac66cfea',
    'ossc.qpf': '5dfcec857ad2d4368cc63662c81e8933b8a627ec',
    'ossc.qsf': '99d6199428cf25d76e3c1f5fb793c6ccbf8b6845',
    'ossc.sdc': '7f7ef32c38e178f89f343d623140e6c8c3d13c03',
    'rtl/neogeo_pixel.v': '3785f8711b465383ea69af519cd278d558dbceb7',
    'rtl/ossc.v': 'e7f88570fa6ad7d70b22c67bd4b27a4ff47721b3',
    'rtl/scanconverter.v': '2b37d236362e6102652cb92267809659dcc19509',
    'rtl/tvp7002_frontend.v': '2c1f1331f7282f3ce56cb42d940c0364b36a8b5b',
    'rtl/videogen.v': '2b525cc3696f093e73023bf6be8cc97e33cfb89f',
    'scripts/qsys.patch': '7f98a01b7e236aac42d1b94d53f2957eb9bbadda',
    'software/sys_controller/Makefile': '9a5d4e2c3fcb9ef76e5cc76722a7c438e6ee8f7f',
    'software/sys_controller/av_controller.c': 'f7b742edaac7fb4a9f268b345714cf7b74045e44',
    'software/sys_controller/inc/av_controller.h': '3cd070d10ecfcb44e51e457dc008b8299bc3ddda',
    'software/sys_controller/inc/firmware.h': 'ee80ca77df17cc11e9c78a857bdc99397f8618f3',
    'software/sys_controller/inc/neogeo_menu.h': 'b7cea9aec0e2c6067a5a56ffaa31a9540fad1ff6',
    'software/sys_controller/inc/neogeo_presets.h': '26b87ebf165c43c16b406561acbac976673f240a',
    'software/sys_controller/inc/neogeo_video.h': '265663b6b1149358a91a0ff379d396278b2bbbd8',
    'software/sys_controller/src/avconfig.c': 'b4343414887d7502b4689ccee7b4b2d037a0a5f0',
    'software/sys_controller/src/menu.c': '04fb774a45eaaf43860c198694c7135fe02c42f2',
    'software/sys_controller/src/neogeo_presets.c': '612e3bd8fb47a295857d5f442b5366c4ae112ccb',
    'software/sys_controller/src/neogeo_video.c': '544e155826ef064bc5b24cd0b542b0423c90dbac',
    'software/sys_controller_bsp/Makefile': 'f848e4bc57002e94650450e916ae6a3320fd50ac',
    'sys.qsys': '63252c7e001e2a0a20a5811564aaa0a3fc5e120d',
    'tools/build_custom_firmware.py': 'cba300cda6b263b0b7fe6889946a440907b5d43d',
    'tools/check_update_image.py': 'f95b0d8e48ce535b367a8c26bdc13e2f72fe0fc6',
    'tools/create_fw_img.c': '9caaecd14dfa6f2a1f5f5f1dea709373e64ab8d0',
    'tools/gamma_rom_study.py': '4a3ad9c6e7c160c5dd14ec39a4e230dfd36536e8',
    'tools/quartus_resources.py': 'e9ef51f925318bb24be531b8343b83f1ad6b3b58',
}
P2_BLOBS = {
    'tests/optimization/gamma/gamma.hex': 'ec122f61fbfd84b4f9078f2bf7726cf66b9220cb',
    'tests/optimization/gamma/neogeo_gamma_lut.v': '7df2e07fefba88c80128791968c79f8ff6c293cb',
    'tests/optimization/gamma/neogeo_pixel_rom_candidate.v': '53733fa885570c3428de9e79639a5efdc9753c9e',
}
def supported_suffix(suffix):
    return isinstance(suffix,str) and bool(re.fullmatch(r'n[A-Za-z0-9_-]{1,6}',suffix)) and suffix not in ('n1','n3') and not suffix.endswith('j')

def target_suffix(target):
    if target == GITHUB_TARGET: return None  # resolved from authenticated main each run
    if target == NG03_TARGET: return 'ng03'
    raise ValueError('Cible de compilation inconnue.')

def github_repository(value):
    match = re.fullmatch(
        r'(?:https://github\.com/)?([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9_.-]+)/?',
        value.strip(),
    )
    if not match:
        raise ValueError('Indiquez un dépôt GitHub, par exemple nic034/neoossc.')
    owner, name = match.groups()
    name = name.removesuffix('.git')
    if not name or name in ('.', '..') or name.startswith('-'):
        raise ValueError('Nom de dépôt GitHub invalide.')
    return f'https://github.com/{owner}/{name}.git'


def startup_settings(root, saved):
    # Legacy private-source paths are ignored; never delete user files.
    saved = saved if isinstance(saved, dict) else {}
    defaults = {'github_url': REPO, 'repo': str(root/'neoossc'), 'jobs': str(min(8, os.cpu_count() or 1))}
    return {**{key:saved.get(key,default) for key,default in defaults.items()},
            'target':GITHUB_TARGET}


def effective_config(config, mode):
    result = dict(config)
    suffix = target_suffix(result['target'])
    if mode == 'gamma-study' and suffix is not None:
        raise ValueError('Étude P2 réservée au dernier firmware custom de main.')
    if 'github_url' in result:
        result['github_url'] = github_repository(result['github_url'])
    result.pop('source', None)
    result.pop('patch', None)
    return result


def git_blob_id(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode('ascii')+b'\0'+data).hexdigest()

def check_source_header(header, suffix):
    versions = [re.findall(rf'(?m)^\s*#\s*define\s+FW_VER_{key}\s+(\d+)\b',header) for key in ('MAJOR','MINOR')]
    suffixes = re.findall(r'(?m)^\s*#\s*define\s+FW_SUFFIX\s+"([^"\n]+)"',header)
    if versions != [['1'],['22']] or suffix not in suffixes:
        raise Blocked(f'Version source incorrecte : {suffixes}. Attendu 1.22{suffix}. Aucun renommage.')
    return suffixes

def latest_suffix(header):
    versions = [re.findall(rf'(?m)^\s*#\s*define\s+FW_VER_{key}\s+(\d+)\b',header) for key in ('MAJOR','MINOR')]
    declared = re.findall(r'(?m)^\s*#\s*define\s+FW_SUFFIX\s+"([^"\n]+)"',header)
    english = [x for x in declared if not x.endswith('j')]
    if (versions != [['1'],['22']] or len(english)!=1 or not supported_suffix(english[0])
            or english[0]=='ng03' or any(x not in (english[0],english[0]+'j') for x in declared)):
        raise Blocked(f'Firmware main non compatible avec ce banc : {versions}, {declared}. Aucune substitution par ng03.')
    return english[0]

def parse_main_ref(output):
    refs = re.findall(r'(?m)^([0-9a-f]{40})[\t ]+refs/heads/main\s*$',output)
    if len(refs)!=1 or refs[0]=='0'*40:
        raise Blocked('Référence main GitHub absente ou ambiguë.')
    return refs[0]

def validate_submodules(output, expected=None):
    found = {}
    for line in output.splitlines():
        if not line: continue
        m = re.fullmatch(r' ([0-9a-f]{40}) ([^ ]+)(?: .*)?',line)
        if not m or m[2] in found:
            raise Blocked('Sous-modules non initialisés, modifiés ou incohérents.')
        found[m[2]] = m[1]
    if expected is not None and any(found.get(k)!=v for k,v in expected.items()):
        raise Blocked('Révisions de sous-modules différentes de la référence GitHub.')
    if not found:
        raise Blocked('Aucun sous-module initialisé.')
    return found

PUBLIC_SUBMODULE_BASE = 'https://github.com/marqs85/'
ALTERA = 'https://www.altera.com/downloads/fpga-development-tools/quartus-prime-lite-edition-design-software-version-24-1-linux'
LICENSE = 'https://www.altera.com/downloads/fpga-development-tools/terms-and-conditions'
MEDIA = {
    'qinst-lite-linux-24.1std-1077.run': '03b7abe3990ce26a70bd953253e7c8a6923126cc',
    'QuartusLiteSetup-24.1std.0.1077-linux.run': '62a899e695d4ea478bc51850867cf6222d9589cf',
    'cyclone-24.1std.0.1077.qdz': '176c1f54c7da0623555a02864d3eb144fe6c00d3',
}
BOOTSTRAP = next(iter(MEDIA))
OFFLINE = tuple(MEDIA)[1:]
FOLDERS = ('downloads', 'neoossc', 'wsl', 'reports', 'logs', 'candidates', 'tools')
PACKAGES = ('build-essential','git','patch','python3','python3-tk','python3-venv','python3-pip',
            'ca-certificates','gcc-riscv64-unknown-elf','binutils-riscv64-unknown-elf',
            'picolibc-riscv64-unknown-elf','libx11-6','libxext6','libxrender1','libxtst6',
            'libxi6','libxft2','libfontconfig1','libglib2.0-0t64','libncurses6','libtinfo6','zlib1g')

class Blocked(RuntimeError): pass
class Cancelled(Blocked): pass

def dirs(root):
    for name in FOLDERS:
        (root / name).mkdir(parents=True, exist_ok=True)

def digest(path, algo='sha1'):
    with path.open('rb') as f:
        return hashlib.file_digest(f, algo).hexdigest()

def decode(data):
    if data.startswith((b'\xff\xfe', b'\xfe\xff')): return data.decode('utf-16', 'replace')
    if b'\0' in data: return data.decode('utf-16-le', 'replace')
    return data.decode('utf-8', 'replace')

def valid_media(path, name):
    return path.is_file() and digest(path) == MEDIA[name]

def pick_media(root, home=None, log=lambda s: None):
    """Copy verified files only, prefer already cached downloads; never execute bad hashes."""
    home = home or Path.home()
    result = set()
    for name in MEDIA:
        dst = root / 'downloads' / name
        for src in (dst, root / name, home / 'Downloads' / name):
            if not src.is_file(): continue
            if not valid_media(src, name):
                log(f'Empreinte non conforme : {src} (ignoré)')
                continue
            if src != dst:
                temp = dst.with_suffix(dst.suffix + '.part')
                shutil.copyfile(src, temp)
                if not valid_media(temp, name):
                    temp.unlink(missing_ok=True)
                    raise Blocked('Le fichier a changé pendant la copie.')
                temp.replace(dst)
            result.add(name); break
    return result

def atomic_json(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    temp.replace(path)

def candidate_ok(report, suffix='n3r'):
    if not supported_suffix(suffix) or not isinstance(report, dict): return False
    slack = report.get('worst_slack_ns', {})
    return (report.get('status') == 'candidate' and report.get('firmware') == '1.22'+suffix
            and not report.get('experiment') and not report.get('image_generation_disabled')
            and report.get('device') == 'EP4CE15E22C8' and report.get('emulated_boot') == 'passed'
            and report.get('flash_release_allowed') is False and report.get('hardware_qualified') is False
            and isinstance(slack, dict) and {'setup','hold'} <= slack.keys()
            and all(isinstance(x,(int,float)) and not isinstance(x,bool) and 0 <= x < float('inf') for x in slack.values()))

def candidate_name_ok(name, suffix):
    if not isinstance(name, str) or not supported_suffix(suffix):
        return False
    # Keep exports from the pinned older firmware working.
    dated = re.escape(f'_NeoOSSC_1.22-{suffix}_PCB18_candidat.bin')
    return (name == f'NeoOSSC_1.22{suffix}_PCB18_candidat.bin' or
            re.fullmatch(r'[0-9]{8}-[0-9]{6}Z' + dated, name) is not None)

def study_ok(report, suffix='n3r'):
    if suffix != 'n3r' or not isinstance(report, dict): return False
    slack = report.get('worst_slack_ns', {})
    return (report.get('status') == 'study_complete' and report.get('firmware') == '1.22'+suffix
            and report.get('experiment') == 'gamma-rom-study' and report.get('image_generation_disabled') is True
            and not report.get('image') and report.get('device') == 'EP4CE15E22C8'
            and report.get('hardware_qualified') is False and report.get('flash_release_allowed') is False
            and isinstance(slack, dict) and {'setup','hold'} <= slack.keys()
            and all(isinstance(x,(int,float)) and not isinstance(x,bool) and 0 <= x < float('inf') for x in slack.values()))

class Bench:
    def __init__(self, root, emit, cancel, config):
        self.root, self.emit, self.cancel, self.config = root, emit, cancel, config
        dirs(root)
        self.run_id = time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6]
        self.logfile = root / 'logs' / (self.run_id+'.log')
        self.report = root / 'reports' / self.run_id
        self.report.mkdir()
        self.work = LINUX + '/runs/' + self.run_id
        self.in_wsl = False
        self.suffix = target_suffix(config.get('target',GITHUB_TARGET))
        self.latest = self.suffix is None
        self.resolved_commit = None
        self.state = {'run':self.run_id,'bench_version':VERSION,'status':'running','hardware_qualified':False,'flash_release_allowed':False,'stages':{},'target_firmware':None if self.latest else '1.22'+self.suffix, 'source_policy':'latest_main' if self.latest else 'pinned_ng03'}
        self.state['github_url'] = self.remote_url
        self.save()
    @property
    def remote_url(self):
        if self.latest and 'github_url' in self.config:
            return github_repository(self.config['github_url'])
        return REPO
    def save(self): atomic_json(self.report/'host.json',self.state)
    def log(self, s):
        s = str(s).rstrip('\n\r')
        with self.logfile.open('a',encoding='utf-8') as f: f.write(s+'\n')
        self.emit('log',s)
    def stage(self, n, s):
        self.check_cancel(); self.state['stage']=s; self.state['stages'][str(n)]=s; self.save(); self.emit('stage',(n,s)); self.log('=== '+s+' ===')
    def check_cancel(self):
        if self.cancel.is_set(): raise Cancelled('Interruption demandée.')
    def cmd(self, argv, *, check=True, capture=False, wsl=False, cwd=None):
        self.check_cancel()
        argv = list(map(str,argv)); self.log('> '+subprocess.list2cmdline(argv))
        # A reader thread prevents a quiet child process from blocking cancellation.
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             cwd=cwd, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        q = queue.Queue()
        def read():
            try:
                for line in iter(p.stdout.readline,b''): q.put(line)
            finally: q.put(None)
        threading.Thread(target=read,daemon=True).start()
        chunks=[]; eof=False
        try:
            while not eof or p.poll() is None:
                if self.cancel.is_set():
                    if wsl:
                        subprocess.run(['wsl.exe','--terminate',DISTRO],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                       timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    p.kill(); raise Cancelled('Processus interrompu.')
                try: b=q.get(timeout=.15)
                except queue.Empty: continue
                if b is None: eof=True; continue
                if capture: chunks.append(b)
                else:
                    line=decode(b).strip('\x00\r\n'); self.log(line)
                    m=re.match(r'^\[\s*(\d+)%\]',line)
                    if m: self.emit('build_progress',int(m.group(1)))
            rc=p.wait()
        finally:
            if p.poll() is None: p.kill(); p.wait()
            p.stdout.close()
        out=decode(b''.join(chunks)).rstrip('\r\n') if capture else ''
        if out: self.log(out)
        if check and rc: raise Blocked(f'Commande en échec ({rc}) : {argv[0]} — voir journal.')
        return rc,out
    def wsl(self,*args,root=False,**kw):
        return self.cmd(['wsl.exe','-d',DISTRO,'-u','root' if root else 'neoossc','--exec',*args],wsl=True,**kw)
    def linux_path(self,p):
        return self.wsl('wslpath','-a','-u',str(p),root=True,capture=True)[1].strip()
    def exists(self,p,flag='-e',root=False):
        return self.wsl('test',flag,p,root=root,check=False)[0]==0
    def install_wsl(self):
        if sys.platform != 'win32': raise Blocked('Banc prévu pour Windows 11 x64.')
        if not shutil.which('wsl.exe'): raise Blocked('WSL absent. Activez le composant Windows WSL puis relancez.')
        rc,names=self.cmd(['wsl.exe','--list','--quiet'],capture=True,check=False)
        if DISTRO.casefold() not in {x.strip().casefold() for x in names.splitlines()}:
            if shutil.disk_usage(self.root).free < 50*1024**3:
                raise Blocked('Prévoir 50 Gio libres pour une première installation.')
            # Elevation is explicit and only required when Windows enables WSL itself.
            rc,_=self.cmd(['wsl.exe','--install','--distribution','Debian','--name',DISTRO,
                           '--location',self.root/'wsl','--no-launch','--web-download'],check=False)
            if rc: raise Blocked('Installation WSL impossible. Utilisez « Installer WSL (admin) », redémarrez si demandé, puis relancez.')
        _,listing=self.cmd(['wsl.exe','--list','--verbose'],capture=True)
        if not re.search(r'(?im)^\s*\*?\s*'+re.escape(DISTRO)+r'\s+.*\s+2\s*$',listing):
            raise Blocked('La distribution dédiée doit fonctionner en WSL2. Vérifiez le journal.')
        # Do not modify a pre-existing distro unless its name and VHD location match this bench.
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Lxss') as key:
                locations=[]
                for i in range(winreg.QueryInfoKey(key)[0]):
                    with winreg.OpenKey(key,winreg.EnumKey(key,i)) as sub:
                        try:
                            if winreg.QueryValueEx(sub,'DistributionName')[0].casefold()==DISTRO.casefold():
                                locations.append(Path(winreg.QueryValueEx(sub,'BasePath')[0]).resolve())
                        except OSError: continue
            expected=(self.root/'wsl').resolve()
            if len(locations)!=1 or not locations[0].is_relative_to(expected) or not any(expected.rglob('*.vhdx')):
                raise Blocked('Distribution WSL non située dans le dossier local : aucun changement effectué.')
        except OSError as e:
            raise Blocked('Impossible de confirmer l’emplacement du VHDX : '+str(e)) from e
        self.in_wsl=True
        _,info=self.wsl('sh','-c','cat /etc/os-release; uname -m',root=True,capture=True)
        if not re.search(r'(?m)^ID=debian$',info) or not re.search(r'(?m)^VERSION_ID="?13"?$',info) or 'x86_64' not in info:
            raise Blocked('Debian 13 x86-64 requis ; aucune mise à niveau du système imposée.')
        self.wsl('sh','-c','id neoossc >/dev/null 2>&1 || useradd -m -s /bin/bash neoossc',root=True)
        self.wsl('mkdir','-p',LINUX,LINUX+'/tools',LINUX+'/runs',LINUX+'/cache',LINUX+'/sources',root=True)
        self.wsl('chown','neoossc:neoossc',LINUX,LINUX+'/tools',LINUX+'/runs',LINUX+'/cache',LINUX+'/sources',root=True)
        self.wsl('mkdir','-p',self.work)
    def packages(self):
        marker=LINUX+'/tools/debian-packages-v1'
        if not self.exists(marker):
            self.wsl('apt-get','update',root=True)
            self.wsl('env','DEBIAN_FRONTEND=noninteractive','apt-get','install','-y',*PACKAGES,root=True)
            self.wsl('touch',marker)
        else: self.log('Paquets déjà installés ; précontrôle réel plus loin.')
    def install_quartus(self):
        exe=QUARTUS+'/quartus/bin/quartus_sh'
        if self.exists(exe,'-x'):
            self.wsl(exe,'--version'); return
        if not self.config['eula']: raise Blocked('Lisez et acceptez la licence Altera avant installation.')
        media=pick_media(self.root,log=self.log)
        if not set(OFFLINE)<=media and BOOTSTRAP not in media:
            self.emit('altera',ALTERA)
            self.log('En attente du fichier officiel (délai maximal 30 min, arrêt possible).')
            deadline=time.monotonic()+1800; signature=None
            while time.monotonic()<deadline:
                self.check_cancel()
                paths=[d/name for d in (self.root/'downloads',self.root,Path.home()/'Downloads') for name in MEDIA]
                seen=[]
                for p in paths:
                    try: stat=p.stat(); seen.append((str(p),stat.st_size,stat.st_mtime_ns))
                    except OSError: pass
                if seen!=signature:
                    signature=seen
                    media=pick_media(self.root,log=self.log)
                    if set(OFFLINE)<=media or BOOTSTRAP in media: break
                self.cancel.wait(3)
            else: raise Blocked('Installateur officiel non reçu. Déposez-le dans downloads puis relancez.')
        download=self.linux_path(self.root/'downloads')
        # Install from verified offline packages when available; else use official downloader.
        if set(OFFLINE)<=media:
            self.wsl('mkdir','-p',self.work+'/media')
            for name in OFFLINE: self.wsl('cp','--',download+'/'+name,self.work+'/media/'+name)
            self.wsl('chmod','u+x',self.work+'/media/'+OFFLINE[0])
            self.wsl(self.work+'/media/'+OFFLINE[0],'--mode','unattended','--unattendedmodeui','none','--installdir',QUARTUS,'--accept_eula','1')
        else:
            local=self.work+'/'+BOOTSTRAP
            self.wsl('cp','--',download+'/'+BOOTSTRAP,local)
            self.wsl('chmod','u+x',local)
            self.wsl(local,'--target',self.work+'/qinst','--noexec')
            qinst=self.work+'/qinst/qinst.sh'
            self.wsl('test','-f',qinst)
            self.wsl('bash',qinst,'--cli','--download-dir',download,'--install-dir',QUARTUS,'--components','quartus,cyclone','--accept-eula')
        self.wsl(exe,'--version')
    def windows_git(self):
        def locate():
            exe=shutil.which('git.exe') or shutil.which('git')
            if exe: return exe
            for base in (os.environ.get('ProgramFiles'),os.environ.get('LOCALAPPDATA')):
                if not base: continue
                for rel in ('Git/cmd/git.exe','Programs/Git/cmd/git.exe'):
                    path=Path(base)/rel
                    if path.is_file(): return str(path)
        git=locate()
        if git: return git
        winget=shutil.which('winget.exe')
        if winget:
            self.log('Installation de Git for Windows (gestionnaire d’identifiants GitHub).')
            self.cmd([winget,'install','--id','Git.Git','--exact','--source','winget','--silent',
                      '--accept-package-agreements','--accept-source-agreements'],check=False)
            git=locate()
        return git
    @property
    def github_suffix(self):
        return self.suffix
    @property
    def github_commit(self):
        if not self.latest: return GITHUB_COMMIT
        if not self.resolved_commit: raise Blocked('Le commit distant main doit être résolu avant import.')
        return self.resolved_commit
    def resolve_latest(self):
        self.log('Vérification en ligne de main sur '+self.remote_url+'.')
        git=self.windows_git()
        if git:
            _,out=self.cmd([git,'ls-remote','--exit-code','--refs',self.remote_url,'refs/heads/main'],capture=True)
        else:
            _,out=self.wsl('env','GIT_TERMINAL_PROMPT=0','git','ls-remote','--exit-code','--refs',self.remote_url,'refs/heads/main',capture=True)
        self.resolved_commit=parse_main_ref(out)
        self.state.update(remote_main_commit=self.resolved_commit, remote_verified=True)
        self.save()
        self.log('Dernier commit main distant : '+self.resolved_commit)
    def verify_github_source(self, folder):
        _,commit=self.wsl('git','-C',folder,'rev-parse','HEAD',capture=True)
        if commit.strip()!=self.github_commit: raise Blocked('Commit GitHub différent du commit vérifié.')
        _,dirty=self.wsl('git','-C',folder,'status','--porcelain','--untracked-files=all','--ignore-submodules=none',capture=True)
        if dirty.strip(): raise Blocked('Cache GitHub modifié : conserver les changements et sélectionner un autre dossier de banc.')
        _,sub=self.wsl('git','-C',folder,'submodule','status','--recursive',capture=True)
        submodules=validate_submodules(sub,None if self.latest else GITHUB_SUBMODULES)
        if not set(GITHUB_SUBMODULES)<=submodules.keys(): raise Blocked('Sous-modules nécessaires manquants.')
        _,header=self.wsl('cat',folder+'/software/sys_controller/inc/firmware.h',capture=True)
        suffix=latest_suffix(header) if self.latest else self.github_suffix
        check_source_header(header,suffix)
        blobs={}
        required = N3R_BLOBS if self.latest else GITHUB_BLOBS
        if self.latest and suffix == 'n3r':
            required = required | P2_BLOBS
        for path in required:
            if self.latest:
                _,expected=self.wsl('git','-C',folder,'rev-parse','--verify','HEAD:'+path,capture=True)
                expected=expected.strip()
                if not re.fullmatch(r'[0-9a-f]{40}',expected): raise Blocked('Blob Git invalide : '+path)
            else: expected=GITHUB_BLOBS[path]
            _,actual=self.wsl('git','-C',folder,'hash-object','--no-filters','--',path,capture=True)
            if actual.strip()!=expected: raise Blocked('Fichier GitHub différent : '+path)
            blobs[path]=expected
        self.suffix=suffix
        self.state.update(bench_commit=self.github_commit,source_commit=self.github_commit,
                          target_firmware='1.22'+suffix,reconstructed_firmware=suffix=='n3r',
                          github_blobs=blobs,github_submodules=submodules)
        self.save()
        self.log('Firmware détecté dans les sources : 1.22'+suffix)
        self.emit('firmware','1.22'+suffix+' — '+self.github_commit[:12])
    def transfer_windows_repo(self, git, repo, temporary):
        # Windows owns the source checkout. Transfer only objects through a bundle;
        # never run Linux upload-pack against a Windows-owned .git directory.
        rc,_=self.cmd([git,'-C',repo,'cat-file','-e',self.github_commit+'^{commit}'],check=False)
        if rc:
            self.cmd([git,'-C',repo,'fetch','--no-tags',self.remote_url,self.github_commit])
        rc,_=self.cmd([git,'-C',repo,'merge-base','--is-ancestor',self.github_commit,'HEAD'],check=False)
        ref='HEAD'
        if rc:
            # A pinned commit can exist only in FETCH_HEAD, or on another branch.
            # Export it via FETCH_HEAD without changing branches or creating refs.
            self.cmd([git,'-C',repo,'fetch','--no-tags',self.remote_url,self.github_commit])
            ref='FETCH_HEAD'
        bundle=self.root/'downloads'/('neoossc-transfer-'+self.run_id+'.bundle')
        self.log('Transfert Git Windows → WSL par bundle ; aucun réglage safe.directory modifié.')
        try:
            self.cmd([git,'-C',repo,'bundle','create',bundle,ref])
            if not bundle.is_file() or bundle.stat().st_size==0:
                raise Blocked('Archive Git Bundle absente ou vide.')
            self.wsl('git','init','--',temporary)
            self.wsl('git','-C',temporary,'bundle','unbundle',self.linux_path(bundle))
            self.wsl('git','-C',temporary,'cat-file','-e',self.github_commit+'^{commit}')
            self.wsl('git','-C',temporary,'remote','add','origin',self.remote_url)
        finally:
            bundle.unlink(missing_ok=True)
    def update_submodules(self, folder):
        # Git -c options propagate to recursive submodule Git processes. Limit the
        # rewrite to the public upstream owner; keep every tracked URL unchanged.
        self.log('Sous-modules publics marqs85 : HTTPS, sans demande SSH ni modification globale de Git.')
        self.wsl('env','GIT_TERMINAL_PROMPT=0',
                 'GIT_SSH_COMMAND=ssh -o BatchMode=yes -o ConnectTimeout=15',
                 'git','-C',folder,
                 '-c',f'url.{PUBLIC_SUBMODULE_BASE}.insteadOf=git@github.com:marqs85/',
                 '-c',f'url.{PUBLIC_SUBMODULE_BASE}.insteadOf=ssh://git@github.com/marqs85/',
                 '-c','http.lowSpeedLimit=1','-c','http.lowSpeedTime=90',
                 'submodule','update','--init','--recursive','--progress')
    def import_github(self):
        if self.latest: self.resolve_latest()
        cache=LINUX+'/sources/'+self.github_commit
        if self.exists(cache):
            self.verify_github_source(cache)
            self.log('Source GitHub vérifiée déjà en cache : '+self.github_commit)
            return cache
        repo=Path(self.config['repo']).expanduser().resolve()
        temporary=self.work+'/github-checkout'
        if (repo/'.git').exists() or (repo/'HEAD').is_file():
            git=self.windows_git()
            if not git:
                raise Blocked('Git for Windows est requis pour exporter ce dépôt local vers WSL.')
            self.transfer_windows_repo(git,repo,temporary)
        elif not repo.exists() or (repo.is_dir() and not any(repo.iterdir())):
            git=self.windows_git()
            if git:
                self.log('Connexion GitHub privée via Git for Windows ; authentification si nécessaire.')
                try:
                    self.cmd([git,'clone','--no-checkout','--branch','main','--',self.remote_url,repo])
                except Blocked as e:
                    raise Blocked('Clonage privé impossible. Vérifiez l’accès au dépôt choisi dans Git Credential Manager et le journal.') from e
                self.transfer_windows_repo(git,repo,temporary)
            else:
                # Works with credentials already configured in the dedicated Linux environment.
                self.wsl('env','GIT_TERMINAL_PROMPT=0','git','clone','--no-checkout','--',self.remote_url,temporary)
                self.wsl('git','-C',temporary,'fetch','--no-tags',self.remote_url,self.github_commit)
        else: raise Blocked('Le dossier neoossc contient des fichiers mais pas de dépôt Git. Choisir un dossier vide ou un vrai checkout.')
        self.wsl('git','-C',temporary,'-c','core.autocrlf=false','checkout','--detach',self.github_commit)
        self.update_submodules(temporary)
        self.verify_github_source(temporary)
        self.wsl('mv','--',temporary,cache)
        return cache
    def sources(self):
        if self.config.get('patch'):
            raise Blocked('Les sources GitHub sont vérifiées. Les patches privés ne sont plus acceptés.')
        self.repo=self.import_github()
        self.src=self.repo
        self.log(f'Sources de compilation : GitHub 1.22{self.suffix} ({self.github_commit}).')
    def preflight(self):
        p=self.root/'tools/preflight_firmware.py'
        p.write_text(PREFLIGHT,encoding='utf-8')
        target=self.work+'/preflight_firmware.py'
        self.wsl('cp',self.linux_path(p),target)
        self.wsl('python3',target,'--sources',self.src,'--quartus-root',QUARTUS,'--suffix',self.suffix,'--json',self.work+'/preflight.json')
    def collect(self):
        # Always copy reports, including failed TimeQuest, but not multi-GB source/build copies.
        # A WSL cancellation terminates the distro; leave all Linux data in VHDX in that case.
        if not self.in_wsl or self.cancel.is_set(): return
        dest=self.linux_path(self.report)
        self.wsl('bash','-c',COLLECT,'collect',self.work,dest)
    def execute(self,mode):
        study = mode == 'gamma-study'
        try:
            if study:
                if not self.latest: raise Blocked('Étude gamma P2 réservée à main.')
                self.state['experiment']='gamma-rom-study'
                self.state['image_generation_disabled']=True
            self.stage(1,'WSL2 : environnement persistant'); self.install_wsl()
            self.stage(2,'Dépendances Debian et RISC-V'); self.packages()
            if mode!='setup':
                self.stage(3,'Récupération et vérification des sources exactes')
                if mode=='import':
                    self.import_github()
                    self.state.update(status='sources_imported',imported_firmware='1.22'+self.github_suffix); return
                self.sources()
            self.stage(4,'Quartus 24.1 / Cyclone IV'); self.install_quartus()
            if mode=='setup': self.state['status']='tools_installed'; return
            self.stage(5,'Précontrôle CPU / FPGA / Picolibc'); self.preflight()
            if mode=='check': self.state['status']='preflight_passed'; return
            if study and self.suffix != 'n3r':
                raise Blocked('Étude gamma P2 réservée au firmware 1.22n3r.')
            self.stage(6,'Étude gamma P2 : CPU / FPGA / TimeQuest, sans BIN' if study else 'Compilation réelle et validation émulateur')
            options = ['--gamma-rom-study'] if study else ['--verify-boot','--emulator-cache',LINUX+'/cache']
            self.wsl('python3',self.repo+'/tools/build_custom_firmware.py','--sources',self.src,'--quartus-root',QUARTUS,
                     '--suffix',self.suffix,'--output',self.work+'/builds','--jobs',str(self.config['jobs']),*options)
            self.stage(7,'Export des rapports P2' if study else 'Export et vérification du candidat'); self.collect()
            reports=list(self.report.glob('build-*/build.json'))
            if len(reports)!=1: raise Blocked('Rapport build.json absent ou ambigu.')
            report=json.loads(reports[0].read_text(encoding='utf-8'))
            if study:
                if not study_ok(report,self.suffix) or list(reports[0].parent.glob('*.bin')):
                    raise Blocked('Rapport étude P2 insuffisant ou présence inattendue de BIN.')
                self.state.update(status='study_complete',worst_slack_ns=report['worst_slack_ns'],
                                  quartus_resources=report.get('quartus_resources',{}),study_report=str(reports[0]))
                return
            if not candidate_ok(report,self.suffix): raise Blocked('Contrôles du candidat insuffisants.')
            name=report.get('image','')
            if not candidate_name_ok(name,self.suffix): raise Blocked('Nom candidat inattendu.')
            candidate=reports[0].parent/name
            if not candidate.is_file() or digest(candidate,'sha256')!=report.get('sd',{}).get('sha256'):
                raise Blocked('Candidat absent ou empreinte différente.')
            dest=self.root/'candidates'/self.run_id
            dest.mkdir(); shutil.copyfile(candidate,dest/name); shutil.copyfile(reports[0],dest/'build.json')
            self.state.update(status='candidate',candidate=str(dest/name),worst_slack_ns=report['worst_slack_ns'],quartus_resources=report.get('quartus_resources',{}))
        except (Exception,KeyboardInterrupt) as e:
            self.state.update(status='cancelled' if isinstance(e,Cancelled) else 'blocked',error=str(e)); self.log('ARRÊT : '+str(e))
        finally:
            try: self.collect()
            except Exception as e: self.log('Export des rapports incomplet : '+str(e))
            self.save(); self.emit('done',self.state)

COLLECT = r'''set -eu
src=$1; dst=$2
# DrvFS can reject chmod/utime even with cp --no-preserve. Open and write
# bytes only; do not copy Unix permissions, timestamps or ownership.
copy_bytes() { cat -- "$1" > "$2"; }
copy_logs() {
  local source=$1 dest=$2 f
  mkdir -p -- "$dest"
  for f in "$source"/* "$source"/.[!.]* "$source"/..?*; do
    if [ -L "$f" ]; then
      echo "Unexpected symlink in reports: $f" >&2; return 1
    elif [ -d "$f" ]; then
      copy_logs "$f" "$dest/${f##*/}"
    elif [ -f "$f" ]; then
      copy_bytes "$f" "$dest/${f##*/}"
    fi
  done
}
if [ -f "$src/preflight.json" ]; then copy_bytes "$src/preflight.json" "$dst/preflight.json"; fi
for b in "$src"/builds/build-*; do
  [ -d "$b" ] || continue
  d="$dst/${b##*/}"; mkdir -p -- "$d/timing"
  if [ -f "$b/build.json" ]; then copy_bytes "$b/build.json" "$d/build.json"; fi
  if [ -d "$b/logs" ]; then copy_logs "$b/logs" "$d/logs"; fi
  for f in "$b"/sources/output_files/*.rpt "$b"/sources/output_files/*.summary "$b"/sources/output_files/*.smsg; do
    if [ -f "$f" ]; then copy_bytes "$f" "$d/timing/${f##*/}"; fi
  done
  for f in "$b"/*_candidat.bin; do
    if [ -f "$f" ]; then copy_bytes "$f" "$d/${f##*/}"; fi
  done
done
exit 0
'''

PREFLIGHT = '#!/usr/bin/env python3\n# SPDX-License-Identifier: GPL-3.0-or-later\n"""Read-only preflight for the NeoOSSC 1.22 custom build (Linux/WSL2)."""\nimport argparse\nimport json\nimport os\nimport platform\nimport re\nimport shutil\nimport subprocess\nimport tempfile\nfrom pathlib import Path\n\n\ndef preflight(source, quartus_root, picolibc, suffix=\'n3r\'):\n    checks = []\n    def add(name, ok, detail):\n        checks.append(dict(check=name, passed=bool(ok), detail=str(detail)))\n    def locate(name, path=None):\n        found = shutil.which(str(path) if path else name)\n        add(name, found, found or f\'Missing: {path or name}\')\n        return found\n    def execute(name, command, cwd=None):\n        try:\n            r = subprocess.run(command, cwd=cwd, capture_output=True, text=True,\n                               errors=\'replace\', timeout=60, env=dict(os.environ, LC_ALL=\'C\'))\n            return r.returncode, (r.stdout + r.stderr).strip()\n        except (OSError, subprocess.TimeoutExpired) as e:\n            return 1, str(e)\n    add(\'platform\', platform.system() == \'Linux\' and platform.machine() in (\'x86_64\',\'AMD64\'), platform.platform())\n    for rel in (\'ossc.qpf\',\'ossc.qsf\',\'sys.qsys\',\'scripts/qsys.patch\',\n                \'software/sys_controller/inc/firmware.h\',\'software/sys_controller/Makefile\',\n                \'software/sys_controller_bsp/Makefile\',\'tools/create_fw_img.c\',\n                \'ip/ibex_qsys/ibex/rtl/ibex_top.sv\',\'ip/ibex_qsys/riscv-dbg/src/dm_top.sv\'):\n        p = source / rel\n        try:\n            ok = p.is_file() and p.stat().st_size > 0\n        except OSError:\n            ok = False\n        add(\'source:\' + rel, ok, p)\n    def read(rel):\n        try:\n            return (source / rel).read_text(encoding=\'utf-8\',errors=\'replace\')\n        except OSError:\n            return \'\'\n    qsf = read(\'ossc.qsf\')\n    header = read(\'software/sys_controller/inc/firmware.h\')\n    add(\'FPGA target\', re.search(r\'(?m)^\\s*set_global_assignment\\s+-name\\s+DEVICE\\s+"?EP4CE15E22C8"?\\s*$\', qsf), \'EP4CE15E22C8\')\n    versions = [re.findall(rf\'(?m)^\\s*#\\s*define\\s+FW_VER_{key}\\s+(\\d+)\\b\',header) for key in (\'MAJOR\',\'MINOR\')]\n    suffixes = re.findall(r\'(?m)^\\s*#\\s*define\\s+FW_SUFFIX\\s+"([^"\\n]+)"\',header)\n    add(\'firmware version/suffix declaration\', versions == [[\'1\'],[\'22\']] and suffix in suffixes, f\'{versions}; suffixes={suffixes}; expected 1.22{suffix}\')\n    for tool in (\'git\',\'make\',\'gcc\',\'patch\',\'riscv64-unknown-elf-gcc-ar\',\'riscv64-unknown-elf-objcopy\'):\n        locate(tool)\n    quartus = locate(\'quartus_sh\', quartus_root/\'quartus/bin/quartus_sh\' if quartus_root else None)\n    qdir = quartus_root/\'quartus\' if quartus_root else Path(quartus).resolve().parents[1] if quartus else None\n    qsys_path = qdir/\'sopc_builder/bin/qsys-generate\' if qdir else None\n    locate(\'qsys-generate\', qsys_path if quartus_root or (qsys_path and qsys_path.is_file()) else None)\n    if quartus:\n        code, out = execute(\'quartus version\', [quartus,\'--version\'])\n        add(\'Quartus 24.1std.0\', code == 0 and re.search(r\'(?m)^Version\\s+24\\.1std\\.0\\b\',out),out)\n    cc = locate(\'riscv64-unknown-elf-gcc\')\n    specs = picolibc/\'picolibc.specs\'\n    add(\'picolibc specs\', specs.is_file(), specs)\n    add(\'picolibc headers\', (picolibc/\'include\').is_dir(), picolibc/\'include\')\n    if cc:\n        with tempfile.TemporaryDirectory(prefix=\'neoossc-preflight-\') as temp:\n            temp = Path(temp)\n            (temp/\'test.c\').write_text(\'int probe(int x) { return x+1; }\\n\')\n            code,out = execute(\'RV32EMC compile\', [cc,\'-march=rv32emc\',\'-mabi=ilp32e\',\'-ffreestanding\',\'-c\',str(temp/\'test.c\'),\'-o\',str(temp/\'test.o\')])\n            add(\'RV32EMC/ILP32E compile\',code == 0 and (temp/\'test.o\').is_file(),out or \'Compiler probe\')\n            if specs.is_file() and (picolibc/\'include\').is_dir():\n                # A no-startup link probes the library multilib without assuming OSSC\'s linker script.\n                local = temp/\'picolibc.specs\'\n                local.write_text(specs.read_text().replace(\'/usr/lib/picolibc/riscv64-unknown-elf\',str(picolibc.resolve())))\n                (temp/\'libtest.c\').write_text(\'#include <string.h>\\nchar dst[16];\\nvoid probe(const char *s) { memcpy(dst,s,16); }\\n\')\n                code,out = execute(\'Picolibc link\', [cc,\'-march=rv32emc\',\'-mabi=ilp32e\',f\'--specs={local}\',f\'-I{picolibc / "include"}\',\'-fno-builtin\',\'-nostartfiles\',\'-Wl,-e,probe\',str(temp/\'libtest.c\'),\'-o\',str(temp/\'libtest.elf\')])\n                add(\'Picolibc RV32E link\',code == 0 and (temp/\'libtest.elf\').is_file(),out or \'Library link probe\')\n    return {\'status\':\'ready_for_build_attempt\' if all(c[\'passed\'] for c in checks) else \'blocked\',\n            \'hardware_qualified\':False,\'flash_release_allowed\':False,\n            \'limitations\':[\'Source suffix declaration is not proof of custom source identity.\', \'Cyclone IV support and timing are verified only during real FPGA compilation.\'], \'checks\':checks}\n\n\ndef main():\n    p=argparse.ArgumentParser(description=__doc__)\n    p.add_argument(\'--sources\',required=True,type=Path)\n    p.add_argument(\'--quartus-root\',type=Path)\n    p.add_argument(\'--picolibc\',type=Path,default=Path(\'/usr/lib/picolibc/riscv64-unknown-elf\'))\n    p.add_argument(\'--suffix\',default=\'n3r\')\n    p.add_argument(\'--json\',type=Path)\n    a=p.parse_args()\n    if not re.fullmatch(r\'n[A-Za-z0-9_-]{1,6}\',a.suffix) or a.suffix in (\'n1\',\'n3\') or a.suffix.endswith(\'j\'):\n        p.error(\'Unsupported custom firmware suffix\')\n    report=preflight(a.sources.resolve(),a.quartus_root.resolve() if a.quartus_root else None,a.picolibc.resolve(),a.suffix)\n    for c in report[\'checks\']:\n        print(f"{\'OK\' if c[\'passed\'] else \'BLOCKED\'} {c[\'check\']}: {c[\'detail\']}")\n    print(report[\'status\'])\n    if a.json:\n        a.json.write_text(json.dumps(report,indent=2,ensure_ascii=False)+\'\\n\',encoding=\'utf-8\')\n    return 0 if report[\'status\']==\'ready_for_build_attempt\' else 1\n\nif __name__==\'__main__\':\n    raise SystemExit(main())\n'

def gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    dirs(ROOT)
    root=tk.Tk(); root.title('NeoOSSC | Firmware Build Bench'); root.geometry('940x680'); root.minsize(880,600)
    style=ttk.Style(root); style.theme_use('clam')
    style.configure('TFrame',background='#f1f4f8'); style.configure('TLabel',background='#f1f4f8',foreground='#243449',font=('Segoe UI',10))
    style.configure('Header.TLabel',font=('Segoe UI',22,'bold'),foreground='#182d48')
    style.configure('Sub.TLabel',foreground='#52667e'); style.configure('TButton',font=('Segoe UI',10),padding=8)
    style.configure('Primary.TButton',background='#1c5a97',foreground='white'); style.map('Primary.TButton',background=[('active','#164c83'),('disabled','#b0bcc8')])
    style.configure('TLabelframe',background='#f1f4f8'); style.configure('TLabelframe.Label',font=('Segoe UI',10,'bold'),background='#f1f4f8')
    frame=ttk.Frame(root,padding=18); frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='NeoOSSC  /  BUILD BENCH',style='Header.TLabel').pack(anchor='w')
    ttk.Label(frame,text=f'v{VERSION}  |  PCB 1.8  |  EP4CE15E22C8  |  Quartus Lite 24.1  |  Aucun flash automatique',style='Sub.TLabel').pack(anchor='w',pady=(0,12))
    lock=None
    if sys.platform=='win32':
        import msvcrt
        lock=(ROOT/'bench.lock').open('a+b'); lock.seek(0)
        if not lock.read(1): lock.write(b'0'); lock.flush()
        lock.seek(0)
        try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            messagebox.showerror('NeoOSSC','Une autre instance utilise déjà ce banc.'); lock.close(); root.destroy(); return
    cfgpath=ROOT/'bench-settings.json'
    try: saved=json.loads(cfgpath.read_text(encoding='utf-8'))
    except (OSError,ValueError): saved={}
    values={key:tk.StringVar(value=value) for key,value in startup_settings(ROOT,saved).items()}
    source=ttk.Frame(frame)
    source.pack(fill='x')
    source.columnconfigure(1,weight=1)
    ttk.Label(source,text='Dépôt GitHub').grid(row=0,column=0,sticky='w',padx=(0,10))
    url_field=ttk.Entry(source,textvariable=values['github_url'])
    url_field.grid(row=0,column=1,sticky='ew')
    detected=tk.StringVar(value='Branche main')
    ttk.Label(source,textvariable=detected,style='Sub.TLabel').grid(row=1,column=1,sticky='w',pady=(4,0))
    settings=ttk.LabelFrame(frame,text='Options et installation',padding=10)
    settings.columnconfigure(1,weight=1)
    entries=[url_field]
    if values['target'].get() not in (GITHUB_TARGET,NG03_TARGET): values['target'].set(GITHUB_TARGET)
    ttk.Label(settings,text='Firmware à compiler').grid(row=1,column=0,sticky='w',pady=(8,0))
    target_box=ttk.Combobox(settings,textvariable=values['target'],values=(GITHUB_TARGET,NG03_TARGET),state='readonly')
    target_box.grid(row=1,column=1,sticky='ew',pady=(8,0)); entries.append(target_box)
    def target_changed(event=None):
        pinned = values['target'].get()==NG03_TARGET
        url_field.configure(state='disabled' if pinned else 'normal')
        detected.set('Référence ng03' if pinned else 'Branche main')
    target_box.bind('<<ComboboxSelected>>',target_changed)
    for i,(key,label) in enumerate([('repo','Cache Git local')]):
        ttk.Label(settings,text=label).grid(row=i,column=0,sticky='w',padx=(0,10),pady=3)
        ent=ttk.Entry(settings,textvariable=values[key]); ent.grid(row=i,column=1,sticky='ew',pady=3); entries.append(ent)
        def browse(k=key):
            path=filedialog.askdirectory()
            if path: values[k].set(path)
        b=ttk.Button(settings,text='Parcourir',command=browse); b.grid(row=i,column=2,padx=(8,0)); entries.append(b)
    ttk.Label(settings,text='Jobs CPU').grid(row=2,column=0,sticky='w'); jobs=ttk.Spinbox(settings,from_=1,to=64,textvariable=values['jobs'],width=6); jobs.grid(row=2,column=1,sticky='w'); entries.append(jobs)
    eula=tk.BooleanVar(value=False)
    eula_box=ttk.Checkbutton(settings,text='J’ai lu et j’accepte la licence Altera pour l’installation automatique.',variable=eula); eula_box.grid(row=3,column=0,columnspan=2,sticky='w',pady=(8,0)); entries.append(eula_box)
    ttk.Button(settings,text='Licence / téléchargements',command=lambda:webbrowser.open(ALTERA)).grid(row=3,column=2,padx=5)
    status=ttk.LabelFrame(frame,text='Chaîne de compilation',padding=10); status.pack(fill='x',pady=10)
    steps=['WSL2','Dépendances','Sources GitHub','Quartus','Précontrôle','Compilation','Export']
    stage_labels=[]
    for i,name in enumerate(steps):
        status.columnconfigure(i,weight=1)
        l=tk.Label(status,text='○ '+name,background='#e1e7ef',foreground='#52667e',padx=5,pady=8,font=('Segoe UI',9,'bold')); l.grid(row=0,column=i,sticky='ew',padx=2); stage_labels.append(l)
    phase=tk.StringVar(value='Prêt — aucune compilation lancée'); ttk.Label(status,textvariable=phase).grid(row=1,column=0,columnspan=7,sticky='w',pady=(10,3))
    progress=ttk.Progressbar(status,maximum=100,mode='determinate'); progress.grid(row=2,column=0,columnspan=7,sticky='ew')
    bar=ttk.Frame(frame); bar.pack(fill='x',pady=(0,9)); buttons=[]; events=queue.Queue(); cancel=threading.Event(); active=False; current=0; visited=set()
    result_path=None
    def emit(k,v): events.put((k,v))
    def start(mode):
        nonlocal active,current,result_path
        if active:return
        if sys.platform!='win32': messagebox.showerror('NeoOSSC','Ce banc s’exécute sous Windows 11.'); return
        try:
            config={k:v.get().strip() for k,v in values.items()}; config['jobs']=int(config['jobs'])
            if not 1<=config['jobs']<=64: raise ValueError('Jobs : 1 à 64')
            if not config['repo']: raise ValueError('Chemin du dépôt obligatoire')
            effective=effective_config(config,mode); effective['eula']=bool(eula.get())
            config['github_url']=effective['github_url']
            atomic_json(cfgpath,config)
            values['github_url'].set(config['github_url'])
            bench=Bench(ROOT,emit,cancel,effective)
        except (ValueError,OSError) as e: messagebox.showerror('Paramètres',str(e)); return
        cancel.clear(); active=True; current=0; visited.clear(); progress['value']=0
        detected.set('Branche main' if effective['target']==GITHUB_TARGET else 'Référence ng03')
        result_path=None
        result_button.configure(state='disabled')
        for l,name in zip(stage_labels,steps): l.configure(text='○ '+name,background='#e1e7ef',foreground='#52667e')
        for b in buttons+entries: b.configure(state='disabled')
        stop.configure(state='normal'); phase.set('Initialisation…'); log.configure(state='normal'); log.delete('1.0','end'); log.configure(state='disabled')
        threading.Thread(target=bench.execute,args=(mode,),daemon=True).start()
    compile_button=ttk.Button(bar,text='Compiler',command=lambda:start('build'),style='Primary.TButton')
    compile_button.pack(side='left',padx=(0,6))
    buttons.append(compile_button)
    setup_bar=ttk.Frame(settings)
    setup_bar.grid(row=4,column=0,columnspan=3,sticky='w',pady=(8,0))
    for text,mode in [('Importer GitHub','import'),('Installer / préparer','setup'),
                      ('Précontrôler','check'),('Étude gamma P2','gamma-study')]:
        button=ttk.Button(setup_bar,text=text,command=lambda m=mode:start(m))
        button.pack(side='left',padx=(0,4))
        buttons.append(button)
    def abort():
        if active and messagebox.askyesno('Arrêter','Interrompre le banc et sa distribution WSL dédiée ? Les résultats partiels restent dans le VHDX.'): cancel.set(); phase.set('Interruption en cours…'); stop.configure(state='disabled')
    stop=ttk.Button(bar,text='Arrêter',command=abort,state='disabled'); stop.pack(side='left',padx=4)
    def elevate():
        if active:return
        if sys.platform!='win32':return
        if messagebox.askyesno('WSL','Installer/activer WSL dans Windows ? Une autorisation administrateur et un redémarrage peuvent être nécessaires.'):
            rc=ctypes.windll.shell32.ShellExecuteW(None,'runas','wsl.exe','--install --no-distribution',None,1)
            if rc<=32: messagebox.showerror('WSL',f'Impossible de lancer l’installation ({rc})')
            else: phase.set('Installation WSL demandée. Relancez après son achèvement/redémarrage.')
    adm=ttk.Button(setup_bar,text='Installer WSL (admin)',command=elevate)
    adm.pack(side='left')
    buttons.append(adm)
    def open_result():
        if sys.platform=='win32' and result_path:
            try: os.startfile(str(result_path))
            except OSError as error: messagebox.showerror('NeoOSSC',str(error))
    result_button=ttk.Button(bar,text='Ouvrir le résultat',command=open_result,state='disabled')
    result_button.pack(side='left',padx=4)
    def show_options(show):
        if show:
            settings.pack(fill='x',pady=(0,8),before=notebook)
        else:
            settings.pack_forget()
        options_button.configure(text='Masquer les options' if show else 'Options')
    options_button=ttk.Button(bar,text='Options',command=lambda:show_options(not settings.winfo_manager()))
    options_button.pack(side='right')
    notebook=ttk.Notebook(frame); notebook.pack(fill='both',expand=True)
    tab=ttk.Frame(notebook); notebook.add(tab,text='Journal en direct'); tab.columnconfigure(0,weight=1); tab.rowconfigure(0,weight=1)
    log=tk.Text(tab,wrap='word',bg='#142338',fg='#e0e9f4',insertbackground='white',font=('Consolas',10),relief='flat',padx=10,pady=8,state='disabled'); log.grid(row=0,column=0,sticky='nsew')
    scroll=ttk.Scrollbar(tab,command=log.yview); scroll.grid(row=0,column=1,sticky='ns'); log.configure(yscrollcommand=scroll.set)
    result=ttk.Frame(notebook,padding=8); notebook.add(result,text='Dernier rapport')
    summary=tk.Text(result,wrap='word',font=('Consolas',10),relief='flat',state='disabled'); summary.pack(fill='both',expand=True)
    def write(widget,s,clear=False):
        widget.configure(state='normal')
        if clear:widget.delete('1.0','end')
        widget.insert('end',s+'\n'); widget.see('end'); widget.configure(state='disabled')
    def pump():
        nonlocal active,current,result_path
        for _ in range(250):
            try:k,v=events.get_nowait()
            except queue.Empty:break
            if k=='log':write(log,v)
            elif k=='firmware':detected.set(v)
            elif k=='stage':
                current,note=v; visited.add(current); phase.set(note); progress['value']=(current-1)*100/7
                for i,l in enumerate(stage_labels,1):
                    if i<current and i in visited:l.configure(text='✓ '+steps[i-1],background='#d7eadf',foreground='#245d3c')
                    elif i==current:l.configure(text='▶ '+steps[i-1],background='#d5e6fb',foreground='#1a4d80')
            elif k=='build_progress':
                if current==6:progress['value']=(5+max(0,min(100,v))/100)*100/7
            elif k=='altera':
                if messagebox.askyesno('Téléchargement officiel','Téléchargez le qinst Linux depuis Altera. Le banc attend automatiquement le fichier. Ouvrir la page ?'):webbrowser.open(v)
            elif k=='done':
                active=False; stop.configure(state='disabled')
                for b in buttons+entries:b.configure(state='readonly' if b is target_box else 'normal')
                if values['target'].get()==NG03_TARGET: url_field.configure(state='disabled')
                ok=v['status'] in ('candidate','study_complete','preflight_passed','tools_installed','sources_imported')
                if ok:
                    progress['value']=100
                    if current:stage_labels[current-1].configure(text='✓ '+steps[current-1],background='#d7eadf',foreground='#245d3c')
                elif current:stage_labels[current-1].configure(text='× '+steps[current-1],background='#f5d9d9',foreground='#8c2828')
                phase.set({'candidate':'Candidat BIN généré — non qualifié sur carte','study_complete':'Étude P2 terminée — aucun BIN produit','preflight_passed':'Précontrôle réussi','tools_installed':'Outils installés','sources_imported':'Sources importées et vérifiées','cancelled':'Interrompu'}.get(v['status'],'Bloqué — consulter le journal'))
                result_path=Path(v['candidate']).parent if 'candidate' in v else ROOT/'reports'/v['run']
                result_button.configure(state='normal')
                if v.get('status')=='blocked' and any(term in v.get('error','') for term in ('licence Altera','Installer WSL (admin)')):
                    show_options(True)
                write(summary,json.dumps(v,ensure_ascii=False,indent=2),True)
                notebook.select(result)
        root.after(100,pump)
    def close():
        if active: messagebox.showinfo('Compilation active','Arrêtez le banc et attendez la fin de l’arrêt avant de fermer.');return
        root.destroy()
    root.protocol('WM_DELETE_WINDOW',close); root.after(100,pump); root.mainloop()
    if lock: lock.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version=VERSION)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            r=Path(t); dirs(r); assert all((r/n).is_dir() for n in FOLDERS)
            assert not pick_media(r,home=r)
            bogus=r/BOOTSTRAP; bogus.write_bytes(b'bad'); assert not pick_media(r,home=r)
            assert decode('NeoOSSC\r\n'.encode('utf-16-le')).strip()=='NeoOSSC'
            good={'status':'candidate','firmware':'1.22n3r','device':'EP4CE15E22C8','emulated_boot':'passed','flash_release_allowed':False,'hardware_qualified':False,'worst_slack_ns':{'setup':0.1,'hold':0.0}}
            assert candidate_ok(good)
            assert not candidate_ok(dict(good,worst_slack_ns={'setup':-0.1,'hold':0.1}))
            assert not candidate_ok(dict(good,emulated_boot='not_run'))
            assert not candidate_ok(dict(good,flash_release_allowed=True))
            assert not candidate_ok(dict(good,firmware='1.22n1'))
            atomic_json(r/'test.json',good); assert json.loads((r/'test.json').read_text())==good
        print('SELF-TEST OK'); return
    gui()
if __name__=='__main__': main()
