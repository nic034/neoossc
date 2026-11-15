"""Replay a compiled startup probe; official crt0 + synthetic alt_main.

This does not boot the complete firmware or qualify the hardware.
"""
import hashlib
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[2]


def run():
    module = runpy.run_path(str(ROOT/'tools/neoossc_riscv_bench.pyw'))
    fixture = ROOT/'validation/riscv_p1/startup_fixture'
    image = (fixture/'startup.bin').read_bytes()
    manifest = json.loads((fixture/'startup.hex.json').read_text())
    decoded, _ = module['inspect_cpu_word_hex']((fixture/'startup.hex').read_bytes(), manifest)
    assert decoded == image, 'Official bin2hex output differs from binary'
    runs = []
    for _ in range(2):
        cpu = module['RiscvPulpinoCPU'](module['Ossc112Bus']())
        cpu.load_cpu_word_hex_file(fixture/'startup.hex')
        visited = []
        for _ in range(1000):
            visited.append(cpu.pc)
            if cpu.pc == 0x10110:
                break
            cpu.step()
        else:
            raise AssertionError('Startup probe never reached fixture_done')
        assert 0x10080 in visited and 0x10090 in visited and 0x100da in visited
        assert cpu.reg(2) == 0x1a400, 'Official stack initialization'
        assert cpu.bus.read(0x10134, 4) == 0 and cpu.bus.read(0x10140, 4) == 0
        assert cpu.bus.lcd.lines()[0].rstrip() == 'STARTUP FIXTURE'
        report = cpu.report()
        assert report['image']['provenance_level'] == 'SYNTHETIC'
        assert not report['image']['authenticity_verified']
        assert not report['firmware_1_12_booted'] and not report['flash_permission']
        runs.append((visited, report))
    assert runs[0] == runs[1], 'Fixed input replay must be deterministic'
    summary = dict(status='PASS', scope='OFFICIAL_CRT0_WITH_SYNTHETIC_ALT_MAIN_ONLY',
                   reset_vector='0x10080', reset_handler='0x10090',
                   alt_main='0x100da', fixture_done='0x10110',
                   retired_instructions=runs[0][1]['executed_instructions'],
                   lcd=runs[0][1]['avalon']['lcd']['lines'],
                   deterministic_runs=2, official_bin2hex_matches_binary=True,
                   source_sha256=hashlib.sha256((ROOT/'tools/neoossc_riscv_bench.pyw').read_bytes()).hexdigest(),
                   firmware_1_12_booted=False, hardware_cycles=None,
                   qualified=False, flash_permission=False)
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == '__main__':
    run()
