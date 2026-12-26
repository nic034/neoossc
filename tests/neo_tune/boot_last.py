"""Exercise Boot last save against a preserved legacy flash in a modeled NOR.

This test is the only one that enables simulated flash programming. No JTAG
or physical flash is accessed. An optional .dump archive supplies real sectors.
"""
from pathlib import Path
import sys
import zipfile
from unicorn import UC_HOOK_MEM_WRITE, UC_PROT_ALL
from cpu import b, CLOCK_HZ, FPS
import fast_session
from fast_session import run_fast

SIZE = 2 * 1024 * 1024
SECTOR = 65536
FLASH_BASE = 0x02000000
MENU = b.KEY_MENU
DOWN, UP, OK = b.KEY_DOWN, b.KEY_UP, b.KEY_OK
BASE_MACHINE = fast_session.FirmwareMachine


class WritableMachine(BASE_MACHINE):
    active = None

    def __init__(self, firmware, *, cpu_image=None):
        super().__init__(firmware, cpu_image=cpu_image)
        WritableMachine.active = self
        bus = self.bus
        bus.flash = bytearray(bus.flash)
        self.events = []
        self.erase_addr = None
        self.cpu.mem_protect(FLASH_BASE, SIZE, UC_PROT_ALL)

        def programmed(_uc, _access, address, size, value, _user):
            if not FLASH_BASE <= address < FLASH_BASE + SIZE:
                return
            offset = address - FLASH_BASE
            data = value.to_bytes(size, 'little')
            assert all(old & new == new for old, new in zip(bus.flash[offset:offset+size], data)), 'NOR programming needs an erase'
            bus.flash[offset:offset+size] = data
            self.events.append(('program', offset, size))

        self.cpu.hook_add(UC_HOOK_MEM_WRITE, programmed, begin=FLASH_BASE, end=FLASH_BASE + SIZE-1)

        def csr(address, value):
            if address == 0x20130 and value is None:
                return bus.flash_status or 0
            if address == 0x2011c:
                assert value in (0x06, 0x1001, 0x1805, 0x04, 0x03d8), hex(value)
                bus.flash_command = value
            elif address == 0x20124:
                self.erase_addr = value
            elif address == 0x20128:
                assert bus.flash_command == 0x1001 and value in (0, 0x5c)
                bus.flash_status_payload = value
            elif address == 0x20120:
                assert value == 1
                command = bus.flash_command
                if command == 0x06:
                    bus.flash_wren = True
                elif command == 0x1001:
                    assert bus.flash_wren
                    bus.flash_status = bus.flash_status_payload
                    bus.flash_wren = False
                elif command == 0x1805:
                    bus.flash_readback = bus.flash_status or 0
                elif command == 0x04:
                    bus.flash_wren = False
                elif command == 0x03d8:
                    assert bus.flash_wren and bus.flash_status == 0
                    assert self.erase_addr is not None and self.erase_addr % SECTOR == 0
                    start = self.erase_addr
                    assert SIZE-SECTOR*15 <= start < SIZE-SECTOR
                    erased = b'\xff'*SECTOR
                    bus.flash[start:start+SECTOR] = erased
                    self.cpu.mem_write(FLASH_BASE+start, erased)
                    self.events.append(('erase', start, SECTOR))
                    bus.flash_wren = False
                else:
                    raise AssertionError(f'Unexpected flash command {command}')
            else:
                raise AssertionError(f'Unexpected CSR {address:x} {value}')
            return None
        bus.flash_csr = csr


class Toggle(b.Controls):
    def __init__(self, want):
        super().__init__(("OSSC fw. 1.22n4s", "Nic034 / Delta I"), (), (264, False, 59.59))
        self.want = want
        self.keys = [MENU]+[DOWN]*4+[OK]+[UP]*3+[OK]
        self.next = 130
        self.done = False
        self.seen_before = None

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle*FPS/CLOCK_HZ)
        result = super().poll(bus, cycle, remote_ready, log)
        row1, row2 = (s.strip() for s in bus.lcd.lines())
        if row1 == 'Boot last save' and row2 in ('On  OK to change', 'Off OK to change'):
            self.seen_before = row2
        if frame >= self.next and remote_ready and self.keys:
            self.remote.put_nowait(self.keys.pop(0))
            self.next = frame + 16
        if not self.keys and row1 == 'Boot last save' and row2 == f'{self.want} - saved':
            self.done = True
            self.stop.set()
        return result


def run(image, out, backup=None):
    flash, meta = b.MODEL['inspect_ossc122_cpu_image'](image.read_bytes(), allow_custom_update=True)
    flash = bytearray(flash)
    if backup:
        with zipfile.ZipFile(backup) as z:
            stock = z.read('flash.bin')
        assert len(stock) == SIZE
        flash[0x100000:] = stock[0x100000:]
    else:
        flash[0x100000:] = b'\xff'*(SIZE-0x100000)
        flash[0x100000:0x10000b] = b'USRDATA\x00\x01\x0c\x01'
        flash[SIZE-SECTOR:SIZE-SECTOR+11] = b'USRDATA\x00\x01\x00\x00'
    original = bytes(flash)
    fast_session.FirmwareMachine = WritableMachine
    try:
        for n, value in enumerate(('Off','On')):
            cpu = b.MODEL['Ossc122CPU'](bytes(flash), meta, timer_scale=b.MODEL['FW122_GUI_TIMER_SCALE'])
            probe = Toggle(value)
            (out/str(n)).mkdir(parents=True, exist_ok=True)
            run_fast(image, probe, out/str(n), frames=450, cpu_image=cpu)
            assert probe.done and not probe.keys, (value, probe.keys, probe.seen_before)
            print('PASS toggle', value, 'previous', probe.seen_before, flush=True)
            flash = bytearray(WritableMachine.active.bus.flash)
            assert flash[0x100000:0x110000] == original[0x100000:0x110000]
            assert flash[SIZE-SECTOR:] == original[SIZE-SECTOR:]
            changed = [i for i in range(16) if flash[0x100000+i*SECTOR:0x110000+i*SECTOR] != original[0x100000+i*SECTOR:0x110000+i*SECTOR]]
            assert changed == [14], changed
            assert flash[0x100000+14*SECTOR:][:8] == b'NEOBOOT\x00'
            assert any(e[0]=='erase' and e[1]==0x100000+14*SECTOR for e in WritableMachine.active.events)
            print('PASS legacy sectors preserved; only slot 14 changed', flush=True)
    finally:
        fast_session.FirmwareMachine = BASE_MACHINE


if __name__ == '__main__':
    image, out = map(Path, sys.argv[1:3])
    out.mkdir(parents=True, exist_ok=True)
    run(image, out, Path(sys.argv[3]) if len(sys.argv)>3 else None)
