#!/usr/bin/env python3
"""Host-only regression tests for the OSSC 1.12 Nios II virtual bench.

This checks a synthetic Nios II guest workload. It does not validate the actual
OSSC firmware's ability to boot or prove timing/FPGA/HDMI functionality.
"""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / 'tools' / 'neoossc_nios2_bench.pyw'


def command(*flags):
    proc = subprocess.run([sys.executable, str(BENCH), *flags],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, timeout=45, check=True)
    return json.loads(proc.stdout)


def main():
    suite = command('--selftest')
    assert suite['machine_instruction_test']['executed_instructions'] == 15
    assert suite['machine_instruction_test']['guest_lcd_instr'] == 157
    assert suite['source_menu_test']['stock_items'] == 115
    assert suite['source_menu_test']['menus'] == 12
    assert suite['extended_isa_mmio']['ihex'] == 'valid + corrupt checked'
    assert suite['i2c_guest_transactions']['unknown_register'] == 'fail-closed'

    lcd = command('--demo-lcd')
    assert lcd['NOT_full_firmware_boot'] is True
    assert lcd['instructions_executed'] == 157
    assert lcd['guest_lcd'][0].strip() == 'NIOS II GUEST'
    assert lcd['guest_osd'][0] == 'NIOS II TEST ROM'
    assert lcd['halt_reason'].startswith('BREAK')

    tvp = command('--demo-i2c')
    assert tvp['instructions_executed'] == 32
    assert tvp['i2c0']['tvp_registers']['0x10'] == '0x5a'
    assert tvp['i2c0']['last_rx'] == 0x5a
    assert tvp['halt_reason'].startswith('BREAK')

    hdmi = command('--demo-hdmi-regs')
    assert hdmi['instructions_executed'] == 32
    assert hdmi['i2c0']['known_it6613_registers'] == 1
    assert hdmi['i2c0']['last_rx'] == 0x64
    assert hdmi['halt_reason'].startswith('BREAK')
    print(json.dumps({
        'result':'PASS',
        'type':'synthetic Nios II guest and host-model checks; NOT firmware 1.12 boot',
        'cpu_lcd_instructions':lcd['instructions_executed'],
        'cpu_tvp_instructions':tvp['instructions_executed'],
        'cpu_it6613_instructions':hdmi['instructions_executed'],
        'menu_model_items':suite['source_menu_test']['stock_items'],
        'firmware_boot_verified':False,
    },indent=2))


if __name__ == '__main__':
    main()
