#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Preview authored masks through settled real RTL pixels (not full raster)."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'validation/mask_preview.png')
    args=parser.parse_args()
    from PIL import Image,ImageDraw,ImageFont
    with tempfile.TemporaryDirectory(prefix='neoossc-preview-') as folder:
        p=Path(folder)
        subprocess.run([sys.executable,str(ROOT/'tests/neogeo_crt/run_framing_tests.py'),str(p/'masks.txt')],cwd=ROOT,check=True)
        env=os.environ.copy();env['NEOOSSC_MASK_PREVIEW']=str(p)
        subprocess.run([sys.executable,str(ROOT/'tests/video_rtl/run_tests.py')],cwd=ROOT,env=env,check=True)
        with Image.open(p/'masks.ppm') as source:
            canvas=Image.new('RGB',(680,454),'#101820');draw=ImageDraw.Draw(canvas)
            draw.text((12,8),'Real RTL settled pixels | synthetic scene | maximum mask strength',fill='white')
            for i,label in enumerate(('Clean','NG RGB grille','NG slot mask','NG shadow mask')):
                x=12+(i%2)*336;y=42+(i//2)*206
                draw.text((x,y-14),label,fill='#88ddcc')
                canvas.paste(source.crop(((i%2)*320,(i//2)*192,(i%2+1)*320,(i//2+1)*192)),(x,y))
            draw.text((12,438),'No mask-RAM timing, ADC, line buffer, scanlines, HDMI or board capture',fill='white')
            args.output.parent.mkdir(parents=True,exist_ok=True);canvas.save(args.output)
        args.output.with_suffix('.json').write_text(json.dumps(dict(
            pixels_verified=245760,mask_source='production C constants',
            rendering='production scanconverter RTL, settled pixels, modeled LPM',
            full_raster_validated=False,hardware_capture=False),indent=2)+'\n')
        ui=Image.new('RGB',(1040,330),'#101820');draw=ImageDraw.Draw(ui)
        try:font=ImageFont.truetype('DejaVuSansMono.ttf',18)
        except OSError:font=ImageFont.load_default()
        draw.text((16,8),'Real C menu tables | host rendering | no board capture',fill='white')
        rows=[0,0,0]
        for i,title in enumerate(('NeoOSSC Home','Color / gamma','Framing')):
            draw.text((16+i*344,40),title,font=font,fill='#88ddcc')
        for line in (p/'masks.txt.ui.tsv').read_text().splitlines():
            page,label,value=line.split('\t');page=int(page)
            x=16+page*344;y=76+rows[page]*26;rows[page]+=1
            draw.text((x,y),label,font=font,fill='white')
            if value:draw.text((x+188,y+3),value,fill='#b0bec5')
        ui.save(args.output.with_name('menu_preview.png'))
        args.output.with_name('menu_preview.json').write_text(json.dumps(dict(
            source='compiled production home/color/framing menu tables',
            rendering='Pillow host rendering, not OSSC OSD pixels',hardware_capture=False),indent=2)+'\n')
        env=os.environ.copy();env['NEOOSSC_COLOR_PREVIEW']=str(p/'color.ppm')
        subprocess.run([sys.executable,str(ROOT/'tests/neogeo_pixel/run_tests.py')],cwd=ROOT,env=env,check=True)
        with Image.open(p/'color.ppm') as source:
            canvas=Image.new('RGB',(680,454),'#101820');draw=ImageDraw.Draw(canvas)
            draw.text((12,8),'New pixel-block RTL | RGB samples checked | synthetic scene',fill='white')
            for i,label in enumerate(('Bypass','Gamma lift 0.85','Gamma darken 1.15','Soft FIR (1,2,1)/4')):
                x=12+(i%2)*336;y=42+(i//2)*206
                draw.text((x,y-14),label,fill='#88ddcc')
                canvas.paste(source.crop(((i%2)*320,(i//2)*192,(i%2+1)*320,(i//2+1)*192)),(x,y))
            draw.text((12,438),'Block simulation; not an ADC, whole-raster or HDMI/board capture',fill='white')
            canvas.save(args.output.with_name('color_preview.png'))
        args.output.with_name('color_preview.json').write_text(json.dumps(dict(
            source='production neogeo_pixel RTL',pixels_verified=245760,
            rendering='continuous visible-row RGB samples, oracle checked',
            full_raster_validated=False,hardware_capture=False),indent=2)+'\n')
if __name__=='__main__':main()
