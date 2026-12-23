"""Simulate preserved profiles, fallback, phase confirmation and startup reminder."""
from pathlib import Path
import struct
import sys
from cpu import b,run_fast,FPS,CLOCK_HZ
from bubble import cell
from status import Status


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


class Startup(Status):
    def __init__(self,name):
        table=[list(map(int,row.split())) for row in
               Path(__file__).with_name("breakrev-rgb.txt").read_text().splitlines()[:32]]
        super().__init__("offset",table)
        self.name=name
        self.hint_frames=[]
        self.bubble_frames=[]
        self.phase=None

    def poll(self,bus,cycle,remote_ready,log):
        frame=round(cycle*FPS/CLOCK_HZ)
        if bus.has_guest_osd() and bus.osd_config&(1<<24) and bus.osd_lmask&1:
            self.bubble_frames.append(frame)
        assert not (bus.osd_lmask|bus.osd_rmask)&256, "Reminder leaked into status"
        if bus.osd_alert:
            ctrl=bus.osd_alert
            assert ctrl>>31 and bus.osd_config&(1<<24) and bus.has_guest_osd()
            assert [cell(bus,j,0) for j in range(16,21)]==[
                "WARNING:", "PLEASE USE", "NEO AUTO TUNE", "TO ADJUST PHASE!", "PRESS 0 TO OPEN"]
            assert len(self.taps)>=7 and self.taps[:7]==[0,1,2,0,2,1,0]
            assert cell(bus,2)=="Phase offset?"
            assert ctrl==0x8135b72a, hex(ctrl)  # 3x, centered in 640x448
            self.hint_frames.append(frame)
        if bus.osd_rmask&2 and cell(bus,1).startswith("Phase "):
            self.phase=int(cell(bus,1)[6:8])
        assert not bus.osd_vu
        result=super().poll(bus,cycle,remote_ready,log)
        if self.name=="reacquire":
            if 310<=frame<370 or 490<=frame<550:
                bus.scan_status[0]&=~(1<<12)
            else:
                bus.scan_status[0]|=1<<12
        if self.name=="recovering":
            bus.scan_status[0]|=1<<14
        return result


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
    probe=Startup(name)
    probe.expected_phase=phase
    if profiles:  # Test records contain only phase data, no Wide Sync item.
        probe.expected_mode="Standard sync"
        probe.expected_sync="OFF"
    if name=="recovering": probe.expected_sync="ON - Recovered"
    check_panel=name in ("default","confirmed","short","saved-5s","off")
    run_fast(image,probe,folder,frames=740 if name=="reacquire" else 420 if check_panel else 315,cpu_image=cpu)
    if name=="reacquire":
        assert probe.taps==[0,1,2,0,2,1,0]*3,probe.taps
    if check_panel:
        frames=probe.bubble_frames
        expected={"short":2,"off":0}.get(name,5)
        assert abs(len(frames)/FPS-expected)<0.06,(name,len(frames))
        if frames:
            assert frames[-1]-frames[0]+1==len(frames) and frames[-1]<419
        print("Acquisition bubble",name,len(frames)/FPS,"seconds")
    assert bytes(cpu.bus.flash[0x100000:])==old
    assert phase==probe.phase,(name,phase,probe.phase)
    assert bool(probe.hint_frames)==show,(name,probe.hint_frames[:3])
    duration=(probe.hint_frames[-1]+1-probe.hint_frames[0])/FPS if show else 0
    if show:
        assert len(probe.hint_frames)==round(duration*FPS)
        assert abs(duration-3)<0.06,(name,duration)
    print("PASS",name,"phase",phase,"seconds",duration,flush=True)


if __name__=="__main__":
    image,root=map(Path,sys.argv[1:])
    slots={0:(4,0),2:(6,0)}
    cases=[("default",{}, {},16,True),("short",{}, {10:0},16,True),
           ("reacquire",{}, {},16,True),("recovering",{}, {},16,False),
           ("saved-5s",{}, {10:1},16,True),("off",{}, {10:3},16,False),
           ("confirmed",{0:(16,0x90)}, {},16,False),
           ("other-input",{0:(16,0xd0)}, {},16,True),
           ("saved",slots,{15:3},6,False),("disabled",slots,{14:0,15:3},4,False),
           ("missing",slots,{15:12},4,False),("invalid",slots,{15:255},4,False),
           ("absent-sd",slots,{15:128},4,False)]
    for case in cases:
        check(image,root,*case)
