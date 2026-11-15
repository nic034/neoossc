"""NeoOSSC v0.23: real 24 KiB M9K checkpoint, guest runtime and safety checks.

All bytes come from validation/m9k_v19; neither source code, CRC alone nor
any synthetic GUI state counts as a stock 1.12 boot.
"""
from pathlib import Path
import hashlib
import json
import runpy
import shutil
import struct
import tempfile

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / 'tools' / 'neoossc_riscv_bench.pyw'


def test():
    m = runpy.run_path(str(BENCH))
    load = m['load_m9k_v19_partial']
    replay = m['replay_m9k_v19']
    repo_blocks = ROOT / 'validation' / 'm9k_v19'
    blocks = m['M9K_V19_REPLAY_BLOCKS']
    assert len(blocks) == 3
    assert {a for a, _, _ in blocks} == {0x10000, 0x16000, 0x18000}
    cpu = load(ROOT)
    assert cpu.pc == 0x10080
    assert cpu.image_info['provenance_level'] == 'EXTRACTED_PARTIAL_UNVERIFIED'
    assert not cpu.image_info['qualified']
    assert not cpu.image_info['flash_permission']
    assert len(cpu.bus.known) == 0xa400 and len(cpu.bus.loaded) == 0xa400
    assert sum(cpu.bus.loaded) == 3 * 8192
    for offset in (0x2000, 0x4000, 0x5fff, 0xa000):
        assert cpu.bus.loaded[offset] == 0 and cpu.bus.known[offset] == 0
    for addr, name, digest in blocks:
        original = (repo_blocks / name).read_bytes()
        assert len(original) == 8192 and hashlib.sha256(original).hexdigest() == digest
        assert cpu.bus.ram[addr-0x10000:addr-0x10000+8192] == original
    print('PASS: 24 KiB checkpoint sha and exact RAM provenance; missing 16 KiB blocked')

    with tempfile.TemporaryDirectory(prefix='neoossc_standalone_') as standalone:
        embedded = load(standalone)
        assert embedded.image_info['source'] == 'M9K_V19_EMBEDDED_PINNED_24K_PARTIAL'
        assert sum(embedded.bus.loaded) == 3 * 8192
        assert embedded.bus.ram == cpu.bus.ram
        assert replay(standalone)['checkpoint_match']
    print('PASS: standalone single-file embedded M9K data runs identically')

    rvfault = m['RiscvFault']
    try:
        cpu.bus.read(0x14966, 2, fetch=True)
    except rvfault as ex:
        assert 'Uninitialized instruction' in str(ex)
    else:
        raise AssertionError('Unverified M9K code fetched!')
    print('PASS: unknown address 0x14966 cannot execute')

    proof = replay(ROOT)
    assert proof['checkpoint_match'], proof
    assert proof['retired'] == 1958 and proof['pc'] == '0x00014966'
    assert proof['epcq_rdid_reads'] == 1
    assert 'Uninitialized instruction read' in proof['blocked_reason']
    assert proof['qualifier'] == 'NOT_QUALIFIED'
    assert proof['flash_permission'] is False and proof['firmware_1_12_booted'] is False
    print('PASS: stock partial trace after EPCQ RDID reaches 1958 retired / PC 0x14966')

    with tempfile.TemporaryDirectory(prefix='neoossc_v23_') as root:
        dest = Path(root) / 'validation' / 'm9k_v19'
        dest.mkdir(parents=True)
        for _, name, _ in blocks:
            shutil.copyfile(repo_blocks / name, dest / name)
        broken = dest / blocks[0][1]
        buf = bytearray(broken.read_bytes())
        buf[0x80] ^= 0x01
        broken.write_bytes(buf)
        try:
            load(root)
        except rvfault as ex:
            assert 'SHA256 mismatch' in str(ex)
        else:
            raise AssertionError('Tampered M9K block accepted')
        broken.unlink()
        try:
            load(root)
        except rvfault as ex:
            assert 'Incomplete external' in str(ex)
        else:
            raise AssertionError('Missing M9K block accepted')
    print('PASS: tampered and absent M9K blocks both fail closed')

    # Write a synthetic JIC with valid self-consistent TLV and CRC: this
    # exercises file preservation across bus resets, NOT JIC authenticity.
    tags = ((1,b'TEST PROGRAMMER\0'), (2,b'EP4CE15\0'), (3,b'fixture\0'),
            (0x1b,b'EPCS16\0'),
            (0x1c,bytes.fromhex('000000000000000000010100')+bytes([255])*0x200000),
            (0x1e,bytes(8)), (0x1a,bytes(38)))
    data=b'JIC\0'+bytes(4)+struct.pack('<I',8)
    for tag, blob in tags:
        data += struct.pack('<HI', tag, len(blob)) + blob
    data += struct.pack('<HI', 8, 2)
    data += struct.pack('<H', m['jic_crc16'](data)^0xffff)
    digest=hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory(prefix='neoossc_jic_') as root:
        path=Path(root)/'fixture.jic'
        path.write_bytes(data)
        first=load(ROOT)
        info=m['remount_epcq_checked'](first,path,digest)
        assert not info['flash_permission']
        assert first.bus.read(0x800000,4)==0xffffffff
        first=load(ROOT)  # real power-cycle loses bus storage; remount restores
        info=m['remount_epcq_checked'](first,path,digest)
        assert first.bus.read(0x9ffffc,4)==0xffffffff
        try:
            first.bus.write(0x20108,4,1)
        except rvfault as ex:
            assert 'read-only' in str(ex)
        else:
            raise AssertionError('Flash write allowed')
        altered=bytearray(data);altered[1000]^=1;path.write_bytes(altered)
        next_cpu=load(ROOT)
        try:
            m['remount_epcq_checked'](next_cpu,path,digest)
        except rvfault as ex:
            assert 'changed' in str(ex)
        else:
            raise AssertionError('Changed JIC silently reused on power-cycle')
        assert next_cpu.bus.epcq.flash is None
    print('PASS: read-only EPCQ JIC re-mount on power-cycle, mutation and writes rejected')

    report = cpu.report()
    assert not report['firmware_1_12_booted'] and not report['full_fpga_hdmi']
    assert not report['flash_permission'] and report['qualifier']=='NOT_QUALIFIED'
    assert report['hardware_cycles'] is None
    print('PASS: full firmware/HDMI/cycle qualification remains false')
    print('V23_M9K_RUNTIME_PASS')


if __name__ == '__main__':
    test()