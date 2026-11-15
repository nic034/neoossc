"""Replay the published 24 KiB v0.19 partial image through the real bench CPU.

No simulated LCD/OSD is called an official firmware boot. Missing blocks are
never padded with zeros or silently inferred. This is a host-only regression.
"""
import hashlib
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "tools" / "neoossc_riscv_bench.pyw"
PARTS = (
    (0x10000, "candidate_000.bin", "98f2e737742e46831fd9db5254612a984b49a9e8b447ce18376c334b5b770005"),
    (0x16000, "mode_table_block.bin", "748865a589427a7620dc13ac1fe2443d2b9381664d0caf43f43c67ea38583bcd"),
    (0x18000, "menu_data_block.bin", "f0cd7997714001d624cadf38a49c29bd87482bb244721434c05a2fcbc7388208"),
)

def main():
    mod = runpy.run_path(str(BENCH))
    bus = mod["Ossc112Bus"]()
    for address, filename, expected in PARTS:
        payload = (ROOT / "validation" / "m9k_v19" / filename).read_bytes()
        assert len(payload) == 8192, filename
        assert hashlib.sha256(payload).hexdigest() == expected, filename
        bus.load(address, payload)
    cpu = mod["RiscvPulpinoCPU"](bus)
    cpu.pc = 0x10080
    cpu.image_info = {
        "provenance": "EXTRACTED_PARTIAL_UNVERIFIED",
        "known_intervals": [[hex(addr), hex(addr + 8192)] for addr, _, _ in PARTS],
        "unknown_intervals": [["0x12000","0x16000"],["0x1a000","0x1a400"]],
        "firmware_booted": False
    }
    baseline_pc = 0x103ee
    report = cpu.run(10000)
    assert report["executed_instructions"] > 1903, report["blocked_reason"]
    assert not (cpu.pc == baseline_pc and "0x00020108" in (report["blocked_reason"] or "")), report
    assert report["firmware_1_12_booted"] is False
    assert report["flash_permission"] is False
    assert report["full_fpga_hdmi"] is False
    assert bus.epcq.csr_reads > 0, "EPCQ RDID must be read by guest"
    print("PARTIAL_REPLAY_PASS: retired=%d pc=%s blocked=%r; NOT_QUALIFIED" %
          (cpu.steps, report["pc"], report["blocked_reason"]))

if __name__ == "__main__":
    main()
