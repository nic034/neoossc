"""Simulate preserved profiles, fallback, phase confirmation and startup reminder."""
from pathlib import Path
import struct
import sys
from cpu import b,run_fast,FPS,CLOCK_HZ
from bubble import cell


def record(kind,*items):
    header=struct.pack("<8s14sBB",b"USRDATA",b"Startup",kind,len(items))
    return header+b"".join(struct.pack("<HHH",key,ver,len(data))+data for key,ver,data in items)


def boot(image,profiles,init):
    flash,meta=b.MODEL["inspect_ossc122_cpu_image"](image.read_bytes(),allow_custom_update=True)
    data=bytearray(flash)
    def slot(idx,s):
        offset=0x100000+idx*65536
        data[offset:offset+len(s)]=s
    start=flash.index(b"1600x240\0")
    for idx,(phase,mark) in profiles.items():
        modes=bytearray(flash[start:start+43*44])
        pos=modes.index(b"NG 320x224\0")
        assert pos%44==0 and modes[pos+32]==16
        modes[pos+32]=phase
        items=[(0,120,modes)]
        if mark:
            marks=bytearray(43)
            marks[pos//44]=mark
            items.append((75,123,marks))
        slot(idx,record(1,*items))
    if init:
        slot(15,record(0,*[(key,120 if key<14 else 123,bytes([value])) for key,value in init.items()]))
    return b.MODEL["Ossc122CPU"](bytes(data),meta,timer_scale=b.MODEL["FW122_GUI_TIMER_SCALE"])


class Startup(b.Controls):
    def __init__(self):
        super().__init__(("OSSC fw. 1.22n4s","Nic034 / Delta I"),(),(264,False,59.59))
        self.hint_frames=[]
        self.phase=None

    def poll(self,bus,cycle,remote_ready,log):
        frame=round(cycle*FPS/CLOCK_HZ)
        if bus.osd_lmask&256 and bus.osd_rmask&256:
            assert cell(bus,8,0)=="Adjust phase" and cell(bus,8)=="0: Neo Auto Tune"
            self.hint_frames.append(frame)
        if bus.osd_rmask&2 and cell(bus,1).startswith("Phase "):
            self.phase=int(cell(bus,1)[6:8])
        assert not bus.osd_vu
        return super().poll(bus,cycle,remote_ready,log)


def check(image,root,name,profiles,init,phase,show):
    cpu=boot(image,profiles,init)
    if name=="absent-sd":
        # No card drives MISO. Every receive on this test bus reads 0xff.
        spi=cpu.bus.i2c_sd
        write=spi.write
        def no_card(idx,value):
            if idx==4 and value&4 and value&0x30:
                spi.registers[3]=0xff
                spi.status=1
            else:
                write(idx,value)
        spi.write=no_card
    old=bytes(cpu.bus.flash[0x100000:])
    folder=root/name
    folder.mkdir(exist_ok=True,parents=True)
    probe=Startup()
    run_fast(image,probe,folder,frames=295,cpu_image=cpu)
    assert bytes(cpu.bus.flash[0x100000:])==old
    assert phase==probe.phase,(name,phase,probe.phase)
    assert bool(probe.hint_frames)==show,(name,probe.hint_frames[:3])
    duration=(probe.hint_frames[-1]+1-probe.hint_frames[0])/FPS if show else 0
    if show:
        assert abs(duration-3)<0.06,(name,duration)
    print("PASS",name,"phase",phase,"seconds",duration,flush=True)


if __name__=="__main__":
    image,root=map(Path,sys.argv[1:])
    slots={0:(4,0),2:(6,0)}
    cases=[("default",{}, {},16,True),("short",{}, {10:0},16,True),
           ("confirmed",{0:(16,0x90)}, {},16,False),
           ("other-input",{0:(16,0xd0)}, {},16,True),
           ("saved",slots,{15:3},6,False),("disabled",slots,{14:0,15:3},4,False),
           ("missing",slots,{15:12},4,False),("invalid",slots,{15:255},4,False),
           ("absent-sd",slots,{15:128},4,False)]
    for case in cases:
        check(image,root,*case)
