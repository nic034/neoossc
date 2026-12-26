"""Timed Signal Check regressions using the compiled menu and modeled RGBS."""
from pathlib import Path
import sys
from cpu import b, run_fast, FPS, CLOCK_HZ
from bubble import cell, RIGHT, BACK

class Signal(b.Controls):
    def __init__(self, seconds, folder):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.60))
        self.seconds, self.folder = seconds, folder
        self.start = None
        self.times = []
        self.done = False
        self.last = None
        self.selected = False

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        if frame == 130:
            for k in (b.KEY_MENU, b.KEY_UP):
                self.remote.put_nowait(k)
        rows = tuple(t.strip() for t in bus.lcd.lines())
        if frame >= 130 and not self.selected and rows[0] in ('Diagnostics >', 'Diagnostics'):
            self.selected = True
            if rows[0] == 'Diagnostics >':
                self.remote.put_nowait(b.KEY_OK)
            for key in (RIGHT,)*(5,30,60).index(self.seconds) + (b.KEY_OK,):
                self.remote.put_nowait(key)
        if self.last!=rows:
            print(frame,rows,flush=True)
            self.last=rows
        if rows[1]==f'Capturing {self.seconds}s' and self.start is None:
            self.start=frame
        if rows[1]=='OK QR   > RETEST' and self.start is not None:
            elapsed = frame-self.start
            assert abs(elapsed-self.seconds*FPS)<=4, (elapsed,self.seconds)
            assert bus.osd_lmask == bus.osd_rmask == (1<<21)-1
            assert not (bus.osd_config & (1<<25))
            assert cell(bus,1) == f'{self.seconds} sec snapshot'
            assert cell(bus,3).startswith('STABLE') and cell(bus,3).endswith('\x03\x03')
            assert cell(bus,6).startswith('59.60 Hz') and cell(bus,7).startswith('15.73 kHz')
            assert cell(bus,8).startswith('4.52 us') and cell(bus,8).endswith('-')
            assert cell(bus,11).startswith('None seen')
            assert not bus.pio_output >> 25
            (self.folder/'screen.chars').write_text(' '.join(map(str,bus.osd_chars[:21*32]))+' '+str(bus.osd_colors))
            (self.folder/'config').write_text(str(bus.osd_config))
            self.times.append(elapsed)
            self.start=None
            self.remote.put_nowait(RIGHT if self.seconds==5 and len(self.times)==1 else BACK)
        if self.times and rows[0] in ('Diagnostics', 'Signal Check') and f'{self.seconds}s test' in rows[1]:
            self.done=True
            self.stop.set()
        result=super().poll(bus, cycle, remote_ready, log)
        bus.scan_status[0] |= 1<<13
        bus.scan_status[1]=(122<<20) | 453014
        return result

if __name__=='__main__':
    firmware, out=map(Path,sys.argv[1:3])
    for seconds in map(int,sys.argv[3:] or [5,30,60]):
        folder=out/str(seconds)
        folder.mkdir(parents=True,exist_ok=True)
        probe=Signal(seconds,folder)
        run_fast(firmware,probe,folder,frames=460+max(10,seconds)*FPS)
        assert probe.done and len(probe.times)==(2 if seconds==5 else 1)
        print('PASS',seconds,probe.times)
