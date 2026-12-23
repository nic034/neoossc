"""Start with a synthetic 1.22 slot and cancel a running phase search."""
from pathlib import Path
import struct
import sys
from cpu import Probe, b, run_fast


def check(firmware, folder, phase):
    flash, meta = b.MODEL["inspect_ossc122_cpu_image"](
        firmware.read_bytes(), allow_custom_update=True)
    # 1.22 RISC-V ABI, profile item 0 v120, 43 mode_data_t records.
    start = flash.index(b"1600x240\0")
    table = bytearray(flash[start:start+43*44])
    offset = table.index(b"NG 320x224\0")
    assert offset % 44 == 0 and table[offset+32] == 16
    table[offset+32] = phase
    header = struct.pack("<8s14sBBHHH", b"USRDATA", b"Phase test", 1, 1, 0, 120, len(table))
    slot = header + table
    data = bytearray(flash)
    data[0x100000:0x100000+len(slot)] = slot
    cpu = b.MODEL["Ossc122CPU"](bytes(data), meta, timer_scale=b.MODEL["FW122_GUI_TIMER_SCALE"])
    rows = Path(__file__).with_name("breakrev-rgb.txt").read_text().splitlines()[:32]
    probe = Probe([list(map(int, row.split())) for row in rows], "cancel")
    probe.home_tune = True
    folder.mkdir(parents=True, exist_ok=True)
    run_fast(firmware, probe, folder, frames=360, cpu_image=cpu)
    actual = round(((probe.h >> 28)*32 + probe.adc)/(((probe.h >> 24) & 15)+1)) & 31
    assert probe.changes and probe.phases[0] == phase == actual, (phase, probe.phases, actual)
    assert cpu.bus.flash[0x100000:] == data[0x100000:]
    print("PASS profile", phase, "restored after cancel, slot unchanged")


if __name__ == "__main__":
    image, root = map(Path, sys.argv[1:])
    for value in (4, 6):
        check(image, root/str(value), value)
