"""Run resolution trials on the compiled RISC-V menu and modeled video registers."""
from pathlib import Path
import sys
from cpu import b,run_fast,FPS,CLOCK_HZ
from bubble import BACK,RIGHT,cell
LM,LEFT=0x1cc8,0x3ead

class Resolution(b.Controls):
    def __init__(self, case, path):
        self.case,self.path=case,path
        signal=(312,False,50.08) if case=='pal' else (262,False,59.6374) if case=='arcade' else (264,False,59.59)
        super().__init__(("OSSC fw. 1.22n4s","Nic034 / Delta I"),(),signal)
        self.repeat=0
        self.last=None
        self.actions=[]
        self.outputs=[]
        self.start=None
        self.end=None
        self.count=[]
        self.next=130
        ok=b.KEY_OK
        if case in ('aes','pal','arcade'):
            self.actions=[LM,LEFT,ok,ok]+[RIGHT,ok,ok]*3
        elif case=='menu':
            self.actions=[b.KEY_MENU,b.KEY_UP,b.KEY_UP,RIGHT,ok,BACK]
        elif case=='advanced':
            self.actions=[b.KEY_MENU]+[b.KEY_DOWN]*3+[ok,b.KEY_DOWN,ok,b.KEY_DOWN,ok,RIGHT]
        else:
            self.actions=[LM,RIGHT,ok]
            if case=='back':self.actions.append(BACK)
        if case=='arcade':
            self.actions=[b.KEY_MENU,b.KEY_DOWN,ok,b.KEY_DOWN,b.KEY_DOWN,ok,b.KEY_MENU]+self.actions
    def poll(self,bus,cycle,remote_ready,log):
        frame=round(cycle*FPS/CLOCK_HZ)
        if not cycle and self.case=='held':
            real_read=bus.read
            def read(addr,count,**kw):
                value=real_read(addr,count,**kw)
                if self.repeat and addr==0x210d0 and count==4:
                    return (value & 0xff0000) | (self.repeat<<24) | b.KEY_OK
                return value
            bus.read=read
        if self.start is not None:
            age=frame-self.start
            if self.case=='loss' and age==60: bus.scan_status[0]=self.signal_word
            if self.case=='held': self.repeat=2+age//6 if age<90 else 0
        if frame==124:
            self.signal_word=bus.scan_status[0]
            self.original=tuple(bus.scan_regs[3:9])
            self.flash=bytes(bus.flash[0x100000:])
        if frame>=self.next and self.actions and remote_ready:
            self.remote.put_nowait(self.actions.pop(0))
            self.next=frame+20
        out=((bus.scan_regs[6]>>12)&4095,(bus.scan_regs[7]>>20)&2047)
        lcd=tuple(x.strip() for x in bus.lcd.lines())
        if frame>=124 and self.last!=(lcd,out):
            print(frame,lcd,out,flush=True)
            self.last=(lcd,out)
        if lcd[0].startswith('Keep ') and lcd[1].startswith('OK keep BACK') and lcd[1].endswith('s'):
            if self.start is None:self.start=frame
            if not self.outputs or self.outputs[-1]!=out:self.outputs.append(out)
            if self.case=='loss' and frame-self.start==30: bus.scan_status[0]=0
            if frame==self.start+4:
                assert (cell(bus,0,0),cell(bus,1,0))==lcd
                assert bus.osd_lmask==3 and not bus.osd_rmask
                raster=('P6\n%d %d\n255\n'%out).encode()+bytes((20,32,54))*(out[0]*out[1])
                data=b.MODEL['composite_guest_osd'](raster,bus,*out)
                (self.path/'confirm.ppm').write_bytes(data)
            if lcd[1][-2].isdigit() and lcd[1][-2:] not in self.count:self.count.append(lcd[1][-2:])
        if self.start and frame>self.start+8 and self.end is None and tuple(bus.scan_regs[3:9])==self.original:
            self.end=frame
        self.final=tuple(bus.scan_regs[3:9])
        if frame>=125:assert self.flash==bytes(bus.flash[0x100000:])
        return super().poll(bus,cycle,remote_ready,log)

if __name__=='__main__':
    fw,folder=map(Path,sys.argv[1:3])
    for case in sys.argv[3:] or ['aes','timeout','menu','back','advanced','pal','arcade','loss','held']:
        path=folder/case
        path.mkdir(parents=True,exist_ok=True)
        probe=Resolution(case,path)
        run_fast(fw,probe,path,frames=700 if case=='advanced' else 565)
        print('result',case,probe.outputs,probe.count,probe.start,probe.end,flush=True)
        assert not probe.actions and probe.start
        if case in ('aes','pal','arcade'):
            heights=[288,576,864,1080] if case=='pal' else [240,480,720,1080]
            assert [v for h,v in probe.outputs]==heights
            assert (probe.final[4]>>20)&2047==1080
        else:
            assert probe.final==probe.original
            if case in ('timeout','advanced','held'):
                assert probe.count==['5s','4s','3s','2s','1s']
                assert 297<=probe.end-probe.start<=307
        print('PASS',case,flush=True)
