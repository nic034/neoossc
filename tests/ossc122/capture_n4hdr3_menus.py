#!/usr/bin/env python3
"""Capture actual guest menu cells from a linked CPU image or full update BIN.

The bus is functional, not a physical TV. A linked CPU image is mounted only
in a private simulation container, never packaged as an update BIN.
"""
from pathlib import Path
import hashlib
import io
import sys
import tempfile
from PIL import Image
import check_rgb_modes as b
from fast_session import run_fast, rgb_preview, FPS, CLOCK_HZ

RIGHT, BACK = 0x3e6d, 0x3eed
DOWN, UP, OK, MENU = b.KEY_DOWN, b.KEY_UP, b.KEY_OK, b.KEY_MENU

def row(bus, i, sec=0):
    return bytes(bus.osd_chars[i*32+sec*16:i*32+sec*16+16]).rstrip(b' \0').decode('ascii')

class Capture(b.Controls):
    def __init__(self, path, actions, expected):
        super().__init__(("OSSC fw. 1.22n4h", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.path, self.actions, self.expected = path, list(actions), expected
        self.next = 130
        self.done = False
        self.last = None

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        if frame>=self.next and remote_ready and not self.done:
            if self.actions:
                self.remote.put_nowait(self.actions.pop(0))
                self.next=frame+16
            else:
                found = {row(bus,i):row(bus,i,1) for i in range(30) if (bus.osd_lmask>>i)&1}
                assert bus.osd_config&4, found
                for name,value in self.expected.items():
                    assert found.get(name)==value,(name,value,found)
                print(self.path.name,found,flush=True)
                w,h=1280,720
                raster=f"P6\n{w} {h}\n255\n".encode()+bytes((15,18,26))*w*h
                # Actual guest OSD register contents and the repository font.
                rendered=b.MODEL['composite_guest_osd'](raster,bus,w,h)
                im=Image.open(io.BytesIO(rendered)); im.save(self.path)
                self.done=True
                self.stop.set()
        return super().poll(bus,cycle,remote_ready,log)

def main():
    source,out=map(Path,sys.argv[1:]);out.mkdir(parents=True,exist_ok=True)
    stereo_checks=[
        ("HDMI", [MENU]+[DOWN]*5+[OK]+[DOWN]*3+[OK]+[DOWN]*2,
          {"TX mode":"HDMI (RGB)","YCbCr matrix":"Auto","HDMI HDR flag":"HLG (HDR compat)","Full TX setup":"Off"}),
        ("Sync", [MENU]+[DOWN]*5+[OK,DOWN,OK]+[DOWN]*9,
          {"Allow TVP HPLL2x":"Off"}),
        ("Line-multiply", [MENU]+[DOWN]*3+[OK,DOWN,OK,DOWN,OK,DOWN],
          {"Line3x sampling":"AES optimized"}),
        ("Line-multiply-generic", [MENU]+[DOWN]*3+[OK,DOWN,OK,DOWN,OK,DOWN,RIGHT],
          {"Line3x sampling":"Generic 4:3"}),
        ("Neo-Auto-Tune", [MENU,DOWN,DOWN],{"Neo Auto Tune":"Phase only    >"})
    ]
    with tempfile.TemporaryDirectory() as temp:
        t=Path(temp)
        if source.suffix=='.bin' and source.name=='flash.bin':
            app=source.read_bytes()
            firmware=t/'guest.neosim'
            firmware.write_bytes(b'NEOSIM1\0'+hashlib.sha256(app).digest()+app)
        else:
            firmware=source
        for name, actions, expected in stereo_checks:
            folder=t/name;folder.mkdir()
            probe=Capture(out/(name+'.png'),actions,expected)
            run_fast(firmware,probe,folder,frames=130+16*(len(actions)+3))
            assert probe.done,name

if __name__=='__main__':
    main()
