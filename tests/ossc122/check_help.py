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
    def raster(name, config, rows, vu=None, width=640, height=448, alert=None):
        target = build/(name+'.pgm')
        command = [build/'single-qr-obj/Vosd_generator_top', folder/'help.chars',
                   target, str(config), str(width), str(height), '30',
                   f'+neoossc_osd_font={build}/font.mem', str(rows)]
        if vu is not None:
            command.append(str(vu))
        if alert is not None:
            command[1]=build/'alert.chars'
            command.append(str(alert))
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
    assert set(logo.crop((46,200,78,232)).tobytes())=={0,3,7}
    assert set(raster('hidden',cfg | 1<<26 | 1<<25,0,0).tobytes())=={26}
    assert set(logo.crop((86,208,278,224)).tobytes())=={0,7}
    assert set(logo.crop((46,232,278,252)).tobytes())=={26}
    home_mask=mask & ((1<<(mask.bit_length()-4))-1)
    for scale,w,h in [(0,320,224),(0,320,240),(1,640,480),(2,1280,720),(2,1920,1080)]:
        # Match the guest's menu size and help margin. Use the same RAM
        # and verify that the banner ends before the first help border.
        pixels=1<<scale
        config=(cfg&~(15<<11)) | (scale<<11) | (scale<<13)
        help_row=min(30,h//(8*pixels)-5)-4
        raster_mask=home_mask | (15<<help_row)
        page=raster(f'menu-{w}-{h}',config,raster_mask,0,w,h)
        def block(x,y,x2,y2):
            return set(page.crop((x*pixels+6,y*pixels,x2*pixels+6,y2*pixels)).tobytes())
        assert block(20,100,36,116)=={0,3,7},(w,h)
        assert block(40,104,136,112)=={0,7},(w,h)
        assert block(20,116,140,20+help_row*8)=={26},(w,h)
    print('PASS Delta Island signature, 224/240/448/480/720/1080, hidden for QR')
    # The normal 8-row panel must keep exactly the same pixels when
    # the warning uses the lower region of the shared character RAM.
    chars=bytearray(960)
    for i,line in enumerate(["    WARNING:", "   PLEASE USE", "  NEO AUTO TUNE",
                             "TO ADJUST PHASE!", " PRESS 0 TO OPEN"],16):
        chars[32*i:32*i+len(line)]=line.encode("ascii")
    (build/'alert.chars').write_text(' '.join(map(str,chars))+' 0')
    for w,h,scale in [(320,224,0),(320,240,0),(320,288,0),(640,448,1),
                      (640,480,1),(1280,720,1),(1920,1080,2)]:
        dx=3<<scale
        cell=4*dx
        left=(w-2+dx//2)//dx-64
        top=(h+dx//2)//dx-20
        y=((top-4)*dx+1)//2
        split=(y-1)//8
        control=(1<<31)|(split<<20)|(scale<<18)|(scale<<16)|(((top-128)&255)<<8)|left
        config=0x108836b | ((1<<13) if h>=700 else 0)
        if y<100:
            config-=2<<8
        assert split*8>=(((config>>8)&7)+8)*(8<<((config>>13)&3))
        base=raster(f'plain-{h}',config,255,0,w,h,0)
        msg=raster(f'warning-{h}',config,255,0,w,h,control)
        assert base.crop((0,0,w,split*8)).tobytes()==msg.crop((0,0,w,split*8)).tobytes()
        x=((left-4)*dx+1)//2+8 # product/scale registers and six OSD stages
        assert abs(2*(x-6)+17*cell-w)<=dx
        assert abs(2*y+6*cell-h)<=dx
        assert x>0 and y>split*8 and x+17*cell<w and y+6*cell<h
        assert set(msg.crop((0,split*8,w,y)).tobytes())=={26}
        assert set(msg.crop((x,y,x+17*cell,y+6*cell)).tobytes())=={1,6,7}
        for row in range(5):
            cy=y+cell//2+row*cell
            assert set(msg.crop((x,cy,x+17*cell,cy+cell)).tobytes())=={1,7 if row%2 else 6}
        assert set(msg.crop((0,y+6*cell,w,h)).tobytes())=={26}
        assert set(msg.crop((0,y,x,y+6*cell)).tobytes())=={26}
        assert set(msg.crop((x+17*cell,y,w,y+6*cell)).tobytes())=={26}
    print('PASS detached Auto Tune alert, 224/240/288/448/480/720/1080, centered with full upper text')
    vu=(1<<31)|(1<<29)|(1<<27)|(252<<16)|0x98fe
    # Control words observed in the n4syncu RISC-V test on the AV1 menu.
    empty=raster('stereo-quiet',1,0,0xa8fc0000)
    assert set(empty.tobytes())=={26,0,7}
    for y in (6,18):
        assert empty.getpixel((514,y))==7
        assert set(empty.crop((524,y,614,y+8)).tobytes())=={0}
    for name,value,top,bottom in [('left',0xa8fc00ff,2,0),('right',0xa8fccc00,0,2)]:
        one=raster('stereo-'+name,1,0,value)
        assert one.getpixel((524,8))==top and one.getpixel((524,20))==bottom
    print('PASS AV1 silent tap shows only L/R, then independent left and right')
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
