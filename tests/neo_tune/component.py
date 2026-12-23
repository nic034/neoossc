"""Model register-level input routing and HDR metadata using the linked guest."""
from pathlib import Path
import sys
from cpu import b,run_fast,FPS,CLOCK_HZ
from bubble import BACK,RIGHT
LEFT=0x3ead

class Routes(b.Controls):
    def __init__(self):
        super().__init__(("OSSC fw. 1.22n4s","Nic034 / Delta I"),(),(264,False,59.59))
        self.samples=[]
        self.steps=[("boot",[]),("av2",[0x3ea9]),("av2-green",[0x3e19]),("av1-y",[0x3e59]),
                    ("av3-y",[0x3e39]),("av3",[0x3e99]),("scart",[0x3e29]),
                    ("hdr-menu",[b.KEY_MENU]+[b.KEY_DOWN]*5+[b.KEY_OK]+[b.KEY_DOWN]*3+[b.KEY_OK,b.KEY_DOWN]),
                    ("hdr-on",[RIGHT]),("dvi",[b.KEY_UP,LEFT]),("hdmi",[RIGHT]),("hdr-off",[b.KEY_DOWN,LEFT])]
        self.next=125
        self.last=None
    def poll(self,bus,cycle,remote_ready,log):
        frame=round(cycle*FPS/CLOCK_HZ)
        if frame>=self.next and remote_ready:
            if self.last:
                self.check(bus,self.last)
                self.last=None
            if self.steps:
                self.last,keys=self.steps.pop(0)
                for key in keys:self.remote.put_nowait(key)
                self.next=frame+max(46,len(keys)*14)
        return super().poll(bus,cycle,remote_ready,log)
    def check(self,bus,case):
        def regs(chip,bank,ids):
            r=bus.chips[chip].registers
            return [r.get((bank,i),0) for i in ids]
        tvp=regs("TVP7002",0,[0x19,0x18,0x55,0x54])
        pcm=regs("PCM1862",0,[6,7])
        gp=regs("IT6613",0,[0xc9])[0]
        packet=regs("IT6613",1,range(0x38,0x38+30))
        lcd=[v.strip() for v in bus.lcd.lines()]
        print(case,lcd,tvp,pcm,hex(bus.pio_output),gp,packet[:7],sum(packet)%256,flush=True)
        expected = {"av2": (0,16,68), "av2-green": (0,0,68), "av1-y": (0,16,72),
                    "av3-y": (170,16,66), "av3": (42,0,66)}
        mux,csc,audio = expected.get(case,(64,0,72))
        assert tvp == [mux,csc,44,229] and pcm == [audio,audio], case
        assert bus.pio_output & 2
        assert bool(bus.pio_output & (1<<11)) == (case not in expected or case=="av3")
        if case in ("hdr-on","hdmi"):
            assert gp == 3 and packet == [135,1,26,92,2]+[0]*25 and sum(packet)%256==0
        else:
            assert gp == 0
        self.samples.append((case,tvp,pcm,bus.pio_output,gp,packet,lcd))

if __name__=="__main__":
    fw,folder=map(Path,sys.argv[1:])
    folder.mkdir(parents=True,exist_ok=True)
    probe=Routes()
    run_fast(fw,probe,folder,frames=1050)
    assert not probe.steps and not probe.last
