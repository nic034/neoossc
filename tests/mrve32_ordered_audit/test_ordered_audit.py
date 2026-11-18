# -*- coding: utf-8 -*-
"""Synthetic ordered Avalon transaction audit, no hardware qualification."""
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest

m=SimpleNamespace(**runpy.run_path(str(Path(__file__).resolve().parents[2]/'tools'/'neoossc_riscv_bench.pyw')))
RESET=m.M9K_RESET_PC

class Bus:
    def __init__(self):
        self.memory=bytearray(m.RAM_SIZE)
        self.memory[0x80:0x88]=b'\x13\0\0\0'*2
        self.epcq=SimpleNamespace(csr_reads=0)
    def read(self,addr,width,*,fetch=False):
        if m.RAM_BASE<=addr and addr+width<=m.RAM_BASE+m.RAM_SIZE:
            return int.from_bytes(self.memory[addr-m.RAM_BASE:addr-m.RAM_BASE+width],'little')
        if addr==m.MMIO_BASE: return 0x55
        raise ValueError('unmodeled read')
    def write(self,addr,width,value):
        if m.RAM_BASE<=addr and addr+width<=m.RAM_BASE+m.RAM_SIZE: return
        if addr==m.MMIO_BASE: return
        raise ValueError('unmodeled write')
    def clock_guest(self,ticks):pass

class Reference:
    def __init__(self,ops):
        self.bus=Bus();self.pc=RESET;self.steps=0;self.x=[0]*16;self.ops=ops
    def step(self):
        if self.steps>=2:raise ValueError('unmodeled code')
        for kind,addr,width,value in self.ops:
            if kind=='R': self.bus.read(addr,width)
            else:self.bus.write(addr,width,value)
        self.pc+=4;self.steps+=1

class Engine:
    ops=()
    def __init__(self,ram_base,ram_size,clint_base,compressed):
        self.pc=RESET;self.instret=0;self.devices=[]
    def map_device(self,base,device,*,size):self.devices.append((base,size,device))
    def read_reg(self,n):return 0
    def step(self):
        for kind,addr,width,value in self.ops:
            for base,size,device in self.devices:
                if base<=addr<base+size:
                    if kind=='R':device.read(addr-base,width)
                    else:device.write(addr-base,width,value)
                    break
        self.pc+=4;self.instret+=1

class Tests(unittest.TestCase):
    def run_case(self,ext,ref):
        class E(Engine):ops=ext
        return m.run_differential(lambda:Reference(ref),steps=2,mrve=SimpleNamespace(Emulator=E))
    def test_same_order(self):
        ops=(('R',m.MMIO_BASE,4,0x55),('W',m.MMIO_BASE,4,0x42))
        self.assertNotEqual(self.run_case(ops,ops).status,'DIVERGED')
    def test_reverse_order_diverges(self):
        a=('R',m.MMIO_BASE,4,0x55);b=('W',m.MMIO_BASE,4,0x42)
        r=self.run_case((a,b),(b,a))
        self.assertEqual(r.status,'DIVERGED')
        self.assertIn('ordered Avalon',r.reason)
    def test_extra_mmio_read_diverges(self):
        r=self.run_case((('R',m.MMIO_BASE,4,0x55),),())
        self.assertEqual(r.status,'DIVERGED')
    def test_ram_read_not_peripheral(self):
        d=m.AvalonMappedDevice(Bus(),m.RAM_BASE,m.RAM_SIZE,event_log=[])
        self.assertEqual(d.read(0x80,4),0x13)
    def test_failed_read_not_logged(self):
        events=[];d=m.AvalonMappedDevice(Bus(),m.MMIO_BASE,m.MMIO_SIZE,event_log=events)
        with self.assertRaises(m.StopBeforeUnknown):d.read(4,4)
        self.assertEqual(events,[])
    def test_native_step_runtime_error_fails_closed(self):
        class ExplodingEngine(Engine):
            def step(self):
                raise RuntimeError('synthetic native decoder crash')
        r=m.run_differential(lambda:Reference(()),steps=2,
                             mrve=SimpleNamespace(Emulator=ExplodingEngine))
        self.assertEqual(r.status,'BLOCKED')
        self.assertEqual(r.retired,0)
        self.assertEqual(r.stopped_at,'0x%08x'%RESET)
        self.assertIn('External MRVE32 step error (RuntimeError)',r.reason)
        self.assertFalse(r.firmware_1_12_booted)
        self.assertFalse(r.flash_permission)
    def test_native_mapped_bus_fault_keeps_original_reason(self):
        class BadIOEngine(Engine):
            def step(self):
                for base,size,device in self.devices:
                    if base==m.MMIO_BASE:
                        device.read(4,4)
        r=m.run_differential(lambda:Reference(()),steps=2,
                             mrve=SimpleNamespace(Emulator=BadIOEngine))
        self.assertEqual(r.status,'BLOCKED')
        self.assertEqual(r.retired,0)
        self.assertIn('Unmodeled data read',r.reason)
        self.assertNotIn('External MRVE32 step error',r.reason)
    def test_native_step_error_after_mmio_write_still_blocks(self):
        class PartialEngine(Engine):
            def step(self):
                for base,size,device in self.devices:
                    if base==m.MMIO_BASE:
                        device.write(0,4,0x42)
                raise RuntimeError('synthetic failure after MMIO')
        r=m.run_differential(lambda:Reference(()),steps=2,
                             mrve=SimpleNamespace(Emulator=PartialEngine))
        self.assertEqual((r.status,r.retired),('BLOCKED',0))
        self.assertIn('synthetic failure after MMIO',r.reason)
        self.assertFalse(r.flash_permission)
    def test_flash_still_not_qualified(self):
        r=self.run_case((),())
        self.assertFalse(r.flash_permission)
        self.assertFalse(r.firmware_1_12_booted)

if __name__=='__main__':unittest.main()
