"""Exercise the actual firmware menu, ADC register and scan selector in Unicorn."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ossc122'))
import check_rgb_modes as b
from fast_session import run_fast, CLOCK_HZ, FPS
from firmware_versions import suffix_of, HOME_TUNE

class Probe(b.Controls):
    def __init__(self,table,case):
        super().__init__(("OSSC fw. 1.22n4s","Nic034 / Delta I"),(),(264,False,59.59))
        self.table,self.case=table,case
        self.last=None
        self.prompt_seen=False
        self.home_tune=False
        self.seen=[]
        self.changes=[]
        self.phases=[]
        self.capture=-1
    def menu_keys(self):
        if self.home_tune:
            return (b.KEY_MENU,b.KEY_DOWN,b.KEY_DOWN,b.KEY_OK)
        return (b.KEY_MENU,b.KEY_UP,b.KEY_UP,b.KEY_OK,b.KEY_UP,b.KEY_OK)
    def poll(self,bus,cycle,remote_ready,log):
        frame=round(cycle*FPS/CLOCK_HZ)
        if not cycle:
            real_read=bus.read
            real_write=bus.write
            def handle_write(addr,count,value,*args,**kw):
                previous=bus.pio_output
                res=real_write(addr,count,value,*args,**kw)
                if (bus.pio_output & 0x40000000) and not (previous & 0x40000000):
                    self.capture+=1
                return res
            bus.write=handle_write
            def handle(addr,count,**kw):
                ctrl=bus.pio_output
                if addr==0x2203c and ctrl>>31:
                    if not (ctrl & (1<<30)) or self.case=="timeout":
                        return 0
                    index=(ctrl>>27)&7
                    # Reconstruct the selected sampling point from the two actual
                    # register writes. The fractional phase is in TVP register 4.
                    h=bus.scan_regs[5]
                    adc=bus.chips["TVP7002"].registers[0,4]>>3
                    phase=round(((h>>28)*32+adc)/(((h>>24)&15)+1))&31
                    if not self.phases or self.phases[-1]!=phase:
                        self.phases.append(phase)
                    row=self.capture*32+phase if self.case=='unstable' else phase
                    return 0x50000000|(index<<22)|self.table[row][index]
                return real_read(addr,count,**kw)
            bus.read=handle
        if frame==130:
            # The passive startup check has its own meter requests. Start
            # the manual replay at capture zero, independently of those.
            self.capture=-1
            self.phases.clear()
            for k in self.menu_keys():
                self.remote.put_nowait(k)
        lines=tuple(x.strip() for x in bus.lcd.lines())
        if lines==('PAUSE THE IMAGE!', 'OK GO  BACK EXIT') and not self.prompt_seen:
            self.prompt_seen=True
            self.remote.put_nowait(b.KEY_OK)
        if self.last!=lines:
            self.last=lines
            self.seen.append(lines)
            print(frame,lines)
        if self.case=='cancel' and len(self.phases)>=3 and not self.changes:
            self.remote.put_nowait(b.KEY_MENU)
            self.changes.append(frame)
        self.pio=bus.pio_output
        self.adc=bus.chips['TVP7002'].registers[0,4]>>3
        self.h=bus.scan_regs[5]
        return super().poll(bus,cycle,remote_ready,log)

if __name__=='__main__':
    firmware,table,output=map(Path,sys.argv[1:4])
    bins=[list(map(int,l.split())) for l in table.read_text().splitlines()]
    assert len(bins) in (32,26*32) and all(len(r)==8 for r in bins)
    for case in sys.argv[4:] or ['apply','timeout','cancel']:
        out=output/case
        out.mkdir(parents=True,exist_ok=True)
        probe=Probe(bins,case)
        probe.home_tune=suffix_of(firmware) in HOME_TUNE
        run_fast(firmware,probe,out,frames=450)
        print(case,probe.phases,hex(probe.pio),probe.adc,hex(probe.h))
        assert not probe.pio>>27
        phase=round(((probe.h>>28)*32+probe.adc)/(((probe.h>>24)&15)+1))&31
        if case=='apply':
            assert phase==11 and any(a=='Phase set' for a,_ in probe.seen)
        elif case=='unstable':
            assert len(bins)==26*32 and phase==16 and any(a=='Unstable' for a,_ in probe.seen)
        elif case=='timeout':
            assert phase==16 and any(a=='Timeout' for a,_ in probe.seen)
        else:
            assert probe.changes and phase==probe.phases[0]
        print('PASS',case)
