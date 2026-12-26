"""Save the new 480p edge controls to modeled NOR and reboot from that profile."""
from pathlib import Path
import sys
import zipfile

from cpu import b, run_fast, FPS, CLOCK_HZ
from bubble import BACK, RIGHT
from frame_adjust import FrameCheck
import fast_session
from boot_last import WritableMachine, BASE_MACHINE, SIZE, SECTOR


class SaveFrame(FrameCheck):
    def __init__(self):
        super().__init__()
        self.saving = False
        self.saved = False

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        if not self.saving:
            result = super().poll(bus, cycle, remote_ready, log)
            if self.stop.is_set():
                self.stop.clear()
                self.saving = True
                self.keys = [BACK]*3 + [b.KEY_DOWN, b.KEY_OK, b.KEY_DOWN,
                                         RIGHT, b.KEY_OK, b.KEY_OK]
                self.next = frame + 20
            return result
        if frame >= self.next and remote_ready and self.keys:
            self.remote.put_nowait(self.keys.pop(0))
            self.next = frame + 18
        if not self.keys and frame >= self.next + 15:
            self.saved = bytes(bus.flash[0x110000:0x110008]).startswith(b'USRDATA')
            if self.saved: self.stop.set()
        return b.Controls.poll(self, bus, cycle, remote_ready, log)


class Reboot(b.Controls):
    def __init__(self):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.geometry = None

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        if frame >= 155:
            self.geometry = FrameCheck.geometry(bus)
            self.stop.set()
        return super().poll(bus, cycle, remote_ready, log)


if __name__ == '__main__':
    image, out = map(Path, sys.argv[1:3])
    backup = Path(sys.argv[3]) if len(sys.argv)>3 else None
    out.mkdir(parents=True, exist_ok=True)
    flash, meta = b.MODEL['inspect_ossc122_cpu_image'](image.read_bytes(), allow_custom_update=True)
    flash = bytearray(flash)
    if backup:
        with zipfile.ZipFile(backup) as z:
            original = z.read('flash.bin')
        assert len(original) == SIZE
        flash[0x100000:] = original[0x100000:]
    else:
        flash[0x100000:] = b'\xff'*(SIZE-0x100000)
        flash[0x100000:0x10000b] = b'USRDATA\x00\x01\x0c\x01'
        flash[SIZE-SECTOR:SIZE-SECTOR+11] = b'USRDATA\x00\x01\x00\x00'
    original = bytes(flash)
    fast_session.FirmwareMachine = WritableMachine
    try:
        cpu = b.MODEL['Ossc122CPU'](bytes(flash), meta, timer_scale=b.MODEL['FW122_GUI_TIMER_SCALE'])
        probe = SaveFrame()
        path = out/'save'; path.mkdir(exist_ok=True)
        run_fast(image, probe, path, frames=1050, cpu_image=cpu)
        assert probe.saved and not probe.keys, (probe.keys, probe.values)
        flash = bytes(WritableMachine.active.bus.flash)
        assert flash[0x100000:0x110000] == original[0x100000:0x110000]
        assert flash[SIZE-SECTOR:] == original[SIZE-SECTOR:]
        for item, value in ((78, 17), (79, 17), (80, 1), (81, 1), (82, 1), (83, 1)):
            signature = item.to_bytes(2,'little') + (124).to_bytes(2,'little') + b'\x01\x00' + bytes([value])
            assert signature in flash[0x110000:0x120000], (item, value)
        cpu = b.MODEL['Ossc122CPU'](flash, meta, timer_scale=b.MODEL['FW122_GUI_TIMER_SCALE'])
        reboot = Reboot()
        path = out/'reboot'; path.mkdir(exist_ok=True)
        run_fast(image, reboot, path, frames=220, cpu_image=cpu)
        assert reboot.geometry == (480,636,444,4,20,1,1,False), reboot.geometry
        print('PASS saved six edge controls; cold boot restores geometry; legacy sectors intact')
    finally:
        fast_session.FirmwareMachine = BASE_MACHINE
