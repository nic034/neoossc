"""Validated OSSC JIC images, SD firmware and complete flash backups."""
import binascii
import hashlib
import io
import json
import re
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

SIZE = 2 * 1024 * 1024
SECTOR_SIZE = 64 * 1024
SD_HEADER_SIZE = 512
DUMP_SUFFIXES = (".dump", ".osscbak")
REVERSE = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))
FORMAT = "OSSC-classic-1.8-SPI-v1"
FLASH_HEADER = bytes.fromhex("000000000000000000010100")


class Problem(Exception):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse_jic(data):
    if data[:8] != b"JIC" + bytes(5) or len(data) < 20:
        raise Problem("Invalid JIC header.")
    count, = struct.unpack_from("<I", data, 8)
    pos = 12
    fields = {}
    for _ in range(count):
        if pos + 6 > len(data):
            raise Problem("Truncated JIC section header.")
        tag, size = struct.unpack_from("<HI", data, pos)
        pos += 6
        if size > len(data) - pos or tag in fields:
            raise Problem("Truncated or duplicate JIC sections.")
        fields[tag] = memoryview(data)[pos:pos + size]
        pos += size
    if pos != len(data) or data[-8:-2] != b"\x08\x00\x02\x00\x00\x00":
        raise Problem("Invalid end of JIC container.")
    if fields.get(2) != b"EP4CE15\0" or fields.get(0x1B) != b"EPCS16\0":
        raise Problem("The JIC must declare EP4CE15 and EPCS16.")
    payload = fields.get(0x1C, b"")
    if len(payload) != SIZE + 12 or payload[:12] != FLASH_HEADER:
        raise Problem("The JIC must contain a complete 2 MiB OSSC image at address zero.")
    # CRC-16/X-25 covers the container through the final record header.
    crc_msb = binascii.crc_hqx(data[:-2].translate(REVERSE), 0xffff)
    crc = int(f"{crc_msb:016b}"[::-1], 2) ^ 0xffff
    if fields.get(8) != struct.pack("<H", crc):
        raise Problem("JIC CRC mismatch. Check the source file.")
    # JIC data is LSB-first. Convert to the physical byte order used by openFPGALoader.
    return bytes(payload[12:]).translate(REVERSE)


@dataclass(frozen=True)
class Firmware:
    path: Path
    digest: str
    raw: bytes
    kind: str = "jic"
    version: str = ""
    jedec: int | None = None

    @property
    def description(self):
        if self.kind == "sd":
            return f"SD firmware {self.version} · {len(self.raw):,} bytes"
        if self.kind == "dump":
            return f"Full backup · 2 MiB · JEDEC {self.jedec:06X}"
        return "JIC image · EP4CE15 / EPCS16 · 2 MiB"

    @property
    def program_data(self):
        # The OSSC erases full sectors starting at address zero.
        size = (len(self.raw) + SECTOR_SIZE - 1) // SECTOR_SIZE * SECTOR_SIZE
        return self.raw.ljust(size, b"\xff")


def parse_sd_firmware(data):
    if len(data) <= SD_HEADER_SIZE or data[:4] != b"OSSC":
        raise Problem("Invalid OSSC SD firmware header.")
    major, minor = data[4:6]
    if major != 1:
        raise Problem("The classic OSSC 1.8 requires 1.xx SD firmware.")
    header_len, payload_len, payload_crc = struct.unpack_from(">III", data, 14)
    if not 26 <= header_len <= 508:
        raise Problem("Invalid SD firmware header length.")
    if not 0 < payload_len < SIZE // 2 or len(data) != SD_HEADER_SIZE + payload_len:
        raise Problem("The SD firmware size does not match the OSSC firmware region.")
    header_crc, = struct.unpack_from(">I", data, 508)
    if binascii.crc32(data[:header_len]) != header_crc:
        raise Problem("SD firmware header CRC mismatch.")
    payload = data[SD_HEADER_SIZE:]
    if binascii.crc32(payload) != payload_crc:
        raise Problem("SD firmware payload CRC mismatch.")
    suffix = data[6:14].split(b"\0", 1)[0].decode("ascii", errors="replace")
    if suffix and not re.fullmatch(r"[A-Za-z0-9._+\-]+", suffix):
        raise Problem("Invalid SD firmware version suffix.")
    version = f"{major}.{minor:02d}" + (f"-{suffix}" if suffix else "")
    return payload.translate(REVERSE), version


def parse_dump(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sorted(archive.namelist()) != ["flash.bin", "manifest.json"]:
                raise Problem("Invalid backup container.")
            if archive.getinfo("flash.bin").file_size != SIZE or archive.getinfo("manifest.json").file_size > 4096:
                raise Problem("Invalid backup size.")
            manifest = json.loads(archive.read("manifest.json"))
            raw = archive.read("flash.bin")
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or manifest.get("sha256") != sha(raw):
            raise Problem("Backup integrity check failed.")
        jedec = manifest.get("jedec")
        if not isinstance(jedec, str) or not re.fullmatch(r"[0-9A-Fa-f]{6}", jedec):
            raise Problem("Missing or invalid backup JEDEC ID.")
        jedec = int(jedec, 16)
        if jedec in (0x000000, 0xFFFFFF):
            raise Problem("Invalid backup JEDEC ID.")
    except (ValueError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
        raise Problem("Unreadable or damaged backup.") from exc
    return raw, jedec


def open_image(path):
    path = Path(path).resolve()
    limit = SIZE + 1024 * 1024
    if not path.is_file() or path.stat().st_size > limit:
        raise Problem("File missing or size incompatible with the 2 MiB flash.")
    with path.open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise Problem("File size incompatible with the 2 MiB flash.")
    if data.startswith(b"JIC\0"):
        return Firmware(path, sha(data), parse_jic(data))
    if data.startswith(b"OSSC"):
        raw, version = parse_sd_firmware(data)
        return Firmware(path, sha(data), raw, "sd", version)
    if data.startswith(b"PK\x03\x04"):
        raw, jedec = parse_dump(data)
        return Firmware(path, sha(raw), raw, kind="dump", jedec=jedec)
    if data.startswith(b"OSS2"):
        raise Problem("This SD firmware targets a secondary slot unsupported on OSSC 1.8.")
    raise Problem("Unrecognized format. Select an OSSC JIC, an SD firmware BIN or a dump with its manifest.")


def make_backup(path, raw, jedec):
    if len(raw) != SIZE:
        raise Problem("Incomplete readback.")
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("flash.bin", raw)
        archive.writestr("manifest.json", json.dumps({"format": FORMAT, "jedec": jedec, "sha256": sha(raw)}))


def compare(expected, received):
    if len(received) != len(expected):
        raise Problem(f"Incomplete readback ({len(received)} of {len(expected)} bytes).")
    if expected != received:
        offset = next(i for i, (a, b) in enumerate(zip(expected, received)) if a != b)
        raise Problem(f"Mismatch at 0x{offset:06X}. Expected {expected[offset]:02X}, read {received[offset]:02X}.")


def simulate(image, log):
    data = image.program_data
    log(f"OFFLINE SIMULATION · {image.description}.")
    flash = bytearray(len(data))
    for start in range(0, len(data), SECTOR_SIZE):
        flash[start:start + SECTOR_SIZE] = b"\xff" * SECTOR_SIZE
    log(f"{len(data) // SECTOR_SIZE} virtual 64 KiB sectors erased.")
    for start in range(0, len(data), 256):
        page = data[start:start + 256]
        flash[start:start + 256] = bytes(old & new for old, new in zip(flash[start:start + 256], page))
    compare(data, flash)
    log(f"{len(data) // 256} virtual pages compared. SHA-256 of the programmed region {sha(flash)}")
