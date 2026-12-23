"""Capture actual MAME screens using its Lua API. No distribution of game data."""
import argparse, os, subprocess, tempfile
from pathlib import Path
from PIL import Image
p=argparse.ArgumentParser()
p.add_argument('driver',choices=['breakrev','aof2','aof3','neogeo','garou','garouh','garoubl','gridlee','pong'])
p.add_argument('rompath',type=Path)
p.add_argument('output',type=Path)
p.add_argument('--start',type=int,default=540)
p.add_argument('--rgb', action='store_true',help='save interleaved RGB24 for the colour bench')
args=p.parse_args()
assert 1<=args.start<=36000
os.environ.update(SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy')
with tempfile.TemporaryDirectory() as td:
    work=Path(td)
    (work/'capture.lua').write_text("""
-- A watchdog reset can execute autoboot_script again on Neo Geo.
if _G.neo_capture_active then return end
_G.neo_capture_active=true
local i=0
emu.register_frame_done(function()
 i=i+1
 if i>=START and i<START+80 then
    local pixels,w,h=manager.machine.screens[":screen"]:pixels()
    local f=assert(io.open("game.raw","ab"))
    if i==START then f:write(w," ",h,"\\n") end
    f:write(pixels)
    f:close()
 end
end)
""".replace("START",str(args.start)))
    subprocess.run(['mame',args.driver,'-noreadconfig','-rompath',str(args.rompath.resolve()),
                    '-video','none','-sound','none','-nothrottle','-skip_gameinfo',
                    '-seconds_to_run',str(3+(args.start+80)//50),
                    '-autoboot_script','capture.lua','-autoboot_delay','0'],cwd=work,check=True)
    with (work/'game.raw').open('rb') as f:
        w,h=map(int,f.readline().split())
        frames=[]
        for i in range(80):
            frame=Image.frombytes('RGB',(w,h),f.read(w*h*4),'raw','BGRX')
            if not args.rgb:
                frame=frame.getchannel('G')
            if args.driver=='pong':
                frame=frame.resize((320,240),Image.Resampling.BOX)
            # Crop excess vertical blank borders, pad narrow games horizontally.
            x=(frame.width-320)//2
            y=(frame.height-224)//2
            frames.append(frame.crop((x,y,x+320,y+224)).tobytes())
        assert not f.read(1), 'Duplicate capture'
        print(args.driver,w,h,'-> 320x224, distinct frames',len(set(frames)))
        args.output.write_bytes(b''.join(frames))
