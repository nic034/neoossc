"""Verilate the real OSD with the menu captured by tests/neo_tune/menu.py."""
import sys
import subprocess
from pathlib import Path
from PIL import Image
import run_diagnostic_qr as qr


def run(folder, build):
    build.mkdir(exist_ok=True, parents=True)
    qr.build_osd(build)
    cfg, mask = map(int,(folder/'help.cfg').read_text().split())
    def raster(name, config, rows, vu=None, width=640, height=448):
        target = build/(name+'.pgm')
        command = [build/'single-qr-obj/Vosd_generator_top', folder/'help.chars',
                   target, str(config), str(width), str(height), '30',
                   f'+neoossc_osd_font={build}/font.mem', str(rows)]
        if vu is not None:
            command.append(str(vu))
        subprocess.run(command,check=True)
        with Image.open(target) as im:
            return im.copy()

    im=raster('help', cfg, mask)
    pos = mask.bit_length()-4
    dx,dy = 1<<((cfg>>11)&3), 1<<((cfg>>13)&3)
    y = (pos+((cfg>>8)&7))*8*dy
    for side in (0,1):
        x = (((cfg>>5)&7)+side*18)*8*dx+6
        top=im.crop((x,y,x+8*12*dx,y+4*dy))
        assert set(top.tobytes())=={0,255}, (x,y,set(top.tobytes()))
    print('PASS both help columns, complete upper glyphs and background',y)
    assert cfg & (1<<26)
    logo=raster('badge',cfg,mask,0)
    assert set(logo.crop((46,184,78,216)).tobytes())=={0,3,7}
    assert set(raster('hidden',cfg | 1<<26 | 1<<25,0,0).tobytes())=={26}
    assert set(logo.crop((86,192,278,208)).tobytes())=={0,7}
    assert set(logo.crop((46,216,278,236)).tobytes())=={26}
    for scale,w,h in [(0,320,224),(0,320,240),(1,640,480),(2,1280,720),(2,1920,1080)]:
        # Match the guest's menu size and help margin. Use the same RAM
        # and verify that the banner ends before the first help border.
        pixels=1<<scale
        config=(cfg&~(15<<11)) | (scale<<11) | (scale<<13)
        help_row=min(30,h//(8*pixels)-5)-4
        raster_mask=255 | (15<<help_row)
        page=raster(f'menu-{w}-{h}',config,raster_mask,0,w,h)
        def block(x,y,x2,y2):
            return set(page.crop((x*pixels+6,y*pixels,x2*pixels+6,y2*pixels)).tobytes())
        assert block(20,92,36,108)=={0,3,7},(w,h)
        assert block(40,96,136,104)=={0,7},(w,h)
        assert block(20,108,140,20+help_row*8)=={26},(w,h)
    print('PASS Delta Island signature, 224/240/448/480/720/1080, hidden for QR')
    vu=(1<<31)|(1<<29)|(1<<27)|(252<<16)|0x98fe
    view=raster('stereo',1,0,vu)
    assert set(view.tobytes())=={26,0,2,4,6,7},set(view.tobytes())
    assert view.getpixel((524,8))==2 and view.getpixel((524,20))==2
    assert view.getpixel((590,8))==6 and view.getpixel((590,20))==0
    assert view.getpixel((604,8))==4
    assert view.getpixel((608,8))==7 and view.getpixel((572,20))==7
    assert view.getpixel((514,6))==7 and view.getpixel((514,18))==7
    assert view.getpixel((507,5))==26 and view.getpixel((622,5))==26
    for name,cfg2,ctrl in [('off',1,0),('menu',5,vu),('diag',1<<25|1,vu),('disabled',0,vu)]:
        assert set(raster(name,cfg2,0,ctrl).tobytes())=={26},name
    print('PASS stereo colors, separate peaks, bounds and suppression')


if __name__=='__main__':
    run(*map(Path,sys.argv[1:]))
