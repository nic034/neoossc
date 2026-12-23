"""Feed signed AUXADC samples to the actual compiled RISC-V menu over the I2C model."""
import sys
from pathlib import Path
from cpu import b,run_fast,FPS,CLOCK_HZ
from bubble import RIGHT
LEFT=0x3ead


class Stereo(b.Controls):
    def __init__(self):
        super().__init__(("OSSC fw. 1.22n4s","Nic034 / Delta I"),(),(264,False,59.59))
        self.aux=[]
        self.steps=[]
        self.ready=True
        self.left=True

    def poll(self,bus,cycle,remote_ready,log):
        frame=round(cycle*FPS/CLOCK_HZ)
        pcm=bus.chips["PCM1862"]
        r=pcm.registers
        if not cycle:
            real_write=pcm.write
            def write(value):
                event=real_write(value)
                if event[0]=="REG_WRITE" and not pcm.bank:
                    _,reg,data=event
                    if reg==10:
                        self.aux.append(data)
                        assert data in (0,3,4)
                        if data:
                            assert r[0,6]==r[0,7]==0x48
                    if reg==0x58 and data&16:
                        sel=r[0,10]
                        assert data==24+sel-1
                        if self.ready:
                            r[0,0x58]|=64
                        signed=(-32768 if self.left else 0) if sel==3 else (0 if self.left else 8192)
                        r[0,0x59]=signed&255
                        r[0,0x5a]=signed>>8&255
                return event
            pcm.write=write
        def keys(*seq):
            for key in seq:self.remote.put_nowait(key)
        if frame==130:
            assert not self.aux and not bus.osd_vu
            keys(b.KEY_MENU,*([b.KEY_DOWN]*5),b.KEY_OK,*([b.KEY_DOWN]*4),b.KEY_OK)
        if frame in (260,290,370,440,480,620,660,700,745):
            lcd=[s.strip() for s in bus.lcd.lines()]
            print(frame,lcd,hex(bus.osd_vu),self.aux[-4:],flush=True)
            self.steps.append(frame)
            if frame==260:
                assert lcd==["L/R meter","Off"] and not self.aux
                keys(RIGHT)
            if frame==290:
                assert lcd==["L/R meter","AV1 OUT > AV3"] and not self.aux
                keys(b.KEY_MENU)
            if frame==370:
                assert bus.osd_vu==0xa8fc00ff
                self.left=False
            if frame==440:
                assert bus.osd_vu & 0xffffff0f == 0xa8fccc00 and (bus.osd_vu & 0xf0)<0xf0
                keys(0x3e99)
            if frame==480:
                assert not bus.osd_vu and self.aux[-1]==0 and r[0,6]==0x42
                keys(0x3e29)
            if frame==620:
                assert bus.osd_vu==0xa8fccc00
                self.ready=False
            if frame==660:
                assert not bus.osd_vu and self.aux[-1]==0
                keys(b.KEY_MENU)
            if frame==700:
                assert lcd[0]=="L/R meter",lcd
                keys(LEFT,b.KEY_MENU)
                self.ready=True
            if frame==745:
                assert not bus.osd_vu and self.aux[-1]==0
        return super().poll(bus,cycle,remote_ready,log)


if __name__=="__main__":
    image,out=map(Path,sys.argv[1:])
    out.mkdir(exist_ok=True,parents=True)
    s=Stereo()
    run_fast(image,s,out,frames=755)
    assert len(s.steps)==9
    print("PASS default off, AV1 tap, stereo levels, AV3 interlock, ADC timeout and off")
