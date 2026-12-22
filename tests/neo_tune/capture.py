"""Generate and capture our original pixel chart via MAME's emulated VDP."""
import os, subprocess as sp, tempfile
from pathlib import Path
from PIL import Image

here = Path(__file__).resolve().parent
def pixel(x, y):
    if min(x,319-x,y,223-y) < 2:
        return 7
    if y < 50:
        return 8+x//40
    if y < 132:
        return 7*((x//(1+x//64) + y//8) % 2)
    if y < 180:
        return (x//10 + y//12) % 8
    return 7 if x%16==0 or y%16==0 or (x+y)%23<2 else 1

with tempfile.TemporaryDirectory() as td:
    work = Path(td)
    def run(*cmd):
        sp.run(cmd, check=True, cwd=work)
    raw = bytes(16*pixel(x+i,y+j)+pixel(x+i+1,y+j)
                for y in range(0,224,8) for x in range(0,320,8)
                for j in range(8) for i in range(0,8,2))
    (work/'tiles.raw').write_bytes(raw)
    run('m68k-linux-gnu-as','-m68000',str(here/'chart.s'),'-o','chart.o')
    run('m68k-linux-gnu-objcopy','-O','binary','chart.o','chart.bin')
    os.environ.update(SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
    run('mame','genesis','-cart','chart.bin','-noreadconfig','-video','none',
        '-sound','none','-nothrottle','-skip_gameinfo','-snapview','native',
        '-seconds_to_run','2','-snapshot_directory',td)
    im = Image.open(next(work.rglob('*.png'))).convert('RGB')
    print(im.size, im.getextrema())
    assert im.size==(320,224) and im.getchannel('G').getextrema()[1]>180
    im.save(here/'mame.png')
    (here/'mame.g8').write_bytes(im.getchannel('G').tobytes())
