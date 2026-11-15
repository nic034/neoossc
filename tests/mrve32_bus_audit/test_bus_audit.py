# -*- coding: utf-8 -*-
"""Regression: write-side-effect correctness, not a hardware qualification.

Run on the real single-file bench in a GitHub checkout. NEOOSSC_V27_MODULE may
point to a locally patched adapter when testing the standalone patch package.
"""
import importlib.util
import os
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest

TARGET=os.environ.get('NEOOSSC_V27_MODULE')
if TARGET:
    path=Path(TARGET)
else:
    path=Path(__file__).resolve().parents[2] / 'tools/neoossc_riscv_bench.pyw'
if not path.is_file():
    raise RuntimeError('NeoOSSC v0.27 module missing: '+str(path))
if path.suffix.lower()=='.pyw':
    m=SimpleNamespace(**runpy.run_path(str(path)))
else:
    import sys
    spec=importlib.util.spec_from_file_location('neoossc_v27_under_test',path)
    mod=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=mod
    spec.loader.exec_module(mod)
    m=mod

RESET=m.M9K_RESET_PC


class Bus:
    def __init__(self):
        self.memory=bytearray(m.RAM_SIZE)
        self.loaded=bytearray(m.RAM_SIZE)
        self.known=bytearray(m.RAM_SIZE)
        self.memory[0x80:0x88]=b'\x13\0\0\0'*2
        self.loaded[0x80:0x88]=b'\1'*8
        self.known[0x80:0x88]=b'\1'*8
        self.writes=[]
        self.epcq=SimpleNamespace(csr_reads=0)
        self.clocks=0

    def read(self, addr, width, *, fetch=False):
        if not m.RAM_BASE <= addr or addr+width>m.RAM_BASE+m.RAM_SIZE:
            raise ValueError('No MMIO/flash read: %x'%addr)
        off=addr-m.RAM_BASE
        mask=self.loaded if fetch else self.known
        if 0 in mask[off:off+width]:
            raise ValueError('Uninitialized '+('instruction' if fetch else 'data'))
        return int.from_bytes(self.memory[off:off+width],'little')

    def write(self, addr, width, val):
        if width not in (1,2,4) or not m.RAM_BASE<=addr or addr+width>m.RAM_BASE+m.RAM_SIZE:
            raise ValueError('MMIO and flash write forbidden')
        off=addr-m.RAM_BASE
        self.memory[off:off+width]=int(val&((1<<(width*8))-1)).to_bytes(width,'little')
        self.loaded[off:off+width]=b'\1'*width
        self.known[off:off+width]=b'\1'*width
        self.writes.append((addr,width,val&((1<<(width*8))-1)))

    def clock_guest(self, ticks):self.clocks+=ticks


class SyntheticReference:
    def __init__(self, writes_per_instruction=()):
        self.bus=Bus();self.pc=RESET;self.steps=0;self.x=[0]*16
        self.ops=list(writes_per_instruction)
    def step(self):
        if self.pc>=RESET+8:raise ValueError('unknown')
        if self.ops:
            for addr,width,value in self.ops[min(self.steps,len(self.ops)-1)]:
                self.bus.write(addr,width,value)
        self.pc+=4;self.steps+=1


class FakeExternalCPU:
    """Tiny synthetic opcode runner only for validating bus audit behavior."""
    stores = ()
    def __init__(self, ram_base,ram_size,clint_base,compressed):
        assert ram_base==0xf0000000 and ram_size==4096 and clint_base is None and compressed is True
        self.pc=ram_base;self.instret=0;self.devices=[]
    def map_device(self,base,device,*,size):
        self.devices.append((base,size,device))
    def read_reg(self,n):return 0
    def step(self):
        for address,width,value in self.stores:
            for base,size,device in self.devices:
                if base <= address < base+size:
                    device.write(address-base,width,value)
                    break
        self.pc+=4;self.instret+=1


class Tests(unittest.TestCase):
    def _run(self, external=(), reference=(), steps=4, compare=True):
        class Engine(FakeExternalCPU):stores=external
        engine_module=SimpleNamespace(Emulator=Engine)
        return m.run_differential(lambda:SyntheticReference(reference),steps=steps,mrve=engine_module,compare_reference=compare)

    def test_clean_nops_match(self):
        r=self._run()
        self.assertEqual((r.status,r.retired,r.pc),('BLOCKED',2,'0x00010088'))
        self.assertTrue(r.same_checkpoint)

    def test_hidden_ram_store_now_diverges_even_if_pc_and_regs_match(self):
        r=self._run(external=((RESET+0x90,4,0xdeadbeef),))
        self.assertEqual((r.status,r.retired),('DIVERGED',1))
        self.assertIn('Avalon write mismatch',r.reason)
        self.assertFalse(r.same_checkpoint)

    def test_identical_ram_stores_match(self):
        writes=((RESET+0x90,4,0x11223344),)
        r=self._run(external=writes,reference=(writes,))
        self.assertEqual((r.status,r.retired),('BLOCKED',2))
        self.assertTrue(r.same_checkpoint)

    def test_equal_bytes_different_access_width_is_not_equivalent(self):
        r=self._run(external=((RESET+0x90,4,0x1234),),
                    reference=(((RESET+0x90,2,0x1234),),))
        self.assertEqual(r.status,'DIVERGED')
        self.assertIn('write mismatch',r.reason)

    def test_different_store_order_detected(self):
        a=(RESET+0x90,4,11);b=(RESET+0x94,4,22)
        r=self._run(external=(a,b),reference=((b,a),))
        self.assertEqual(r.status,'DIVERGED')

    def test_successful_write_only_is_recorded(self):
        bus=Bus();events=[]
        d=m.AvalonMappedDevice(bus,m.RAM_BASE,m.RAM_SIZE,write_log=events)
        d.write(0x90,4,0xabcdef12)
        self.assertEqual(events,[(m.RAM_BASE+0x90,4,0xabcdef12)])
        with self.assertRaises(m.StopBeforeUnknown):d.write(-1,4,0)
        self.assertEqual(len(events),1)

    def test_flash_write_refused_and_never_logged(self):
        bus=Bus();events=[]
        d=m.AvalonMappedDevice(bus,m.XIP_BASE,m.XIP_SIZE,write_log=events)
        with self.assertRaisesRegex(m.StopBeforeUnknown,'write'):
            d.write(0,4,0)
        self.assertEqual(events,[])

    def test_native_engine_with_no_reference_does_not_invent_comparison(self):
        r=self._run(compare=False)
        self.assertEqual((r.status,r.retired),('BLOCKED',2))
        self.assertIsNone(r.same_checkpoint)

    def test_mismatched_stores_stop_at_first_instruction(self):
        r=self._run(external=((RESET+0x90,1,123),))
        self.assertEqual(r.retired,1)
        self.assertEqual(r.reference_retired,1)
        self.assertEqual(r.pc,'0x00010084')

    def test_rv32e_register_limit_preserved(self):
        m.check_rv32e_instruction(0x00000013,4)
        with self.assertRaises(m.CompatibilityError):
            m.check_rv32e_instruction(0x00000813,4)

    def test_reference_comparator_does_not_enable_flash(self):
        r=self._run()
        self.assertFalse(r.flash_permission)
        self.assertFalse(r.firmware_1_12_booted)
        self.assertFalse(r.fpga_hdmi_qualified)


if __name__=='__main__':unittest.main()
