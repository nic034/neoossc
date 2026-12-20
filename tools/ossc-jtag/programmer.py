"""Indirect OSSC flash programming through USB-Blaster I JTAG."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from images_flash import DUMP_SUFFIXES, Problem, SIZE, compare, make_backup, open_image, sha, simulate
from usb_driver import present_drivers, run_elevated_zadig

IDCODE = 0x020F20DD
SUPPORTED_PCB_REVISION = "1.8"
ISSI_JEDEC = 0x9D6015
CABLE_ID = re.compile(r"USB\\VID_09FB&PID_6001(?:&|\\)", re.I)
ZADIG_SHA256 = "4ecaa95df3da3621486a043aef8b3050b8bafe7c901402871e816229ef82039b"
BRIDGE = "ossc-ep4ce15e22.rbf"
ANSI = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
PROGRESS_SAMPLE = re.compile(r"(?P<stage>[^:]+):\s*\[[= ]*\]\s*(?P<percent>\d+(?:\.\d+)?)%")
LOADER_STAGES = {
    "Load SRAM": "Loading the JTAG bridge",
    "Read flash": "Reading flash",
    "Erasing": "Erasing flash",
    "Writing": "Programming flash",
    "Reading": "Verifying with openFPGALoader",
}
LOADER_STAGE_START = {
    "dump flash (May take time)": "Read flash",
    "Verifying write (May take time)": "Reading",
}


@dataclass(frozen=True)
class FlashProfile:
    model: str
    native_name: str | None = None


FLASHES = {
    0x014015: FlashProfile("S25FL216K / S25FL116K"),
    0xEF4015: FlashProfile("W25Q16"),
    0x202015: FlashProfile("M25P16"),
    ISSI_JEDEC: FlashProfile("ISSI IS25LP016D", native_name="ISSI IS25LP016D"),
}


@dataclass(frozen=True)
class FlashReading:
    jedec: int
    status: int | None
    native_name: str | None = None
    function: int | None = None

    @property
    def profile(self):
        return FLASHES.get(self.jedec)

    @property
    def writable(self):
        profile = self.profile
        return profile is not None and (profile.native_name is None or profile.native_name == self.native_name)

    @property
    def summary(self):
        model = f"{self.profile.model} · 2 MiB" if self.profile else "Unknown flash model"
        status = f"0x{self.status:02X}" if self.status is not None else "unreadable"
        return f"JEDEC {self.jedec:06X} · {model} · RDSR {status}"


@dataclass(frozen=True)
class Tools:
    exe: Path
    bridge: Path


def find_tools():
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    folder = base / "moteur"
    return Tools(folder / "openFPGALoader.exe", folder / BRIDGE)


@dataclass(frozen=True)
class Cable:
    name: str
    status: str
    ready: bool


def stream_output(proc, record, timeout):
    expired = threading.Event()

    def abort():
        if proc.poll() is None:
            expired.set()
            proc.kill()

    timer = threading.Timer(timeout, abort) if timeout is not None else None
    if timer is not None:
        timer.start()
    try:
        pending = b""
        while chunk := proc.stdout.read1(8192):
            *records, pending = re.split(rb"[\r\n]+", pending + chunk)
            for raw in records:
                record(raw)
        record(pending)
        code = proc.wait()
    finally:
        if timer is not None:
            timer.cancel()
            timer.join()
    if expired.is_set():
        raise subprocess.TimeoutExpired(proc.args, timeout)
    return code


def invoke(tools, args, folder, log, timeout=None, progress=None):
    if not tools.exe.is_file():
        raise Problem("openFPGALoader is missing. Extract the entire release to one folder.")
    cmd = [str(tools.exe), "-c", "usb-blaster", *args]
    log("> openFPGALoader " + " ".join(cmd[1:]))
    env = os.environ.copy()
    env["PATH"] = str(tools.exe.parent) + os.pathsep + env.get("PATH", "")
    options = dict(cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    lines = []

    def record(raw):
        line = ANSI.sub("", raw.decode("utf-8", "replace")).strip()
        if not line:
            return
        if progress is not None:
            sample = PROGRESS_SAMPLE.fullmatch(line)
            if sample and (stage := sample["stage"].strip()) in LOADER_STAGES:
                percent = float(sample["percent"])
                # The engine can print 100% on failure. Confirm completion separately.
                if 0 <= percent < 100:
                    progress(stage, percent)
                return
            stage = LOADER_STAGE_START.get(line)
            if line.startswith("start addr:"):
                stage = "Erasing"
            if stage is not None:
                progress(stage, None)
        lines.append(line)
        log(line)

    try:
        if timeout is None or progress is not None:
            with subprocess.Popen(cmd, **options) as proc:
                code = stream_output(proc, record, timeout)
        else:
            result = subprocess.run(cmd, timeout=timeout, **options)
            for raw in result.stdout.splitlines():
                record(raw)
            code = result.returncode
    except subprocess.TimeoutExpired as exc:
        raise Problem("The openFPGALoader read timed out.") from exc
    output = "\n".join(lines)
    if code or re.search(r"(?im)^\s*(?:error\s*:|fail(?:ed)?\s*$|failed to read flash)", output):
        raise Problem(f"openFPGALoader failed (exit code {code}). See the operation log.")
    return output


def inspect_drivers(log):
    devices = present_drivers()
    for dev in devices:
        log(f"Windows · {dev.summary} | {dev.instance}")
    if not devices:
        log("Windows detects no USB-Blaster.")
    return devices


def setup_winusb(zadig, log):
    with cable_lock():
        devices = inspect_drivers(log)
        if len(devices) != 1 or not CABLE_ID.match(devices[0].instance):
            raise Problem("Connect a single USB-Blaster I (09FB:6001) before starting WinUSB setup.")
        cable = devices[0]
        if cable.winusb_ready:
            return devices, "WinUSB is already active. Setup is unnecessary."
        if not zadig.is_file() or sha(zadig.read_bytes()) != ZADIG_SHA256:
            raise Problem("The original Zadig installer is missing or damaged. Extract the complete release again.")
        log("Opening Zadig with the Windows administrator prompt. Select USB ID 09FB:6001 and install WinUSB.")
        exit_code = run_elevated_zadig(zadig)
        devices = inspect_drivers(log)
        if exit_code is None:
            return devices, "WinUSB setup was cancelled at the Windows administrator prompt."
        if (len(devices) == 1 and devices[0].instance.casefold() == cable.instance.casefold()
                and devices[0].winusb_ready):
            return devices, "WinUSB is active for this cable. Check the JTAG connection before using the programmer."
        if exit_code:
            log(f"Zadig exited with code {exit_code}.")
        return devices, "Zadig closed. Windows hasn't confirmed WinUSB on the original cable. Check the driver again."


def scan(tools, log):
    devices = inspect_drivers(log)
    results = []
    for dev in devices:
        if len(devices) != 1:
            status = "Connect a single cable to this OSSC"
        elif not CABLE_ID.match(dev.instance):
            status = "USB-Blaster I 09FB:6001 required"
        elif not dev.ready:
            status = f"Driver unavailable · Windows code {dev.problem}"
        elif dev.service.lower() not in ("winusb", "libusbk", "libusb0"):
            status = f"{dev.service} driver · WinUSB recommended"
        else:
            try:
                output = invoke(tools, ["--detect"], tools.exe.parent, log, timeout=25)
                indexes = re.findall(r"(?im)^\s*index\s+(\d+)\s*:", output)
                codes = re.findall(r"(?im)^\s*idcode\s+(0x[0-9a-f]+)\s*$", output)
                if indexes == ["0"] and [int(c, 16) for c in codes] == [IDCODE]:
                    results.append(Cable(dev.instance, f"{dev.service} active · 020F20DD", True))
                    continue
                status = "Unexpected JTAG chain · " + (", ".join(codes) or "no IDCODE")
            except (OSError, Problem) as exc:
                log(str(exc))
                status = "Driver active · JTAG check failed"
        log(status)
        results.append(Cable(dev.instance, status, False))
    return results


def check_connection(tools, name, log):
    cables = scan(tools, log)
    if len(cables) != 1 or cables[0].name != name or not cables[0].ready:
        raise Problem("The driver, cable or JTAG chain changed. Operation stopped.")


@contextmanager
def cable_lock():
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "OSSC-JTAG"
    base.mkdir(parents=True, exist_ok=True)
    with (base / "cable.lock").open("a+b") as lock:
        if lock.seek(0, 2) == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Problem("Another instance is using the cable.") from exc
        yield


def parse_flash(output):
    match = re.search(r"(?im)^\s*JEDEC ID\s*:\s*0x([0-9a-f]{6})\s*$", output)
    if match:
        ident = int(match[1], 16)
    else:
        parts = [re.search(rf"(?im)^\s*{key}\s*:\s*([0-9a-f]{{2}})\s*$", output)
                 for key in ("Jedec ID", "memory type", "memory capacity")]
        if not all(parts):
            raise Problem("Flash JEDEC ID unreadable.")
        ident = int("".join(p[1] for p in parts), 16)
    if ident in (0x000000, 0xFFFFFF):
        raise Problem(f"Invalid flash JEDEC ID ({ident:06X}).")
    reg = re.search(r"(?im)^\s*RDSR\s*:\s*0x([0-9a-f]{2})\s*$", output)
    detected = re.search(r"(?im)^\s*Detected:\s*(.+?)\s+\d+ sectors size:[^\r\n]*$", output)
    function = re.search(r"(?im)^\s*RDFR\s*:\s*([0-9a-f]{2})\s*$", output)
    return FlashReading(ident, int(reg[1], 16) if reg else None, detected[1] if detected else None,
                        int(function[1], 16) if function else None)


def identify(tools, work, log, *, reboot=False):
    reset_flags = [] if reboot else ["--skip-reset"]
    report = invoke(tools, ["-B", "bridge.rbf", *reset_flags, "--detect", "-f"], work, log, timeout=90)
    flash = parse_flash(report)
    log(flash.summary)
    return flash


def require_flash(flash, *, writing=False):
    profile = flash.profile
    if profile is None:
        raise Problem(f"Unsupported OSSC flash JEDEC ID {flash.jedec:06X}.")
    if flash.status is None:
        raise Problem(f"Status register unreadable for flash JEDEC ID {flash.jedec:06X}.")
    if flash.status & 1:
        raise Problem("The flash reports an operation in progress (WIP).")
    if writing and not flash.writable:
        raise Problem(f"{profile.model} is read-only with this engine. Extract the complete release with its flash profile.")
    if writing and flash.jedec == ISSI_JEDEC:
        if flash.function is None or flash.function & 0x0C:
            raise Problem("The ISSI function register is unreadable or reports a suspended operation.")
        if flash.status & 0x3C:
            raise Problem("The ISSI flash reports protected blocks. Programming requires a clear protection status.")


def read_flash(tools, work, name, jedec, log, stage, report):
    path = work / name
    if path.exists():
        raise Problem("The temporary readback file already exists.")
    def read_progress(phase, percent):
        label = stage if phase == "Read flash" else f"{stage} · {LOADER_STAGES[phase]}"
        report(label, percent)

    read_progress("Load SRAM", None)
    output = invoke(tools, ["-B", "bridge.rbf", "--skip-reset", "--dump-flash", "--file-size", str(SIZE), name],
                    work, log, timeout=1200, progress=read_progress)
    if parse_flash(output).jedec != jedec:
        raise Problem("The flash JEDEC ID changed during the read. The result was discarded.")
    if not path.is_file() or path.stat().st_size != SIZE:
        raise Problem("Incomplete SPI readback.")
    return path.read_bytes()


def save_backup(path, data, ident):
    if path.suffix.lower() not in DUMP_SUFFIXES or path.exists():
        raise Problem("Choose a new .dump filename for the backup.")
    with tempfile.TemporaryDirectory(prefix=".ossc-", dir=path.parent) as temp:
        staged = Path(temp) / "flash.dump"
        make_backup(staged, data, f"{ident:06X}")
        compare(data, open_image(staged).raw)
        with staged.open("r+b") as output:
            os.fsync(output.fileno())
        if os.name == "nt":
            os.rename(staged, path)  # Windows rename refuses an existing destination.
        else:
            os.link(staged, path)


def operate(mode, tools, cable, image, destination, log, progress=None, *, pcb_revision=None):
    if mode == "simulate":
        if image is None:
            raise Problem("Select an OSSC firmware image or backup.")
        simulate(image, log)
        return
    if mode not in ("identify", "backup", "verify", "write"):
        raise ValueError(mode)
    if pcb_revision != SUPPORTED_PCB_REVISION:
        raise Problem("Select the confirmed PCB revision. Flash access requires a Classic OSSC marked 1.8.")
    if mode in ("verify", "write") and image is None:
        raise Problem("Select an OSSC firmware image or backup.")
    if mode == "backup" and (not destination or destination.exists() or destination.suffix.lower() not in DUMP_SUFFIXES):
        raise Problem("Choose a new .dump destination for the backup.")

    def report(stage, percent=None):
        if progress is not None:
            progress(stage, percent)

    with cable_lock(), tempfile.TemporaryDirectory(prefix="ossc-jtag-") as tmp:
        work = Path(tmp)
        if not tools.bridge.is_file():
            raise Problem("EP4CE15E22 JTAG bridge missing. Extract the entire release.")
        local_bridge = work / "bridge.rbf"
        shutil.copyfile(tools.bridge, local_bridge)
        checksum = tools.bridge.with_suffix(".sha256")
        if not checksum.is_file() or sha(local_bridge.read_bytes()) != checksum.read_text("ascii").strip():
            raise Problem("FPGA bridge checksum mismatch. Extract the engine folder again.")
        report("Checking the driver, JTAG chain and flash")
        check_connection(tools, cable, log)
        flash = identify(tools, work, log, reboot=mode == "identify")
        if mode == "identify":
            if flash.profile is None:
                log("This JEDEC ID has no supported OSSC flash profile.")
            elif not flash.writable:
                log("Read-only profile. Backup and comparison are available.")
            return flash
        require_flash(flash, writing=mode == "write")
        if mode == "backup":
            log("Reading the flash for the first time…")
            first = read_flash(tools, work, "read1.bin", flash.jedec, log, "Backup · Read 1 of 2", report)
            log("Reading all 2 MiB independently a second time…")
            report("Checking JTAG before the second read")
            check_connection(tools, cable, log)
            second = read_flash(tools, work, "read2.bin", flash.jedec, log, "Backup · Read 2 of 2", report)
            report("Comparing both reads and saving the backup")
            compare(first, second)
            save_backup(destination, first, flash.jedec)
            log(f"Backup saved to {destination} | Flash SHA-256 {sha(first)}")
            return

        if mode == "write":
            if image.kind == "dump" and image.jedec != flash.jedec:
                raise Problem(f"Backup flash {image.jedec:06X} differs from the detected flash {flash.jedec:06X}.")
            program_data = image.program_data
            expected = program_data
            if image.kind == "sd":
                log("Reading the existing flash to verify that data outside the firmware region is preserved.")
                baseline = read_flash(tools, work, "before.bin", flash.jedec, log, "Read before update", report)
                expected += baseline[len(program_data):]
            (work / "image.bin").write_bytes(program_data)
            check_connection(tools, cable, log)
            before = identify(tools, work, log)
            require_flash(before, writing=True)
            if (before.jedec, before.status & 0xFC) != (flash.jedec, flash.status & 0xFC):
                raise Problem("Flash identity or protection status changed before programming.")
            log("Programming at address 0 and verifying with openFPGALoader…")
            flags = ["--unprotect-flash"] if flash.jedec != ISSI_JEDEC and flash.status & 0x1C else []
            try:
                report(LOADER_STAGES["Load SRAM"])
                invoke(tools, ["-B", "bridge.rbf", "--skip-reset", "--write-flash", "--verify", *flags, "image.bin"],
                       work, log, progress=lambda phase, percent: report(LOADER_STAGES[phase], percent))
            except (OSError, Problem) as exc:
                raise Problem(f"Programming failed or was interrupted. The flash may contain a partial image. {exc}") from exc
            log("Programming finished. Running independent driver, JTAG and flash checks…")
            try:
                report("Checking the driver, JTAG chain and flash independently")
                check_connection(tools, cable, log)
                after = identify(tools, work, log)
                require_flash(after, writing=True)
                if (after.jedec, after.status & 0xFC) != (flash.jedec, flash.status & 0xFC):
                    raise Problem("Flash identity or protection status changed.")
                data = read_flash(tools, work, "check.bin", flash.jedec, log, "Independent flash readback", report)
                report("Comparing all 2 MiB with the expected data")
                compare(expected, data)
            except (OSError, Problem) as exc:
                raise Problem(f"Programming completed but final verification failed. {exc}") from exc
        else:
            data = read_flash(tools, work, "check.bin", flash.jedec, log, "Read for comparison", report)
            report("Comparing the selected image with the flash")
            expected = image.raw
            compare(expected, data[:len(expected)])
        log(f"Physical comparison passed: {len(expected)} bytes. SHA-256: {sha(expected)}")
