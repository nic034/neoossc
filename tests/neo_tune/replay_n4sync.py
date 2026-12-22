"""Replay the four n4sync guest scenarios using recorded RTL measurements."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1] / "firmware/neoossc-v1.22/candidates/1.22n4sync"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path, help="Local seed 11 LAB update image")
    args = parser.parse_args()
    image = args.firmware.read_bytes()
    expected = json.loads((LAB / "qualification.json").read_text())["sd"]["sha256"]
    if sha256(image).hexdigest() != expected:
        parser.error("Image SHA-256 does not match the recorded n4sync LAB candidate")

    live = HERE / "breakrev-2700.txt"
    rows = live.read_text(encoding="ascii").splitlines()
    if len(rows) != 26 * 32 or any(
        len(row.split()) != 8 or any(not 0 <= int(v) < 2**22 for v in row.split())
        for row in rows
    ):
        parser.error("Invalid RTL measurements, expected 26 x 32 x 8 unsigned 22-bit bins")

    with tempfile.TemporaryDirectory(prefix="n4sync-") as tmp:
        out = Path(tmp)
        firmware = out / "candidate.bin"
        firmware.write_bytes(image)
        # One sweep of all phases from the same frame models a paused scene.
        still = out / "still.txt"
        still.write_text("\n".join(rows[:32]) + "\n", encoding="ascii")
        guest = [sys.executable, HERE / "cpu.py", firmware]
        subprocess.run([*guest, still, out, "apply", "timeout", "cancel"], check=True)
        subprocess.run([*guest, live, out, "unstable"], check=True)


if __name__ == "__main__":
    main()
