"""Programming and file-validation regressions without physical hardware."""
import binascii
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import programmer as pg
from images_flash import FLASH_HEADER, REVERSE, SECTOR_SIZE, SIZE, Firmware, Problem, open_image, parse_jic, sha
from usb_driver import Driver

INSTANCE = r"USB\VID_09FB&PID_6001\ABC"
OK = Driver(INSTANCE, "USB-Blaster", "WinUSB", 8, 0)
TARGET = "index 0:\n  idcode 0x20f20dd\n  model EP4CE15"
FLASH = "Jedec ID : 01\nmemory type : 40\nmemory capacity : 15\nRDSR : 0x00\nDone"
ISSI = "Detail:\nJedec ID          : 9d\nmemory type       : 60\nmemory capacity   : 15\nRDSR : 0x00\nRDFR : 01\nDone"
ISSI_NATIVE = "JEDEC ID: 0x9d6015\nDetected: ISSI IS25LP016D 32 sectors size: 16Mb\nRDSR : 0x00\nRDFR : 01\nDone"


def sample_jic(raw):
    data = b"JIC\0" + struct.pack("<II", 0, 4)
    for tag, value in [(2, b"EP4CE15\0"), (0x1B, b"EPCS16\0"), (0x1C, FLASH_HEADER + raw.translate(REVERSE))]:
        data += struct.pack("<HI", tag, len(value)) + value
    data += struct.pack("<HI", 8, 2)
    crc = binascii.crc_hqx(data.translate(REVERSE), 0xffff)
    return data + struct.pack("<H", int(f"{crc:016b}"[::-1], 2) ^ 0xffff)


def sample_sd(raw, key=b"OSSC", major=1):
    payload = raw.translate(REVERSE)
    header = bytearray(512)
    struct.pack_into(">4sBB8sIII", header, 0, key, major, 12, b"aud", 26, len(payload), binascii.crc32(payload))
    struct.pack_into(">I", header, 508, binascii.crc32(header[:26]))
    return bytes(header) + payload


class Workflow(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, LOCALAPPDATA=str(self.root)))
        self.driver = stack.enter_context(patch.object(pg, "present_drivers", return_value=[OK]))
        self.invoke = stack.enter_context(patch.object(pg, "invoke", side_effect=self.loader))
        self.tools = pg.Tools(self.root / "loader", self.root / "bridge.rbf")
        self.tools.bridge.write_bytes(b"test")
        self.tools.bridge.with_suffix(".sha256").write_text(sha(b"test"), encoding="ascii")
        self.raw = bytes(range(256)) * (SIZE // 256)
        self.image = Firmware(self.root / "image.jic", sha(self.raw), self.raw)
        self.stored = bytes(SIZE)
        self.target, self.flash, self.ops = TARGET, FLASH, []

    def loader(self, tools, args, folder, log, timeout=None, progress=None):
        self.ops.append(tuple(args))
        if args == ["--detect"]:
            return self.target
        if "--detect" in args:
            return self.flash
        if "--write-flash" in args:
            data = (folder / args[-1]).read_bytes()
            self.stored = data + self.stored[len(data):]
            if progress:
                for phase in ("Erasing", "Writing", "Reading"):
                    progress(phase, 40.0)
        if "--dump-flash" in args:
            (folder / args[-1]).write_bytes(self.stored)
            if progress:
                progress("Read flash", 40.0)
            return self.flash
        return "Done"

    def run_job(self, mode, dest=None, progress=None):
        return pg.operate(mode, self.tools, INSTANCE, self.image, dest, lambda msg: None, progress,
                          pcb_revision="1.8")

    def test_flash_operations_require_confirmed_pcb_18(self):
        for revision in (None, "1.6", "1.7", "Earlier than 1.8", "Other or unknown"):
            for mode in ("identify", "backup", "verify", "write"):
                with self.subTest(revision=revision, mode=mode), self.assertRaisesRegex(Problem, "marked 1.8"):
                    pg.operate(mode, self.tools, INSTANCE, self.image, None, lambda msg: None,
                               pcb_revision=revision)
        self.driver.assert_not_called()
        self.invoke.assert_not_called()

    def test_winusb_setup_requires_a_single_cable_and_needed_driver(self):
        other = Driver(INSTANCE.replace("6001", "6010"), "USB-Blaster II", "WinUSB", 8, 0)
        with patch.object(pg, "run_elevated_zadig") as launch:
            for devices in ([], [other], [OK, OK]):
                self.driver.return_value = devices
                with self.assertRaisesRegex(Problem, "single USB-Blaster I"):
                    pg.setup_winusb(self.root / "zadig.exe", lambda msg: None)
            self.driver.return_value = [OK]
            devices, message = pg.setup_winusb(self.root / "zadig.exe", lambda msg: None)
            self.assertEqual(devices, [OK])
            self.assertIn("already active", message)
            launch.assert_not_called()

    def test_winusb_setup_validates_installer_and_rechecks_after_uac(self):
        missing = Driver(INSTANCE, "USB-Blaster", "", 0, 28)
        installer = self.root / "zadig.exe"
        installer.write_bytes(b"fixture")
        self.driver.return_value = [missing]
        with patch.object(pg, "run_elevated_zadig") as launch:
            with self.assertRaisesRegex(Problem, "missing or damaged"):
                pg.setup_winusb(installer, lambda msg: None)
            launch.assert_not_called()
            with patch.object(pg, "ZADIG_SHA256", sha(b"fixture")):
                launch.return_value = None
                devices, message = pg.setup_winusb(installer, lambda msg: None)
                self.assertEqual(devices, [missing])
                self.assertIn("cancelled", message)
                launch.return_value = 0
                self.driver.side_effect = [[missing], [missing]]
                devices, message = pg.setup_winusb(installer, lambda msg: None)
                self.assertEqual(devices, [missing])
                self.assertIn("hasn't confirmed WinUSB", message)
                self.driver.side_effect = [[missing], [OK]]
                devices, message = pg.setup_winusb(installer, lambda msg: None)
                self.assertEqual(devices, [OK])
                self.assertIn("WinUSB is active", message)

    def test_jic_payload_and_bit_order(self):
        self.assertEqual(parse_jic(sample_jic(self.raw)), self.raw)

    def test_jic_damaged_or_wrong_target(self):
        blob = bytearray(sample_jic(self.raw))
        blob[200] ^= 1
        for wrong in [blob, blob[:-1], blob.replace(b"EP4CE15", b"EP4CE10"), b"OSSC" + blob[4:]]:
            with self.assertRaises(Problem):
                parse_jic(bytes(wrong))

    def test_unplugged_faulty_driver_or_wrong_binding(self):
        for ds in [[], [OK, OK], [Driver(INSTANCE, "", "", 0x400, 28)],
                   [Driver(INSTANCE, "USB-Blaster", "usbblstr", 8, 0)]]:
            self.driver.return_value = ds
            with self.assertRaises(Problem):
                self.run_job("write")
        self.assertEqual(self.ops, [])

    def test_wrong_or_ambiguous_chain(self):
        for self.target in [TARGET + "\nindex 1:", "index 0:\nidcode 0xffffffff", "index 0:"]:
            with self.assertRaises(Problem):
                self.run_job("write")
        self.assertFalse(any("--write-flash" in op for op in self.ops))

    def test_wrong_jedec_or_busy_chip(self):
        for self.flash in [FLASH.replace("40", "99"), FLASH.replace("0x00", "0x01"),
                           FLASH.replace("0x00", "??"), ""]:
            with self.assertRaises(Problem):
                self.run_job("write")
        self.assertFalse(any("--write-flash" in op for op in self.ops))

    def test_identifies_flash_without_firmware(self):
        for self.flash, jedec, model in [
            (ISSI, 0x9D6015, "ISSI IS25LP016D"),
            ("JEDEC ID: 0xef4015\nRDSR : 0x00", 0xEF4015, "W25Q16"),
            (ISSI.replace("60", "99"), 0x9D9915, "Unknown flash model"),
        ]:
            with self.subTest(jedec=f"{jedec:06X}"):
                self.ops.clear()
                messages = []
                result = pg.operate("identify", self.tools, INSTANCE, None, None, messages.append,
                                    pcb_revision="1.8")
                self.assertEqual((result.jedec, result.status), (jedec, 0))
                self.assertIn(model, result.summary)
                self.assertIn(result.summary, messages)
                self.assertEqual(self.ops, [("--detect",), ("-B", "bridge.rbf", "--detect", "-f")])

    def test_issi_backup_and_write_rejection(self):
        self.flash = ISSI
        self.stored = self.raw
        path = self.root / "issi.dump"
        pg.operate("backup", self.tools, INSTANCE, None, path, lambda msg: None, pcb_revision="1.8")
        self.assertEqual(sum("--dump-flash" in op for op in self.ops), 2)
        self.assertEqual(open_image(path).raw, self.raw)
        with ZipFile(path) as archive:
            self.assertEqual(json.loads(archive.read("manifest.json"))["jedec"], "9D6015")
        self.run_job("verify")
        with self.assertRaisesRegex(Problem, "read-only"):
            self.run_job("write")
        self.assertFalse(any("--write-flash" in op for op in self.ops))

    def test_unplug_between_flash_identification_and_write(self):
        self.driver.side_effect = [[OK], []]
        with self.assertRaises(Problem):
            self.run_job("write")
        self.assertFalse(any("--write-flash" in op for op in self.ops))

    def test_write_then_separate_readback(self):
        progress = []
        self.run_job("write", progress=lambda *args: progress.append(args))
        write = next(i for i, args in enumerate(self.ops) if "--write-flash" in args)
        self.assertIn("--verify", self.ops[write])
        self.assertEqual(self.ops[write-2], ("--detect",))
        self.assertIn("--detect", self.ops[write-1])
        self.assertEqual(self.ops[write+1], ("--detect",))
        self.assertIn("--dump-flash", self.ops[-1])
        self.assertEqual(self.stored, self.raw)
        for stage in ("Erasing", "Writing", "Reading"):
            self.assertIn((pg.LOADER_STAGES[stage], 40.0), progress)
        self.assertIn(("Independent flash readback", 40.0), progress)

    def test_write_success_code_with_wrong_readback(self):
        def corrupt(*args, **kwargs):
            result = self.loader(*args, **kwargs)
            if "--write-flash" in args[1]:
                self.stored = bytes([0xab]) + self.raw[1:]
            return result
        self.invoke.side_effect = corrupt
        with self.assertRaisesRegex(Problem, "final verification.*0x000000"):
            self.run_job("write")
        self.assertEqual(sum("--write-flash" in x for x in self.ops), 1)

    def test_verify_is_read_only(self):
        self.stored = self.raw
        self.run_job("verify")
        self.assertFalse(any("--write-flash" in op for op in self.ops))

    def test_backup_can_be_restored(self):
        self.stored = self.raw
        path = self.root / "copie.osscbak"
        progress = []
        self.run_job("backup", path, lambda *args: progress.append(args))
        self.assertEqual(sum("--dump-flash" in op for op in self.ops), 2)
        self.assertIn(("Backup · Read 1 of 2", 40.0), progress)
        self.assertIn(("Backup · Read 2 of 2", 40.0), progress)
        self.image = open_image(path)
        self.assertEqual(self.raw, self.image.raw)
        with self.assertRaises(Problem):
            self.run_job("backup", path)
        self.stored = bytes(SIZE)
        self.run_job("write")
        self.assertEqual(self.stored, self.raw)

    def test_failed_second_read_publishes_nothing(self):
        def disconnect(*args, **kwargs):
            if args[1][-1] == "read2.bin":
                self.stored = b""
            return self.loader(*args, **kwargs)
        self.invoke.side_effect = disconnect
        path = self.root / "copie.osscbak"
        with self.assertRaises(Problem):
            self.run_job("backup", path)
        self.assertFalse(path.exists())

    def test_simulation_never_opens_usb(self):
        self.run_job("simulate")
        self.driver.assert_not_called()
        self.invoke.assert_not_called()

    def test_incorrect_bridge_stops_before_usb(self):
        self.tools.bridge.write_bytes(b"wrong bridge")
        with self.assertRaisesRegex(Problem, "bridge checksum"):
            self.run_job("write")
        self.driver.assert_not_called()
        self.invoke.assert_not_called()

    def test_sd_auto_detection_validation_and_profile_preservation(self):
        self.flash = ISSI_NATIVE
        payload = self.raw[:SECTOR_SIZE + 17]
        path = self.root / "renamed.jic"
        good = sample_sd(payload)
        path.write_bytes(good)
        self.image = open_image(path)
        self.assertEqual((self.image.kind, self.image.version, self.image.raw), ("sd", "1.12-aud", payload))
        self.assertEqual(len(self.image.program_data), 2 * SECTOR_SIZE)
        for damaged in (good[:-1], good[:-1] + bytes([good[-1] ^ 1]),
                        good[:9] + b"y" + good[10:], sample_sd(payload, major=0), sample_sd(payload, key=b"OSS2")):
            path.write_bytes(damaged)
            with self.assertRaises(Problem):
                open_image(path)
        self.stored = b"\x54" * SIZE
        self.run_job("write")
        self.assertEqual(self.stored, self.image.program_data + b"\x54" * (SIZE - len(self.image.program_data)))
        self.assertEqual(sum("--dump-flash" in op for op in self.ops), 2)
        self.run_job("verify")

    def test_issi_write_checks_protection_and_function_register(self):
        for self.flash in (ISSI_NATIVE.replace("0x00", "0x20"), ISSI_NATIVE.replace("RDFR : 01", "RDFR : 05")):
            with self.assertRaises(Problem):
                self.run_job("write")
        self.assertFalse(any("--write-flash" in op for op in self.ops))

    def test_rejects_backups_and_reads_from_different_flash(self):
        path = self.root / "backup.dump"
        self.run_job("backup", path)
        self.image = open_image(path)
        self.flash = ISSI_NATIVE
        with self.assertRaisesRegex(Problem, "Backup flash"):
            self.run_job("write")
        self.assertFalse(any("--write-flash" in op for op in self.ops))

        def changed_flash(*args, **kwargs):
            output = self.loader(*args, **kwargs)
            return FLASH if "--dump-flash" in args[1] else output

        self.invoke.side_effect = changed_flash
        bad_path = self.root / "bad.dump"
        with self.assertRaisesRegex(Problem, "JEDEC ID changed"):
            self.run_job("backup", bad_path)
        self.assertFalse(bad_path.exists())


class EngineProgress(unittest.TestCase):
    def test_streams_updates_before_exit_and_rejects_false_full_progress(self):
        child = """
from pathlib import Path
import sys
import time
sys.stdout.buffer.write(b'\\rRead flash : [====      ] 40.00%\\r')
sys.stdout.flush()
while not Path('received').is_file():
    time.sleep(0.01)
sys.stdout.buffer.write(b'Read flash : [==========] 100.00%\\nFail\\n')
sys.stdout.flush()
"""
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            real_popen = subprocess.Popen
            progress = []
            log = []

            def receive(stage, percent):
                progress.append((stage, percent))
                (folder / "received").touch()

            def launch(_, **options):
                return real_popen([sys.executable, "-u", "-c", child], **options)

            tools = pg.Tools(Path(sys.executable), folder / "bridge.rbf")
            with patch.object(pg.subprocess, "Popen", side_effect=launch):
                with self.assertRaisesRegex(Problem, "openFPGALoader failed"):
                    pg.invoke(tools, ["--dump-flash"], folder, log.append, timeout=15, progress=receive)
            self.assertEqual(progress, [("Read flash", 40.0)])
            self.assertIn("Fail", log)


if __name__ == "__main__":
    unittest.main()
