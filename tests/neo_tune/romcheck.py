"""Check user-provided Neo Geo game ROMs against MAME. Leave inputs untouched."""
import hashlib, re, subprocess, sys, zipfile
from pathlib import Path
src, target = map(Path,sys.argv[1:3])
target.mkdir(exist_ok=True,parents=True)
for game,prefix in [('aof2','056-'),('aof3','096-'),('breakrev','245-')]:
    if not (src/(game+'.zip')).exists():
        continue
    info = subprocess.check_output(['mame','-listroms',game],text=True)
    records = re.findall(r'^(\S+)\s+(\d+) CRC\(([a-f0-9]+)\) SHA1\(([a-f0-9]+)\)',info,re.M)
    assert records
    matched={}
    with zipfile.ZipFile(src/(game+'.zip')) as z:
        for name,size,crc,sha in records:
            if not name.startswith(prefix):
                continue
            for item in z.infolist():
                if item.file_size!=int(size):
                    continue
                data=z.read(item)
                if hashlib.sha1(data).hexdigest()!=sha:
                    if game!='aof3' or not re.fullmatch(r'096-c[1-6]\.c[1-6]',name):
                        continue
                    data=data[2097152:]+data[:2097152]
                    if hashlib.sha1(data).hexdigest()!=sha:
                        continue
                    print(name,'2 MiB halves reordered')
                if zipfile.crc32(data)!=int(crc,16):
                    raise ValueError(name)
                matched[name]=data
                break
            if name not in matched:
                raise ValueError('Missing or unexpected contents for '+name)
    if not matched:
        raise ValueError(game)
    print(game,len(matched),'game ROMs verified (CRC + SHA1), BIOS variants not counted')
    with zipfile.ZipFile(target/(game+'.zip'),'x') as out:
        for name,data in matched.items():
            out.writestr(name,data)
