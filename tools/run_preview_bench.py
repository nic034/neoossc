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
    from PIL import Image,ImageDraw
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
if __name__=='__main__':main()
