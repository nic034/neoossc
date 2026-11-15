"""ELF load rejection must be atomic; fixtures are synthetic, not stock firmware."""
import json
from pathlib import Path
import runpy
import struct
import tempfile

ROOT = Path(__file__).resolve().parents[2]
n = runpy.run_path(str(ROOT/'tools/neoossc_nios2_bench.pyw'), run_name='elf_loader_test')

def image(*, size=4, memsize=8, entry=0x10000, paddr=0x10000,
          flags=5, align=4, version=1, ehsize=52):
    ident = b'\x7fELF\x01\x01\x01'+bytes(9)
    header = struct.pack('<16sHHIIIIIHHHHHH', ident, 2, 113, version,
                         entry, 52, 0, 0, ehsize, 32, 1, 0, 0, 0)
    ph = struct.pack('<IIIIIIII', 1, 84, 0x10000, paddr, size, memsize, flags, align)
    return header+ph+b'\x3a\x88\x01\x00'[:size]

def main():
    bus=n['Nios2Bus']() if 'Nios2Bus' in n else n['Nios2CPU']().bus
    cases = [dict(size=1), dict(size=3), dict(entry=0x10004),
             dict(flags=4), dict(paddr=0x10004), dict(align=3),
             dict(align=8), dict(version=2), dict(ehsize=51)]
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/'guest.elf'
        path.write_bytes(image())
        assert bus.load_elf32(path)==(0x10000,1)
        assert bus.peek(0x10004,4)==bytes(4)
        assert bytes(bus.ram_loaded[:8])==b'\x01'*8
        for kw in cases:
            before=(bytes(bus.ram),bytes(bus.ram_loaded),bytes(bus.flash))
            path.write_bytes(image(**kw))
            try: bus.load_elf32(path)
            except n['Nios2Fault']: pass
            else: raise AssertionError('invalid ELF accepted: '+repr(kw))
            assert before==(bytes(bus.ram),bytes(bus.ram_loaded),bytes(bus.flash))
        path.write_bytes(image(paddr=0))
        assert bus.load_elf32(path)==(0x10000,1)
    print(json.dumps(dict(status='PASS',rejected_cases=len(cases),
                         atomic_rejection=True,stock_firmware_booted=False)))

if __name__=='__main__': main()
