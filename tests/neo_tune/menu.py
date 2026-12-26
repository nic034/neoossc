"""Remote-only smoke test of the compact home screen, help and profile guards."""
from pathlib import Path
import sys
from cpu import b, run_fast, FPS, CLOCK_HZ
from fast_session import rgb_preview
from bubble import cell, RIGHT, BACK

ZERO, LEFT = 0x3ec9, 0x3ead
HOME = ['Video input >', 'AES Wide Sync >', 'Neo Auto Tune', 'Picture >',
        'Profiles >', 'Advanced >', 'Resolution', 'Diagnostics >']
HOME_MASK = (1 << len(HOME)) - 1


class Menu(b.Controls):
    def __init__(self, path, boot_enabled=True):
        self.boot_hint = "On  OK to change" if boot_enabled else "Off OK to change"
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.path = path
        self.actions = [
            (b.KEY_MENU, 'home'), (b.KEY_DOWN, 'wide'), (b.KEY_OK, 'sync'),
            (BACK, 'wide'), (b.KEY_DOWN, 'phase'), (RIGHT, 'aes'), (RIGHT, 'cps'),
            (b.KEY_OK, 'blocked'), (b.KEY_DOWN, 'leave'), (b.KEY_DOWN, 'profiles'),
            (b.KEY_OK, 'load'), (b.KEY_UP, 'reset'), (b.KEY_UP, 'link'),
            (b.KEY_UP, 'boot'), (b.KEY_DOWN, 'link'), (b.KEY_DOWN, 'reset'),
            (b.KEY_DOWN, 'load'), (b.KEY_DOWN, 'save'), (b.KEY_OK, 'confirm'),
            (BACK, 'cancel'), (BACK, 'profiles'), (b.KEY_DOWN, 'expert'),
            (b.KEY_OK, 'advanced'), (BACK, 'expert'), (BACK, 'closed'), (ZERO, 'phase'),
            (BACK, 'closed')]
        self.next = 130
        self.last = None

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        if frame == 126:
            self.initial = self.settings(bus)
        if frame >= self.next and remote_ready:
            if self.last:
                self.check(bus, self.last)
                self.last = None
            if self.actions:
                key, self.last = self.actions.pop(0)
                self.remote.put_nowait(key)
                self.next = frame + 16
        return super().poll(bus, cycle, remote_ready, log)

    @staticmethod
    def settings(bus):
        return tuple(bus.scan_regs[3:6]), bus.chips['TVP7002'].registers[0, 4], bytes(bus.flash[0x100000:])

    def check(self, bus, step):
        lcd = tuple(s.strip() for s in bus.lcd.lines())
        print(step, lcd, hex(bus.osd_lmask), flush=True)
        assert not bus.pio_output >> 25 and self.settings(bus) == self.initial, step
        if step == 'closed':
            assert not bus.osd_config & 4
            return
        assert bus.osd_config & 4
        if step in ('phase', 'aes', 'cps', 'blocked'):
            assert lcd[0] == 'Neo Auto Tune'
            pos = bus.osd_lmask.bit_length()-4
            assert pos > len(HOME) and bus.osd_lmask == bus.osd_rmask == (HOME_MASK | (15 << pos))
            assert cell(bus, pos, 0) == 'NEO AUTO TUNE'
            assert cell(bus, pos+1) == {'phase':'Keep sample rate','aes':'384 clocks/line',
                                        'cps':'512 clocks/line','blocked':'512 clocks/line'}[step]
            assert cell(bus,pos+3) == ('Need 262p CPS2' if step in ('cps','blocked') else 'OK: pause guide')
            if step == 'phase':
                assert cell(bus,pos+1,0) == 'Recommended'
                assert bus.osd_config & (1<<26)
                assert cell(bus,10,0)=='DELTA ISLAND'
                (self.path/'help.chars').write_text(' '.join(map(str,bus.osd_chars))+' '+str(bus.osd_colors))
                (self.path/'help.cfg').write_text(f'{bus.osd_config} {bus.osd_lmask}')
            if step == 'blocked': assert lcd[1] == 'Need 262p CPS2'
        if step in ('home','wide','leave','profiles','expert'):
            assert [cell(bus,i,0) for i in range(len(HOME))] == HOME
            assert bus.osd_lmask == bus.osd_rmask == HOME_MASK
            assert cell(bus,1) == 'AES wide 264p'
        if step == 'sync': assert cell(bus,1) == 'Selected'
        if step == 'advanced': assert cell(bus,6,0) == 'Firmware >'
        if step in ('load','reset','link','boot','save','confirm','cancel'):
            assert cell(bus,4,0) == 'Boot last save'
            assert bus.osd_rmask & (1<<4) and cell(bus,4) == self.boot_hint
            if step == 'boot': assert lcd == ('Boot last save',self.boot_hint)
        if step == 'confirm': assert lcd == ('Save profile','OK to save 0')
        if step == 'cancel': assert lcd[0] == 'Save profile' and 'OK to' not in lcd[1]
        raster = rgb_preview((20, 32, 54), (), 0, 0, 0)
        data = b.MODEL['composite_guest_osd'](raster, bus, 640, 448)
        (self.path/(step+'.ppm')).write_bytes(data)


if __name__ == '__main__':
    firmware, folder = map(Path, sys.argv[1:])
    folder.mkdir(parents=True, exist_ok=True)
    probe = Menu(folder)
    run_fast(firmware, probe, folder, frames=610)
    assert not probe.actions and not probe.last
    from startup import boot
    disabled = Menu(folder, boot_enabled=False)
    disabled.actions = disabled.actions[:15]
    run_fast(firmware, disabled, folder, frames=405, cpu_image=boot(firmware, {}, {14:0}))
    assert not disabled.actions and not disabled.last
    print('PASS home, sync, three help panels, early rejection, cancel, shortcut')
