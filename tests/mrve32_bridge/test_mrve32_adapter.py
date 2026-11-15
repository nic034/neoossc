"""Contract tests for optional mrve32 bridge (NOT a CPU conformance suite)."""
import runpy
from pathlib import Path
from types import SimpleNamespace
import unittest

# Test the actual single-file embedded bridge, not a duplicate standalone adapter.
REPO = Path(__file__).resolve().parents[2]
m = SimpleNamespace(**runpy.run_path(str(REPO / 'tools' / 'neoossc_riscv_bench.pyw')))


class KnownOnlyBus:
    def __init__(self, program=b'', address=m.M9K_RESET_PC):
        self.mem = bytearray(m.RAM_SIZE)
        self.known = bytearray(m.RAM_SIZE)
        self.loaded = bytearray(m.RAM_SIZE)
        off = address - m.RAM_BASE
        self.mem[off:off+len(program)] = program
        self.known[off:off+len(program)] = b'\x01' * len(program)
        self.loaded[off:off+len(program)] = b'\x01' * len(program)
        self.clock = 0
        self.epcq = SimpleNamespace(csr_reads=0)
        self.flash = None

    def read(self, addr, width, *, fetch=False):
        if addr == 0x20108 and width == 4 and not fetch:
            self.epcq.csr_reads += 1
            return 0x15
        if addr >= m.XIP_BASE and addr < m.XIP_BASE + m.XIP_SIZE:
            raise RuntimeError('XIP unmapped')
        if not m.RAM_BASE <= addr or addr + width > m.RAM_BASE + m.RAM_SIZE:
            raise RuntimeError('Unimplemented MMIO: %08x' % addr)
        off = addr - m.RAM_BASE
        mask = self.loaded if fetch else self.known
        if 0 in mask[off:off+width]:
            raise RuntimeError('Uninitialized ' + ('instruction' if fetch else 'data'))
        return int.from_bytes(self.mem[off:off+width], 'little')

    def write(self, addr, width, value):
        if not m.RAM_BASE <= addr or addr + width > m.RAM_BASE + m.RAM_SIZE:
            raise RuntimeError('Writes refused outside RAM')
        off = addr - m.RAM_BASE
        self.mem[off:off+width] = value.to_bytes(width, 'little')
        self.known[off:off+width] = b'\x01' * width
        self.loaded[off:off+width] = b'\x01' * width

    def clock_guest(self, ticks):
        self.clock += ticks


class FakeEmulator:
    """Only the mrve32 public API contract for two test NOPs; not a CPU."""
    def __init__(self, ram_base, ram_size, clint_base, compressed):
        assert (ram_base,ram_size,clint_base,compressed) == (0xf0000000,4096,None,True)
        self.pc = ram_base
        self.instret = 0
        self.devices = {}

    def map_device(self, base, device, *, size):
        assert base not in self.devices
        self.devices[base] = (device,size)

    def read_reg(self, reg):
        return 0

    def step(self):
        for base,(device,size) in self.devices.items():
            if base <= self.pc < base+size:
                # Real engine decodes and executes. This fake explicitly permits NOP only.
                assert device.read(self.pc-base,4) == 0x00000013
                self.pc += 4
                self.instret += 1
                return None
        raise RuntimeError('Fake CPU PC is unmapped')


FakeMRVE32 = SimpleNamespace(Emulator=FakeEmulator)


class Tests(unittest.TestCase):
    def test_original_nop(self):
        m.check_rv32e_instruction(0x00000013,4)

    def test_invalid_RV32E_32bit_registers(self):
        vectors=[0x00000813, # addi x16, x0, 0
                 0x00080093, # addi x1, x16, 0
                 0x01000033, # add x0, x0, x16
                 0x01002023] # sw x16, 0(x0)
        for x in vectors:
            with self.subTest(word=hex(x)), self.assertRaises(m.CompatibilityError):
                m.check_rv32e_instruction(x,4)

    def test_forbid_atomic_and_float(self):
        for x in (0x0000202f,0x00000053,0x00000000):
            with self.subTest(word=hex(x)),self.assertRaises(m.CompatibilityError):
                m.check_rv32e_instruction(x,4)

    def test_allow_rv32e_c_jal_and_upper_halfword_target(self):
        m.check_rv32e_instruction(0x2005,2)
        m.check_rv32e_instruction(0x8082,2)
        m.check_rv32e_instruction(0x0000,2)  # illegal instruction forwarded to engine
        m.check_rv32e_instruction(0x06d0406f,4)  # actual j 0x14966

    def test_forbid_compressed_high_register(self):
        for h in (0x0801, # c.addi x16, 0
                  0x8802, # c.mv x16, x0 or c.jr x16
                  0xc042): # c.swsp x16, 0(sp) (rs2 bits[6:2] = 16)
            with self.subTest(word=hex(h)), self.assertRaises(m.CompatibilityError):
                m.check_rv32e_instruction(h,2)

    def test_prefetch_halfword_not_known(self):
        bus=KnownOnlyBus(b'\x13\x00') # lower half of a 32-bit nop only
        with self.assertRaisesRegex(m.StopBeforeUnknown,'Unverified fetch'):
            m.fetch_checked(bus,m.M9K_RESET_PC)

    def test_prefetch_cross_4byte_boundary(self):
        bus=KnownOnlyBus(b'\x13\x00\x00\x00')
        self.assertEqual((0x13,4),m.fetch_checked(bus,m.M9K_RESET_PC))
        with self.assertRaises(m.StopBeforeUnknown):
            m.fetch_checked(bus,m.M9K_RESET_PC+4)

    def test_mapped_bus_forwards_reads_and_denies_flash_write(self):
        bus=KnownOnlyBus(b'\x13\x00\x00\x00')
        dev=m.AvalonMappedDevice(bus,m.RAM_BASE,m.RAM_SIZE)
        self.assertEqual(dev.read(0x80,4),0x13)
        dev.write(0x90,1,0x6b)
        self.assertEqual(dev.read(0x90,1),0x6b)
        flash=m.AvalonMappedDevice(bus,m.XIP_BASE,m.XIP_SIZE)
        with self.assertRaisesRegex(m.StopBeforeUnknown,'read'):
            flash.read(0,4)
        with self.assertRaisesRegex(m.StopBeforeUnknown,'write'):
            flash.write(0,4,0)

    def test_external_map_setup(self):
        bus=KnownOnlyBus()
        emu=m.new_external_machine(bus,FakeMRVE32)
        self.assertEqual(emu.pc,m.M9K_RESET_PC)
        self.assertEqual(set(emu.devices),{m.RAM_BASE,m.MMIO_BASE,m.XIP_BASE})
        self.assertEqual(emu.devices[m.XIP_BASE][1],m.XIP_SIZE)

    def test_independent_differential_stub_stops_only_on_missing_memory(self):
        def factory():
            bus=KnownOnlyBus(b'\x13\0\0\0'*2)
            class Ref:
                def __init__(self):
                    self.bus=bus;self.pc=m.M9K_RESET_PC;self.steps=0;self.x=[0]*16
                def step(self):
                    word,size=m.fetch_checked(self.bus,self.pc)
                    assert (word,size)==(0x13,4)
                    self.pc+=4;self.steps+=1
            return Ref()
        r=m.run_differential(factory,steps=10,mrve=FakeMRVE32)
        self.assertEqual((r.status,r.retired,r.pc,r.reference_retired),('BLOCKED',2,'0x00010088',2))
        self.assertTrue(r.same_checkpoint)
        self.assertFalse(r.flash_permission)
        self.assertFalse(r.firmware_1_12_booted)
        self.assertFalse(r.fpga_hdmi_qualified)

    def test_independent_mismatch_is_reported(self):
        def factory():
            bus=KnownOnlyBus(b'\x13\0\0\0'*2)
            class Ref:
                def __init__(self):
                    self.bus=bus;self.pc=m.M9K_RESET_PC;self.steps=0;self.x=[0]*16
                def step(self):
                    self.pc+=8;self.steps+=1  # deliberately wrong
            return Ref()
        r=m.run_differential(factory,steps=10,mrve=FakeMRVE32)
        self.assertEqual(r.status,'DIVERGED')
        self.assertFalse(r.same_checkpoint)

    def test_executable_unknown_data_stays_rejected(self):
        bus=KnownOnlyBus()
        off=m.M9K_RESET_PC - m.RAM_BASE
        bus.known[off:off+4]=b'\x01'*4
        with self.assertRaises(m.StopBeforeUnknown):
            m.fetch_checked(bus,m.M9K_RESET_PC)

    def test_invalid_budget(self):
        with self.assertRaises(ValueError):
            m.run_differential(lambda:None,steps=0,mrve=FakeMRVE32)
        with self.assertRaises(ValueError):
            m.run_differential(lambda:None,steps=1_000_001,mrve=FakeMRVE32)


if __name__ == '__main__':unittest.main()
