# -*- coding: utf-8 -*-
# NeoOSSC single-file virtual test bench (Bitfunx 1.8 / OSSC firmware v1.xx).
# No firmware flashing. Preview and menus are HOST MODELS, not real firmware output.
# RISC-V partial guest CPU and ELF support; complete FPGA/ADC/HDMI emulation NOT provided.
# NeoOSSC monofichier pour Windows (.pyw) — laboratoire PULPino expérimentale.
# Exécution hors ligne : Python 3 + Tkinter uniquement, sans installateur.
# Ceci n'est PAS une émulation complète du firmware OSSC 1.12 ni un flashage.
"""NeoOSSC OSSC v1.12 RISC-V/PULPino *experimental* instruction laboratory.

Grounded in official v1.12 sys.qsys at 429b0f720178f98e96b7ab63ff79934ed6026536:
pulpino_0 / Zero-riscy / ZERO_RV32E=true / ZERO_RV32M=true.
Software linker: on-chip RAM 0x10000..0x1A3FF. Not a board simulator.
"""
import struct as _rvstruct
import hashlib as _rvhashlib
from collections import deque as _rvdeque

RV_RAM_BASE = 0x10000
RV_RAM_SIZE = 0xA400
RV_SOURCE_COMMIT = '429b0f720178f98e96b7ab63ff79934ed6026536'
RV32_MASK = 0xffffffff
BOARD_PROFILE = 'OSSC_BITFUNX_PCB_1_8'
FW_PROFILE = 'OSSC_FW_1_12_AUD'
RV_RESET_VECTOR = RV_RAM_BASE + 0x80


def jic_crc16(data):
    """Reflected CCITT, init ffff; file checksum uses xorout ffff."""
    table=[]
    for v in range(256):
        c=v
        for _ in range(8):
            c=(c>>1)^0x8408 if c&1 else c>>1
        table.append(c)
    crc=0xffff
    for value in data:
        crc=(crc>>8)^table[(crc^value)&255]
    return crc


def inspect_ossc_jic(data):
    """Read-only JIC subset observed on EP4CE15/EPCS16, never a CPU loader.

    TLV layout and checksum cross-checked with debit's Altera SOF parser.
    The 0x1c prefix is deliberately matched as opaque bytes, not guessed fields.
    """
    if not isinstance(data,bytes) or not 12 <= len(data) <= 8*1024*1024:
        raise RiscvFault('JIC size invalid')
    if data[:8] != b'JIC\0\0\0\0\0':
        raise RiscvFault('JIC signature/version unsupported')
    count=int.from_bytes(data[8:12],'little')
    if not 1 <= count <= 64:
        raise RiscvFault('JIC record count invalid')
    records=[]
    tags={}
    offset=12
    for _ in range(count):
        if offset+6 > len(data):
            raise RiscvFault('JIC truncated TLV header')
        tag,size=_rvstruct.unpack_from('<HI',data,offset)
        start=offset+6
        if size > len(data)-start or tag in tags:
            raise RiscvFault('JIC TLV bounds or duplicate tag')
        records.append(dict(tag=tag,offset=start,size=size))
        tags[tag]=(start,size)
        offset=start+size
    if offset != len(data) or records[-1]['tag'] != 8 or records[-1]['size'] != 2:
        raise RiscvFault('JIC trailing bytes or missing final CRC')
    expected=jic_crc16(data[:-2])^0xffff
    if int.from_bytes(data[-2:],'little') != expected:
        raise RiscvFault('JIC checksum mismatch')
    def text(tag):
        if tag not in tags:
            raise RiscvFault('JIC missing metadata')
        start,size=tags[tag]
        value=data[start:start+size]
        if not value.endswith(b'\0'):
            raise RiscvFault('JIC metadata not terminated')
        try:
            return value.rstrip(b'\0').decode('ascii')
        except UnicodeDecodeError as exc:
            raise RiscvFault('JIC non-ASCII metadata') from exc
    chip,flash=text(2),text(0x1b)
    if chip != 'EP4CE15' or flash != 'EPCS16' or 0x1c not in tags:
        raise RiscvFault('JIC target/flash profile unsupported')
    start,size=tags[0x1c]
    if size != 12+0x200000 or data[start:start+12] != bytes.fromhex('000000000000000000010100'):
        raise RiscvFault('JIC flash record layout unsupported')
    address=start+12
    image=data[address:address+0x200000]
    info=dict(format='JIC FPGA/serial-flash container; NOT CPU ELF',
              size=len(data),sha256=_rvhashlib.sha256(data).hexdigest(),
              programmer=text(1),device=chip,flash_device=flash,records=records,
              integrity='PASS',crc16='%04x'%expected,
              crc_algorithm='CRC-16/IBM-SDLC reflected CCITT init ffff xorout ffff',
              flash_file_offset=address,flash_size=len(image),
              flash_sha256=_rvhashlib.sha256(image).hexdigest(),
              cpu_image_extracted=False,firmware_booted=False,
              authenticity_verified=False,qualified=False,flash_permission=False)
    return image,info


def decode_sparse_nibble_candidate(data, start=32, max_output=2*1024*1024):
    """Experimental sparse-nibble stream, based on Mistral cv-files.cc.

    Cyclone V algorithm is a hypothesis for IV until an independently checked
    region is found. Prefix/tail output is NOT certified as a raw RBF.
    """
    if not isinstance(data,bytes) or not 0 <= start < len(data) or len(data)>8*1024*1024:
        raise RiscvFault('Candidate decoder input/start invalid')
    nibbles=len(data)*2
    cursor=start*2
    out=bytearray()
    while cursor<nibbles:
        key=(data[cursor//2] >> (4*(cursor&1)))&15
        cursor+=1
        if cursor+key.bit_count()>nibbles:
            break  # incomplete tail is reported, never silently certified
        if len(out)+2>max_output:
            raise RiscvFault('Candidate decoder output limit')
        word=0
        for position in range(4):
            if key & (1<<position):
                word|=((data[cursor//2] >> (4*(cursor&1)))&15) << (4*position)
                cursor+=1
        out.extend(word.to_bytes(2,'little'))
    return bytes(out),dict(start=start,consumed_nibbles=cursor-start*2,
                           remaining_nibbles=nibbles-cursor,
                           scope='HYPOTHESIS_NOT_COMPLETE_RBF',cpu_image_extracted=False)


def crc_checked_config_region(candidate, first, frame_size, frame_count):
    """Verify an explicitly supplied region; does not infer RAM/site mapping."""
    if first<0 or frame_size<3 or frame_count<1 or first+frame_size*frame_count>len(candidate):
        raise RiscvFault('Configuration CRC region bounds invalid')
    table=[]
    for value in range(256):
        c=value
        for _ in range(8):c=(c>>1)^0xa001 if c&1 else c>>1
        table.append(c)
    region=candidate[first:first+frame_size*frame_count]
    for frame in range(frame_count):
        crc=0xfe54
        block=region[frame*frame_size:(frame+1)*frame_size]
        for value in block:crc=(crc>>8)^table[(crc^value)&255]
        if crc != 0:
            raise RiscvFault('Configuration frame CRC mismatch at index %d'%frame)
    return region


def find_config_crc_run(candidate, frame_size=255, minimum_frames=16):
    """Locate a consecutive CRC-valid region with a rolling linear CRC.

    Frame size is a measured input, not inferred from the device name.
    This proves checksums of these bytes, not CPU memory mapping or RTL boot.
    """
    if not isinstance(candidate,bytes) or not 3 <= frame_size <= 4096 or minimum_frames<2 or len(candidate)>2*1024*1024:
        raise RiscvFault('CRC search bounds invalid')
    if len(candidate)<frame_size*minimum_frames:
        raise RiscvFault('CRC candidate too short')
    table=[]
    for value in range(256):
        c=value
        for _ in range(8):c=(c>>1)^0xa001 if c&1 else c>>1
        table.append(c)
    def update(c,v):return (c>>8)^table[(c^v)&255]
    removed=[]
    for value in range(256):
        c=update(0,value)
        for _ in range(frame_size):c=update(c,0)
        removed.append(c)
    target=0xfe54
    for _ in range(frame_size):target=update(target,0)
    crc=0
    for value in candidate[:frame_size]:crc=update(crc,value)
    last=[-frame_size-1]*frame_size
    lengths=[0]*frame_size
    best=(0,0)
    for start in range(len(candidate)-frame_size+1):
        if crc==target:
            phase=start%frame_size
            lengths[phase]=lengths[phase]+1 if last[phase]+frame_size==start else 1
            last[phase]=start
            if lengths[phase]>best[1]:
                best=(start-(lengths[phase]-1)*frame_size,lengths[phase])
        if start+frame_size<len(candidate):
            crc=update(crc,candidate[start+frame_size])^removed[candidate[start]]
    first,count=best
    if count<minimum_frames:
        raise RiscvFault('No sufficiently long CRC-valid configuration region')
    region=crc_checked_config_region(candidate,first,frame_size,count)
    return region,dict(decoded_offset=first,frame_size=frame_size,frame_count=count,
                        bytes=len(region),sha256=_rvhashlib.sha256(region).hexdigest(),
                        crc_init='fe54',crc_reflected_polynomial='a001',residue='0000',
                        scope='PARTIAL_CONFIGURATION_REGION_NOT_CPU_MEMORY',
                        cpu_image_extracted=False,firmware_booted=False)


def inspect_cpu_word_hex(data, manifest):
    """Decode OSSC bin2hex(4), whose addresses count 32-bit words, not bytes.

    Manifest assertions identify an experiment; they cannot authenticate a
    release. No bitstream extraction or standard byte-addressed IHEX support.
    """
    if not isinstance(manifest, dict):
        raise RiscvFault('CPU manifest must be an object')
    expected = {'format':'OSSC_WORD_IHEX32', 'cpu_isa':'RV32EMC',
                'cpu_abi':'ilp32e', 'load_address':RV_RAM_BASE,
                'reset_vector':RV_RESET_VECTOR, 'ram_size':RV_RAM_SIZE}
    for key, value in expected.items():
        if type(manifest.get(key)) is not type(value) or manifest[key] != value:
            raise RiscvFault('CPU manifest incompatible: '+key)
    level = manifest.get('provenance_level')
    if level not in ('SYNTHETIC', 'REBUILT_UNVERIFIED'):
        raise RiscvFault('CPU provenance unsupported; extracted authenticity is not verified')
    if manifest.get('build_commit') != RV_SOURCE_COMMIT:
        raise RiscvFault('CPU source commit must be pinned to OSSC v1.12')
    if not isinstance(manifest.get('toolchain'), dict) or not manifest['toolchain']:
        raise RiscvFault('CPU toolchain provenance missing')
    if not isinstance(manifest.get('image_source'), str) or not manifest['image_source'].strip():
        raise RiscvFault('CPU image_source missing')
    if not isinstance(data, bytes) or len(data) > 400000:
        raise RiscvFault('CPU HEX input invalid or too large')
    try:
        lines = data.decode('ascii').splitlines()
    except UnicodeDecodeError as exc:
        raise RiscvFault('CPU HEX must be ASCII') from exc
    memory = bytearray()
    eof = False
    for line in lines:
        if not line or eof or not line.startswith(':') or any(c not in '0123456789abcdefABCDEF' for c in line[1:]):
            raise RiscvFault('Invalid CPU HEX line or data after EOF')
        try:
            record = bytes.fromhex(line[1:])
        except ValueError as exc:
            raise RiscvFault('Invalid CPU HEX encoding') from exc
        if len(record) < 5 or len(record) != record[0] + 5 or sum(record) & 255:
            raise RiscvFault('CPU HEX size/checksum mismatch')
        count, address, kind = record[0], int.from_bytes(record[1:3], 'big'), record[3]
        if kind == 1:
            if record != bytes.fromhex('00000001ff'):
                raise RiscvFault('Invalid CPU HEX EOF')
            eof = True
        elif kind == 0:
            if count != 4 or address != len(memory)//4 or len(memory)+4 > RV_RAM_SIZE:
                raise RiscvFault('CPU HEX word address/width exceeds contiguous RAM image')
            memory.extend(record[4:8][::-1])
        else:
            raise RiscvFault('CPU HEX record type not supported')
    if not eof or len(memory) < 0x84:
        raise RiscvFault('CPU HEX missing EOF or reset instruction')
    digest = _rvhashlib.sha256(memory).hexdigest()
    if manifest.get('memory_sha256') != digest:
        raise RiscvFault('CPU memory SHA256 mismatch')
    info = {key:manifest[key] for key in expected}
    info.update({key:manifest[key] for key in ('provenance_level','build_commit',
                                            'toolchain','image_source','memory_sha256')})
    info.update(bytes=len(memory), entry=RV_RESET_VECTOR,
                sha256=_rvhashlib.sha256(data).hexdigest(),
                authenticity_verified=False, firmware_1_12_booted=False,
                qualified=False, qualifier='NOT_QUALIFIED', flash_permission=False)
    return bytes(memory), info

class RiscvFault(RuntimeError):
    """Explicit unsupported or invalid behavior; never silently succeeds."""


def rv_u32(n):
    return n & RV32_MASK


def rv_signed(n, bits=32):
    n &= (1 << bits) - 1
    return n - (1 << bits) if n & (1 << (bits - 1)) else n


class RiscvBus:
    """RAM-only exact address bounds; register shadows are *not* hardware emulation."""
    MMIO_RANGES = (
        (0x20000, 0x20020, 'timer'),
        (0x20020, 0x20028, 'jtag_uart'),
        (0x20100, 0x20200, 'flash_control'),
        (0x21000, 0x21020, 'crc'),
        (0x21020, 0x21040, 'i2c_sd'),
        (0x21040, 0x21060, 'i2c_video'),
        (0x210d0, 0x210e0, 'pio_remote'),
        (0x210e0, 0x210f0, 'pio_lcd'),
        (0x22000, 0x22100, 'scanconverter'),
        (0x24000, 0x24400, 'osd'),
        (0x28000, 0x28100, 'pll'),
        (0x800000, 0xa00000, 'flash_xip'),
    )

    def __init__(self):
        self.ram = bytearray(RV_RAM_SIZE)
        self.known = bytearray(RV_RAM_SIZE)
        self.loaded = bytearray(RV_RAM_SIZE)
        self.mmio_trace = _rvdeque(maxlen=1024)
        self.mmio_writes = {}
        self.unsupported = []

    def ram_index(self, address, count):
        if count <= 0 or not (RV_RAM_BASE <= address and address + count <= RV_RAM_BASE + RV_RAM_SIZE):
            raise RiscvFault('Unmapped RAM at 0x%08x (%d bytes)' % (address, count))
        return address - RV_RAM_BASE

    def load(self, address, data):
        data = bytes(data)
        idx = self.ram_index(address, len(data))
        self.ram[idx:idx+len(data)] = data
        self.known[idx:idx+len(data)] = b'\1' * len(data)
        self.loaded[idx:idx+len(data)] = b'\1' * len(data)

    def mmio_name(self, address, count):
        for start, end, name in self.MMIO_RANGES:
            if start <= address and address + count <= end:
                return name
        return None

    def access(self, address, count, *, write=None, fetch=False):
        if address < 0 or address > RV32_MASK or count not in (1, 2, 4):
            raise RiscvFault('Invalid bus address/count')
        if (count == 2 and address % 2) or (count == 4 and address % 4):
            raise RiscvFault('Unaligned access at 0x%08x size %d' % (address, count))
        if RV_RAM_BASE <= address and address + count <= RV_RAM_BASE + RV_RAM_SIZE:
            ix = self.ram_index(address, count)
            if write is None:
                provenance = self.loaded if fetch else self.known
                if any(b == 0 for b in provenance[ix:ix+count]):
                    raise RiscvFault('Uninitialized %s read at 0x%08x' % ('instruction' if fetch else 'data', address))
                return int.from_bytes(self.ram[ix:ix+count], 'little')
            self.ram[ix:ix+count] = (write & ((1 << (count * 8)) - 1)).to_bytes(count, 'little')
            self.known[ix:ix+count] = b'\1' * count
            # Guest-generated code is modeled as executable in on-chip RAM.
            self.loaded[ix:ix+count] = b'\1' * count
            return None
        device = self.mmio_name(address, count)
        if fetch or device == 'flash_xip':
            raise RiscvFault('Unmodeled instruction/flash bus at 0x%08x' % address)
        if device is None:
            raise RiscvFault('Unmapped MMIO at 0x%08x' % address)
        # A trace is useful, but a successful write cannot be faked as an
        # accepted hardware transaction. All non-RAM accesses are blocking.
        self.mmio_trace.append(dict(device=device, operation='read' if write is None else 'write',
                                    address='0x%08x' % address, size=count,
                                    value=None if write is None else '0x%08x' % rv_u32(write),
                                    fidelity='UNIMPLEMENTED'))
        raise RiscvFault('MMIO %s %s at 0x%08x not implemented' %
                         (device, 'read' if write is None else 'write', address))

    def read(self, address, count, *, fetch=False):
        return self.access(address, count, fetch=fetch)

    def write(self, address, count, value):
        return self.access(address, count, write=value)

    def load_elf32(self, file_or_bytes):
        if isinstance(file_or_bytes, (bytes, bytearray)):
            data = bytes(file_or_bytes)
        else:
            from pathlib import Path as _RVPath
            p = _RVPath(file_or_bytes)
            if p.stat().st_size > 16 * 1024 * 1024:
                raise RiscvFault('ELF input exceeds 16 MiB safety limit')
            data = p.read_bytes()
        if data.startswith(b'OSSC') or data.startswith(b'OSS2'):
            raise RiscvFault('Firmware updater .bin encapsulates FPGA; not RISC-V ELF')
        if not (52 <= len(data) <= 16 * 1024 * 1024) or data[:7] != b'\x7fELF\x01\x01\x01':
            raise RiscvFault('Expected little-endian ELF32 RISC-V, not FPGA/HEX/binary')
        header = _rvstruct.unpack_from('<16sHHIIIIIHHHHHH', data)
        etype, machine, version, entry, phoff, flags = header[1], header[2], header[3], header[4], header[5], header[7]
        phentsize, phnum = header[9], header[10]
        if etype != 2 or machine != 243 or version != 1 or header[8] != 52:
            raise RiscvFault('Expected linked ET_EXEC RISC-V ELF32 (machine=243)')
        # RVE ELF flag is 0x8; some custom historical toolchains don't set it.
        # Explicitly reject known incompatible float ABI; leave RVE flag advisory.
        if flags & 0x6:
            raise RiscvFault('Floating-point ABI incompatible with configured Zero-riscy RV32E')
        if phentsize != 32 or not 1 <= phnum <= 128 or phoff < 52 or phoff > len(data) or phentsize * phnum > len(data) - phoff:
            raise RiscvFault('Invalid ELF program header table')
        if entry & 1 or not (RV_RAM_BASE <= entry < RV_RAM_BASE + RV_RAM_SIZE):
            raise RiscvFault('ELF entry not halfword aligned in v1.12 on-chip RAM')
        segs, exec_entry = [], False
        for n in range(phnum):
            ptype, off, va, pa, fsize, msize, pflags, align = _rvstruct.unpack_from('<8I', data, phoff+n*32)
            if ptype != 1: continue
            if msize == 0 or fsize > msize or off > len(data) or fsize > len(data)-off:
                raise RiscvFault('Invalid ELF PT_LOAD sizes')
            if pa not in (0, va):
                raise RiscvFault('Separate LMA/VMA requires startup copy; not modeled')
            if align not in (0, 1) and ((align & (align - 1)) or va % align != off % align):
                raise RiscvFault('Invalid PT_LOAD alignment')
            self.ram_index(va, msize)
            # PT_LOAD overlap is legal: map in ELF program-header order.
            if pflags & 1 and va <= entry < va+fsize:
                exec_entry = True
            segs.append((va, msize, data[off:off+fsize]+bytes(msize-fsize), fsize, pflags))
        if not segs or not exec_entry:
            raise RiscvFault('ELF entry must be in file-backed executable PT_LOAD')
        new_ram = bytearray(RV_RAM_SIZE)
        new_known = bytearray(RV_RAM_SIZE)
        new_loaded = bytearray(RV_RAM_SIZE)
        for va, _, contents, file_size, pflags in segs:
            ix = va-RV_RAM_BASE
            new_ram[ix:ix+len(contents)] = contents
            new_known[ix:ix+len(contents)] = b'\1'*len(contents)
            # File-backed code only. Zero-filled BSS is valid data, never executable.
            # Only file-backed executable segments are legal CPU fetches.
            # Later overlapping segments override previous execute permissions.
            new_loaded[ix:ix+len(contents)] = bytes(len(contents))
            if pflags & 1:
                new_loaded[ix:ix+file_size] = b'\1'*file_size
        if not all(new_loaded[entry-RV_RAM_BASE:entry-RV_RAM_BASE+2]):
            raise RiscvFault('ELF entry overwritten by a non-executable segment')
        self.ram, self.known, self.loaded = new_ram, new_known, new_loaded
        self.mmio_trace.clear()
        self.mmio_writes.clear()
        return dict(entry=entry, segments=len(segs), sha256=_rvhashlib.sha256(data).hexdigest(),
                    abi_flags='0x%x' % flags, rv32e_elf_flag=bool(flags & 8),
                    provenance='external ELF, NOT official firmware identity')


class RiscvPulpinoCPU:
    """Experimental RV32E I/M and partial C: no CSR/IRQ/traps/actual peripherals."""
    def __init__(self, bus=None):
        self.bus = bus or RiscvBus()
        self.x = [0] * 16
        self.pc = RV_RAM_BASE
        self.steps = 0
        self.trace = _rvdeque(maxlen=16384)
        self.halt_reason = None
        self.image_info = None

    def reg(self, num):
        if num >= 16:
            raise RiscvFault('RV32E register x%d illegal; only x0..x15 exist on Zero-riscy v1.12' % num)
        return 0 if num == 0 else self.x[num]

    def setreg(self, num, value):
        if num >= 16:
            raise RiscvFault('RV32E register x%d illegal; only x0..x15 exist' % num)
        if num:
            self.x[num] = rv_u32(value)

    def load_elf32(self, path):
        info = self.bus.load_elf32(path)
        self.x = [0] * 16
        self.steps = 0
        self.trace.clear()
        self.pc = info['entry']
        self.halt_reason = None
        self.image_info = info
        return info

    def load_synthetic(self, data, address=RV_RAM_BASE):
        if bytes(data).startswith((b'OSSC', b'OSS2', b'\x7fELF')):
            raise RiscvFault('Refusing firmware update/ELF as synthetic raw instructions')
        if address % 2:
            raise RiscvFault('RISC-V address must be 2-byte aligned')
        self.bus = type(self.bus)()
        self.bus.load(address, data)
        self.x = [0] * 16
        self.pc = address
        self.steps = 0
        self.trace.clear()
        self.halt_reason = None
        self.image_info = dict(entry=address, bytes=len(data), source='synthetic raw test only')

    def load_cpu_word_hex(self, data, manifest):
        memory, info = inspect_cpu_word_hex(data, manifest)
        # Validate everything before replacing the prior experiment's state.
        bus = type(self.bus)()
        bus.load(RV_RAM_BASE, memory)
        self.bus = bus
        self.x = [0] * 16
        self.pc = RV_RESET_VECTOR
        self.steps = 0
        self.trace.clear()
        self.halt_reason = None
        self.image_info = info
        return info

    def load_cpu_word_hex_file(self, filename):
        from pathlib import Path as _RVPath
        import json as _RVJson
        path = _RVPath(filename)
        sidecar = _RVPath(str(path)+'.json')
        if path.stat().st_size > 400000 or sidecar.stat().st_size > 65536:
            raise RiscvFault('CPU HEX or manifest file too large')
        manifest = _RVJson.loads(sidecar.read_text(encoding='utf-8'))
        return self.load_cpu_word_hex(path.read_bytes(), manifest)

    def _muldiv(self, a, b, code):
        sa, sb = rv_signed(a), rv_signed(b)
        if code == 0: return a * b
        if code == 1: return (sa * sb) >> 32
        if code == 2: return (sa * b) >> 32
        if code == 3: return (a * b) >> 32
        if code in (4, 5):
            if b == 0: return RV32_MASK
            if code == 5: return a // b
            if sa == -0x80000000 and sb == -1: return sa
            return (abs(sa) // abs(sb)) * (-1 if (sa < 0) != (sb < 0) else 1)
        if code in (6, 7):
            if b == 0: return a
            if code == 7: return a % b
            if sa == -0x80000000 and sb == -1: return 0
            quotient = (abs(sa) // abs(sb)) * (-1 if (sa < 0) != (sb < 0) else 1)
            return sa - quotient * sb
        raise RiscvFault('Unsupported RISC-V M subopcode')

    def _compressed(self, h, pc):
        op = h & 3
        f = (h >> 13) & 7
        rp = lambda shift: 8 + ((h >> shift) & 7)
        def ci(): return rv_signed(((h >> 12) & 1) << 5 | (h >> 2) & 31, 6)
        def cj():
            imm = (((h >> 12) & 1) << 11 | ((h >> 11) & 1) << 4 |
                   ((h >> 9) & 3) << 8 | ((h >> 8) & 1) << 10 |
                   ((h >> 7) & 1) << 6 | ((h >> 6) & 1) << 7 |
                   ((h >> 3) & 7) << 1 | ((h >> 2) & 1) << 5)
            return rv_signed(imm, 12)
        def cb():
            imm = (((h >> 12) & 1) << 8 | ((h >> 10) & 3) << 3 |
                   ((h >> 5) & 3) << 6 | ((h >> 3) & 3) << 1 |
                   ((h >> 2) & 1) << 5)
            return rv_signed(imm, 9)
        if op == 0:
            if f == 0:  # c.addi4spn
                nz = (((h >> 7) & 15) << 6 | ((h >> 11) & 3) << 4 |
                      ((h >> 5) & 1) << 3 | ((h >> 6) & 1) << 2)
                if nz == 0: raise RiscvFault('Illegal C.ADDI4SPN zero immediate')
                self.setreg(rp(2), self.reg(2) + nz)
            elif f in (2, 6):
                off = (((h >> 10) & 7) << 3 | ((h >> 6) & 1) << 2 | ((h >> 5) & 1) << 6)
                addr = rv_u32(self.reg(rp(7)) + off)
                if f == 2: self.setreg(rp(2), self.bus.read(addr, 4))
                else: self.bus.write(addr, 4, self.reg(rp(2)))
            else: raise RiscvFault('Unsupported compressed quadrant0 funct3=%d' % f)
        elif op == 1:
            rd = (h >> 7) & 31
            imm = ci()
            if f == 0: self.setreg(rd, self.reg(rd) + imm)
            elif f == 1:  # C.JAL (RV32 only)
                self.setreg(1, pc + 2)
                return rv_u32(pc+cj())
            elif f == 2: self.setreg(rd, imm)
            elif f == 3:
                if rd == 2:  # c.addi16sp
                    val = (((h >> 12) & 1) << 9 | ((h >> 6) & 1) << 4 |
                           ((h >> 5) & 1) << 6 | ((h >> 3) & 3) << 7 |
                           ((h >> 2) & 1) << 5)
                    if val == 0: raise RiscvFault('Illegal C.ADDI16SP')
                    self.setreg(2, self.reg(2) + rv_signed(val, 10))
                else:
                    if rd == 0 or imm == 0: raise RiscvFault('Illegal C.LUI')
                    self.setreg(rd, imm << 12)
            elif f == 4:
                r = rp(7)
                sub = (h >> 10) & 3
                if sub in (0, 1):
                    shift = ((h >> 12) & 1) << 5 | ((h >> 2) & 31)
                    if shift & 32: raise RiscvFault('Reserved C shift shamt[5] RV32')
                    self.setreg(r, self.reg(r) >> shift if sub == 0 else rv_signed(self.reg(r)) >> shift)
                elif sub == 2: self.setreg(r, self.reg(r) & imm)
                else:
                    if (h >> 12) & 1: raise RiscvFault('Unsupported C RV64/extension ALU')
                    other = self.reg(rp(2))
                    sel = (h >> 5) & 3
                    value = self.reg(r)
                    self.setreg(r, (value-other) if sel == 0 else value ^ other if sel == 1 else value | other if sel == 2 else value & other)
            elif f == 5: return rv_u32(pc+cj())
            elif f in (6, 7):
                if (self.reg(rp(7)) == 0) == (f == 6): return rv_u32(pc+cb())
            else: raise RiscvFault('Unsupported compressed quadrant1 funct3=%d' % f)
        elif op == 2:
            rd = (h >> 7) & 31
            rs2 = (h >> 2) & 31
            if f == 0:
                if ((h >> 12) & 1): raise RiscvFault('Reserved C.SLLI shamt[5] RV32')
                self.setreg(rd, self.reg(rd) << ((h >> 2) & 31))
            elif f == 2:  # c.lwsp
                if not rd: raise RiscvFault('Illegal C.LWSP rd=x0')
                offset = (((h >> 12) & 1) << 5 | ((h >> 4) & 7) << 2 | ((h >> 2) & 3) << 6)
                self.setreg(rd, self.bus.read(rv_u32(self.reg(2)+offset), 4))
            elif f == 6:  # c.swsp
                offset = (((h >> 9) & 15) << 2 | ((h >> 7) & 3) << 6)
                self.bus.write(rv_u32(self.reg(2)+offset), 4, self.reg(rs2))
            elif f == 4:
                if ((h >> 12) & 1) == 0:
                    if rs2 == 0:
                        if rd == 0: raise RiscvFault('Illegal C.JR x0')
                        return self.reg(rd) & ~1
                    self.setreg(rd, self.reg(rs2))
                else:
                    if rs2 == 0:
                        if rd == 0: raise RiscvFault('C.EBREAK trap (not implemented)')
                        self.setreg(1, pc+2)
                        return self.reg(rd) & ~1
                    self.setreg(rd, self.reg(rd) + self.reg(rs2))
            else: raise RiscvFault('Unsupported compressed quadrant2 funct3=%d' % f)
        else: raise RiscvFault('Reserved compressed opcode')
        return rv_u32(pc+2)

    def _execute(self, w, pc):
        op = w & 0x7f
        rd, f3, rs1, rs2, f7 = (w >> 7) & 31, (w >> 12) & 7, (w >> 15) & 31, (w >> 20) & 31, (w >> 25) & 127
        imm = rv_signed(w >> 20, 12)
        nxt = rv_u32(pc+4)
        if op == 0x37: self.setreg(rd, w & 0xfffff000)
        elif op == 0x17: self.setreg(rd, pc + (w & 0xfffff000))
        elif op == 0x6f:
            off = ((w >> 31) & 1) << 20 | ((w >> 12) & 255) << 12 | ((w >> 20) & 1) << 11 | ((w >> 21) & 1023) << 1
            self.setreg(rd, nxt)
            nxt = rv_u32(pc + rv_signed(off, 21))
        elif op == 0x67:
            if f3 != 0: raise RiscvFault('Illegal JALR funct3')
            target = rv_u32(self.reg(rs1)+imm) & ~1
            self.setreg(rd, nxt)
            nxt = target
        elif op == 0x63:
            a, b = self.reg(rs1), self.reg(rs2)
            tests = {0:a == b, 1:a != b, 4:rv_signed(a) < rv_signed(b), 5:rv_signed(a) >= rv_signed(b), 6:a < b, 7:a >= b}
            if f3 not in tests: raise RiscvFault('Invalid branch funct3')
            if tests[f3]:
                off = (((w >> 31) & 1) << 12 | ((w >> 7) & 1) << 11 | ((w >> 25) & 63) << 5 | ((w >> 8) & 15) << 1)
                nxt = rv_u32(pc+rv_signed(off, 13))
        elif op == 0x03:
            if f3 not in (0,1,2,4,5): raise RiscvFault('Unsupported load funct3')
            count = 4 if f3 == 2 else 2 if f3 in (1,5) else 1
            val = self.bus.read(rv_u32(self.reg(rs1)+imm), count)
            self.setreg(rd, rv_signed(val, 8 if f3 == 0 else 16) if f3 in (0,1) else val)
        elif op == 0x23:
            if f3 not in (0,1,2): raise RiscvFault('Unsupported store funct3')
            offset = rv_signed(((w >> 25) << 5) | ((w >> 7) & 31), 12)
            self.bus.write(rv_u32(self.reg(rs1)+offset), 1 << f3, self.reg(rs2))
        elif op == 0x13:
            a = self.reg(rs1)
            if f3 == 0: v = a + imm
            elif f3 == 2: v = int(rv_signed(a) < imm)
            elif f3 == 3: v = int(a < rv_u32(imm))
            elif f3 == 4: v = a ^ imm
            elif f3 == 6: v = a | imm
            elif f3 == 7: v = a & imm
            elif f3 == 1:
                if f7 != 0: raise RiscvFault('Unsupported SLLI extension')
                v = a << (rs2 & 31)
            elif f3 == 5:
                if f7 == 0: v = a >> (rs2 & 31)
                elif f7 == 0x20: v = rv_signed(a) >> (rs2 & 31)
                else: raise RiscvFault('Unsupported SRLI/SRAI extension')
            else: raise RiscvFault('Invalid OP-IMM funct3')
            self.setreg(rd, v)
        elif op == 0x33:
            a, b = self.reg(rs1), self.reg(rs2)
            if f7 == 1: v = self._muldiv(a,b,f3)
            elif f7 in (0,0x20):
                if f7 == 0x20 and f3 not in (0,5): raise RiscvFault('Unsupported OP funct7')
                if f3 == 0: v = a-b if f7 else a+b
                elif f3 == 1: v = a << (b & 31)
                elif f3 == 2: v = int(rv_signed(a) < rv_signed(b))
                elif f3 == 3: v = int(a < b)
                elif f3 == 4: v = a ^ b
                elif f3 == 5: v = rv_signed(a) >> (b&31) if f7 else a >> (b&31)
                elif f3 == 6: v = a | b
                else: v = a & b
            else: raise RiscvFault('Unsupported OP funct7')
            self.setreg(rd, v)
        elif op == 0x0f:
            if f3 not in (0,1): raise RiscvFault('Unsupported FENCE opcode')
            # FENCE is a model-level ordering barrier; caches/DMA not modeled.
        elif op == 0x73:
            raise RiscvFault('CSR/ECALL/EBREAK/traps not yet emulated: 0x%08x' % w)
        else: raise RiscvFault('Unsupported RISC-V instruction 0x%08x at 0x%08x' % (w,pc))
        return nxt

    def step(self):
        if self.halt_reason:
            raise RiscvFault('CPU blocked: '+self.halt_reason)
        pc = self.pc
        try:
            if pc & 1: raise RiscvFault('Misaligned instruction PC 0x%08x' % pc)
            lo = self.bus.read(pc, 2, fetch=True)
            if lo & 3 != 3:
                word = lo
                nxt = self._compressed(word, pc)
                size = 2
            else:
                hi = self.bus.read(pc+2, 2, fetch=True)
                word = lo | hi << 16
                nxt = self._execute(word, pc)
                size = 4
            if nxt & 1: raise RiscvFault('Misaligned branch target 0x%08x' % nxt)
            self.pc = nxt
            self.x[0] = 0
            self.steps += 1
            if hasattr(self.bus, 'clock_guest'):
                self.bus.clock_guest(1)  # one *model tick* per retired instruction
            self.trace.append(dict(pc='0x%08x'%pc, word='0x%0*x'%(size*2,word), size=size, next_pc='0x%08x'%nxt))
        except RiscvFault as exc:
            self.halt_reason = str(exc)
            self.trace.append(dict(pc='0x%08x'%pc, fault=self.halt_reason))
            raise
        return self.pc

    def run(self, max_steps=1000):
        if not 1 <= max_steps <= 1000000: raise RiscvFault('Instruction budget out of bounds')
        fault = None
        for _ in range(max_steps):
            try: self.step()
            except RiscvFault as exc:
                fault = str(exc)
                break
        return self.report(fault)

    def is_breakpoint_address(self, address):
        return type(address) is int and not address & 1 and RV_RAM_BASE <= address < RV_RAM_BASE + RV_RAM_SIZE

    def run_until(self, max_steps=1000, stop_before_pcs=()):
        """Run guest code until an exact pre-instruction PC breakpoint.

        Breakpoints are host controls only: they do not patch guest RAM, skip
        instructions, advance device timers, or synthesize an interrupt.
        """
        if not isinstance(max_steps, int) or not 1 <= max_steps <= 1000000:
            raise RiscvFault('Instruction budget out of bounds')
        stops = frozenset(stop_before_pcs)
        if len(stops) > 64:
            raise RiscvFault('Too many CPU breakpoints')
        for address in stops:
            if not self.is_breakpoint_address(address):
                raise RiscvFault('Invalid CPU breakpoint address')
        if self.halt_reason:
            return self.report(self.halt_reason)
        for _ in range(max_steps):
            if self.pc in stops:
                result = self.report()
                result['status'] = 'BREAKPOINT'
                result['stop_reason'] = 'PRE_INSTRUCTION_PC_MATCH'
                result['breakpoint_pc'] = '0x%08x' % self.pc
                return result
            try:
                self.step()
            except RiscvFault as exc:
                return self.report(str(exc))
        result = self.report()
        result['stop_reason'] = 'INSTRUCTION_BUDGET'
        return result

    def report(self, fault=None):
        return dict(cpu='PULPino Zero-riscy (RV32E + M, partial C; CSR not emulated)',
                    board_profile=BOARD_PROFILE, firmware_profile=FW_PROFILE,
                    cpu_isa='RV32EMC', evidence_level='MODEL_ONLY',
                    model_ticks=self.steps, hardware_cycles=None,
                    clock_model='ONE_TICK_PER_RETIRED_INSTRUCTION_NOT_CYCLE_ACCURATE',
                    source_commit=RV_SOURCE_COMMIT, pc='0x%08x'%self.pc,
                    executed_instructions=self.steps, registers=['0x%08x'%v for v in self.x],
                    image=self.image_info, trace=list(self.trace)[-80:],
                    mmio_trace=list(self.bus.mmio_trace)[-50:],
                    status='BLOCKED' if fault or self.halt_reason else 'MODEL_ONLY',
                    blocked_reason=fault or self.halt_reason,
                    firmware_1_12_booted=False, lcd_from_firmware=False,
                    full_fpga_hdmi=False, qualifier='NOT_QUALIFIED', flash_permission=False,
                    avalon=self.bus.summary() if hasattr(self.bus,'summary') else None)

    def full_debug_report(self):
        """Bounded diagnostic export, never a full firmware boot certificate."""
        result = self.report()
        trace = list(self.trace)
        committed = sum('word' in record for record in trace)
        result['instruction_trace'] = trace
        result['instruction_trace_records'] = len(trace)
        result['trace_capacity'] = self.trace.maxlen
        result['trace_truncated'] = committed < self.steps
        result['cpu_registers_at_stop'] = ['0x%08x' % value for value in self.x]
        result['firmware_1_12_booted'] = False
        result['full_fpga_hdmi'] = False
        result['qualifier'] = 'NOT_QUALIFIED'
        result['flash_permission'] = False
        return result



# ---------------------------------------------------------------------------
# OSSC v1.12 RISC-V bus integration (MODELLED / tests / NEVER FLASH)
# Source: marqs85/ossc @ 429b0f720178f98e96b7ab63ff79934ed6026536
# sys.qsys, ip/osd_generator/osd_generator_top.sv,
# ip/sc_config/sc_config_top.sv, software/sys_controller/ossc/controls.c
# Original OSSC source/ROM © Markus Hiienkari and contributors, GPLv3+.
# This covers documented registers only, not the complete Cyclone IV fabric.
# ---------------------------------------------------------------------------

OSSC112_RC_CODES = {
    'Up': 0x3E2D, 'Down': 0x3ECD, 'Left': 0x3EAD,
    'Right': 0x3E6D, 'Return': 0x3E1D, 'KP_Enter': 0x3E1D,
    'Escape': 0x3EED, 'm': 0x3E4D, 'M': 0x3E4D,
}


# ------------------- OSSC v1.12 Avalon peripheral progression -------------
# Hardware address and bit-field definitions checked against v1.12 upstream:
# sys.qsys, drivers/inc/altera_avalon_timer_regs.h,
# ip/i2c_opencores/inc/i2c_opencores_regs.h.
# Models are instruction-ticked, NOT clock-accurate 27MHz FPGA simulation.
class Ossc112Timer:
    """Altera Avalon 32-bit interval timer: software-visible register subset."""
    def __init__(self, words=2):
        self.words = words
        self.period = 0xffffffff
        self.counter = self.period
        self.snapshot = self.counter
        self.control = 0
        self.running = False
        self.timeout = False
        self.ticks = 0

    def step(self, cycles=1):
        if cycles < 0: raise ValueError('negative timer cycles')
        self.ticks += cycles
        if not self.running or not cycles: return
        # Efficiently handle a budget of *instruction-equivalent* ticks.
        while cycles and self.running:
            if cycles < self.counter:
                self.counter -= cycles
                break
            cycles -= self.counter
            self.timeout = True
            if self.control & 2:  # CONT
                self.counter = self.period + 1
            else:
                self.counter = 0
                self.running = False

    def read(self, index):
        if index == 0: return int(self.timeout) | (2 if self.running else 0)
        if index == 1: return self.control & 3
        if 2 <= index < 2 + self.words:
            return (self.period >> (16 * (index - 2))) & 0xffff
        if 2 + self.words <= index < 2 + 2 * self.words:
            return (self.snapshot >> (16 * (index - 2 - self.words))) & 0xffff
        raise RiscvFault('Undocumented Avalon timer index %d' % index)

    def write(self, index, value):
        value &= 0xffff
        if index == 0:
            self.timeout = False
        elif index == 1:
            self.control = value & 3
            if value & 8: self.running = False
            if value & 4:
                self.counter = self.period + 1
                self.running = True
        elif 2 <= index < 2 + self.words:
            shift = 16 * (index - 2)
            self.period = (self.period & ~(0xffff << shift)) | (value << shift)
            self.counter = self.period + 1
        elif 2 + self.words <= index < 2 + 2 * self.words:
            self.snapshot = self.counter
        else:
            raise RiscvFault('Undocumented Avalon timer index %d' % index)


class Ossc112I2CRegisterDevice:
    """Transaction-level I2C register shadow, NOT an analog device simulation.

    Register *writes* are recorded. Only grounded reset values and previously
    written registers are readable; unverified reset defaults fail explicitly.
    Origin: OSSC 1.12 TVP7002/IT6613/THS7353/PCM1862 register headers and drivers.
    """
    def __init__(self, name, address, defaults=None, page_register=None, bank_register=None):
        self.name = name
        self.address = address
        self.page_register = page_register
        self.bank_register = bank_register
        self.bank = 0
        self.pointer = None
        self.awaiting_pointer = True
        self.writes = 0
        self.reads = 0
        self.unmodeled_reads = 0
        self.registers = dict(defaults or {})

    def start(self, read):
        if not read:
            self.awaiting_pointer = True

    def stop(self):
        self.awaiting_pointer = True

    def _bank_select(self, index):
        return index == self.page_register or index == self.bank_register

    def write(self, value):
        value &= 0xff
        if self.awaiting_pointer:
            self.pointer = value
            self.awaiting_pointer = False
            return ('POINTER', value)
        if self.pointer is None:
            raise RiscvFault('%s register pointer missing' % self.name)
        reg = self.pointer
        if self._bank_select(reg):
            self.bank = value
            result = ('BANK', value)
        else:
            # PCM1862 page 1 DSP2 configuration bit0/bit2 are busy flags.
            # The model completes a single DSP2 write immediately; no audio DSP
            # engine exists, so this is a software-handshake approximation.
            if self.name == 'PCM1862' and self.bank == 1 and reg == 0x01 and value & 1:
                self.registers[(self.bank, reg)] = value & ~0x05
            else:
                self.registers[(self.bank, reg)] = value
            self.writes += 1
            result = ('REG_WRITE', reg, value)
        self.pointer = (reg + 1) & 0xff
        return result

    def read(self):
        if self.pointer is None:
            raise RiscvFault('%s read without register pointer' % self.name)
        reg = self.pointer
        if self._bank_select(reg):
            value = self.bank
        else:
            key = (self.bank, reg)
            if key not in self.registers:
                self.unmodeled_reads += 1
                raise RiscvFault('%s bank %d register 0x%02x RESET UNKNOWN (fail closed)' %
                                (self.name, self.bank, reg))
            value = self.registers[key]
        self.pointer = (reg + 1) & 0xff
        self.reads += 1
        return value

    def describe(self):
        return {'i2c_address':'0x%02x'%self.address,'bank':self.bank,
                'stored_registers':len(self.registers),'writes':self.writes,
                'reads':self.reads,'unmodeled_reads':self.unmodeled_reads,
                'fidelity':'CONTROL_REGISTER_SHADOW_ONLY_NOT_ANALOG_OR_PHY'}


class Ossc112LCDModel:
    """ST7032-like 16x2 LCD command/data subset driven by guest SPI writes.

    Keeps DDRAM text and cursor, but has no LCD analog timing or graphics.
    """
    def __init__(self):
        self.ddram = bytearray(b' '*80)
        self.cursor = 0
        self.command_count = 0
        self.write_count = 0
        self.commands = _rvdeque(maxlen=64)

    def receive(self, value, is_data):
        value &= 0xff
        if not is_data:
            self.command_count += 1
            self.commands.append(value)
            if value == 0x01:
                self.ddram[:] = b' '*80
                self.cursor = 0
            elif value == 0x02:
                self.cursor = 0
            elif value & 0x80:
                self.cursor = value & 0x7f
            # More LCD controller commands are not modeled as hardware.
            return
        if 0 <= self.cursor < 80:
            self.ddram[self.cursor] = value
        self.cursor = (self.cursor + 1) & 0x7f
        self.write_count += 1

    def lines(self):
        return (bytes(self.ddram[:16]).decode('cp437','replace'),
                bytes(self.ddram[0x40:0x50]).decode('cp437','replace'))


class Ossc112I2CMaster:
    """OpenCores byte-addressed I2C master at 32-bit Avalon word offsets.

    Address ACK reflects registered slave presence only. Unknown slave NACK;
    unknown register RESET values trap instead of falsely returning zeros.
    This does not simulate electrical I2C waveforms, sample clocks or bus stalls.
    """
    def __init__(self, name, devices=None, spi_callback=None):
        self.name = name
        self.devices = {d.address:d for d in (devices or ())}
        self.spi_callback = spi_callback
        self.registers = [0, 0, 0, 0xff, 0]
        self.status = 0
        self.transactions = _rvdeque(maxlen=128)
        self.active_address = None
        self.active_device = None
        self.active_read = None
        self.spi_bytes = _rvdeque(maxlen=128)

    def read(self, idx):
        if idx == 4: return self.status
        if 0 <= idx < 5: return self.registers[idx]
        raise RiscvFault('Unmapped %s index %d' % (self.name, idx))

    def write(self, idx, value):
        if not 0 <= idx < 5: raise RiscvFault('Unmapped %s index %d' % (self.name,idx))
        value &= 255
        if idx != 4:
            self.registers[idx] = value
            return
        # Reject unsupported operations before mutating IF, slave state or LCD.
        # SPI_read() is a separate RX operation in the official HAL. It cannot
        # be represented as a write of stale TXR to the LCD.
        if value & 0x30:
            if not (self.registers[2] & 0x80):
                raise RiscvFault('%s I2C controller is disabled' % self.name)
            if value & 4:
                if value & 0x20:
                    raise RiscvFault('%s SPI receive not modeled' % self.name)
                if self.spi_callback is None:
                    raise RiscvFault('%s SPI slave not modeled' % self.name)
            else:
                if (value & 0x30) == 0x30:
                    raise RiscvFault('%s simultaneous I2C RD/WR unsupported' % self.name)
                if value & 0x80 and not value & 0x10:
                    raise RiscvFault('%s I2C address requires STA+WR' % self.name)
                if not value & 0x80 and self.active_device is not None:
                    if bool(value & 0x20) != self.active_read:
                        raise RiscvFault('%s I2C transfer direction mismatch' % self.name)
        if value & 1: self.status &= ~1  # IACK
        if value & (0x10 | 0x20):
            if not (self.registers[2] & 0x80):
                raise RiscvFault('%s I2C controller is disabled' % self.name)
            if value & 4:  # SPI master mode, used by OSSC LCD and SD card
                byte=self.registers[3]
                self.spi_bytes.append(byte)
                if self.spi_callback is not None:
                    self.spi_callback(byte, value)
                    self.transactions.append(('SPI_LCD_CLOCKED',byte,value))
                else:
                    self.transactions.append(('SPI_UNMODELLED_SLAVE',byte,value))
                self.status = 1
            elif value & 0x80:  # I2C START + WR/RD slave address
                byte=self.registers[3]
                addr, rd = byte >> 1, byte & 1
                self.active_address = addr
                self.active_read = bool(rd)
                self.active_device = self.devices.get(addr)
                if self.active_device is None:
                    self.status = 0xc1  # BUSY + RXNACK + IF
                    self.transactions.append(('NACK_UNMODELLED_SLAVE', addr, rd))
                else:
                    self.active_device.start(bool(rd))
                    self.status = 0x41  # BUSY + IF, ACK
                    self.transactions.append(('ADDR_ACK', addr, rd))
            elif value & 0x20:  # read byte from selected slave
                if self.active_device is None:
                    self.registers[3]=0xff
                    self.status=0xc1
                    self.transactions.append(('NACK_READ',self.active_address,0xff))
                else:
                    byte=self.active_device.read()
                    self.registers[3]=byte
                    self.status=0x41
                    self.transactions.append(('READ',self.active_address,byte))
            else:  # write a register pointer or value
                if self.active_device is None:
                    self.status=0xc1
                    self.transactions.append(('NACK_WRITE',self.active_address,self.registers[3]))
                else:
                    result=self.active_device.write(self.registers[3])
                    self.status=0x41
                    self.transactions.append((result[0],self.active_address,self.registers[3]))
        if value & 0x40:  # STOP, BUSY clears; status RXNACK may remain latched
            if self.active_device is not None:
                self.active_device.stop()
            self.active_address = None
            self.active_device = None
            self.active_read = None
            self.status &= ~0x40
        self.registers[4] = value


class Ossc112SignalPath:
    """Deterministic SYNTHETIC AES wave/sync-source and HDMI mode summary.

    Models coherent status values for guest MMIO tests. Neither TVP7002 ADC
    analog behaviour nor RTL scanconverter/HDMI serialization is implemented.
    """
    # Deliberately keep synthetic and hardware-provenance flags distinct.
    def __init__(self):
        self.source = 'DISCONNECTED'
        self.frames = 0
        self.sync_locked = False
        self.frequency_hz = None
        self.hsync_hz = None
        self.status_words = [0,0,0]

    def connect_neogeo_aes(self):
        self.source = 'SYNTHETIC_NEO_GEO_AES'
        self.frequency_hz = NEOGEO_AES_VSYNC_HZ
        self.hsync_hz = NEOGEO_AES_HSYNC_HZ
        self.sync_locked = True
        self.frames = 0
        # FE_STATUS: vtotal bits 10:0, sync_active bit12, interlace bit11.
        # FE_STATUS2: pcnt_field bits19:0 (nominal 27 MHz system clocks/frame).
        # hsync_width left zero: analog TVP7002 is NOT acquired or measured.
        self.status_words = [NEOGEO_TOTAL_LINES | (1 << 12),
                             round(27000000 / self.frequency_hz) & 0xfffff, 0]

    def disconnect(self):
        self.__init__()

    def frame_tick(self):
        if self.sync_locked: self.frames += 1

    def describe(self, scan_regs):
        hv = scan_regs[6]
        out_width = (hv >> 12) & 0xfff
        out_total = hv & 0xfff
        sl = scan_regs[12]
        return {'input':self.source,'synthetic_sync':self.sync_locked,
                'frontend_hw_cycle_accuracy':False,
                'video_frames_previewed':self.frames,
                'fpga_configured_output_width':out_width,
                'fpga_configured_htotal':out_total,
                'scanline_word':'0x%08x'%sl,
                'adc_analog_model':'NOT_IMPLEMENTED',
                'hdmi_phy_model':'NOT_IMPLEMENTED',
                'fpga_rtl_cycle_accurate':False}




# ---- v0.35: PIN-LEVEL DIGITAL VIDEO WITNESS, never analog/FPGA/PHY qualification ----
class Ossc112VideoPinBridge:
    """CPU-controlled Avalon registers -> RTL-derived timings -> IT6613 input pins.

    This is an *idealized digital timing witness*, NOT execution of Verilog,
    TVP7002 analog ADC, linebuf/PLL/scanline RTL or HDMI TMDS serial PHY.
    Only feed_tvp() observes captured TVP parallel 8-bit samples; only
    clock_hdmi() advances one output pixel clock. No invented analog lock.
    """
    PIPE_CYCLES = 13  # scanconverter PP_PL_END=12 + ossc.v output register

    def __init__(self, scan_regs):
        self.scan_regs = scan_regs
        self.src_rows = {}
        self.input_clock = 0
        self.input_lines = 0
        self._last_h_edge = None
        self._last_v_line = None
        self._prev_hs = 1
        self._prev_vs = 1
        self.input_htotal = None
        self.input_vtotal = None
        self.input_pixels = 0
        self.output_clocks = 0
        self._x = 0
        self._y = 0
        self._fifo = _rvdeque([(0, 0, 0, 1, 1, 0)] * self.PIPE_CYCLES)
        self._last_pins = (0, 0, 0, 1, 1, 0)

    def feed_tvp(self, rgb, hs, vs, de):
        """A single sampled TVP_R/G/B/HS/VS/DE input clock, not RGBS voltage."""
        if (not isinstance(rgb, (tuple, list)) or len(rgb) != 3 or
                any(type(c) is not int or not 0 <= c <= 255 for c in rgb)
                or hs not in (0, 1) or vs not in (0, 1) or de not in (0, 1, False, True)):
            raise RiscvFault('TVP digital pin sample invalid')
        self.input_clock += 1
        if self._prev_vs and not vs:
            if self._last_v_line is not None:
                self.input_vtotal = self.input_lines - self._last_v_line
            self._last_v_line = self.input_lines
            self.src_rows = {}
        if self._prev_hs and not hs:
            if self._last_h_edge is not None:
                self.input_htotal = self.input_clock - self._last_h_edge
            self._last_h_edge = self.input_clock
            self.input_lines += 1
        if de:
            row = self.src_rows.setdefault(self.input_lines, bytearray())
            if len(row) >= 4096 * 3 or len(self.src_rows) > 1152:
                raise RiscvFault('TVP synthetic digital frame exceeds bounded capture')
            row.extend(rgb)
            self.input_pixels += 1
        self._prev_hs = int(hs)
        self._prev_vs = int(vs)

    @staticmethod
    def _signed(raw, bits):
        return raw - (1 << bits) if raw & (1 << (bits - 1)) else raw

    def timing(self):
        """Packed register fields from rtl/scanconverter.v @ OSSC v1.12."""
        h, v, ve = (self.scan_regs[i] for i in (6, 7, 8))
        t = {
            'h_total':h & 4095, 'h_active':(h >> 12) & 4095,
            'h_sync':(h >> 24) & 255, 'h_back':v & 511,
            'v_total':(v >> 9) & 2047, 'v_active':(v >> 20) & 2047,
            'v_sync':ve & 15, 'v_back':(ve >> 4) & 511,
            'interlaced':bool(v >> 31),
        }
        if t['interlaced']:
            raise RiscvFault('Output interlace field phase not modeled by pin witness')
        if (not 1 <= t['h_total'] <= 4095 or not 1 <= t['v_total'] <= 2047 or
                not 1 <= t['h_sync'] < t['h_total'] or
                not 1 <= t['v_sync'] < t['v_total'] or
                not 1 <= t['h_active'] <= t['h_total'] or
                not 1 <= t['v_active'] <= t['v_total'] or
                t['h_sync'] + t['h_back'] + t['h_active'] > t['h_total'] or
                t['v_sync'] + t['v_back'] + t['v_active'] > t['v_total']):
            raise RiscvFault('Invalid/unprogrammed scanconverter output timing')
        return t

    def clock_hdmi(self, *, osd_enable=False, osd_color=0):
        """Clock the six 8-bit/1-bit PARALLEL pins entering IT6613; not TMDS."""
        t = self.timing()
        if any(self.scan_regs[i] for i in (12, 13, 14)) or (self.scan_regs[11] & (1 << 15)):
            raise RiscvFault('Scanlines/shadow masks require actual RTL, not pin approximation')
        x, y = self._x, self._y
        sx = t['h_sync'] + t['h_back']
        sy = t['v_sync'] + t['v_back']
        de = int(sx <= x < sx + t['h_active'] and sy <= y < sy + t['v_active'])
        rgb = (0, 0, 0)
        if de and self.src_rows:
            rows = sorted(self.src_rows)
            row = self.src_rows[rows[min(len(rows) - 1,
                    (y - sy) * len(rows) // t['v_active'])]]
            width = len(row) // 3
            if width:
                src_x = min(width - 1, (x - sx) * width // t['h_active'])
                at = 3 * src_x
                rgb = (row[at], row[at + 1], row[at + 2])
        # Mask rectangle mirrors rtl/scanconverter.v stage PP_MASK_END
        xy1, xy2, misc = self.scan_regs[9], self.scan_regs[10], self.scan_regs[11]
        size_x, size_y = xy1 & 4095, (xy1 >> 12) & 2047
        off_x = self._signed(xy2 & 1023, 10)
        off_y = self._signed((xy1 >> 23) & 511, 9)
        if de and not (off_x <= x - sx < off_x + size_x and
                       off_y <= y - sy < off_y + size_y):
            br, color = misc & 15, (misc >> 4) & 7
            rgb = tuple(br * 17 if color & bit else 0 for bit in (4, 2, 1))
        if osd_enable:
            if not type(osd_color) is int or not 0 <= osd_color <= 7:
                raise RiscvFault('OSD 3-bit color invalid')
            rgb = tuple(255 if osd_color & bit else 0 for bit in (4, 2, 1))
        current = (*rgb, int(x >= t['h_sync']), int(y >= t['v_sync']), de)
        # 12 scanconverter stages + the output register in ossc.v; the RGB
        # source selection is idealized, so this is not RTL cycle equivalence.
        result = self._fifo.popleft()
        self._fifo.append(current)
        self._last_pins = result
        self.output_clocks += 1
        self._x += 1
        if self._x == t['h_total']:
            self._x = 0
            self._y = (self._y + 1) % t['v_total']
        return {'R':result[0], 'G':result[1], 'B':result[2],
                'HS':result[3], 'VS':result[4], 'DE':result[5],
                'output_clock':self.output_clocks,
                'provenance':'RTL_TIMING_EQUATIONS_IDEALIZED_RGB_PARALLEL_ONLY'}

    def output_timing_report(self, pixel_clock_hz):
        """Derived digital IT6613 parallel input rates, not measured HDMI PHY."""
        if (type(pixel_clock_hz) not in (int,float) or
                not 0 < pixel_clock_hz < 500_000_000):
            raise RiscvFault('Valid external pixel clock frequency required')
        t = self.timing()
        h_freq = pixel_clock_hz / t['h_total']
        v_freq = h_freq / t['v_total']
        return {'parallel_pixel_clock_hz':pixel_clock_hz,
                'nominal_horizontal_hz':h_freq,
                'nominal_vertical_hz':v_freq,
                'pixels_per_line':t['h_total'],
                'lines_per_frame':t['v_total'],
                'active_size':[t['h_active'],t['v_active']],
                'sync_polarity':'HS_VS_ACTIVE_LOW',
                'physical_clock_measured':False,
                'it6613_configuration_verified':False,
                'tmds_emulated':False,'not_qualified':True}

    def describe(self):
        return {'source':'TVP7002_DIGITAL_PARALLEL_PINS_NOT_ANALOG',
                'tvp_observed_pclk_samples':self.input_clock,
                'tvp_observed_hperiod_samples':self.input_htotal,
                'tvp_observed_vperiod_lines':self.input_vtotal,
                'tvp_samples_with_de':self.input_pixels,
                'fpga_timing_witness':'RTL_EQUATIONS_NOT_VERILOG_EXECUTION',
                'hdmi_parallel_input_cycles':self.output_clocks,
                'hdmi_last_pins':list(self._last_pins),
                'it6613_tmds_serialized':False,
                'tvp_adc_analog_emulated':False,
                'fpga_full_rtl_emulated':False,
                'flash_permission':False}


# ---- v0.20: pinned stock OSSC v1.12 EPCQ Controller II; READ-ONLY ----
# Pin: marqs85/ossc @ 429b0f720178f98e96b7ab63ff79934ed6026536
# software/sys_controller_bsp/drivers/inc/altera_epcq_controller2_regs.h
# 0x20108 is RDID, EPCQ16 = 0x15 (not the newer GSFI controller).
class Ossc112EpcqController2:
    """Register subset, not cycle-accurate or a verified physical chip.

    Design's expected EPCQ16 ID is provided at RDID. All unknown registers
    trap. Flash XIP requires an integrity-checked JIC and is always read-only.
    """
    CSR_BASE = 0x20100
    CSR_SPAN = 0x40
    XIP_BASE = 0x800000
    XIP_SIZE = 0x200000
    DESIGN_RDID = 0x15

    def __init__(self):
        self.flash = None
        self.image_sha256 = None
        self.origin = None
        self.csr_reads = 0
        self.xip_reads = 0

    def mount_verified_jic(self, blob):
        # Container CRC/profile only: this is not a board-specific dump
        # authentication and EPCS16 programmer metadata is not EPCQ16 proof.
        flash, info = inspect_ossc_jic(blob)
        if info['integrity'] != 'PASS' or info['device'] != 'EP4CE15':
            raise RiscvFault('EPCQ JIC FPGA/CRC evidence inadequate')
        if len(flash) != self.XIP_SIZE:
            raise RiscvFault('EPCQ expected exactly 2 MiB flash contents')
        digest = _rvhashlib.sha256(flash).hexdigest()
        self.flash = bytes(flash)
        self.image_sha256 = digest
        self.origin = 'JIC_INTEGRITY_CHECKED_NOT_PHYSICAL_CHIP_VERIFIED'
        return dict(jic_profile=info['flash_device'], sha256=digest,
                    physical_chip_identity_verified=False,
                    firmware_booted=False, flash_permission=False)

    def access(self, address, count, *, write=None):
        if count not in (1, 2, 4) or address % count:
            raise RiscvFault('EPCQ unaligned or invalid bus access')
        if write is not None:
            raise RiscvFault('EPCQ read-only bench: CSR/flash writes refused')
        if self.CSR_BASE <= address and address + count <= self.CSR_BASE + self.CSR_SPAN:
            off = address - self.CSR_BASE
            if (off & 3) + count > 4:
                raise RiscvFault('EPCQ CSR read crosses register boundary')
            if (off & ~3) != 8:
                raise RiscvFault('EPCQ CSR 0x%02x not modeled for stock 1.12' % (off & ~3))
            self.csr_reads += 1
            return (self.DESIGN_RDID >> ((off & 3) * 8)) & ((1 << (count * 8)) - 1)
        if self.XIP_BASE <= address and address + count <= self.XIP_BASE + self.XIP_SIZE:
            if self.flash is None:
                raise RiscvFault('EPCQ XIP flash not mounted: refusing fabricated data')
            start = address - self.XIP_BASE
            self.xip_reads += 1
            return int.from_bytes(self.flash[start:start + count], 'little')
        raise RiscvFault('EPCQ address unmapped at 0x%08x' % address)

    def describe(self):
        return dict(controller='altera_epcq_controller2',
                    firmware_source='marqs85/ossc@429b0f720178f98e96b7ab63ff79934ed6026536',
                    expected_device='EPCQ16', expected_rdid='0x15',
                    physical_device_verified=False, mounted=self.flash is not None,
                    image_sha256=self.image_sha256, origin=self.origin,
                    csr_reads=self.csr_reads, xip_reads=self.xip_reads,
                    fidelity='RDID_ONLY_JIC_XIP_READ_ONLY_NOT_CYCLE_ACCURATE',
                    flash_permission=False)
# ---- end stock 1.12 EPCQ2 register model ----

class Ossc112Bus(RiscvBus):
    """Subset of authentic OSSC v1.12 Avalon-MMIO with fail-closed fallbacks.

    Guest writes to OSD RAM and scanconverter registers affect the UI model.
    Other devices (FPGA signal path, I2C, ADC, HDMI, flash, PLL) BLOCK on access.
    Acknowledged OSD writes are not a claim of full hardware fidelity.
    """
    JTAG_UART_BASE = 0x20020

    def __init__(self):
        super().__init__()
        self.osd_chars = bytearray(b' ' * 960)  # 30 rows * 2 sections * 16 chars
        self.osd_config = 0
        self.osd_lmask = 0
        self.osd_rmask = 0
        self.osd_colors = 0
        self.osd_writes = 0
        self.scan_regs = [0] * 15
        self.scan_writes = 0
        # No acquired RGBS cycles yet: input front-end status remains zero.
        self.scan_status = [0, 0, 0]
        # Optional read-only RGB meter word at SC register 15. Tests must
        # explicitly inject digital ADC values; no analog voltage is modeled.
        self.scan_meter = 0
        self.remote_code = 0
        self.remote_ticks = 0
        self.pio_output = 0
        self.guest_events = _rvdeque(maxlen=256)
        self.guest_event_total = 0
        self.osd_timeout_ticks = 0
        self.last_guest_lcd = ('', '')
        self.timer = Ossc112Timer()
        self.lcd = Ossc112LCDModel()
        # IDs from official OSSC 1.12 IT6613 and PCM1862 drivers. Unknown
        # register reset defaults are NOT invented; they trap on read.
        self.chips = {
          'TVP7002': Ossc112I2CRegisterDevice('TVP7002',0x5c),
          'THS7353': Ossc112I2CRegisterDevice('THS7353',0x2c),
          'PCM1862': Ossc112I2CRegisterDevice('PCM1862',0x4a,
                        defaults={(0,0x05):0x86},page_register=0x00),
          'IT6613': Ossc112I2CRegisterDevice('IT6613',0x4c,
                        defaults={(0,0x01):0xca,(0,0x02):0x13},bank_register=0x0f)
        }
        self.i2c_video = Ossc112I2CMaster('I2C_VIDEO',self.chips.values(),
                                          spi_callback=self._clock_lcd_spi)
        self.i2c_sd = Ossc112I2CMaster('I2C_SD')
        self.jtag_console = bytearray()
        self.signal_path = Ossc112SignalPath()
        self.video_pin = Ossc112VideoPinBridge(self.scan_regs)
        self.epcq = Ossc112EpcqController2()


    def _clock_lcd_spi(self, value, command):
        # OSSC PIO0 LCD_CS_N bit6 (active low), LCD_RS bit5.
        # SPI transaction still runs when LCD is deselected; then ignored.
        if self.pio_output & (1<<6):
            self._event('lcd-spi-deselected',0x21040,value)
            return
        is_data=bool(self.pio_output & (1<<5))
        self.lcd.receive(value,is_data)
        self._event('lcd-data' if is_data else 'lcd-command',0x21040,value)

    def _event(self, name, addr, value):
        self.guest_event_total += 1
        self.guest_events.append((name, addr, value))

    def press_remote(self, key):
        code = OSSC112_RC_CODES.get(key)
        if code is None:
            return False
        self.remote_code = code
        self.remote_ticks = 4  # four GUI ticks ~= 640 ms in this time-discrete bench
        self._event('remote', 0x210d0, code)
        return True

    def clock_guest(self, instruction_count=1):
        # Approximate CPU cycles only; PULPino pipeline stalls not yet modeled.
        self.timer.step(instruction_count)

    def inject_synthetic_aes(self):
        self.signal_path.connect_neogeo_aes()
        self.scan_status[:] = self.signal_path.status_words
        self._event('synthetic-source', 0x22000, self.scan_status[0])

    def feed_tvp_parallel(self, rgb, hs, vs, de):
        """Inject digital pin samples only (no TVP7002 voltage or PLL claim)."""
        self.video_pin.feed_tvp(rgb, hs, vs, de)
        if self.video_pin.input_vtotal is not None:
            # FE_STATUS0 bits 10:0 and sync_active (bit 12) are inferred
            # from DIGITAL pin edges. PCNT_FIELD / HS width remain unknown.
            self.scan_status[0] = (self.video_pin.input_vtotal & 2047) | (1 << 12)
            self.scan_status[1] = 0
            self.scan_status[2] = 0

    def clock_hdmi_parallel(self, **kwargs):
        """Sample output FPGA-to-IT6613 parallel bus (NOT HDMI TMDS)."""
        return self.video_pin.clock_hdmi(**kwargs)

    def analyze_hdmi_parallel_timing(self, pixel_clock_hz):
        return self.video_pin.output_timing_report(pixel_clock_hz)

    def inject_neogeo_aes_digital(self, *, master_clock_hz=24_167_829, frames=2):
        """Generate pinned Neo Geo 384x264 DIGITAL timing at TVP sample pins.

        This produces separated active-low HS/VS and an RGB test pattern;
        it does NOT model analog composite RGBS sync extraction by TVP7002.
        The early 24MHz AES profile gives ~59.1856 Hz, late 24.167829MHz
        gives ~59.5995 Hz. Distinguish them before any sync qualifications.
        """
        if type(master_clock_hz) is not int or master_clock_hz not in (24_000_000, 24_167_829):
            raise RiscvFault('Only independently documented Neo Geo master clocks supported')
        if type(frames) is not int or not 2 <= frames <= 3:
            raise RiscvFault('Need at least two and at most three frames for digital sync period')
        # NeoGeo Development Wiki: total 384x264; HS=28px, back=28px,
        # active=320px, front=8px; VS=8 lines, top/bottom 16, active 224.
        for _ in range(frames):
            for y in range(264):
                vs = int(y >= 8)
                for x in range(384):
                    de = int(56 <= x < 376 and 24 <= y < 248)
                    rgb = ((x - 56) & 255, (y - 24) & 255, ((x ^ y) & 255))
                    self.feed_tvp_parallel(rgb, int(x >= 28), vs, de)
        return {'origin':'SYNTHETIC_NEO_GEO_DIGITAL_PIN_TRACE_NOT_ANALOG_RGBS',
                'master_clock_hz':master_clock_hz,
                'pixel_clock_hz':master_clock_hz / 4,
                'nominal_vertical_hz':master_clock_hz / (4 * 384 * 264),
                'lines_per_frame':264, 'pixels_per_line':384,
                'active_size':[320,224],
                'observed_input_htotal':self.video_pin.input_htotal,
                'observed_input_vtotal':self.video_pin.input_vtotal,
                'tvp7002_analog_sync_separator_emulated':False,
                'firmware_booted':False, 'flash_permission':False}


    def tick(self):
        self.signal_path.frame_tick()
        if self.remote_ticks:
            self.remote_ticks -= 1
            if not self.remote_ticks:
                self.remote_code = 0
        if self.osd_timeout_ticks:
            self.osd_timeout_ticks -= 1

    def has_guest_osd(self):
        active = bool((self.osd_config & 1) and ((self.osd_config & 4) or self.osd_timeout_ticks))
        return active and self.osd_writes > 0

    @staticmethod
    def _byte_merge(old, address, count, value):
        shift = (address % 4)*8
        mask = ((1 << (8*count)) - 1) << shift
        return (old & ~mask) | ((value << shift) & mask)

    def _timer_access(self, address, count, write):
        index = (address - 0x20000) // 4
        full = self.timer.read(index)
        if write is None:
            if count == 4:
                return full
            return (full >> ((address & 3) * 8)) & ((1 << (8 * count)) - 1)
        updated = (write if count == 4 else self._byte_merge(full, address, count, write)) & 0xffff
        self.timer.write(index, updated)
        self._event('timer-reg-%d' % index, address, updated)
        self.mmio_trace.append(dict(device='timer', operation='write', address='0x%08x' % address,
                                    value='0x%04x' % updated, fidelity='AVALON_REGISTER_MODEL_NON_CYCLE_ACCURATE'))
        return None

    def access(self, address, count, *, write=None, fetch=False):
        if not (0 <= address <= RV32_MASK) or count not in (1,2,4):
            raise RiscvFault('Invalid bus address/count')
        if address % count:
            raise RiscvFault('Unaligned access at 0x%08x size %d' % (address,count))
        if fetch or (RV_RAM_BASE <= address and address + count <= RV_RAM_BASE + RV_RAM_SIZE):
            return super().access(address, count, write=write, fetch=fetch)
        # Stock v1.12 EPCQ2 (not Intel Generic Serial Flash from later sources).
        if ((0x20100 <= address and address + count <= 0x20140) or
                (0x800000 <= address and address + count <= 0xa00000)):
            try:
                result = self.epcq.access(address, count, write=write)
            except RiscvFault:
                self.mmio_trace.append(dict(device='epcq_controller2',
                    operation='read' if write is None else 'write',
                    address='0x%08x' % address, size=count,
                    fidelity='BLOCKED_UNMODELED_OR_READ_ONLY'))
                raise
            self.mmio_trace.append(dict(device='epcq_controller2',
                operation='read', address='0x%08x' % address, size=count,
                fidelity='RDID_DESIGN_ID_OR_CHECKED_JIC_XIP_READ_ONLY'))
            return result
        # Avalon TIMER: six 16-bit logical registers at word-aligned offsets.
        if 0x20000 <= address and address+count <= 0x20000 + 4 * (2 + 2 * self.timer.words):
            return self._timer_access(address, count, write)
        # OpenCores I2C, 8-bit regs at 32-bit Avalon offsets.
        for base, ctrl in ((0x21040,self.i2c_video),(0x21020,self.i2c_sd)):
            if base <= address and address+count <= base+20:
                idx = (address-base)//4
                shift = (address&3)*8
                full = ctrl.read(idx)
                if write is None:
                    return (full>>shift)&((1<<(8*count))-1)
                val = (write>>0) & 0xff if (address&3)==0 else self._byte_merge(full,address,count,write)&255
                ctrl.write(idx,val)
                self._event('i2c-'+ctrl.name+'-%d'%idx,address,val)
                self.mmio_trace.append(dict(device=ctrl.name,operation='write',
                                  address='0x%08x'%address,value='0x%02x'%val,
                                  fidelity='I2C_REGISTER_SHADOW_NOT_ANALOG_OR_PHY'))
                return None
        # JTAG UART Avalon data/control registers (write-through diagnostics).
        if self.JTAG_UART_BASE <= address and address+count <= self.JTAG_UART_BASE+8:
            idx=(address-self.JTAG_UART_BASE)//4
            if idx==0:
                if write is None: return 0  # RVALID=0, no physical host stream
                b=write & 255
                if len(self.jtag_console)<4096: self.jtag_console.append(b)
                self._event('jtag-tx',address,b)
                return None
            if idx==1:
                if write is None: return 64<<16  # modeled 64-word TX free space
                self._event('jtag-control',address,write)
                return None
                # Avalon OSD: 960 char bytes, then 0xf0..0xf3 32-bit config words.
        if 0x24000 <= address and address + count <= 0x24400:
            off = address - 0x24000
            if off < 960 and off+count <= 960:
                if write is None:
                    # RTL returns zero on char-array read; char RAM is write-only.
                    result = 0
                else:
                    for j in range(count):
                        self.osd_chars[off+j] = (write >> (8*j)) & 255
                    self.osd_writes += 1
                    self._event('osd-char', address, write)
                    result = None
            elif 0x3c0 <= off and off+count <= 0x3d0:
                idx = (off - 0x3c0) // 4
                regs = ['osd_config', 'osd_lmask', 'osd_rmask', 'osd_colors']
                attr = regs[idx]
                if write is None:
                    full = getattr(self, attr)
                    result = (full >> ((off%4)*8)) & ((1 << (8*count))-1)
                else:
                    val = self._byte_merge(getattr(self, attr), address, count, write)
                    setattr(self, attr, val & RV32_MASK)
                    self.osd_writes += 1
                    if idx == 0 and (val & 2):
                        self.osd_timeout_ticks = (120,300,600,0)[(val >> 3)&3]
                        # RTL clears the refresh pulse on the following idle clock.
                        # A later read/modify/write must not restart this timer.
                        self.osd_config &= ~2
                    self._event('osd-'+attr, address, val)
                    result = None
            else:
                raise RiscvFault('Unimplemented OSSC OSD register 0x%08x' % address)
            self.mmio_trace.append(dict(device='osd', operation='read' if write is None else 'write',
                             address='0x%08x'%address, value=None if write is None else '0x%08x'%rv_u32(write),
                             fidelity='RTL_REGISTER_SUBSET'))
            return result
        # Scanconverter: 0..2 status, 3..14 write-only configuration,
        # 15 optional read-only RGB meter. No analog conversion is modeled.
        if 0x22000 <= address and address + count <= 0x22040:
            idx = (address-0x22000)//4
            if idx >= 16:
                raise RiscvFault('Unimplemented scanconverter register 0x%08x' % address)
            if write is None:
                value = self.scan_status[idx] if idx < 3 else self.scan_meter if idx == 15 else 0
                result = (value >> ((address%4)*8)) & ((1 << (8*count))-1)
            else:
                if idx < 3 or idx == 15:
                    # RTL ignores writes to read-only status/meter registers.
                    result = None
                else:
                    self.scan_regs[idx] = self._byte_merge(self.scan_regs[idx], address, count, write)
                    self.scan_writes += 1
                    self._event('scan-config-'+str(idx), address, self.scan_regs[idx])
                    result = None
            self.mmio_trace.append(dict(device='scanconverter', operation='read' if write is None else 'write',
                             address='0x%08x'%address, value=None if write is None else '0x%08x'%rv_u32(write),
                             fidelity='RTL_REGISTER_SUBSET_NO_VIDEO_PIPELINE'))
            return result
        # PIO_1: 0x210d0 input remote code (active-low physical button bits).
        if 0x210d0 <= address and address+count <= 0x210d4:
            if write is not None:
                raise RiscvFault('PIO1 input register is read-only')
            full = 0x00030000 | self.remote_code
            self.mmio_trace.append(dict(device='pio_remote',operation='read', address='0x%08x'%address,
                                        fidelity='INPUT_REGISTER_MODEL'))
            return (full >> ((address%4)*8)) & ((1<<(8*count))-1)
        # PIO_0: output for LCD control and reset (pins not electrically simulated).
        if 0x210e0 <= address and address+count <= 0x210e4:
            if write is not None:
                self.pio_output = self._byte_merge(self.pio_output, address, count, write)
                self._event('pio-lcd-control', address, self.pio_output)
                result = None
            else:
                result = (self.pio_output >> ((address%4)*8)) & ((1<<(8*count))-1)
            self.mmio_trace.append(dict(device='pio_lcd',operation='read' if write is None else 'write',
                                        address='0x%08x'%address, fidelity='PIO_LCD_SPI_SUBSET_NOT_ELECTRICAL'))
            return result
        # Fail-closed for all other MMIO devices; no fabricated ACKs.
        return super().access(address, count, write=write, fetch=fetch)

    def summary(self):
        return {'osd_writes':self.osd_writes,'osd_config':'0x%08x'%self.osd_config,
                'osd_active':self.has_guest_osd(),'scan_writes':self.scan_writes,
                'scan_config':{'%d'%i:'0x%08x'%self.scan_regs[i] for i in range(3,15) if self.scan_regs[i]},
                'remote':'0x%04x'%self.remote_code, 'guest_events':self.guest_event_total,
                'fpga_video_emulated':False,'input_adc_emulated':False,'hdmi_emulated':False,
                'qualified':False,'timer':{'period':self.timer.period,
                'counter':self.timer.counter,'running':self.timer.running,
                'timeout':self.timer.timeout,'model_clocks':self.timer.ticks},
                'i2c':{'video_transactions':list(self.i2c_video.transactions),
                       'sd_transactions':list(self.i2c_sd.transactions),
                       'chip_register_models':{k:v.describe() for k,v in self.chips.items()}},
                'lcd':{'lines':self.lcd.lines(),'character_writes':self.lcd.write_count,
                       'commands':self.lcd.command_count,'fidelity':'DDRAM_COMMAND_SUBSET_ONLY'},
                'jtag_uart_tx':bytes(self.jtag_console).decode('ascii','replace'),
                'epcq':self.epcq.describe(),
                'signal_path':self.signal_path.describe(self.scan_regs),
                'video_pin':self.video_pin.describe()}



import base64 as _ossc_base64
from functools import lru_cache as _ossc_lru_cache
_OSSC_CHAR_ROM_BASE64 = (
    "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"
)
OSSC_CHAR_ROM = _ossc_base64.b64decode(_OSSC_CHAR_ROM_BASE64)
assert len(OSSC_CHAR_ROM) == 2048, 'OSSC 8x8 ROM wrong length'

@_ossc_lru_cache(maxsize=2048)
def _osd_glyph_row(bits, scale, highlight, status_black=False):
    background = bytes((0, 0, 0) if status_black else (10, 25, 118)) * scale
    foreground = bytes((255, 225, 70) if highlight else (255, 255, 255)) * scale
    return b''.join(foreground if bits & (128 >> x) else background for x in range(8))

@_ossc_lru_cache(maxsize=2048)
def _osd_green_runs(bits, scale, visible):
    return tuple((x * scale * 3, b'\0\xff\0' * min(scale, visible - x * scale))
                 for x in range(8) if bits & (128 >> x) and x * scale < visible)

@_ossc_lru_cache(maxsize=1)
def _retro_badge():
    asset = Path(__file__).resolve().parents[1] / 'tests/ossc122/retro_badge.hex'
    return tuple(int(line, 16) for line in asset.read_text(encoding='ascii').splitlines())


def composite_guest_osd(ppm, bus, width=320, height=224):
    if not isinstance(bus, Ossc112Bus) or not bus.has_guest_osd():
        return ppm
    prefix = f'P6\n{width} {height}\n255\n'.encode()
    if not ppm.startswith(prefix):
        raise RiscvFault('Wrong Neo Geo framebuffer format')
    pixels = bytearray(ppm[len(prefix):])
    if len(pixels) != width * height * 3:
        raise RiscvFault('Wrong Neo Geo framebuffer size')
    cfg = bus.osd_config
    diag_tiles = bool(cfg & (1 << 25))
    retro_status = not diag_tiles and bool(cfg & (1 << 21)) and not cfg & 4
    status_black = diag_tiles or (bool(cfg & (1 << 24)) and not cfg & 4)
    xsize, ysize = 1 << ((cfg >> 11)&3), 1 << ((cfg >> 13)&3)
    ox, oy = ((cfg >> 5)&7)*8*xsize, ((cfg >> 8)&7)*8*ysize
    if diag_tiles:
        # The two sections touch in tile mode. Keep historical BINs readable.
        suffix = getattr(bus, "firmware_suffix", "")
        if suffix == "n4syncy":
            ox = ((cfg >> 5 & 7) | (cfg >> 21 & 7) << 3 | (cfg >> 27 & 1) << 6) * 4 * xsize
            oy = ((cfg >> 8 & 7) | (cfg >> 28 & 15) << 3) * 4 * ysize
        elif suffix in ("n4syncz", "n4hdr1", "n4hdr2", "n4hdr3") or (not suffix and bus.osd_lmask == (1 << 26) - 1):
            ox += ((cfg >> 27 & 31) * 64 + (cfg >> 15 & 1) * 4) * xsize
            oy += ((cfg >> 21 & 7) * 64 + (cfg >> 17 & 1) * 512 + (cfg >> 16 & 1) * 4) * ysize
    retro_input = (cfg >> 22) & 3
    if retro_status and retro_input:
        start_row = 16 if retro_input == 3 else 0
        for dy, bits in enumerate(_retro_badge()[start_row:start_row + 16], 8):
            spans = [(ox + x*xsize, min(xsize, width - ox - x*xsize))
                     for x in range(32) if bits & (1 << (31 - x)) and ox + x*xsize < width]
            for y in range(oy + dy*ysize, min(oy + (dy+1)*ysize, height)):
                for x, size in spans:
                    start = 3 * (y*width + x)
                    pixels[start:start + 3*size] = b'\0\xff\0' * size
    for row in range(30):
        y0 = row * 8 * ysize + oy
        if y0 >= height:
            break
        highlight = not status_black and bool((bus.osd_colors >> row) & 1)
        for sec, mask in ((0,bus.osd_lmask),(1,bus.osd_rmask)):
            if not (mask >> row) & 1:
                continue
            for column in range(16):
                index = row*32 + sec*16 + column
                ch = bus.osd_chars[index]
                x0 = (column + sec * (16 if diag_tiles else 18)) * 8 * xsize + ox
                if x0 >= width:
                    break
                visible = min(width - x0, 8 * xsize)
                for cy in range(8):
                    if diag_tiles and ch < 16:
                        modules = ch >> (2 * (cy // 4))
                        bits = (0xf0 if modules & 1 else 0) | (0x0f if modules & 2 else 0)
                    else:
                        bits = OSSC_CHAR_ROM[ch*8+(7-cy)]
                    runs = (_osd_green_runs(bits, xsize, visible) if retro_status and not status_black else
                            ((0, _osd_glyph_row(bits, xsize, highlight, status_black)[:3 * visible]),))
                    top = y0 + cy * ysize
                    for y in range(top, min(top + ysize, height)):
                        start = 3 * (y * width + x0)
                        for offset, glyph in runs:
                            pixels[start + offset:start + offset + len(glyph)] = glyph
    alert = getattr(bus, "osd_alert", 0)
    if alert >> 31 and status_black and not diag_tiles:
        # One pixel of horizontal latency in the alert's multiplier.
        dx, dy = 3 << (alert >> 16 & 3), 3 << (alert >> 18 & 3)
        left = ((alert & 255)*dx + 1)//2 + 1
        top = (((128+(alert >> 8)) & 255)*dy+1)//2
        x1, x2 = max(0, left-2*dx), min(width, left+66*dx)
        if x1 < x2:
            for y in range(max(0,top-2*dy),min(height,top+22*dy)):
                start = 3*(y*width+x1)
                pixels[start:start+3*(x2-x1)] = bytes((0,0,255))*(x2-x1)
            for row in range(5):
                ink = bytes((255,255,255 if row%2 else 0))
                for cy in range(8):
                    line = bytearray()
                    for col in range(16):
                        glyph = bus.osd_chars[(16+row)*32+col]
                        bits = OSSC_CHAR_ROM[glyph*8+7-cy]
                        for x in range(8):
                            repeat = (dx+1-((x+alert)&1))//2
                            line.extend((ink if bits & (128>>x) else b'\0\0\xff')*repeat)
                    y0 = top+((row*8+cy)*dy+1-((alert>>8)&1))//2
                    for y in range(y0,min(height,y0+(dy+1-((cy+(alert>>8))&1))//2)):
                        start = 3*(y*width+left)
                        count = min(len(line),3*(width-left))
                        if count>0:
                            pixels[start:start+count] = line[:count]
    return prefix + pixels




# Reproducible, synthetic RISC-V *test program* (not OSSC firmware) that draws
# actual characters into the OSSC v1.12 Avalon OSD RAM and polls PIO_1.
# Stored here as instructions (not a host-side painted menu).
# --- NeoOSSC v0.23 guest runtime: provenance-checked M9K partial checkpoint ---
# Do not turn on physical flash, HDMI, or firmware-boot qualification here.
M9K_V19_EMBEDDED_B64 = (
    (
        "EwAAABMAAAATAAAAEwAAABMAAAATAAAAEwAAABMAAAATAAAAEwAAABMAAAATAAAAEwAAABMAAAATAAAAEwAAABMAAAAT"
        "AAAAEwAAABMAAAATAAAAEwAAABMAAAATAAAAEwAAABMAAAATAAAAEwAAABMAAAATAAAAEwAAAG8AAAFvAAABbwCAAG8A"
        "QABvAAAAkwAAAAaBhoEGgoaCBoOGgwaEhoQGhYaFBoaGhgaHhocXoQAAEwEBNReXAAATB8dMl6cAAJOHx+ZjV/cAIyAH"
        "ABEH493n/u8AQABREQFFBsQFIAUg6WcDpsfs6WeDpQft6WeiQAOlR+0xAW9A0AaVqYKA6Wc3BwIAI67n7GVltwecAWln"
        "k4cHzBMFxZIjLPfsfaxpZwMnh+3pZ4Onx+19VRHLIUfYw0FnfReYx9jHEUfYwwFFgoDpZ4Onh+19VZHP6WeDp8ftI6gH"
        "AIhL3EtCBUGBwgddjRNF9f+CgOlnA6WH7YKADcmDJwUMURGiBSLCBsST5TUAKoTMxwMnBAwcQ4WLmeeiQBJEHEMBRTEB"
        "goAFRcEu3bcpVYKAqocpVYHPmckRyphbbVUYwhHHk4dHA5zBAUWCgIKAqocpVanLY8gFBAOnRwxj9OUEg6YHDROH9v9t"
        "jw3vs9XVAjcHAAETBwfwAUWiBfmNA6cHDJPmRQCT5SUAVMcDpwcMTMcDpwcMHEuFi4nHhUccy21VgoCCgGPEBQwBESLM"
        "Bs4myiqDMoQpVWNOBghjDAMI0cqDJ0MMY3f2CGP19QiDJwMNuoQzB7ZAM4fnQGNslwZjygQG/Rftj7XnmeABRZ2gfVc6"
        "yBN1NAA9wRFHCY8mhmNzlwA6hgmMs4X2AD7CHAg+lRrGMsQ2wO9QMHgyQyJGkkcDJ4MLkYyyl0JGIpeCRhDDAyeDCyKX"
        "DENjA7YAEMMDJwMMEwYHARhLCYsZz4lHHMJtVfJAYkTSRAVhgoANRxFG42OX+iaGRbcRBL2/KVWCgBMBwf0G0CLOJswy"
        "wFnNKoQpVUnOAyeEC7aHroQulzOG5gCDJsQLY3PXCGPhxggDIwQNgUIz02UCAyfEDGNk4wABRa2g9d+DJQQNAUezBbBA"
        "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"
        "BUUGyibG7/CP8xFF7/AP6JNlhQCT9fUPEUXv8E/skwUAAxMFEAbv8I/rgUUTBdAM7/Dv6oFFEwWQDO/wT+rpZxOHh+D1"
        "RZOHh+ARRYNENwE+wO/wz+jpZhOGhtqDR8YAEwfk/zM34AAGB/Wb2Y8Th4baszSQACMG9gA6womLhQSBxwVF7/Cv65JH"
        "EwUAB4PHNwA+xO/wj9+iR5N1NQAT94cAGcOT5QUCE/cXABIH2Y0T9ycACceT5YUAk/X1D5GLmcOT5UUAEwUAB+/wT+GF"
        "R4FFYx30BOVng8UHVxMFMAfv8O/f5WeThwdXg8UXABMFQAfv8M/e5WeThwdXg8UnABMFUAfv8K/dgUdlZxMHx04+l4NF"
        "BwAThWcHPsTv8C/cokdJR4UH45Ln/olFEwUgBy7E7/Cv1aJFcYnJjRMFIAfv8O/ZkkeFRYPHxwCJi5HjgUUTBQAM7/CP"
        "2NVFEUXv8A/YwUUTBRAG7/Bv14lHY570EJMFgAgTBSAG7/BP1sFFEwUwBu/wr9WTBUAIEwVABu/w79QTBYA+7+A/jBFF"
        "7/DvzpN11QERRe/wb9NhZRMFBWrv4J+KEUXv8E/Nk3VVARFF7/DP0ZMEQAY5Re/wD8xBiQnp/RTCBBMFgD7BgO/g34fl"
        "9IFFMUXv8G/PkwUABDVF7/DPzoVFOUXv8E/OgUU5Re/wz82BRT1F7/BPzYFFEwUQBu/wr8yJR2MO9ATpZGlnk4eE24NG"
        "p9dpZwPGdwQDRXfYszWAAIYF7/C/hJOHhNsDxZcEk4SE2xnB7/Av3YPHhASBxw1F7/Dv3wJHg8d0BCMA9waDx4QEowD3"
        "BoPHlAQjAfcGIoXv8M/gQkTSQLJEAUVhAW/wj8vhRRMFIAbv8O/EwUUTBTAG7/BPxLFF9bWJZ0ERk4cHcSbCs1T1AiLE"
        "BsYuhIFGtxcCAAOnBw3lZ5OHR1lCB0GDE4ZHA4PVBwBjheUCiQfjm8f+CWUTBQVxNsDv4G/3gkaFBuOWlvwBRbJAIkSS"
        "REEBgoAYwAVFzb9REaMBoQA3FQIAIsIFRi6EEwUFBJMFMQAGxO/g37gihe/gj/OiQBJEMQGCgGEREwUgAgbCIsDv8J+M"
        "k2UF+BN09Q+T9fUPEwUgAu/wf5ATBYA+7+Bv8JN19AcTBSAC7/A/jxMFgD7v4C/vzUVZRe/wP44CRJJAnUUTBbACIQFv"
        "8D+NUREmwAbEIsKFR+lkY+KnBGMY9gC3Z2ICk4f3n2P9txLpZ4PHB+JjiAcSN4cCABxDA6XE8ZPnFwAcw4OnxPElgQWJ"
        "k+cHIBNFFQAjrvTwzaiJR2MS9RC39/oCk4cHCGP8tw4dRDMEhgIZBLeHAgCYQwOlxPETdPQPeZuYwwOnxPElgQWJE3f3"
        "3yOu5PA1R2NphwqYQ22DPYtjBIcKUUazBcQCXWcTB0d0E4VHAD2ICgS6le9AoHO3hwIAmEMTdzf8QY9pZJjDkweE4IPH"
        "hwETBITgic+Dp8TxNxcCAClF9ZsjrvTwIyD3Du/g7963FwIAg6cHDROXxwBjSgcCt4cCAJhDY1kHAJhDBUUTZxcAmMPv"
        "4G/ct4cCAJhDKUV5m5jDmEMTZycAmMPv4O/ag0eEAZnHg6fE8ZPnJwAjrvTwBUUDp8TxokASRLcXAgAjoOcOgkQxAYKA"
        "nUczBvYCMwTFAH0UIbeTB3BGMwX1ApMGQAZhZhMGRonFRbNG1QJpZRMFhelvQLB8t0cPAJOHByQzBfUCiWeTh0eWEweA"
        "Prc2YwCThgbqYWYTBsaJxUWzV/UCs/fnAilHs1bVAmllEwWF6TPX5wJvQJB4BQWTBxAnMwX1ApMGQAZhZhMGhorFRbNG"
        "1QJpZRMFhelvQFB2kwcQJzMF9QKTBkAGYWYTBoaKxUWzRtUCaWUTBYXpb0AwdPm/DcHhZ5OGx4oTBxUAk4fHimFmaWUT"
        "BoaLxUUTBYXpb0DwcelnA8dX7+Fm4WcFB5OGBouTh8cM6b8NweFnk4bHihMHFQCTh8eKYWZpZRMGhovFRRMFhelvQHBu"
        "6WcDx0fv4WbhZwUHk4YGi5OHxwzpv6qGYWZpZRMGBozFRRMFhelvQNBrqoZhZmllEwYGlcVFEwWF6W9AkGqTBgX44gZh"
        "Zmll4YYTBoa1xUUTBYXpb0DwaJMWhQHhhmFmaWXRFhMGxozFRRMFhelvQFBnhUazlqYAYWZpZRMGBozFRRMFhelvQNBl"
        "BQWFRrOWpgBhZmllEwZGjcVFEwWF6W9AMGSDR0UAEUeyhmNp9wZdZ4oHEwdH3LqXnEOChxxFRUYDxwcAHEkKB7qXjENp"
        "ZRMFhelvQHBdGEUcSQNFBwCChxxJCEWCh+lnI4wH6IKAlcER5uFlRUaThQWOyb9jUAYCYWZpZRMGho7FRRMFhelvQDBd"
        "XEXp25hDnEfBt4KA6WeDxwfyxc/lZwPHN1eFR2MX9woxESLGJsQGyIFEgUYBRGlmA0YW8uVnk4cHUA4GspecQwPGBwBj"
        "TcQAt0cCACOi1zwjpJc8wkAyRKJEUQGCgFFGMwbEAtxDExdUADdFAgA6lTbCspeMQ0FGPsDvQNBRgkeSRoVFA8ZHADOT"
        "hQAawnUWE3b2D7PmZgBj98UCPoUBRoFFNsD1NUFGN0UCADKVkxdUAOllk4WF6T6V70DQTRJDgkaz5GQABQSdt4KAURHp"
        "ZyLCJsAGxJOHh+ADxycB5WQqhOlmk4SEXWlmcc+DhRcBg8em72OZ9QwTB8ACM4flArOH5AAD1ScBA1cm72MW5QhpZwPF"
        "RwEDRwfvYx/lBmlnA8XHAQNH5+5jGOUGaWcD1YcBA1fH7mMR5QZpZwPVxwADV6fuYxrlBGlnA8XXAQNHh+5jE+UEaWcD"
        "1acBA1dn7mMc5QID1+cA6WeD10fuYxX3AhMHwAIzh+UC6WeD1yfuJpcDRRcCYxn1AOlnA0cnAoPXB+5jBvcA6WcFR6OO"
        "5+7pZwPVh++TB8ACs4f1AqaXg8cHAmOJpwCFRRN19Q/v8K+9aWbpZoPHpu8TB8AC6WWzh+cCg9Xl7ulig1Ym7wPHAu9p"
        "ZaaXI463AOllg9XF7iOZ1wAjiucAI5y3AOllg9Wl7iOWtwDpZYPVhe6jjrcA6WWD1WXuI523AOllg9VF7iOXtwDpZYPV"
        "Je6jgLcC6WWD1QXuI4G3AullA8OF75OFhe8jgGcCYxe0Ag1nEwcnvzMH4wKTBoA+YWY="
    ),
    (
        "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"
        "3AQIANwECADcBAgA3AQIAFgEAQBeBAEAZAQBAGoEAQAMBAEALAQBACwEAQAsBAEALAQBACwEAQAsBAEAMAQBADYEAQBg"
        "YwEAgGMBAIBjAQBwYwEAgGMBAIBjAQCAYwEARGMBAIBjAQCAYwEAgGMBAFxjAQCAYwEAaGMBAIBjAQCAYwEAQGMBAPhk"
        "AQAIZgEArGcBAKxnAQCsZwEArGcBAAhmAQCsZwEArGcBAKxnAQCsZwEArGcBAPxnAQCcZwEArGcBAKxnAQAQZQEArGcB"
        "AAhnAQBQHQEAah0BAHQdAQCmHQEAgh0BAOZFAQDiRAEAhEcBAKZFAQBeUAEAcFABAHBQAQA0UQEANFEBAD5RAQBCUQEA"
        "UFEBAFBRAQAsWQEAuFIBAMBSAQBiUQEAvFIBAMRSAQC0UgEADFMBAMhSAQDMUgEA0FIBAAxTAQAMUwEADFMBAAxTAQAM"
        "UwEAHFkBABBTAQD0VAEABFUBAJ5VAQDqVQEA6lUBAFBWAQBMVwEATFcBACJYAQAXnwEADgAAABomAQDwhwEA9IcBAPiH"
        "AQD8hwEAAIgBAAx8AQAEiAEACIgBAAyIAQBkfwEAEIgBABiIAQAciAEAJIgBACiIAQAwiAEAOIgBAECIAQBIiAEAWIgB"
        "AGiIAQB4iAEAiIgBAJiIAQCoiAEAsIgBALiIAQApPqk+aT7pPhk+mT5ZPtk+OT7JPk0+HT7tPi0+zT6tPm0+ZT4BPkgc"
        "GBxQHNAcyBxYXtheuT4AAAEBAQABAAABAAAAAAAAAAAAgAABAAAAAAABAAAAAAAAAAAAAAAAAAAAAAgAAAAACwZEAQAA"
        "AAAAAwmAgIAaGhoIAAEADAAAAAAAAAAKAAAAAAIDAwIBAAIDAAAAMTYwMHgyNDAAAAAAQAbwAHAX/gcAAAYBygAPAJYD"
        "AAAQAAABAQAAAAAAIAAxMjgweDI0MAAAAAAABfAAcBcYBgAABgGqAA8ASAMAABAAAAEBAAAAAAIBADk2MHgyNDAAAAAA"
        "AMAD8ABwF5IEAAAGAYAADwA2AwAAEAAAAQEAAAAABAAENTEyeDI0MAAAAAAAAALwAHAXqgIAAAYBTQAOADIDAAAQAAAB"
        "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"
        "AABlBJQAJAAsBQAAEAAADAoAAAAEAAAAMTYwMHgxMjAwAAAAQAawBHAXcAgAAOIEMAEuAMADAAAQAAAIAAAAAAQAAAB4"
        "gQEAACAAAOUsACD99CbpACC8OAAAAACEgQEAACAAAD4yACAE+hPxACBhOwAAAABohwEAeIcBAISHAQCQhwEAnIcBAKiH"
        "AQC0hwEAwIcBAMyHAQDYhwEA5IcBAABggA0QIEAAIACACAIACAAAAAAAAGCADQggQAAgAIAEAgAIAAAAAAAAYIANBxxE"
        "ACAAgAICAAgAAAAAAABggA0EIEAAIACAAgIACAAAAAAAAGCADQUcRAAgAIABAgAIAAAAAAAAYIANAhgwACAAgAECAAgA"
        "AAAAAABgQA4HFCgAIACAAgIACAAAAAAAcEAABBjw4CEgAIAMAgAIAAAAAABwQAAEDPDgISAAgAYCAAgAAAAAAHBAAAQI"
        "8OAhIACABAIACAAAAAAAcEAABAbw4CEgAIADAgAIAAAAAABwQAAEBMiQISAAgAICAAgAAAAAAHBAAAQE8OAhIACAAgIA"
        "CAAAAAAA8EAABATQoGEgAIACAgAIAAAAAAAvZGV2L2VwY3FfY29udHJvbGxlcjJfMF9hdmxfbWVtAChudWxsKQAAKmZs"
        "b2F0KgBObyBsaW5rACVkIG1WAAAAJXUuJS4ydSB1cwAAJXUlJQAAAABBdXRvICgAACVzJXUlcwAAJXUgbGluZXMAAAAA"
        "JWQgZEIAAAAldSBwaXhlbHMAAABEb25lAAAAAEZhaWxlZCAoJWQpACVkIGRlZwAAJXUuJS4ydQA8dXNlZD4AAFVTUkRB"
        "VEEAPGVtcHR5PgAldTogJXMAACAAAAAlcyAldS0lYwAAAAAldS4lLjJ1a0h6ICV1LiUuMnVIegAAAAAlcyB4JXUAAP//"
        "//////////8AAFNEL0ZsYXNoIGVycm9yAABTdWNjZXNzAE5vIFNEIGNhcmQgZGV0LgBJbnZhbGlkIHBhcmFtcy4AQ2Fu"
        "Y2VsbGVkAAAAU0QgRm9ybWF0AAAAMT1GQVQxNiwgMj1SQVcAAEV4cG9ydGluZy4uLgAAAABVcGRhdGUgY2FuY2VsbGVk"
        "AAAAAEludmFsaWQgaW1hZ2UAAABJbnZhbGlkIGhlYWRlcgAASW52YWxpZCBoZHIgQ1JDAEludmFsaWQgZGF0YSBDUkMA"
        "AAAARmxhc2ggdmVyaWYgZmFpbAAAAABPU1NDAAAAAFZhbGlkYXRpbmcgZGF0YQAldSBieXRlcwAAAAAldS4lLjJ1JXMl"
        "cwBVcGRhdGluZyBGVwBwbGVhc2Ugd2FpdC4uLgAAVmVyaWZ5aW5nIGZsYXNoAHBsZWFzZSByZXN0YXJ0AABSZXRyeWlu"
        "ZyB1cGRhdGUAVXBkYXRlPyAxPVksIDI9TgAAAABGaXJtd2FyZSB1cGRhdGVkAAAAAExvYWRpbmcuLi4AACVkIHNsb3Rz"
        "IGxvYWRlZABJbXBvcnQ/IDE9WSwgMj1OAAAAAEZhaWxlZAAAUHJlc3MAAABDb25maXJtAE1pc21hdGNoLCByZXRyeQBP"
        "U1NDICBmdy4gJXUuJS4ydWEAAEluaXQgZXJyb3IgICVkAABNb2RlIHByZXNldDoAAAAAUmVmcmVzaCByYXRlOgAAACV1"
        "LiUuMnVIegAAAEgvViBzeW5jbGVuOgAAAAAlLTV1ICUtNXUAAABIL1YgYmFja3BvcmNoOgAASC9WIGFjdGl2ZToASC9W"
        "IHRvdGFsOgAAUHJvZmlsZToAAAAARlc6ACV1LiUuMnVhIEAgTWFyIDIzIDIwMjUAAExpbmVtdWx0IG1vZGU6AABwcmVz"
        "cyAxLTYAAAAldXggdW5zdXBwb3J0ZWQAUHJvZmlsZSBsb2FkOgAAAHByZXNzICV1LSV1ACAgICBOTyBTWU5DADIwMTQt"
        "MjAyNSAgbWFycXMAAAAAAT8/Bw8PBwcBAwEASCBpbnRlcnZhbAAAViBpbnRlcnZhbAAAU3ViLWxpbmUgMSBzdHIAAFN1"
        "Yi1saW5lIDIgc3RyAABTdWItbGluZSAzIHN0cgAAU3ViLWxpbmUgNCBzdHIAAFN1Yi1saW5lIDUgc3RyAABTdWItbGlu"
        "ZSA2IHN0cgAAU3ViLWNvbHVtbiAxIHN0cgAAAABTdWItY29sdW1uIDIgc3RyAAAAAFN1Yi1jb2x1bW4gMyBzdHIAAAAA"
        "U3ViLWNvbHVtbiA0IHN0cgAAAABTdWItY29sdW1uIDUgc3RyAAAAAFN1Yi1jb2x1bW4gNiBzdHIAAAAASC4gc2FtcGxl"
        "cmF0ZQAAAEguIHMucmF0ZSBmcmFjAABILiBzeW5jbGVuAABILiBiYWNrcG9yY2gAAAAASC4gYWN0aXZlAAAAVi4gc3lu"
        "Y2xlbgAAVi4gYmFja3BvcmNoAAAAAFYuIGFjdGl2ZQAAAEguIGJvcmRlcgAAAFYuIGJvcmRlcgAAAFNhbXBsaW5nIHBo"
        "YXNlAAAycwAANXMAADEwcwBPZmYARnVsbAAAAABTaW1wbGUAADNzAAAzMHMAQ3VycmVudCBpbnB1dAAAAEFsbCBpbnB1"
        "dHMAAE9mZiAoZnMgPSA5NmtIeikAAAAAMnggIChmcyA9IDQ4a0h6KQAAAABBVjEAQVYyAEJsYWNrAAAAQmx1ZQAAAABH"
        "cmVlbgAAAEN5YW4AAAAAUmVkAE1hZ2VudGEAWWVsbG93AABXaGl0ZQAAAEEtR3JpbGxlAAAAAFRWAABQVk0ASG9yaXpv"
        "bnRhbAAAVmVydGljYWwAAAAASG9yaXouICsgVmVydC4AAEN1c3RvbQAAVG9wAEJvdHRvbQAATXVsdGlwbGljYXRpb24A"
        "AFN1YnRyYWN0aW9uAEF1dG8AAAAAT24AAEhETUkgKFJHQikAAEhETUkgKFlDYkNyNDQ0KQBEVkkAUHNldWRvIDQ6MyBE"
        "QVIAADE6MSBQQVIAMTkyMHgxMDgwAAAAMTYwMHgxMjAwAAAAMTkyMHgxMjAwAAAAR2VuZXJpYyAxNjo5AAAAAEdlbmVy"
        "aWMgNDozADUxMngyNDAgb3B0aW0uAAAzODR4MjQwIG9wdGltLgAAMzIweDI0MCBvcHRpbS4AADI1NngyNDAgb3B0aW0u"
        "AABOb3JtYWwAAEhpZ2ggc2FtcGxlcmF0ZQBQYXNzdGhydQAAAABMaW5lMnggKGJvYik="
    ),
    (
        "AAAAAExpbmUyeAAATGluZTN4IEdlbmVyaWMAAExpbmUzeCAobGFjZWQpAABMaW5lNHggKGJvYikAAAAATGluZTJ4IDI0"
        "MHgzNjAAAExpbmUzeCAyNDB4MzYwAABMaW5lM3gAAExpbmU0eAAATGluZTV4AABMaW5lNngAAEhpZ2gAAAAATG93AE1l"
        "ZGl1bQAAVWx0cmEgbG93AAAANC44TUh6IChIRFRWL1BDKQAAAAAwLjVNSHogKFNEVFYpAAAAMS43TUh6IChFRFRWKQAA"
        "ADIuNU1IeiAobWF4KQAAAAAxME1IeiAobWVkKQAzM01IeiAobWluKQBWR0EgNjQweDQwMEA3MAAAVkdBIDcyMHg0MDBA"
        "NzAAAERUViA0ODBwAAAAAFZFU0EgNjQweDQ4MEA2MABQU1AgNDgweDI3MgBDNjQAU3BlY3RydW0AAAAAQ29sZWNvL01T"
        "WAAATkVTAEF0YXJpIEdUSUEAAEF0YXJpIFZDUwAAAFJlYy4gNjAxAAAAAFJlYy4gNzA5AAAAADk1TUh6IChIRFRWIElJ"
        "KQAzNU1IeiAoSERUViBJKQAAMTZNSHogKEVEVFYpAAAAADlNSHogKFNEVFYpAExpbmsgcHJvZi0+aW5wdXQAAAAATGlu"
        "ayBpbnB1dC0+cHJvZgAAAABJbml0aWFsIGlucHV0AAAAQXV0b2RldGVjdCBpbnB1dAAAAABBdXRvIEFWMSBZL0dzAAAA"
        "QXV0byBBVjIgWS9HcwAAAEF1dG8gQVYzIFkvR3MAAABMQ0QgQkwgdGltZW91dAAAT1NEAE9TRCBzdGF0dXMgZGlzcC4A"
        "AAAAUGhhc2UgaG90a2V5AAAAADxMb2FkIHByb2ZpbGUgPgA8U2F2ZSBwcm9maWxlID4APFJlc2V0IHNldHRpbmdzPgAA"
        "AAA8SW1wb3J0IHNldHQuICA+AAAAADxFeHBvcnQgc2V0dC4gID4AAAAAPEZ3LiB1cGRhdGUgICAgPgAAAABEb3duLXNh"
        "bXBsaW5nAAAAU3dhcCBsZWZ0L3JpZ2h0AE1vbm8gbW9kZQAAAFByZS1BREMgZ2FpbgAAAABGdWxsIFRYIHNldHVwAAAA"
        "QWxsb3cgVFZQIEhQTEwyeAAAAABBVjMgdXNlIGFsdC4gUkdCAAAAAEZ1bGwgVlNZTkMgYnlwYXMAAAAARGVmYXVsdCBI"
        "RE1JIFZJQwAAAABTaGFkb3cgbWFzawBCb3JkZXIgY29sb3IAAAAAQm9yZGVyIGJyaWdodG4uAFNjYW5saW5lcwAAAFNs"
        "LiBzdHJlbmd0aAAAAABTbC4gaHlicmlkIHN0ci4AU2wuIG1ldGhvZAAAU2wuIGFsdGVybmF0aW5nAFNsLiBhbGlnbm1l"
        "bnQAAABTbC4gdHlwZQAAAAA8ICBDdXN0b20gU2wuICA+AAAAADI0MHAvMjg4cCBwcm9jAAAzODRwLzQwMHAgcHJvYwAA"
        "NDgwaS81NzZpIHByb2MAADQ4MHAvNTc2cCBwcm9jAAA5NjBpLzEwODBpIHByb2MAUGFzc3RocnUgbW9kZQAAAExpbmUy"
        "eCBtb2RlAExpbmUzeCBtb2RlAExpbmU0eCBtb2RlAExpbmU1eCBtb2RlAExpbmU2eCBtb2RlAExpbmU1eCBmb3JtYXQA"
        "AAAyNTZ4MjQwIGFzcGVjdAAAVFggbW9kZQBIRE1JIElUQwAAAABIRE1JIEhEUiBmbGFnAAAASERNSSBWUlIgZmxhZwAA"
        "AEFuYWxvZyBzeW5jIExQRgBBbmFsb2cgU1RDIExQRgAAQW5hbG9nIHN5bmMgVnRoAEhzeW5jIHRvbGVyYW5jZQBWc3lu"
        "YyB0aHJlc2hvbGQASC1QTEwgUHJlLUNvYXN0AEgtUExMIFBvc3QtQ29hc3QAAAAAQURDIFBMTCBCVwAARlBHQSBQTEwg"
        "QlcANDgwcCBpbiBzYW1wbGVyADQwMHAgaW4gc2FtcGxlcgBBbGxvdyB1cHNhbXBsZTJ4AAAAADxBZHYuIHRpbWluZyAg"
        "ID4AAAAAVmlkZW8gTFBGAAAAUmV2ZXJzZSBMUEYAWVBiUHIgaW4gQ29sU3BhAFIvUHIgb2Zmc2V0AEcvWSBvZmZzZXQA"
        "AEIvUGIgb2Zmc2V0AFIvUHIgZ2FpbgAAAEcvWSBnYWluAAAAAEIvUGIgZ2FpbgAAAFByZS1BREMgR2FpbgAAAABDbGFt"
        "cC9BTEMgb2Zmc2V0AAAAAEFMQyBWIGZpbHRlcgAAAABBTEMgSCBmaWx0ZXIAAAAATHVtYWNvZGUAAAAAVmlkZW8gaW4g"
        "cHJvYyAgPgAAAABTYW1wbGluZyBvcHQuICA+AAAAAFN5bmMgb3B0LiAgICAgID4AAAAAT3V0cHV0IG9wdC4gICAgPgAA"
        "AABTY2FubGluZSBvcHQuICA+AAAAAFBvc3QtcHJvYy4gICAgID4AAAAAQ29tcGF0aWJpbGl0eSAgPgAAAABBdWRpbyBv"
        "cHRpb25zICA+AAAAAFNldHRpbmdzIG9wdCAgID4AAAAAVGVzdCBwYXR0ZXJuAAAAAEFWMV9SR0JTAAAAAEFWMV9SR3NC"
        "AAAAAEFWMV9ZUGJQcgAAAEFWMl9ZUGJQcgAAAEFWMl9SR3NCAAAAAEFWM19SR0JIVgAAAEFWM19SR0JTAAAAAEFWM19S"
        "R3NCAAAAAEFWM19ZUGJQcgAAAExhc3QgdXNlZAAAADEAAAAyAAAAMwAAADQAAAA1AAAANwAAADgAAAA5AAAATUVOVQAA"
        "AABPSwAAQkFDSwAAAABVUAAARE9XTgAAAABMRUZUAAAAAFJJR0hUAAAASU5GTwAAAABMQ0RfQkFDS0xJR0hUAAAAU0NB"
        "TkxJTkVfTU9ERQAAAFNDQU5MSU5FX1RZUEUAAABTQ0FOTElORV9JTlQrAAAAU0NBTkxJTkVfSU5ULQAAAExJTkVNVUxU"
        "X01PREUAAABQSEFTRSsAAFBIQVNFLQAAUFJPRklMRV9IT1RLRVkAAA4AAAAIigEAEQAAAKyNAQAEAAAAAI8BAAUAAABQ"
        "jwEAAwAAALSPAQARAAAAkJABAAkAAADkkQEABAAAAJiSAQAOAAAA6JIBAAkAAAAAlAEACwAAACCLAQAIAAAA8I8BAEtV"
        "lsgAAAAAAAAAAFx4AQAAAAAAAAAAAOwCAQCkAwEAqgEBAMgBAQAgAgEAAACAAAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAB0AQEAAACAAAAAoAAAAQIAAAAgAAAAAAAg"
        "AAAAAAABAAABAAAAAAAAaHwBAAEAAADgnQEAAAAEADgcAQB0fAEAAQAAAOGdAQAAAAUAcBwBAIB8AQABAAAA1J0BAAAA"
        "EAAUHAEAkHwBAAEAAADVnQEAAAAQABQcAQCgfAEAAQAAANadAQAAABAAFBwBALB8AQABAAAA150BAAAAEAAUHAEAwHwB"
        "AAEAAADYnQEAAAAQABQcAQDQfAEAAQAAANmdAQAAABAAFBwBAOB8AQABAAAA2p0BAAAAEAAUHAEA9HwBAAEAAADbnQEA"
        "AAAQABQcAQAIfQEAAQAAANydAQAAABAAFBwBABx9AQABAAAA3Z0BAAAAEAAUHAEAMH0BAAEAAADenQEAAAAQABQcAQBE"
        "fQEAAQAAAN+dAQAAABAAFBwBAFh9AQACAAAA8p4BACwB8ApyHgEAaH0BAAIAAADwngEAAAATAHIeAQB4fQEAAgAAAO6e"
        "AQAKAP8Ach4BAIR9AQACAAAA7J4BAAAA/wFyHgEAlH0BAAIAAADqngEAyAAACHIeAQCgfQEAAgAAAOieAQABAA8Ach4B"
        "AKx9AQACAAAA5p4BAAAA/wFyHgEAvH0BAAIAAADkngEAoADABnIeAQDIfQEAAgAAAOKeAQAAAP8Ach4BANR9AQACAAAA"
        "4J4BAAAAPwByHgEA4H0BAAIAAAD4ngEAAAAfAHIeAQDwfQEA9H0BAPh9AQD8fQEA/H0BAAB+AQAIfgEA/H0BABB+AQD4"
        "fQEAFH4BAPx9AQAYfgEAKH4BAPx9AQBcfgEAYH4BAGR+AQBsfgEAdH4BAHx+AQCEfgEAiH4BAJB+AQCYfgEA/H0BAKB+"
        "AQCsfgEAsH4BALR+AQDAfgEAzH4BANx+AQD8fQEADH8BABR/AQAYfwEAJH8BADR/AQBQfwEAXH8BAGh/AQB0fwEAhH8B"
        "AJB/AQCgfwEAsH8BAMB/AQCEfwEAkH8BAKB/AQCwfwEAwH8BANB/AQDYfwEAkH8BAKB/AQCwfwEAwH8BAOh/AQAEgAEA"
        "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"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
    )
)
M9K_V19_REPLAY_BLOCKS = (
    (0x10000, 'candidate_000.bin', '98f2e737742e46831fd9db5254612a984b49a9e8b447ce18376c334b5b770005'),
    (0x16000, 'mode_table_block.bin', '748865a589427a7620dc13ac1fe2443d2b9381664d0caf43f43c67ea38583bcd'),
    (0x18000, 'menu_data_block.bin', 'f0cd7997714001d624cadf38a49c29bd87482bb244721434c05a2fcbc7388208'),
)


def load_m9k_v19_partial(repository_root):
    """Create a guest from the *three* known JIC-derived blocks, never zero-pad.

    The remaining memory is marked unreadable by RiscvBus.loaded/known, even
    though the bytearray backing store has zero-initialized capacity. SHA256
    integrity only proves correspondence to our v0.19 checkpoint, not the
    authenticity of the installed Bitfunx hardware firmware.
    """
    from pathlib import Path as _Path
    import base64 as _base64
    base = _Path(repository_root) / 'validation' / 'm9k_v19'
    paths = [base / filename for _, filename, _ in M9K_V19_REPLAY_BLOCKS]
    present = [p.exists() for p in paths]
    if any(present) and not all(present):
        raise RiscvFault('Incomplete external M9K checkpoint; refusing mixed embedded/file inputs')
    embedded = not any(present)
    if embedded and len(M9K_V19_EMBEDDED_B64) != len(M9K_V19_REPLAY_BLOCKS):
        raise RiscvFault('Embedded M9K checkpoint not installed in this monofile')
    verified = []
    for index, (address, filename, digest) in enumerate(M9K_V19_REPLAY_BLOCKS):
        path = paths[index]
        if embedded:
            try:
                data = _base64.b64decode(M9K_V19_EMBEDDED_B64[index], validate=True)
            except (ValueError, _base64.binascii.Error) as exc:
                raise RiscvFault('Embedded M9K block invalid: ' + filename) from exc
        else:
            try:
                if path.stat().st_size != 8192:
                    raise RiscvFault('M9K checkpoint block must be exactly 8192 bytes: ' + filename)
                data = path.read_bytes()
            except OSError as exc:
                raise RiscvFault('M9K checkpoint absent: ' + str(path)) from exc
        if len(data) != 8192 or _rvhashlib.sha256(data).hexdigest() != digest:
            raise RiscvFault('M9K checkpoint SHA256 mismatch: ' + filename)
        verified.append((address, filename, digest, data))
    guest = RiscvPulpinoCPU(Ossc112Bus())
    for address, filename, digest, blob in verified:
        guest.bus.load(address, blob)
    guest.pc = RV_RESET_VECTOR
    guest.image_info = {
        'source': ('M9K_V19_EMBEDDED_PINNED_24K_PARTIAL' if embedded else
                   'M9K_V19_CHECKPOINT_24K_PARTIAL'),
        'source_commit': RV_SOURCE_COMMIT,
        'provenance_level': 'EXTRACTED_PARTIAL_UNVERIFIED',
        'load_address': RV_RAM_BASE,
        'entry': RV_RESET_VECTOR,
        'known_intervals': [
            {'start': '0x%08x' % addr, 'end_exclusive': '0x%08x' % (addr + 8192),
             'filename': name, 'sha256': digest}
            for addr, name, digest, _ in verified
        ],
        'unknown_intervals': [
            {'start': '0x00012000', 'end_exclusive': '0x00016000'},
            {'start': '0x0001a000', 'end_exclusive': '0x0001a400'},
        ],
        'firmware_1_12_booted': False,
        'qualified': False,
        'flash_permission': False,
    }
    return guest


def remount_epcq_checked(guest, filename, original_jic_sha256):
    """Restore JIC after power reset; refuse changed files or unverified CRC.

    Explicitly re-check the original file identity before the EPCQ device
    creates its own independent read-only XIP flash byte buffer.
    """
    from pathlib import Path as _Path
    path = _Path(filename)
    if path.stat().st_size > MAX_FW_BYTES:
        raise RiscvFault('JIC flash file exceeds safety limit')
    data = path.read_bytes()
    digest = _rvhashlib.sha256(data).hexdigest()
    if not original_jic_sha256 or digest != original_jic_sha256:
        raise RiscvFault('Mounted JIC changed since verification; power ON refused')
    info = guest.bus.epcq.mount_verified_jic(data)
    if info['flash_permission'] is not False:
        raise RiscvFault('Unsafe EPCQ model: flash write permission not false')
    return info


def replay_m9k_v19(repository_root, limit=10000):
    """Headless deterministic regression; a partial boot is NOT full boot."""
    cpu = load_m9k_v19_partial(repository_root)
    report = cpu.run(limit)
    summary = {
        'model': 'PULPino RV32EMC partial',
        'source': cpu.image_info['source'],
        'retired': report['executed_instructions'],
        'pc': report['pc'],
        'blocked_reason': report['blocked_reason'],
        'epcq_rdid_reads': cpu.bus.epcq.csr_reads,
        'firmware_1_12_booted': False,
        'full_fpga_hdmi': False,
        'qualifier': 'NOT_QUALIFIED',
        'flash_permission': False,
    }
    expected = (summary['retired'] == 1958 and summary['pc'] == '0x00014966'
                and summary['epcq_rdid_reads'] == 1
                and summary['blocked_reason'] == 'Uninitialized instruction read at 0x00014966'
                and report['status'] == 'BLOCKED'
                and not report['firmware_1_12_booted']
                and not report['flash_permission'])
    summary['checkpoint_match'] = bool(expected)
    return summary
# --- end v0.23 guest runtime ---


def make_guest_osd_demo():
    w, names, fixups = [], {}, []
    def emit(v):
        w.append(v & RV32_MASK)
    def label(name):
        if name in names: raise ValueError('Duplicate guest label')
        names[name] = len(w)
    def lui(rd, value): emit((value & 0xfffff000) | (rd<<7) | 0x37)
    def addi(rd, rs1, imm):
        assert -2048 <= imm < 2048
        emit(((imm & 0xfff)<<20) | (rs1<<15) | (rd<<7) | 0x13)
    def slli(rd, rs, imm): emit((imm<<20) | (rs<<15) | (1<<12) | (rd<<7) | 0x13)
    def srli(rd, rs, imm): emit((imm<<20) | (rs<<15) | (5<<12) | (rd<<7) | 0x13)
    def lb_word(rd, base, offset=0):
        emit(((offset & 0xfff)<<20) | (base<<15) | (2<<12) | (rd<<7) | 0x03)
    def sb(rd, base, offset):
        imm=offset & 0xfff
        emit(((imm>>5)<<25) | (rd<<20) | (base<<15) | ((imm & 31)<<7) | 0x23)
    def sw(rd, base, offset):
        imm=offset & 0xfff
        emit(((imm>>5)<<25) | (rd<<20) | (base<<15) | (2<<12) | ((imm & 31)<<7) | 0x23)
    def beq(rs1, rs2, target):
        fixups.append((len(w),'beq',rs1,rs2,target)); emit(0)
    def jal(target):
        fixups.append((len(w),'jal',0,0,target)); emit(0)
    def load_constant(rd, value):
        # Standard RISC-V LUI+ADDI pair, properly sign-adjusted.
        upper=(value+0x800)>>12
        lower=value-(upper<<12)
        lui(rd,upper<<12)
        addi(rd,rd,lower)

    # x3 OSD char RAM, x4 PIO_1, x10 scanconverter
    lui(3,0x24000)
    load_constant(4,0x210d0)
    load_constant(5,0x3e2d)  # Up
    load_constant(6,0x3ecd)  # Down
    load_constant(13,0x3ead) # Left
    load_constant(14,0x3e6d) # Right
    lui(10,0x22000)
    addi(7,0,0)  # previous remote code
    addi(8,0,0)  # selected menu index
    # These strings are emitted as RV32E ADDI + SB instructions into OSSC OSD.
    rows=[
        ' OSSC / RISC-V  ',
        ' RV32E AVALON   ',
        '> VIDEO PROCESS ',
        '  SYNC OPTIONS  ',
        '  MASK / CRT    ',
        ' UP / DOWN MENU ',
        ' LEFT / RIGHT SL',
        ' RGBS NEO GEO   ',
        ' AES ~59.60 HZ  ',
        'DEMO : NO FWBOOT',
    ]
    assert all(len(s)==16 for s in rows), [(s,len(s)) for s in rows]
    for row,text in enumerate(rows):
        for col,ch in enumerate(text):
            if ch != ' ':  # 0x00 initially black glyph on blue bg
                addi(1,0,ord(ch))
                sb(1,3,row*32+col)
    # OSD registers 0xf0..0xf3 are indexed at 0x243c0 etc.
    addi(1,0,5)      # enable+menu_active
    sw(1,3,0x3c0)
    addi(1,0,(1<<len(rows))-1) # enabled left-section rows 0..9
    sw(1,3,0x3c4)
    addi(1,0,1)     # header row yellow
    sw(1,3,0x3cc)
    # Previous remote code tracked to avoid repeated nav on held key.
    label('poll')
    lb_word(11,4)
    slli(11,11,16)
    srli(11,11,16)
    beq(11,7,'poll')
    addi(7,11,0)
    beq(11,5,'up')
    beq(11,6,'down')
    beq(11,13,'sl_off')
    beq(11,14,'sl_on')
    jal('poll')
    label('up')
    addi(8,0,0)
    jal('draw_selection')
    label('down')
    addi(8,0,1)
    jal('draw_selection')
    label('draw_selection')
    beq(8,0,'select_first')
    addi(1,0,32); sb(1,3,64)  # erase row2 marker
    addi(1,0,62); sb(1,3,96)  # draw row3 marker
    jal('poll')
    label('select_first')
    addi(1,0,62); sb(1,3,64)
    addi(1,0,32); sb(1,3,96)
    jal('poll')
    label('sl_on')
    load_constant(1,0x00088888)
    sw(1,10,0x30)    # SL_CONFIG, real sc_config address
    jal('poll')
    label('sl_off')
    addi(1,0,0)
    sw(1,10,0x30)
    jal('poll')

    for pos,kind,r1,r2,target in fixups:
        if target not in names: raise ValueError('Unknown guest label: '+target)
        off=(names[target]-pos)*4
        if kind=='beq':
            assert -4096 <= off < 4096 and not(off & 1)
            w[pos] = (((off>>12)&1)<<31 | ((off>>5)&0x3f)<<25 |
                      r2<<20 | r1<<15 | ((off>>1)&0xf)<<8 |
                      ((off>>11)&1)<<7 | 0x63)
        else:
            assert -(1<<20) <= off < (1<<20) and not(off & 1)
            w[pos] = (((off>>20)&1)<<31 | ((off>>1)&0x3ff)<<21 |
                      ((off>>11)&1)<<20 | ((off>>12)&0xff)<<12 | 0x6f)
    return b''.join(struct.pack('<I',word) for word in w)




# Only a *preview* of scanline-strength settings written via a REAL guest MMIO
# transaction. Per-pixel FPGA results are NOT emulated or bit-exact.
def guest_visual_settings(host_config, bus):
    cfg=dict(host_config)
    if not isinstance(bus,Ossc112Bus) or not bus.scan_writes:
        return cfg, False
    sl=bus.scan_regs[12]
    visible=any(((sl>>(4*i))&15) for i in range(6))
    cfg['sl_mode'] = 2 if visible else 0
    cfg['sl_str'] = max((sl>>(4*i))&15 for i in range(6))
    return cfg, True


# ====================== NeoOSSC unified virtual bench GUI ====================
# Single-file application. Optional downloaded .bin files are data, not code.
# No installation, external Python packages or hardware flashing.
import argparse
import hashlib
import json
import queue
import re
import struct
import threading
import urllib.parse
import urllib.request
import zlib
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_VERSION = 'NeoOSSC — banc CPU OSSC Classic 1.22-aud'
NEOGEO_AES_MASTER_HZ = 24_167_829
NEOGEO_AES_PIXEL_HZ = NEOGEO_AES_MASTER_HZ / 4
NEOGEO_ACTIVE_WIDTH = 320
NEOGEO_ACTIVE_HEIGHT = 224
NEOGEO_TOTAL_DOTS = 384
NEOGEO_TOTAL_LINES = 264
NEOGEO_AES_HSYNC_HZ = NEOGEO_AES_PIXEL_HZ / NEOGEO_TOTAL_DOTS
NEOGEO_AES_VSYNC_HZ = NEOGEO_AES_HSYNC_HZ / NEOGEO_TOTAL_LINES
# Source for AES timing: https://wiki.neogeodev.org/index.php/Display_timing
# Distinguish AES (24.167829 MHz) vs MVS (24.000000 MHz) oscillator.
OSSC_BASE_URL = 'https://www.infocult.com/m/ossc/fw/v1-series/'
FW112_SHA256 = 'c469d3f519b76eea2c6ca994087891a0e5bff22e99be5f1e20642f88bdf8f481'
MAX_FW_BYTES = 8 * 1024 * 1024
MAX_INDEX_BYTES = 128 * 1024
FIRMWARE_RE = re.compile(r'ossc_1\.(\d{2})-aud\.bin\Z', re.I)
DARK = '#0b1220'
PANEL = '#172337'
PANEL_B = '#1f3147'
TEAL = '#42d9c0'
BRIGHT = '#eaf3fb'
MUTED = '#9cb1c4'
ORANGE = '#ffbf69'
RED = '#fb6478'


# NEOOSSC_MRVE32_V26_START: optional audited source-first CPU backend
# -*- coding: utf-8 -*-
"""NeoOSSC external-core differential harness.

Reuses mrve32 (Apache-2.0, external wheel) for RV32IMAC execution.
The original v1.12 RV32EMC/zero-riscy model remains authoritative for its
ISA constraints, its Avalon bus and per-byte memory provenance.

This file is deliberately a *bus/ISA adapter*, not another CPU emulator.
See docs/SOURCE_FIRST_V26.md before choosing the core in a real GUI.
"""

import importlib
from dataclasses import dataclass
from typing import Any

RAM_BASE = 0x10000
RAM_SIZE = 0xA400
MMIO_BASE = 0x20000
MMIO_SIZE = 0x10000
XIP_BASE = 0x800000
XIP_SIZE = 0x200000
M9K_RESET_PC = 0x10080


class CompatibilityError(RuntimeError):
    """Experiment cannot be compared faithfully with a 16-register core."""


class StopBeforeUnknown(RuntimeError):
    """Instruction coverage, ROM provenance or bus model stopped a CPU step."""


@dataclass(frozen=True)
class DifferentialResult:
    source: str
    engine: str
    status: str
    retired: int
    pc: str
    stopped_at: str | None
    reason: str | None
    epcq_reads: int
    reference_retired: int | None
    reference_pc: str | None
    same_checkpoint: bool | None
    firmware_1_12_booted: bool = False
    fpga_hdmi_qualified: bool = False
    flash_permission: bool = False


def check_rv32e_instruction(word: int, size: int) -> None:
    """Enforce 16-register OSSC Zero-riscy subset *before* external CPU runs.

    This validation is not an instruction decoder or cycle-accurate emulation.
    mrve32 itself decodes and executes the instruction. We only reject the
    features in RV32IMAC not available on the OSSC RV32EMC core.
    """
    word &= 0xffffffff
    if size == 2:
        h = word & 0xffff
        quadrant, funct = h & 3, (h >> 13) & 7
        if quadrant == 3:
            raise CompatibilityError('Compressed guard received 32-bit instruction')
        if quadrant == 0 and funct not in (0, 2, 6):
            raise CompatibilityError('Unimplemented quadrant-0 extension')
        if quadrant == 1:
            if funct in (0, 2, 3):
                rd = (h >> 7) & 31
                if rd > 15:
                    raise CompatibilityError('RV32E forbids C instruction rd=x%d' % rd)
            # Other register references are the compact x8..x15 bank, or implicit x0/x1.
            if funct == 4 and ((h >> 12) & 1) and ((h >> 10) & 3) == 3:
                raise CompatibilityError('Compressed RV64-only ALU extension')
        elif quadrant == 2:
            if funct not in (0, 2, 4, 6):
                raise CompatibilityError('Unimplemented quadrant-2 extension')
            rd, rs2 = (h >> 7) & 31, (h >> 2) & 31
            if funct in (0, 2, 4) and rd > 15:
                raise CompatibilityError('RV32E forbids C instruction rd=x%d' % rd)
            if funct in (4, 6) and rs2 > 15:
                raise CompatibilityError('RV32E forbids C instruction rs2=x%d' % rs2)
        return

    if size != 4 or (word & 3) != 3:
        raise CompatibilityError('Invalid RISC-V instruction width/length')
    opcode = word & 0x7f
    rd = (word >> 7) & 31
    rs1 = (word >> 15) & 31
    rs2 = (word >> 20) & 31
    f3 = (word >> 12) & 7
    if opcode in (0x37, 0x17, 0x6f):
        regs = (rd,)
    elif opcode in (0x67, 0x03, 0x13):
        regs = (rd, rs1)
    elif opcode in (0x23, 0x63):
        regs = (rs1, rs2)
    elif opcode == 0x33:
        regs = (rd, rs1, rs2)
    elif opcode == 0x73:
        # CSR instructions require rs1 only for register forms (not CSRxI).
        regs = (rd, rs1) if f3 in (1, 2, 3) else (rd,)
    elif opcode == 0x0f:
        regs = ()
    else:
        raise CompatibilityError('RV32EMC unsupported opcode 0x%02x' % opcode)
    for r in regs:
        if r > 15:
            raise CompatibilityError('RV32E forbids register x%d (opcode 0x%02x)' % (r, opcode))


def fetch_checked(bus: Any, pc: int) -> tuple[int, int]:
    """Never fetch unknown RAM or beyond true M9K sub-intervals."""
    if pc & 1:
        raise StopBeforeUnknown('Misaligned instruction PC 0x%08x' % pc)
    if pc < RAM_BASE or pc + 2 > RAM_BASE + RAM_SIZE:
        raise StopBeforeUnknown('Unqualified instruction fetch outside on-chip RAM: 0x%08x' % pc)
    try:
        low = bus.read(pc, 2, fetch=True)
        if low & 3 != 3:
            return low, 2
        high = bus.read(pc + 2, 2, fetch=True)
        return (low | high << 16) & 0xffffffff, 4
    except Exception as exc:
        raise StopBeforeUnknown('Unverified fetch at 0x%08x: %s' % (pc, exc)) from exc


class AvalonMappedDevice:
    """Existing OSSC bus exposed through mrve32's documented Python protocol.

    Device handles *data* accesses only. Instruction fetch provenance is
    enforced by fetch_checked() before every external CPU step.
    """
    def __init__(self, bus: Any, base: int, size: int, write_log=None, event_log=None):
        self.bus, self.base, self.size = bus, base, size
        self._write_log = write_log
        self._event_log = event_log

    def _address(self, offset: int, width: int) -> int:
        if width not in (1, 2, 4) or not 0 <= offset <= self.size - width:
            raise StopBeforeUnknown('Out-of-bounds device request')
        return self.base + offset

    def read(self, offset: int, width: int) -> int:
        address = self._address(offset, width)
        try:
            value = self.bus.read(address, width)
            if self._event_log is not None and self.base in (MMIO_BASE, XIP_BASE):
                self._event_log.append(('R', address, width, value & ((1 << (width * 8)) - 1)))
            return value
        except Exception as exc:
            raise StopBeforeUnknown('Unmodeled data read at 0x%08x: %s' % (address, exc)) from exc

    def write(self, offset: int, width: int, value: int) -> None:
        address = self._address(offset, width)
        try:
            self.bus.write(address, width, value)
            if self._write_log is not None:
                self._write_log.append((address, width, value & ((1 << (width * 8)) - 1)))
            if self._event_log is not None:
                self._event_log.append(('W', address, width, value & ((1 << (width * 8)) - 1)))
        except Exception as exc:
            raise StopBeforeUnknown('Unmodeled data write at 0x%08x: %s' % (address, exc)) from exc


def new_external_machine(bus: Any, mrve: Any, *, write_log=None, event_log=None) -> Any:
    """Use upstream engine; native zero-initialized RAM is mapped far away."""
    engine = mrve.Emulator(
        ram_base=0xf0000000, ram_size=4096,
        clint_base=None, compressed=True,
    )
    for base, size in (
        (RAM_BASE, RAM_SIZE), (MMIO_BASE, MMIO_SIZE), (XIP_BASE, XIP_SIZE),
    ):
        engine.map_device(base, AvalonMappedDevice(bus, base, size, write_log=write_log, event_log=event_log), size=size)
    engine.pc = M9K_RESET_PC
    return engine


def run_differential(
    create_reference: Any,
    *,
    steps: int = 4000,
    mrve: Any = None,
    compare_reference: bool = True,
    expected_stop: int = 0x14966,
) -> DifferentialResult:
    """Run the existing RAM/MMIO with an independent upstream CPU engine.

    create_reference is a factory returning the repo's RiscvPulpinoCPU
    (e.g. lambda: load_m9k_v19_partial(repo_root)); it must create fresh
    guest/bus instances each time, including for the built-in comparator.
    """
    if not 1 <= steps <= 1_000_000:
        raise ValueError('Instruction budget 1..1000000 required')
    if mrve is None:
        try:
            mrve = importlib.import_module('mrve32')
        except ImportError as exc:
            raise CompatibilityError('External source mrve32==0.1.1 not installed') from exc
    original = create_reference()
    bus = original.bus
    # NEOOSSC_MRVE32_V27_BUS_AUDIT: compare successful bus writes per step.
    # Unknown memory and flash remain fail-closed in the original OSSC bus.
    external_writes = []
    reference_writes = []
    external_events = []
    reference_events = []
    runner = new_external_machine(bus, mrve, write_log=external_writes, event_log=external_events)
    reference = create_reference() if compare_reference else None
    checked_writes = 0
    checked_events = 0
    if reference is not None:
        original_reference_read = reference.bus.read
        def record_reference_read(address, width, *, fetch=False):
            value = original_reference_read(address, width, fetch=fetch)
            if not fetch and ((MMIO_BASE <= address < MMIO_BASE + MMIO_SIZE) or
                              (XIP_BASE <= address < XIP_BASE + XIP_SIZE)):
                reference_events.append(('R', address, width, value & ((1 << (width * 8)) - 1)))
            return value
        reference.bus.read = record_reference_read
        original_reference_write = reference.bus.write
        def record_reference_write(address, width, value):
            # Record AFTER a successful write: failed MMIO attempts are not
            # claimed as device side effects.
            original_reference_write(address, width, value)
            reference_writes.append((address, width, value & ((1 << (width * 8)) - 1)))
            reference_events.append(('W', address, width, value & ((1 << (width * 8)) - 1)))
        reference.bus.write = record_reference_write
    retired, stopped, status, reason = 0, None, 'BUDGET', None
    while retired < steps:
        pc = runner.pc
        try:
            word, size = fetch_checked(bus, pc)
            check_rv32e_instruction(word, size)
            try:
                trap = runner.step()
            except (StopBeforeUnknown, CompatibilityError):
                raise
            except Exception as exc:
                # A native/PyO3 exception must produce an explicit blocked
                # checkpoint, never escape to the GUI as an unreported crash.
                raise StopBeforeUnknown(
                    'External MRVE32 step error (%s): %s' %
                    (type(exc).__name__, exc)) from exc
            if trap is not None:
                # A trap path in RV32IMAC is not assumed to equal PULPino v1.12.
                raise CompatibilityError('External CPU trapped: %s' % getattr(trap, 'description', trap))
            # One guest instruction == one Ossc112Bus model tick, not hardware cycles.
            bus.clock_guest(1)
        except (StopBeforeUnknown, CompatibilityError) as exc:
            stopped, status, reason = pc, 'BLOCKED', str(exc)
            break
        retired += 1
        if getattr(runner, 'instret', retired) != retired:
            stopped, status = runner.pc, 'DIVERGED'
            reason = 'External engine retired instruction count differs'
            break
        if reference is not None:
            try:
                reference.step()
            except Exception as exc:
                stopped, status = runner.pc, 'DIVERGED'
                reason = 'Built-in CPU stopped earlier after %d steps: %s' % (retired, exc)
                break
            # PC/register snapshots alone are insufficient: a CPU could have
            # performed additional RAM/MMIO side effects.
            ext_delta = external_writes[checked_writes:]
            ref_delta = reference_writes[checked_writes:]
            if ext_delta != ref_delta:
                stopped, status = runner.pc, 'DIVERGED'
                reason = ('First Avalon write mismatch after %d instructions: '
                          'external=%s reference=%s' %
                          (retired, repr(ext_delta[:3]), repr(ref_delta[:3])))
                break
            checked_writes = len(external_writes)
            ext_events = external_events[checked_events:]
            ref_events = reference_events[checked_events:]
            if ext_events != ref_events:
                stopped, status = runner.pc, 'DIVERGED'
                reason = ('First ordered Avalon transaction mismatch after %d instructions: '
                          'external=%s reference=%s' %
                          (retired, repr(ext_events[:3]), repr(ref_events[:3])))
                break
            checked_events = len(external_events)
            if runner.pc != reference.pc:
                stopped, status = runner.pc, 'DIVERGED' 
                reason = ('First PC divergence at step %d, external %08x vs built-in %08x' %
                          (retired, runner.pc, reference.pc))
                break
            # The first wrong register is more actionable than a late PC mismatch.
            for reg in range(1,16):
                a, b = runner.read_reg(reg), reference.x[reg]
                if a != b:
                    stopped, status = runner.pc, 'DIVERGED'
                    reason = ('First RV32E register mismatch after %d instructions: x%d '
                              'external %08x, built-in %08x' % (retired,reg,a,b))
                    break
            if status == 'DIVERGED':
                break
    reference_retired = reference_pc = same = None
    if reference is not None:
        reference_retired = reference.steps
        reference_pc = '0x%08x' % reference.pc
        same = (status != 'DIVERGED' and retired == reference_retired and
                ('0x%08x' % runner.pc) == reference_pc)
        if not same and status != 'DIVERGED':
            status = 'DIVERGED'
            reason = (reason or '') + (' | built-in engine: %d %s' %
                                       (reference_retired, reference_pc))
    epcq_reads = getattr(getattr(bus, 'epcq', None), 'csr_reads', 0)
    return DifferentialResult(
        source='M9K v0.19 24KiB candidate; NOT original complete FW112',
        engine='mrve32 RV32IMAC + RV32E preflight + OSSC Avalon bus',
        status=status, retired=retired, pc='0x%08x' % runner.pc,
        stopped_at=('0x%08x' % stopped if stopped is not None else None),
        reason=reason, epcq_reads=epcq_reads,
        reference_retired=reference_retired,
        reference_pc=reference_pc, same_checkpoint=same,
    )

# NEOOSSC_MRVE32_V26_END


def _neoossc_mrve32_compare(repo_root, install=False):
    """One-shot external Rust engine vs built-in RV32E model, in own thread."""
    if install:
        import subprocess as _nsprocess
        import sys as _nsys
        cmd=[_nsys.executable,'-m','pip','install',
             '--disable-pip-version-check','mrve32==0.1.1']
        proc=_nsprocess.run(cmd,capture_output=True,text=True,timeout=180)
        if proc.returncode:
            raise CompatibilityError('MRVE32 install failed: '+proc.stderr[-1200:])
        importlib.invalidate_caches()
    result=run_differential(lambda:load_m9k_v19_partial(repo_root),steps=10000)
    return result.__dict__.copy()


class FirmwareError(ValueError):
    pass


def inspect_ossc_bin(blob):
    """Validate the updater header and payload independently of CPU execution.

    Based on tools/create_fw_img.c, OSSC v1.12 upstream. CRC equality is
    integrity only; authenticity needs a pinned known-good digest/signature.
    """
    if not isinstance(blob, (bytes, bytearray)) or not 512 <= len(blob) <= MAX_FW_BYTES:
        raise FirmwareError('Taille image invalide : 512 octets à 8 Mio')
    if blob[:4] != b'OSSC':
        raise FirmwareError('En-tête OSSC absent (ce fichier n’est pas un updater OSSC)')
    major, minor = blob[4], blob[5]
    suffix_bytes = bytes(blob[6:14]).split(b'\0', 1)[0]
    if not all(32 <= ch < 127 for ch in suffix_bytes):
        raise FirmwareError('Suffixe firmware non ASCII')
    suffix = suffix_bytes.decode('ascii')
    header_length, payload_length, expected_data_crc = struct.unpack_from('>III', blob, 14)
    expected_header_crc, = struct.unpack_from('>I', blob, 508)
    if header_length != 26:
        raise FirmwareError('Longueur en-tête différente de 26')
    if 512 + payload_length != len(blob):
        raise FirmwareError('Longueur du payload incorrecte')
    header_crc = zlib.crc32(blob[:26]) & 0xffffffff
    if header_crc != expected_header_crc:
        raise FirmwareError('CRC32 en-tête invalide')
    data_crc = zlib.crc32(blob[512:]) & 0xffffffff
    if data_crc != expected_data_crc:
        raise FirmwareError('CRC32 payload invalide')
    digest = hashlib.sha256(blob).hexdigest()
    version = '%d.%02d' % (major, minor)
    is_pinned112 = (major, minor, suffix) == (1, 12, 'aud') and digest == FW112_SHA256
    return dict(format='OSSC updater, FPGA image / not standalone RISC-V ELF',
                version=version, suffix=suffix, size=len(blob),
                payload_size=payload_length, crc_header='%08x' % header_crc,
                crc_payload='%08x' % data_crc, sha256=digest,
                sha256_known_112=is_pinned112, integrity='PASS',
                rv32e_image_extracted=False, firmware_booted=False,
                full_hardware_qualification=False, flash_permission=False)


FW122_SOURCE_COMMIT = 'e800f095dee6954a38f652b0bd08e6915eab100a'
FW122_FILENAME = 'ossc_1.22-aud.bin'
FW122_RELEASE_URL = 'https://github.com/marqs85/ossc/releases/download/v1.22/' + FW122_FILENAME
FW122_BIN_SHA256 = '69bf03c86ba873c90a5ebcdbef104bd7707253351f03d42ffd925463fb9d5d76'
FW122_JIC_SHA256 = 'ca500e4fe1f99543ddeb5cb929fdb87154495bc2653560c8ba203c0491fd11e0'
FW122_APP_SHA256 = '06c2e517997f81ba290b7061368b0c6caa279ed9f9796a4f24ac1db46fd154cb'
FW122_FACTORY_FLASH_SHA256 = '182c395b18600cd218712141ccef2bc559d6bfb92e455a4857342567e2b27886'
FW122_FLASH_SIZE = 0x200000
FW122_APP_OFFSET = 0x50000
FW122_APP_LENGTH = 74360
FW122_APP_LIMIT = 0x80000
FW122_SIM_MAGIC = b'NEOSIM1\0'
FW122_STOCK_LCD = (' OSSC fw. 1.22  ', '2014-2026  marqs')
FW122_FLASH_BASE = 0x02000000
FW122_RESET_VECTOR = FW122_FLASH_BASE + FW122_APP_OFFSET + 0x80
FW122_RAM_SIZE = 0x4000
FW122_GUI_TIMER_SCALE = 32
GUEST_FIRMWARE_KINDS = ('elf', 'cpuhex', 'demo', 'm9k_partial', 'stock122')
_REVERSE_BYTE_BITS = bytes(int(f'{byte:08b}'[::-1], 2) for byte in range(256))


def ossc122_reset_target(app):
    if len(app) < 0x84:
        raise FirmwareError('Programme RISC-V absent à 0x50000')
    reset = int.from_bytes(app[0x80:0x84], 'little')
    if reset & 0xfff != 0x06f:
        raise FirmwareError('Vecteur de démarrage 0x02050080 invalide : saut RISC-V JAL x0 attendu')
    offset = (((reset >> 31) & 1) << 20 | ((reset >> 12) & 0xff) << 12
              | ((reset >> 20) & 1) << 11 | ((reset >> 21) & 0x3ff) << 1)
    if offset & (1 << 20):
        offset -= 1 << 21
    target = 0x80 + offset
    if not 0x84 <= target <= len(app) - 2:
        raise FirmwareError('Le vecteur de démarrage pointe hors du programme RISC-V')
    return FW122_FLASH_BASE + FW122_APP_OFFSET + target


def inspect_ossc122_cpu_image(blob, *, allow_custom_update=False):
    """Load official OSSC 1.22, a CPU lab fixture or an opted-in SD update image."""
    if blob.startswith(FW122_SIM_MAGIC):
        # Private simulator container: magic, SHA-256, then the linked XIP app.
        header_size = len(FW122_SIM_MAGIC) + 32
        app = blob[header_size:]
        if not 0x84 <= len(app) <= FW122_APP_LIMIT - FW122_APP_OFFSET:
            raise FirmwareError('Taille incorrecte du programme NeoOSSC pour simulation')
        digest = hashlib.sha256(app)
        if blob[len(FW122_SIM_MAGIC):header_size] != digest.digest():
            raise FirmwareError('Image NeoOSSC pour simulation altérée')
        target = ossc122_reset_target(app)
        flash = bytes(b'\xff' * FW122_APP_OFFSET + app).ljust(FW122_FLASH_SIZE, b'\xff')
        return flash, dict(format='NeoOSSC CPU simulation', version='1.22 compatible',
                           sha256=hashlib.sha256(blob).hexdigest(), app_sha256=digest.hexdigest(),
                           app_bytes=len(app), simulation_only=True, authenticity_verified=False,
                           cpu_image_extracted=True, entry=FW122_RESET_VECTOR,
                           reset_target=target)
    if blob.startswith(b'JIC\0'):
        if hashlib.sha256(blob).hexdigest() != FW122_JIC_SHA256:
            raise FirmwareError('JIC différent de la publication officielle 1.22-aud')
        flash, info = inspect_ossc_jic(blob)
        info.update(version='1.22', suffix='aud', authenticity_verified=True)
    else:
        info = inspect_ossc_bin(blob)
        if info['sha256'] != FW122_BIN_SHA256:
            if allow_custom_update and info['version'] == '1.12':
                raise FirmwareError('Le firmware 1.12 est accepté par Contrôle SD. Le banc CPU actuel exécute la série 1.22.')
            if not allow_custom_update or info['version'] != '1.22':
                raise FirmwareError('BIN différent de la publication officielle 1.22-aud')
            payload = blob[512:]
            if not FW122_APP_OFFSET + 0x84 <= len(payload) <= FW122_APP_LIMIT or len(payload) % 4:
                raise FirmwareError('Image 1.22 incomplète, mal alignée ou hors du slot primaire')
            chip_payload = payload.translate(_REVERSE_BYTE_BITS)
            if chip_payload[0x20:0x24] != b'\x56\xef\xef\xef' or len(set(payload[:FW122_APP_OFFSET])) < 3:
                raise FirmwareError('Empreinte FPGA OSSC absente')
            app = chip_payload[FW122_APP_OFFSET:]
            reset_target = ossc122_reset_target(app)
            info.update(format='OSSC 1.22 SD updater; FPGA plus CPU flash image',
                        custom_update=True, authenticity_verified=False,
                        cpu_image_extracted=True, rv32e_image_extracted=True,
                        app_bytes=len(app), app_sha256=hashlib.sha256(app).hexdigest(),
                        entry=FW122_RESET_VECTOR, reset_target=reset_target)
            return chip_payload.ljust(FW122_FLASH_SIZE, b'\xff'), info
        info['format'] = 'OSSC 1.22 SD updater; FPGA plus CPU flash image'
        # The matching stock JIC contains exactly this payload, followed
        # by erased flash across all remaining sectors including profiles.
        flash = bytes(blob[512:]).ljust(FW122_FLASH_SIZE, b'\xff')
    if len(flash) != FW122_FLASH_SIZE or hashlib.sha256(flash).hexdigest() != FW122_FACTORY_FLASH_SHA256:
        raise FirmwareError('Image de flash usine 1.22 incorrecte')
    # create_fw_img.c reverses the bits of each byte of the CPU image.
    flash = flash.translate(_REVERSE_BYTE_BITS)
    app = flash[FW122_APP_OFFSET:FW122_APP_OFFSET + FW122_APP_LENGTH]
    digest = hashlib.sha256(app).hexdigest()
    if digest != FW122_APP_SHA256:
        raise FirmwareError('Empreinte du programme CPU 1.22 incorrecte')
    info.update(rv32e_image_extracted=True, cpu_image_extracted=True, sha256_known_122=True,
                app_sha256=digest, app_bytes=len(app), entry=FW122_RESET_VECTOR,
                source_commit=FW122_SOURCE_COMMIT, flash_origin='OFFICIAL_1_22_FACTORY_JIC',
                firmware_booted=False)
    return flash, info


class Ossc122Bus(Ossc112Bus):
    """Ibex sees the stock serial flash read-only and 16 KiB of on-chip RAM."""
    JTAG_UART_BASE = 0x20040
    REUSED_REGISTERS = ((0x20040, 0x20048), (0x21020, 0x21034), (0x21040, 0x21054),
                        (0x210d0, 0x210d4), (0x210e0, 0x210e4),
                        (0x22000, 0x22040), (0x24000, 0x243d0))
    REUSED_REGISTER_END = {address: end for start, end in REUSED_REGISTERS for address in range(start, end)}

    def __init__(self, flash, timer_scale, *, app_length=FW122_APP_LENGTH, boot_lcd=FW122_STOCK_LCD):
        super().__init__()
        self.osd_vu = 0
        self.osd_alert = 0
        self.flash = flash
        self.app_length = app_length
        self.boot_lcd = boot_lcd
        self.timer = Ossc112Timer(words=4)
        self.timer_scale = timer_scale
        self.remote_pending = _rvdeque(maxlen=32)
        self.remote_gap = False
        self.boot_screen_seen = False
        self.flash_command = None
        self.flash_wren = False
        self.flash_status = None
        self.flash_status_payload = None
        self.flash_readback = None
        # TI SLES206C Table 11: power-on register defaults used by the guest.
        for index, value in ((0x00, 0x02), (0x04, 0x80), (0x10, 0x5d),
                             (0x1a, 0xc2), (0x22, 0x08)):
            self.chips['TVP7002'].registers[(0, index)] = value
        # CAT6613 Programming Guide, no connected sink or stable HDMI video.
        for index, value in ((0x0e, 0x0c), (0x59, 0x00), (0x70, 0x00), (0x72, 0x00), (0xc1, 0x01)):
            self.chips['IT6613'].registers[(0, index)] = value
        self.pll_regs = [0] * 6
        self.pll_current = 0
        self.pll_busy_until = 0
        self.shadow_mask_ram = [0] * 256
        self.lumacode_ram = [0] * 256

    def _clock_lcd_spi(self, value, command):
        super()._clock_lcd_spi(value, command)
        if not self.boot_screen_seen and self.lcd.write_count >= 30:
            lines = self.lcd.lines()
            if self.boot_lcd is None:
                self.boot_screen_seen = (bool(re.fullmatch(r'OSSC fw\. 1\.22[A-Za-z0-9-]{0,8}', lines[0].strip()))
                                         and bool(lines[1].strip()))
            else:
                self.boot_screen_seen = lines == self.boot_lcd

    def clock_guest(self, instruction_count=1):
        self.timer.step(instruction_count * self.timer_scale)

    def press_remote(self, key):
        code = OSSC112_RC_CODES.get(key)
        if code is None or len(self.remote_pending) == self.remote_pending.maxlen:
            return False
        self.remote_pending.append(code)
        return True

    def tick(self):
        was_active = bool(self.remote_code)
        super().tick()
        if was_active and not self.remote_code:
            self.remote_gap = True
        elif self.remote_gap:
            self.remote_gap = False
        if not self.remote_code and not self.remote_gap and self.remote_pending:
            self.remote_code = self.remote_pending.popleft()
            self.remote_ticks = 1
            self._event('remote', 0x210d0, self.remote_code)

    def pll_csr(self, address, count, value):
        offset = address - 0x28000
        index, byte = divmod(offset, 4)
        busy = self.timer.ticks < self.pll_busy_until
        if self.pll_busy_until and not busy:
            self.pll_current = (self.pll_regs[0] >> 2) & 15
            self.pll_busy_until = 0
        if value is None:
            status = (self.pll_regs[0] & 0xfd) | (self.pll_current << 27) | (int(busy) << 31)
            return ((status if index == 0 else 0) >> (8 * byte)) & ((1 << (8 * count)) - 1)
        if index == 0 and byte == 0:
            self.pll_regs[0] = value & 255
            if value & 1:
                self.pll_busy_until = 0
            elif value & 2 and not busy:
                self.pll_busy_until = self.timer.ticks + 146
        elif index and not busy:
            self.pll_regs[index] = self._byte_merge(self.pll_regs[index], address, count, value)
        self._event('pll-register-model', address, value)
        return None

    def flash_csr(self, address, value):
        # Only the startup status-register write/protection sequence from
        # flash.c is modeled. Erase, program and clearing protection trap.
        if address == 0x20130 and value is None and self.flash_readback is not None:
            return self.flash_readback
        if address == 0x2011c and value in (0x06, 0x1001, 0x1805, 0x04):
            self.flash_command = value
        elif address == 0x20128 and value == 0x5c and self.flash_command == 0x1001:
            self.flash_status_payload = value
        elif address == 0x20120 and value == 1:
            if self.flash_command == 0x06:
                self.flash_wren = True
            elif self.flash_command == 0x1001 and self.flash_wren and self.flash_status_payload == 0x5c:
                self.flash_status = self.flash_status_payload
                self.flash_wren = False
            elif self.flash_command == 0x1805 and self.flash_status is not None:
                self.flash_readback = self.flash_status | (int(self.flash_wren) << 1)
            elif self.flash_command == 0x04:
                self.flash_wren = False
            else:
                raise RiscvFault('Unsupported OSSC 1.22 flash command execution')
        else:
            raise RiscvFault('Unsupported OSSC 1.22 flash CSR at 0x%08x' % address)
        self._event('gsfi-protection-csr', address, value)
        self.mmio_trace.append(dict(device='gsfi', address='0x%08x' % address, size=4,
                                    operation='write', value=value, fidelity='PROTECTION_LATCH_ONLY'))
        return None

    def access(self, address, count, *, write=None, fetch=False):
        if count not in (1, 2, 4) or address % count:
            raise RiscvFault('Invalid or unaligned OSSC 1.22 bus access')
        # Timer reads and snapshot writes dominate the translated CPU's MMIO.
        if not fetch and 0x20000 <= address < 0x20028:
            return self._timer_access(address, count, write)
        if FW122_FLASH_BASE <= address < FW122_FLASH_BASE + FW122_FLASH_SIZE:
            offset = address - FW122_FLASH_BASE
            if write is not None:
                raise RiscvFault('OSSC 1.22 XIP flash is read-only')
            if offset + count > len(self.flash):
                raise RiscvFault('Unmapped OSSC 1.22 flash read at 0x%08x' % address)
            if fetch and not FW122_APP_OFFSET <= offset <= FW122_APP_OFFSET + self.app_length - count:
                raise RiscvFault('Instruction outside the OSSC 1.22 XIP CPU image')
            return int.from_bytes(self.flash[offset:offset + count], 'little')
        if RV_RAM_BASE <= address < RV_RAM_BASE + RV_RAM_SIZE:
            if address + count > RV_RAM_BASE + FW122_RAM_SIZE:
                raise RiscvFault('Unmapped OSSC 1.22 RAM at 0x%08x' % address)
            return RiscvBus.access(self, address, count, write=write, fetch=fetch)
        if not fetch and count == 4 and 0x20100 <= address < 0x20138:
            return self.flash_csr(address, write)
        if not fetch and 0x28000 <= address and address + count <= 0x28018:
            return self.pll_csr(address, count, write)
        # The Avalon host can write these two video RAMs without CPU readback.
        if not fetch and 0x22400 <= address < 0x22c00:
            if write is None:
                return 0
            if count != 4:
                raise RiscvFault('Expected a word write to OSSC scanconverter RAM')
            index = (address >> 2) & 0xff
            if address < 0x22800:
                self.shadow_mask_ram[index] = write & 0x7ff
                self._event('shadow-mask', address, self.shadow_mask_ram[index])
            else:
                self.lumacode_ram[index] = rv_u32(write)
                self._event('lumacode', address, self.lumacode_ram[index])
            return None
        if not fetch and address == 0x243d4 and count == 4 and write is not None:
            self.osd_alert = rv_u32(write)
            return None
        if not fetch and address == 0x243d0 and count == 4 and write is not None:
            self.osd_vu = rv_u32(write)
            return None
        if not fetch and address + count <= self.REUSED_REGISTER_END.get(address, address):
            result = super().access(address, count, write=write)
            if write is None and 0x210d0 <= address < 0x210d4 and self.remote_code:
                result |= (1 << 24) >> (8 * (address - 0x210d0))
                result &= (1 << (8 * count)) - 1
            return result
        self.mmio_trace.append(dict(address='0x%08x' % address, size=count,
                                    operation='read' if write is None else 'write',
                                    value=write, fidelity='UNIMPLEMENTED_OSSC_122'))
        raise RiscvFault('Unmodeled OSSC 1.22 %s at 0x%08x' %
                         ('fetch' if fetch else 'MMIO read' if write is None else 'MMIO write', address))

    def summary(self):
        result = super().summary()
        result['flash'] = {'controller': 'intel_generic_serial_flash_interface_top',
                           'xip_base': '0x02000000', 'cpu_offset': '0x50000', 'read_only': True}
        del result['epcq']
        return result


class Ossc122CPU(RiscvPulpinoCPU):
    def __init__(self, flash, metadata, *, timer_scale=1):
        if type(timer_scale) is not int or not 1 <= timer_scale <= 64:
            raise RiscvFault('Invalid OSSC 1.22 virtual timer scale')
        boot_lcd = None if metadata.get('simulation_only') or metadata.get('custom_update') else FW122_STOCK_LCD
        super().__init__(Ossc122Bus(flash, timer_scale, app_length=metadata['app_bytes'], boot_lcd=boot_lcd))
        self.pc = FW122_RESET_VECTOR
        self.bus.firmware_suffix = metadata.get("suffix", "")
        self.image_info = metadata
        self.icache_enabled = False

    def is_breakpoint_address(self, address):
        app_start = FW122_FLASH_BASE + FW122_APP_OFFSET
        return type(address) is int and not address & 1 and (
            RV_RAM_BASE <= address < RV_RAM_BASE + FW122_RAM_SIZE or
            app_start <= address < app_start + self.bus.app_length
        )

    def _execute(self, word, pc):
        # Stock crt0.boot_E.S writes CPUCTRLSTS.icache_enable on Ibex.
        if word == 0x7c00d073:  # csrwi 0x7c0, 1
            self.icache_enabled = True
            return pc + 4
        return super()._execute(word, pc)

    def report(self, fault=None):
        result = super().report(fault)
        result.update(cpu='Ibex RV32EMC instruction model', firmware_profile='OSSC_FW_1_22_AUD',
                      source_commit=FW122_SOURCE_COMMIT, icache_enable_requested=self.icache_enabled,
                      model_ticks=self.bus.timer.ticks, timer_ticks_per_instruction=self.bus.timer_scale,
                      clock_model='VIRTUAL_AVALON_TIMER_NOT_CYCLE_ACCURATE',
                      firmware_1_22_booted=self.bus.boot_screen_seen,
                      lcd_from_firmware=bool(self.bus.lcd.write_count),
                      menu_active=bool(self.bus.osd_config & 4))
        return result


def load_ossc122_cpu(filename, *, timer_scale=1, allow_custom_update=False):
    path = Path(filename)
    with path.open('rb') as file:
        flash, metadata = inspect_ossc122_cpu_image(file.read(MAX_FW_BYTES + 1), allow_custom_update=allow_custom_update)
    return Ossc122CPU(flash, metadata, timer_scale=timer_scale)


class FirmwareCatalogParser(HTMLParser):
    """Read ONLY simple firmware basenames from the approved index."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.names = set()

    def handle_starttag(self, tag, attrs):
        if tag != 'a':
            return
        href = dict(attrs).get('href', '')
        if not isinstance(href, str):
            return
        basename = urllib.parse.unquote(href)
        if FIRMWARE_RE.fullmatch(basename):
            self.names.add(basename)


def parse_catalog(page):
    parser = FirmwareCatalogParser()
    parser.feed(page.decode('utf-8', 'replace') if isinstance(page, bytes) else page)
    return sorted(parser.names, key=lambda s: int(FIRMWARE_RE.fullmatch(s).group(1)), reverse=True)


def checked_download_url(filename):
    if not FIRMWARE_RE.fullmatch(filename):
        raise FirmwareError('Nom de firmware non autorisé pour ce serveur')
    if filename == FW122_FILENAME:
        return FW122_RELEASE_URL
    return OSSC_BASE_URL + filename


def _fetch_limited(url, limit=MAX_FW_BYTES):
    request = urllib.request.Request(url, headers={'User-Agent': 'NeoOSSC-bench/0.12 read-only'})
    with urllib.request.urlopen(request, timeout=15) as response:
        final = urllib.parse.urlsplit(response.geturl())
        if url == FW122_RELEASE_URL:
            accepted = (response.geturl() == FW122_RELEASE_URL or
                        final.hostname in ('release-assets.githubusercontent.com', 'objects.githubusercontent.com'))
        else:
            accepted = (final.hostname in ('www.infocult.com', 'infocult.com') and
                        final.path.startswith('/m/ossc/fw/v1-series/'))
        if final.scheme != 'https' or not accepted:
            raise FirmwareError('Redirection hors serveur OSSC autorisé')
        content = response.read(limit + 1)
        if len(content) > limit:
            raise FirmwareError('Téléchargement plus volumineux que la limite autorisée')
        return content


def fetch_firmware_catalog():
    legacy = parse_catalog(_fetch_limited(OSSC_BASE_URL, MAX_INDEX_BYTES))
    return [FW122_FILENAME, *(name for name in legacy if name != FW122_FILENAME)]


def firmware_directory():
    # The PROGRAM remains monofile; downloaded firmware data lives separately.
    parent = Path(__file__).resolve().parent
    if parent.exists() and parent.is_dir():
        return parent / 'NeoOSSC_firmwares'
    return Path.home() / 'NeoOSSC_firmwares'


def download_online_firmware(filename):
    url = checked_download_url(filename)
    data = _fetch_limited(url)
    if filename == FW122_FILENAME:
        _, metadata = inspect_ossc122_cpu_image(data)
    else:
        metadata = inspect_ossc_bin(data)
    expected_minor = int(FIRMWARE_RE.fullmatch(filename).group(1))
    if metadata['version'] != '1.%02d' % expected_minor or metadata['suffix'] != 'aud':
        raise FirmwareError('Firmware téléchargé ne correspond pas au nom demandé')
    # v1.12 is pinned to a known digest, so treat any mismatch as failure.
    if expected_minor == 12 and not metadata['sha256_known_112']:
        raise FirmwareError('Empreinte SHA256 de v1.12 différente de la référence validée')
    folder = firmware_directory()
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / filename
    # Atomic temp write in same directory. Do not leave invalid downloads.
    import tempfile
    import os
    fd, temporary = tempfile.mkstemp(dir=str(folder), prefix='.download-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, str(out))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return str(out), metadata


# The menu below is a host-side reconstruction for interactive testing;
# NOTHING here is asserted to originate from executing the actual OSSC CPU.
# Options and naming are derived from the upstream v1.12 menu model.
def E(label, key, *values):
    return ('enum', label, key, values)


def N(label, key, lo, hi, step=1):
    return ('number', label, key, (lo, hi, step))


def A(label, action):
    return ('action', label, action, ())


MENU_GROUPS = [
    ('Video in proc', [
        E('Video LPF', 'video_lpf', 'Auto', 'Off', '95MHz', '35MHz', '16MHz', '9MHz'),
        N('Reverse LPF', 'reverse_lpf', 0, 31),
        E('YPbPr ColSpa', 'ypbpr_cs', 'Rec. 601', 'Rec. 709', 'Auto'),
        N('R offset', 'r_off', 0, 255), N('G offset', 'g_off', 0, 255),
        N('B offset', 'b_off', 0, 255), N('R gain', 'r_gain', 0, 255),
        N('G gain', 'g_gain', 0, 255), N('B gain', 'b_gain', 0, 255),
        N('Clamp offset', 'clamp_offset', 28, 228),
        E('Lumacode', 'lumacode', 'Off', 'C64', 'Spectrum', 'Coleco/MSX', 'NES', 'GTIA', 'VCS')]),
    ('Sampling opt.', [
        E('480p sampler', 'sample480', 'Auto', 'DTV', 'VESA', 'PSP'),
        E('Allow 2x', 'upsample', 'Off', 'On'),
        N('Sampling phase', 'phase', 0, 31),
        N('H. samplerate', 'hsampler', 300, 2800)]),
    ('Sync opt.', [
        E('Analog sync LPF', 'sync_lpf', '2.5MHz', '10MHz', '33MHz', 'Off'),
        N('Hsync tolerance', 'linelen_tol', 0, 255),
        N('Vsync threshold', 'vsync_thold', 10, 200),
        N('H-PLL Pre-Coast', 'pre_coast', 0, 10),
        N('H-PLL Post-Coast', 'post_coast', 0, 10),
        E('ADC PLL BW', 'adc_pll_bw', 'High', 'Medium', 'Low', 'Ultra low'),
        E('FPGA PLL BW', 'fpga_pll_bw', 'High', 'Low')]),
    ('Output opt.', [
        E('240p/288p proc', 'pm_240p', 'Passthru', 'Line2x', 'Line3x', 'Line4x', 'Line5x', 'Line6x'),
        E('384p/400p proc', 'pm_384p', 'Passthru', 'Line2x', 'Line3x'),
        E('480i/576i proc', 'pm_480i', 'Passthru', 'Line2x bob', 'Line3x', 'Line4x bob'),
        E('Line2x mode', 'l2_mode', 'Generic 4:3', '512x240', '384x240', '320x240', '256x240'),
        E('Line3x mode', 'l3_mode', 'Generic 16:9', 'Generic 4:3', '512x240', '384x240', '320x240', '256x240'),
        E('TX mode', 'tx_mode', 'HDMI RGB', 'HDMI YCbCr444', 'DVI'),
        E('HDMI HDR flag', 'hdmi_hdr', 'Off', 'On'),
        E('HDMI VRR flag', 'hdmi_vrr', 'Off', 'On')]),
    ('Scanline opt.', [
        E('Scanlines', 'sl_mode', 'Off', 'Auto', 'On'),
        N('Sl. strength', 'sl_str', 0, 15),
        N('Sl. hybrid str.', 'sl_hybrid', 0, 28),
        E('Sl. method', 'sl_method', 'Multiplication', 'Subtraction'),
        E('Sl. type', 'sl_type', 'Horizontal', 'Vertical', 'H+V', 'Custom'),
        E('Sl. alternating', 'sl_altern', 'Off', 'On')]),
    ('Post-proc.', [
        E('Shadow mask', 'shmask', 'Off', 'A-Grille', 'TV', 'PVM'),
        N('Border brightn.', 'border_bright', 0, 15),
        E('Border color', 'border_color', 'Black', 'Blue', 'Green', 'Cyan', 'Red', 'Magenta', 'Yellow', 'White')]),
    ('Compatibility', [
        E('Full TX setup', 'full_tx', 'Off', 'On'),
        E('Allow HPLL2x', 'hpll2x', 'Off', 'On'),
        E('Full VSYNC bypass', 'full_vs_bypass', 'Off', 'On'),
        N('Default HDMI VIC', 'default_vic', 0, 31)]),
    ('Audio options', [
        E('Downsampling', 'aud_down', 'Off', '2x'),
        E('Swap left/right', 'aud_swap', 'Off', 'On'),
        E('Mono mode', 'mono', 'Off', 'On'),
        N('Pre-ADC gain', 'audio_gain', 0, 24)]),
    ('Settings opt.', [
        E('OSD', 'osd', 'Off', 'Full', 'Simple'),
        E('LCD BL timeout', 'lcd_timeout', 'Off', '3s', '10s', '30s'),
        E('Autodetect input', 'auto_input', 'Off', 'Current', 'All'),
        A('Reset settings', 'reset'),
        A('Firmware update', 'flash_blocked')]),
    ('Neo Geo LAB (virtuel)', [
        E('Mire RGBS', 'pattern', 'Bordures RGB', 'Checkerboard', 'Rampe', 'Sprites'),
        E('Mode entree', 'input', 'AV1 RGBS', 'AV3 RGBS', 'Signal absent'),
        N('Gamma visuel', 'gamma', 0, 3),
        N('Gain visuel', 'levels', 0, 3)])
]

DEFAULT_CONFIG = {
    'video_lpf': 0, 'ypbpr_cs': 2, 'r_off': 128, 'g_off': 128, 'b_off': 128,
    'r_gain': 26, 'g_gain': 26, 'b_gain': 26, 'clamp_offset': 128,
    'sync_lpf': 0, 'linelen_tol': 6, 'vsync_thold': 68, 'pre_coast': 1,
    'adc_pll_bw': 1, 'pm_240p': 1, 'pm_384p': 1, 'pm_480i': 1,
    'l3_mode': 1, 'sl_altern': 1, 'border_bright': 8,
    'audio_gain': 12, 'aud_down': 1, 'osd': 1,
    'pattern': 0, 'input': 0,
}


class HostMenu:
    def __init__(self):
        self.config = dict(DEFAULT_CONFIG)
        self.group = None
        self.cursor = 0
        self.root_cursor = 0

    def rows(self):
        return [(g[0], None) for g in MENU_GROUPS] if self.group is None else [
            (item[1], item) for item in MENU_GROUPS[self.group][1]]

    def selected(self):
        rows = self.rows()
        return rows[self.cursor % len(rows)]

    def move(self, by):
        rows = self.rows()
        self.cursor = (self.cursor + by) % len(rows)

    def value(self, item):
        typ, _, key, opts = item
        n = self.config.get(key, 0)
        return str(opts[n % len(opts)]) if typ == 'enum' else str(n) if typ == 'number' else 'ENTER'

    def current(self):
        if self.group is None:
            return 'OSSC MAIN MENU', MENU_GROUPS[self.cursor][0]
        label, item = self.selected()
        return MENU_GROUPS[self.group][0], label + ': ' + self.value(item)

    def enter(self):
        if self.group is None:
            self.root_cursor = self.cursor
            self.group = self.cursor
            self.cursor = 0
            return ('open', MENU_GROUPS[self.group][0])
        label, item = self.selected()
        if item[0] == 'action':
            return ('action', item[2])
        self.adjust(1)
        return ('value', label + ' = ' + self.value(item))

    def back(self):
        if self.group is not None:
            self.group = None
            self.cursor = self.root_cursor
            return True
        return False

    def adjust(self, by):
        if self.group is None:
            return False
        _, item = self.selected()
        kind, label, key, opts = item
        if kind == 'action':
            return False
        value = self.config.get(key, 0)
        if kind == 'enum':
            value = (value + by) % len(opts)
        else:
            lo, hi, step = opts
            value = min(hi, max(lo, value + step * by))
        self.config[key] = value
        return True

    def reset(self):
        self.config = dict(DEFAULT_CONFIG)
        self.group = None
        self.cursor = 0
        self.root_cursor = 0


def frame_ppm(frame_no, cfg, powered):
    """MODEL-ONLY RGBS Neo Geo sized TEST PATTERN, never real firmware video."""
    w, h = 320, 224
    if not powered or cfg.get('input') == 2:
        return b'P6\n320 224\n255\n' + bytes(w * h * 3)
    pattern = cfg.get('pattern', 0)
    scan = cfg.get('sl_mode', 0) > 0
    strength = cfg.get('sl_str', 0)
    mask = cfg.get('shmask', 0)
    gamma = cfg.get('gamma', 0)
    levels = cfg.get('levels', 0)
    bars = ((240, 240, 240), (240, 240, 20), (22, 230, 230), (20, 225, 45),
            (220, 20, 210), (240, 35, 40), (40, 65, 240), (4, 12, 20))
    data = bytearray(w * h * 3)
    mv = memoryview(data)
    pos = 0
    shift = frame_no // 3
    for y in range(h):
        for x in range(w):
            if pattern == 0:
                r, g, b = bars[x // 40]
                if 32 <= y < 192 and (x % 40 in (0, 1) or y in (32, 191)):
                    r, g, b = 255, 255, 255
                if 84 < y < 140 and 100 <= x < 222:
                    r, g, b = 22, 28, 56
                    if x in (101, 220) or y in (85, 139):
                        r, g, b = 80, 216, 214
                if 92 < y < 133 and 109 <= x < 210:
                    if (x//9 + y//9 + shift//6)%2:
                        r, g, b = 60, 150, 180
                    else:
                        r, g, b = 18, 70, 125
            elif pattern == 1:
                v = 235 if ((x + shift) // 8 + y // 8) & 1 else 12
                r = g = b = v
            elif pattern == 2:
                r, g, b = (x * 255 // 319, y * 255 // 223, (319 - x) * 255 // 319)
                if x % 32 == 0 or y % 28 == 0:
                    r = g = b = 240
            else:
                r, g, b = (10, 31, 66)
                if 20 < y < 196 and (x % 32 == 0 or y % 24 == 0):
                    r, g, b = (35, 85, 127)
                sx = 34 + (shift * 3) % 226
                if sx <= x < sx + 32 and 90 <= y < 122:
                    r, g, b = (235, 185, 45) if (x + y) % 8 < 4 else (241, 60, 116)
                if 180 <= x < 230 and 36 <= y < 84:
                    r, g, b = (67, 211, 183)
            if gamma:
                factor = (0, 10, 22, 38)[gamma]
                r += (255 - r) * factor // 255
                g += (255 - g) * factor // 255
                b += (255 - b) * factor // 255
            if levels:
                gain = 255 + 9 * levels
                r = min(255, r * gain // 255)
                g = min(255, g * gain // 255)
                b = min(255, b * gain // 255)
            if scan and y & 1:
                factor = 255 - (60 + min(15, strength) * 11)
                r, g, b = r * factor // 255, g * factor // 255, b * factor // 255
            if mask:
                channel = x % 3
                other = 182 if mask == 1 else 211 if mask == 2 else 148
                if channel != 0: r = r * other // 255
                if channel != 1: g = g * other // 255
                if channel != 2: b = b * other // 255
            mv[pos], mv[pos+1], mv[pos+2] = r, g, b
            pos += 3
    return b'P6\n320 224\n255\n' + data


class BenchUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('NeoOSSC — OSSC 1.8 / firmware 1.12 — RISC-V bus Avalon')
        self.geometry('1270x950')
        self.minsize(1080, 870)
        self.configure(bg=DARK)
        self.option_add('*Font', ('Segoe UI', 10))
        self.cpu = RiscvPulpinoCPU(Ossc112Bus())
        self.menu = HostMenu()
        self.powered = False
        self.cpu_active = False
        self.cpu_breakpoints = frozenset()
        self.firmware = None
        self.firmware_path = None
        self.firmware_kind = None
        self.epcq_jic_path = None
        self.epcq_jic_sha256 = None
        self._firmware_before_demo = None
        self.counter = 0
        self.tasks = queue.Queue()
        self._log_history = []
        self._last_image = None
        self._image_item = None
        self._log_first_error = False
        self._build_gui()
        self.bind_all('<KeyPress>', self._key, add='+')
        self.protocol('WM_DELETE_WINDOW', self.destroy)
        self.after(60, self._pump_async)
        self.after(160, self._tick)
        self._set_power_visual()
        self._update_menu()
        self._render_video()
        self.log('INFO', 'NeoOSSC monofichier démarré ; PCB cible : Bitfunx 1.8 ; CPU ciblé : PULPino RV32E+M')
        self.log('INFO', 'BOARD_PROFILE=%s FW_PROFILE=%s CPU=RV32EMC EVIDENCE=MODEL_ONLY ; cycles matériels inconnus' % (BOARD_PROFILE, FW_PROFILE))
        self.log('WARN', 'Image updater FPGA .bin : CPU NON EXÉCUTABLE directement ; accepter un ELF RISC-V lié au firmware')
        self.log('INFO', 'RISC-V Avalon : OSD 0x24000, SC 0x22000, PIO 0x210d0, timer 0x20000, I2C 0x21020/40, JTAG UART 0x20020')
        self.log('INFO', 'I2C0 registres uniquement : TVP7002=0x5c, THS7353=0x2c, PCM1862=0x4a, IT6613=0x4c ; LCD SPI ST7032 subset')
        self.log('INFO', 'Firmware local ou catalogue HTTPS ; .bin vérifié par CRC, jamais flashé')
        self.log('INFO', 'F5 : démo synthétique ; F6 : M9K v0.19 24 Kio ; mémoire manquante bloquante')

    def _label(self, parent, text, size=10, fg=BRIGHT, weight='normal', **kwargs):
        return tk.Label(parent, text=text, bg=parent['bg'], fg=fg,
                        font=('Segoe UI', size, weight), **kwargs)

    def _button(self, parent, title, callback, bg=PANEL_B, fg=BRIGHT):
        return tk.Button(parent, text=title, command=callback, bg=bg, fg=fg,
                         activebackground='#36566e', activeforeground='white',
                         relief='flat', bd=0, cursor='hand2',
                         font=('Segoe UI', 10, 'bold'), padx=15, pady=9)

    def _build_gui(self):
        header = tk.Frame(self, bg=DARK)
        header.pack(fill='x', padx=24, pady=(18, 9))
        title = tk.Frame(header, bg=DARK)
        title.pack(side='left')
        self._label(title, 'NeoOSSC', 23, BRIGHT, 'bold').pack(anchor='w')
        self._label(title, 'BANC VIRTUEL  •  PCB BITFUNX 1.8  /  FIRMWARE OSSC 1.xx', 9,
                    MUTED, 'bold').pack(anchor='w')
        pill = tk.Frame(header, bg='#3b2e28', padx=11, pady=7)
        pill.pack(side='right')
        tk.Label(pill, text='NON QUALIFIÉ MATÉRIEL', bg='#3b2e28', fg=ORANGE,
                 font=('Segoe UI', 9, 'bold')).pack()

        toolbar = tk.Frame(self, bg=PANEL, padx=14, pady=12)
        toolbar.pack(fill='x', padx=24, pady=6)
        self._button(toolbar, '📁  CHOISIR FIRMWARE', self.choose_local).pack(side='left', padx=(0, 10))
        self._button(toolbar, '☁  FIRMWARE EN LIGNE', self.choose_online).pack(side='left', padx=(0, 8))
        self._button(toolbar, 'JIC FLASH (LECTURE)', self.choose_epcq_jic).pack(side='left', padx=(0, 8))
        power = tk.Frame(toolbar, bg=PANEL)
        power.pack(side='left', padx=(0, 9))
        self.power_canvas = tk.Canvas(power, width=21, height=22, bg=PANEL,
                                      highlightthickness=0)
        self.power_canvas.pack(side='left', padx=(3, 4))
        self.power_led = self.power_canvas.create_oval(3, 3, 19, 19, fill=RED,
                                                       outline='#5b2631', width=2)
        self.power_button = self._button(power, 'POWER OFF', self.toggle_power,
                                         bg='#653342')
        self.power_button.pack(side='left')
        self.fw_label = self._label(toolbar, 'AUCUN FIRMWARE', 10, MUTED, 'bold',
                                    anchor='w', wraplength=320)
        self.fw_label.pack(side='right', padx=6)
        self._label(toolbar, 'FICHIER CHARGÉ', 8, MUTED).pack(side='right', padx=5)

        sub = tk.Frame(self, bg=DARK)
        sub.pack(fill='x', padx=26, pady=(6, 8))
        self._button(sub, 'M9K 1.12 • 24 Kio', self.choose_m9k_checkpoint, bg='#284159').pack(side='left', padx=(0, 12))
        self.state_label = self._label(sub, 'BANC ÉTEINT', 10, RED, 'bold')
        self.state_label.pack(side='left')
        self.cpu_label = self._label(sub, '  •  CPU RISC-V : NON DÉMARRÉ', 9, ORANGE)
        self.cpu_label.pack(side='left', padx=10)
        self.mode_label = self._label(sub, 'Aperçu = signal RGBS synthétique', 9, MUTED)
        self.mode_label.pack(side='right')

        diagnostics = tk.Frame(self, bg=DARK)
        diagnostics.pack(fill='x', padx=26, pady=(0, 7))
        self._button(diagnostics, 'PAUSE / REPRISE', self.toggle_cpu_pause, bg='#284159').pack(side='left', padx=(0, 8))
        self._button(diagnostics, 'PAS CPU', self.step_guest_cpu, bg='#284159').pack(side='left', padx=(0, 8))
        self._button(diagnostics, 'RESET CPU', self.reset_guest_cpu, bg='#284159').pack(side='left', padx=(0, 8))
        self._button(diagnostics, 'MRVE32 SOURCE', self.verify_mrve32, bg='#284159').pack(side='left', padx=(0, 8))
        self._button(diagnostics, 'EXPORT TRACE', self.export_cpu_trace, bg='#284159').pack(side='left', padx=(0, 8))
        self.debug_label = self._label(diagnostics, 'PC=0x00010000  •  0 instructions', 9, MUTED)
        self.debug_label.pack(side='right')
        self._button(diagnostics, 'BREAK PC', self.set_cpu_breakpoint, bg='#284159').pack(side='left', padx=(0, 5))
        self.breakpoint_var = tk.StringVar(value='')
        self.breakpoint_entry = tk.Entry(diagnostics, textvariable=self.breakpoint_var,
              width=12, bg='#0a1322', fg=BRIGHT, insertbackground=BRIGHT)
        self.breakpoint_entry.pack(side='left', padx=(0, 8))
        self.breakpoint_entry.bind('<Return>', lambda event: self.set_cpu_breakpoint())

        center = tk.Frame(self, bg=DARK)
        center.pack(fill='both', expand=True, padx=24, pady=(0, 8))
        left = tk.Frame(center, bg=PANEL, padx=15, pady=12)
        left.pack(side='left', fill='both', expand=True, padx=(0, 10))
        top = tk.Frame(left, bg=PANEL)
        top.pack(fill='x', pady=(0, 9))
        self._label(top, 'ÉCRAN NEO GEO RGBS', 12, BRIGHT, 'bold').pack(side='left')
        self._label(top, 'AES 320 × 224  •  4:3 640 × 480', 9, MUTED).pack(side='right')
        self.video = tk.Canvas(left, bg='black', width=640, height=480,
                               highlightthickness=1, highlightbackground='#40596e')
        self.video.pack(anchor='center', expand=True)
        self._image_item = self.video.create_image(0, 16, anchor='nw')
        self.video.create_rectangle(0, 0, 640, 16, fill='#0a101e', outline='')
        self.video.create_text(10, 8, text='NEO GEO AES RGBS  •  SOURCE DE TEST  •  OSD DU CPU INVITÉ',
                               anchor='w', fill='#d2f7ef', font=('Consolas', 8, 'bold'))
        self.video.create_rectangle(0, 464, 640, 480, fill='#091221', outline='')
        self.screen_caption = self.video.create_text(10, 472, text='POWER OFF',
                                                     fill=RED, anchor='w', font=('Consolas', 8))
        self._label(left, 'Entrée synthétique Neo Geo AES ; surimpression OSD officielle si CPU invité. Traitement FPGA/HDMI : non qualifié.',
                    9, ORANGE, justify='left', wraplength=640).pack(anchor='w', pady=(8, 1))
        self.timing_label=self._label(left, 'AES : 384 × 264 total / 320 × 224 actif  •  '
                                       '15.734 kHz / 59.60 Hz (profil)', 9, MUTED)
        self.timing_label.pack(anchor='w')

        side = tk.Frame(center, bg=PANEL, padx=14, pady=12, width=355)
        side.pack(side='right', fill='y')
        side.pack_propagate(False)
        self._label(side, 'OSD DU CPU INVITÉ / LCD HÔTE', 12, BRIGHT, 'bold').pack(anchor='w', pady=(0, 8))
        lcd = tk.Frame(side, bg='#0a2627', bd=2, relief='sunken', padx=10, pady=10)
        lcd.pack(fill='x')
        self.lcd_a = tk.Label(lcd, text='', font=('Consolas', 13, 'bold'), bg='#0a2627',
                               fg='#77efbd', anchor='w', width=24)
        self.lcd_a.pack(anchor='w')
        self.lcd_b = tk.Label(lcd, text='', font=('Consolas', 13, 'bold'), bg='#0a2627',
                               fg='#77efbd', anchor='w', width=24)
        self.lcd_b.pack(anchor='w')
        self._label(side, 'MENUS : CPU INVITÉ OU MODÈLE', 11, BRIGHT, 'bold').pack(anchor='w', pady=(20, 8))
        self.menu_list = tk.Listbox(side, height=12, bg='#111d2d', fg=BRIGHT,
                                    selectbackground='#226759', selectforeground='#ffffff',
                                    highlightthickness=0, bd=0, relief='flat',
                                    font=('Consolas', 10), activestyle='none',
                                    exportselection=False)
        self.menu_list.pack(fill='both', expand=True)
        self.menu_list.bind('<Double-Button-1>', self._menu_doubleclick)
        self.menu_list.bind('<<ListboxSelect>>', self._menu_click)
        self._label(side, '↑ ↓ naviguer   •   Entrée ouvrir / valider', 9, MUTED).pack(anchor='w', pady=(10, 2))
        self._label(side, '← → modifier   •   Échap retour   •   P mire   •   F5 démo   •   F6 M9K', 9, MUTED).pack(anchor='w')

        log_area = tk.Frame(self, bg=PANEL, padx=15, pady=10, height=160)
        log_area.pack(fill='x', padx=24, pady=(2, 14))
        log_area.pack_propagate(False)
        log_head = tk.Frame(log_area, bg=PANEL)
        log_head.pack(fill='x', pady=(0, 6))
        self._label(log_head, 'JOURNAL D’ANALYSE', 11, BRIGHT, 'bold').pack(side='left')
        self._button(log_head, 'Exporter le log', self.export_log, bg='#284159').pack(side='right')
        logframe = tk.Frame(log_area, bg=PANEL)
        logframe.pack(fill='both', expand=True)
        self.log_widget = tk.Text(logframe, bg='#0a1322', fg='#cde1ef',
                                  insertbackground=BRIGHT, relief='flat', bd=0,
                                  font=('Consolas', 9), height=9, wrap='word', state='disabled')
        logscroll = tk.Scrollbar(logframe, command=self.log_widget.yview)
        logscroll.pack(side='right', fill='y')
        self.log_widget.pack(side='left', fill='both', expand=True)
        self.log_widget.configure(yscrollcommand=logscroll.set)
        self.log_widget.tag_configure('INFO', foreground='#a9c7df')
        self.log_widget.tag_configure('WARN', foreground=ORANGE)
        self.log_widget.tag_configure('ERROR', foreground=RED)
        self.log_widget.tag_configure('OK', foreground=TEAL)
        footer = tk.Frame(self, bg=DARK)
        footer.pack(fill='x', padx=26, pady=(0, 10))
        self._label(footer, '1.22-AUD  •  M : MENU  •  FLÈCHES / ENTRÉE / ÉCHAP',
                    9, ORANGE, 'bold').pack(side='left')
        self._label(footer, APP_VERSION, 8, MUTED).pack(side='right')

    def log(self, level, message):
        stamp = datetime.now().strftime('%H:%M:%S')
        s = f'[{stamp}] [{level}] {message}\n'
        self._log_history.append(s)
        if len(self._log_history) > 4000:
            self._log_history = self._log_history[-3000:]
        self.log_widget.configure(state='normal')
        self.log_widget.insert('end', s, level)
        linecount = int(self.log_widget.index('end-1c').split('.')[0])
        if linecount > 550:
            self.log_widget.delete('1.0', '75.0')
        self.log_widget.see('end')
        self.log_widget.configure(state='disabled')

    def report_callback_exception(self, exctype, value, traceback):
        self.log('ERROR', f'Exception GUI : {exctype.__name__}: {value}')

    def _set_power_visual(self):
        color = TEAL if self.powered else RED
        self.power_canvas.itemconfigure(self.power_led, fill=color,
                                        outline='#13594c' if self.powered else '#5b2631')
        self.power_button.configure(text='POWER ON' if self.powered else 'POWER OFF',
                                    bg='#186152' if self.powered else '#653342')
        self.state_label.configure(text='BANC SOUS TENSION' if self.powered else 'BANC ÉTEINT',
                                   fg=color)
        if not self.powered:
            cpu_state = 'HORS TENSION'
        elif self.cpu.halt_reason:
            cpu_state = 'BLOQUÉ PC=0x%08x' % self.cpu.pc
        elif self.cpu_active and self.firmware_kind == 'demo':
            cpu_state = 'DÉMO SYNTHÉTIQUE'
        elif self.cpu_active and self.firmware_kind == 'm9k_partial':
            cpu_state = 'M9K 24 Kio PARTIEL EN COURS'
        elif self.cpu_active and self.firmware_kind == 'stock122':
            cpu_state = '1.22 ACTIF' if self.cpu.bus.boot_screen_seen else '1.22 EN DÉMARRAGE'
        elif self.cpu_active:
            cpu_state = 'ELF/HEX LAB EN COURS'
        elif self.firmware_kind in GUEST_FIRMWARE_KINDS:
            cpu_state = 'EN PAUSE'
        else:
            cpu_state = 'NON DÉMARRÉ / NON AUTHENTIFIÉ'
        self.cpu_label.configure(text='• CPU RISC-V : ' + cpu_state)
        self._refresh_guest_status()

    def _refresh_guest_status(self):
        if hasattr(self, 'debug_label'):
            msg = 'PC=0x%08x  •  %d instructions  •  %s' % (
                self.cpu.pc, self.cpu.steps,
                'ARRÊT : ' + self.cpu.halt_reason[:65] if self.cpu.halt_reason else
                'EN COURS' if self.cpu_active else 'EN PAUSE')
            self.debug_label.configure(text=msg, fg=RED if self.cpu.halt_reason else MUTED)

    def toggle_guest_demo(self):
        if self.firmware_kind == 'demo':
            self.powered=False
            self.cpu_active=False
            previous=self._firmware_before_demo
            self._firmware_before_demo=None
            if previous is None:
                self.firmware=None; self.firmware_kind=None; self.firmware_path=None
                self.fw_label.configure(text='AUCUN FIRMWARE',fg=MUTED)
            else:
                self.firmware,self.firmware_kind,self.firmware_path=previous
                self.fw_label.configure(text='FIRMWARE PRÉCÉDENT', fg=ORANGE)
            self.cpu=RiscvPulpinoCPU(Ossc112Bus())
            self.log('INFO','F5 : fin de la démonstration CPU ; firmware précédent restauré')
        else:
            if self._firmware_before_demo is None:
                self._firmware_before_demo=(self.firmware,self.firmware_kind,self.firmware_path) if self.firmware is not None else None
            self.powered=False
            self.cpu_active=False
            self.firmware={'synthetic':True, 'label':'OSD demonstration, not OSSC 1.12'}
            self.firmware_kind='demo'
            self.firmware_path=None
            self.fw_label.configure(text='DÉMO RISC-V (SYNTHÉTIQUE)',fg=ORANGE)
            self.log('WARN','Démo CPU synthétique : exécution MMIO réelle dans le banc, PAS firmware OSSC officiel')
            self.toggle_power()
            return
        self._set_power_visual()
        self._update_menu()
        self._render_video()

    def choose_m9k_checkpoint(self):
        """Load only known 24 KiB from repo, not the whole OSSC updater."""
        try:
            cpu = load_m9k_v19_partial(Path(__file__).resolve().parent.parent)
        except (OSError, ValueError, RiscvFault) as exc:
            self.log('ERROR', 'Checkpoint M9K refusé : ' + str(exc))
            return False
        self.cpu = cpu
        self.firmware = cpu.image_info
        self.firmware_kind = 'm9k_partial'
        self.firmware_path = None
        self.epcq_jic_path = None
        self.epcq_jic_sha256 = None
        self._firmware_before_demo = None
        self.powered = False
        self.cpu_active = False
        self.fw_label.configure(text='M9K 1.12 • 24 Kio PARTIEL', fg=ORANGE)
        self.log('OK', 'M9K : 3 blocs 8 Kio et SHA256 validés ; reset 0x10080')
        self.log('WARN', 'CPU NON COMPLET : 0x12000..0x15FFF absent ; démarrage authentique non acquis')
        self.log('INFO', 'POWER ON pour rejouer le code invité ; arrêt attendu PC 0x14966')
        self._set_power_visual()
        self._update_menu()
        self._render_video()
        return True

    def set_cpu_breakpoint(self):
        """Set an exact pre-instruction PC; blank clears it."""
        raw = self.breakpoint_var.get().strip()
        if not raw:
            self.cpu_breakpoints = frozenset()
            self.log('INFO', 'Point arrêt CPU supprimé')
            return True
        try:
            if len(raw) > 12 or not raw.lower().startswith('0x'):
                raise ValueError('use hex address, e.g. 0x14966')
            address = int(raw, 16)
            if not self.cpu.is_breakpoint_address(address):
                raise ValueError('PC non aligné ou hors mémoire exécutable du profil chargé')
        except ValueError as exc:
            self.log('ERROR', 'Point arrêt refusé : ' + str(exc))
            return False
        self.cpu_breakpoints = frozenset((address,))
        self.log('INFO', 'Point arrêt AVANT instruction PC=0x%08x' % address)
        return True

    def toggle_cpu_pause(self):
        if not self.powered or self.firmware_kind not in GUEST_FIRMWARE_KINDS:
            self.log('WARN', 'PAUSE : aucun CPU invité actif')
            return
        if self.cpu.halt_reason:
            self.log('WARN', 'CPU bloqué : RESET nécessaire avant reprise')
            return
        self.cpu_active = not self.cpu_active
        self.log('INFO', 'CPU ' + ('REPRISE' if self.cpu_active else 'PAUSE') +
                 ' pc=0x%08x' % self.cpu.pc)
        self._set_power_visual()

    def step_guest_cpu(self):
        if not self.powered or self.firmware_kind not in GUEST_FIRMWARE_KINDS:
            self.log('WARN', 'PAS : charger et allumer un CPU invité')
            return
        self.cpu_active = False
        if self.cpu.halt_reason:
            self.log('ERROR', 'PAS impossible : CPU bloqué : ' + self.cpu.halt_reason)
        else:
            try:
                self.cpu.step()
                self.log('INFO', 'PAS invité : PC=0x%08x instructions=%d' % (self.cpu.pc, self.cpu.steps))
            except RiscvFault as exc:
                self.log('ERROR', 'PAS bloqué à PC=0x%08x : %s' % (self.cpu.pc, exc))
        self._set_power_visual()
        self._update_menu()
        self._render_video()

    def reset_guest_cpu(self):
        if self.firmware_kind not in GUEST_FIRMWARE_KINDS:
            self.log('WARN', 'RESET : aucun CPU ELF/HEX/M9K sélectionné')
            return
        if self.powered:
            self.toggle_power()
        self.toggle_power()  # reloads immutable source and rechecks mounted JIC
        if self.powered:
            self.cpu_active = False  # reset gives deterministic paused PC
            self.log('INFO', 'RESET CPU terminé, en pause PC=0x%08x' % self.cpu.pc)
            self._set_power_visual()
            self._update_menu()
            self._render_video()

    def export_cpu_trace(self):
        if self.firmware_kind not in GUEST_FIRMWARE_KINDS:
            self.log('WARN', 'TRACE : aucune image CPU invitée')
            return
        filename = filedialog.asksaveasfilename(parent=self, title='Exporter trace CPU NeoOSSC',
                      defaultextension='.json', filetypes=[('Trace JSON', '*.json')])
        if not filename:
            return
        try:
            report = self.cpu.full_debug_report()
            report['bench_version'] = APP_VERSION
            report['current_mode'] = self.firmware_kind
            Path(filename).write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
            self.log('OK', 'Trace CPU enregistrée : ' + filename)
        except (OSError, ValueError) as exc:
            self.log('ERROR', 'Export CPU refusé : ' + str(exc))

    def verify_mrve32(self):
        if self.firmware_kind != 'm9k_partial':
            self.log('WARN', 'MRVE32 : sélectionner le checkpoint M9K 1.12 partiel (F6)')
            return
        try:
            import mrve32 as _ignored
            kind='mrve32'
        except ImportError:
            if not messagebox.askyesno('Moteur RISC-V externe',
                   'Installer mrve32==0.1.1 (Apache-2.0) depuis PyPI ?\n'
                   'Ce moteur Rust est une vérification indépendante, pas un boot certifié.'):
                return
            kind='mrve32_install'
        self.log('INFO', 'Comparaison CPU original vs mrve32 en tâche isolée; firmware partiel')
        root=Path(__file__).resolve().parent.parent
        self._async(kind, lambda: _neoossc_mrve32_compare(root,install=kind=='mrve32_install'))

    def choose_local(self):
        filename = filedialog.askopenfilename(parent=self, title='Choisir un firmware OSSC ou une image CPU de laboratoire',
                                              filetypes=[('Firmware OSSC', '*.bin'),
                                                         ('Configuration JTAG JIC (inspection)', '*.jic'),
                                                         ('RISC-V ELF32 (laboratoire)', '*.elf'),
                                                         ('Mémoire CPU HEX + manifeste .hex.json', '*.hex'),
                                                         ('Tous les fichiers', '*.*')])
        if filename:
            self._load_firmware(filename)

    def choose_epcq_jic(self):
        """Attach JIC flash to loaded ELF/HEX CPU; does not import CPU RAM."""
        if self.firmware_kind not in ('elf', 'cpuhex', 'm9k_partial'):
            self.log('WARN', 'Charger un ELF/HEX CPU de laboratoire avant de monter le flash JIC')
            return
        filename = filedialog.askopenfilename(parent=self,
            title='Monter flash JIC en lecture seule (OSSC 1.12)',
            filetypes=[('Configuration JIC', '*.jic'), ('Tous les fichiers', '*.*')])
        if not filename:
            return
        try:
            p = Path(filename)
            if p.stat().st_size > MAX_FW_BYTES:
                raise RiscvFault('JIC dépasse la limite 8 Mio')
            image = p.read_bytes()
            info = self.cpu.bus.epcq.mount_verified_jic(image)
            self.epcq_jic_path = str(p.resolve())
            self.epcq_jic_sha256 = _rvhashlib.sha256(image).hexdigest()
            self.log('INFO', 'EPCQ image JIC montée en lecture seule ; SHA256='+info['sha256'])
            self.log('WARN', 'EPCS16 JIC != preuve de puce EPCQ16; CPU/FPGA/HDMI non qualifiés')
        except (RiscvFault, OSError, KeyError) as exc:
            self.log('ERROR', 'Montage JIC refusé : '+str(exc))

    def _load_firmware(self, filename, metadata=None):
        try:
            self._firmware_before_demo=None
            candidate = Path(filename)
            if candidate.stat().st_size > MAX_FW_BYTES:
                raise FirmwareError('Fichier supérieur à la limite 8 Mio')
            payload = candidate.read_bytes()
            digest = hashlib.sha256(payload).hexdigest()
            if metadata and digest != metadata['sha256']:
                raise FirmwareError('Le fichier a changé entre téléchargement et chargement')
            if payload[:6] == b'OSSC\x01\x16' or digest == FW122_JIC_SHA256:
                flash, info = inspect_ossc122_cpu_image(payload)
                self.cpu = Ossc122CPU(flash, info, timer_scale=FW122_GUI_TIMER_SCALE)
                self.firmware_kind = 'stock122'
                self.firmware = info
                self.firmware_path = str(candidate)
                self.cpu_active = False
                self.fw_label.configure(text='OSSC CLASSIC 1.22-AUD • IBEX', fg=TEAL)
                self.log('OK', '1.22-aud vérifié. Programme RV32E extrait, reset 0x%08x.' % self.cpu.pc)
                self.log('INFO', 'Power On démarre le CPU invité. M ouvre son menu.')
            elif payload[:4] == b'JIC\0':
                _,info=inspect_ossc_jic(payload)
                self.firmware_kind='jic'
                self.firmware=info
                self.firmware_path=str(candidate)
                self.cpu=RiscvPulpinoCPU(Ossc112Bus())
                self.cpu_active=False
                self.fw_label.configure(text='JIC • '+info['device']+' / '+info['flash_device'],fg=ORANGE)
                self.log('INFO','JIC CRC conforme ; flash offset=0x%x, %d octets'%(info['flash_file_offset'],info['flash_size']))
                self.log('WARN','Configuration FPGA inspectée ; mémoire CPU non extraite, firmware NON démarré')
            elif payload[:4] == b'OSSC':
                info = inspect_ossc_bin(payload)
                self.firmware_kind = 'bin'
                self.cpu = RiscvPulpinoCPU(Ossc112Bus())
                self.cpu_active = False
                self.firmware = info
                self.firmware_path = str(candidate)
                self.fw_label.configure(text='OSSC ' + info['version'] + '-' + info['suffix'], fg=TEAL)
                self.log('OK', f'Firmware OSSC {info["version"]}-{info["suffix"]} : CRC en-tête + payload conformes')
                self.log('INFO', 'SHA256 ' + info['sha256'])
                self.log('INFO', f'Image FPGA {info["payload_size"]} octets ; source = {candidate}')
                if info['sha256_known_112']:
                    self.log('OK', 'SHA256 correspond à l’image OSSC 1.12-aud référencée')
                else:
                    self.log('WARN', 'Intégrité vérifiée ; authenticité externe non démontrée pour cette image')
                self.log('WARN', 'Image .bin : processeur RISC-V NON exécuté (bitstream FPGA ≠ ELF CPU)')
                if info['version'] != '1.12':
                    self.log('WARN', 'Menus du banc modélisés d’après v1.12 : options possiblement différentes pour ' + info['version'])
            elif candidate.suffix.lower() == '.hex':
                cpu = RiscvPulpinoCPU(Ossc112Bus())
                info = cpu.load_cpu_word_hex_file(candidate)
                self.cpu = cpu
                self.firmware_kind = 'cpuhex'
                self.firmware = info
                self.cpu_active = False
                self.firmware_path = str(candidate)
                self.fw_label.configure(text='CPU HEX LAB • '+info['provenance_level'],fg=ORANGE)
                self.log('INFO', 'CPU HEX validé ; reset=0x10080 ; SHA256 mémoire='+info['memory_sha256'])
                self.log('WARN', 'Provenance déclarée '+info['provenance_level']+' ; authenticité officielle NON vérifiée')
            elif payload[:4] == b'\x7fELF':
                self.cpu = RiscvPulpinoCPU(Ossc112Bus())
                info = self.cpu.load_elf32(payload)
                self.firmware_kind = 'elf'
                self.firmware = info
                self.cpu_active = False
                self.firmware_path = str(candidate)
                self.fw_label.configure(text='ELF32 LAB • RV32E', fg=ORANGE)
                self.log('OK', f'ELF32 chargé, entrée : 0x{info["entry"]:08x} ; {info["segments"]} segments')
                self.log('WARN', 'ELF indépendant : aucune preuve de correspondance au firmware OSSC 1.12')
            else:
                raise FirmwareError('Format inconnu : .bin OSSC, JIC, ELF32 ou mémoire .hex avec .hex.json attendu')
            self.epcq_jic_path = None
            self.epcq_jic_sha256 = None
            self.cpu_breakpoints = frozenset()
            if self.powered:
                self.powered = False
                self.log('INFO', 'Alimentation du banc coupée après changement de firmware')
            self._set_power_visual()
            self._render_video()
            return True
        except (OSError, ValueError, RiscvFault) as exc:
            self.log('ERROR', 'Firmware non chargé : ' + str(exc))
            return False

    def choose_online(self):
        if getattr(self, '_online_dialog', None) and self._online_dialog.winfo_exists():
            self._online_dialog.lift()
            return
        dialog = tk.Toplevel(self)
        self._online_dialog = dialog
        dialog.title('Catalogue officiel OSSC Classic v1-series')
        dialog.geometry('480x495')
        dialog.minsize(425, 390)
        dialog.configure(bg=DARK)
        dialog.transient(self)
        self._label(dialog, 'FIRMWARES OSSC EN LIGNE', 15, BRIGHT, 'bold').pack(anchor='w', padx=19, pady=(18, 2))
        self._label(dialog, 'GitHub officiel pour 1.22-aud, Infocult pour les versions précédentes.', 9,
                    MUTED).pack(anchor='w', padx=19, pady=(0, 10))
        lb = tk.Listbox(dialog, bg=PANEL, fg=BRIGHT, selectbackground='#226759',
                         relief='flat', bd=0, font=('Consolas', 11), height=13,
                         exportselection=False)
        lb.pack(fill='both', expand=True, padx=19)
        lb.insert('end', FW122_FILENAME, 'ossc_1.12-aud.bin')
        lb.selection_set(0)
        status = tk.StringVar(value='1.22-aud est sélectionné.')
        tk.Label(dialog, textvariable=status, bg=DARK, fg=MUTED, wraplength=440,
                 justify='left').pack(anchor='w', padx=19, pady=9)
        actions = tk.Frame(dialog, bg=DARK)
        actions.pack(fill='x', padx=19, pady=(0, 18))
        def refresh():
            status.set('Consultation HTTPS en cours…')
            self._async('catalog', fetch_firmware_catalog)
        def download():
            chosen = lb.curselection()
            if not chosen:
                status.set('Sélectionner un firmware')
                return
            name = lb.get(chosen[0])
            if not FIRMWARE_RE.fullmatch(name):
                status.set('Nom non autorisé')
                return
            status.set('Téléchargement + CRC en cours…')
            self.log('INFO', f'Téléchargement manuel demandé : {name}')
            self._async('download', lambda: download_online_firmware(name))
        self._button(actions, 'Actualiser la liste', refresh).pack(side='left', padx=(0, 8))
        self._button(actions, 'Télécharger et charger', download, bg='#186152').pack(side='left')
        self._online_lb = lb
        self._online_status = status
        refresh()

    def _async(self, kind, callback):
        def worker():
            try:
                self.tasks.put((kind, 'ok', callback()))
            except Exception as exc:
                self.tasks.put((kind, 'error', str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def _pump_async(self):
        try:
            while True:
                kind, status, result = self.tasks.get_nowait()
                dialog = getattr(self, '_online_dialog', None)
                alive = dialog is not None and dialog.winfo_exists()
                if status != 'ok':
                    self.log('ERROR', f'{"Moteur externe" if kind.startswith("mrve32") else "Réseau"} {kind} : {result}')
                    if alive:
                        self._online_status.set('Erreur réseau : ' + str(result))
                elif kind in ('mrve32','mrve32_install'):
                    self._mrve32_last_result=result
                    safe=bool(result.get('same_checkpoint')) and result.get('retired')==1958
                    self.log('OK' if safe else 'WARN',
                        'MRVE32: %s, %d instructions, PC=%s, référence=%s/%s' %
                        (result['status'],result['retired'],result['pc'],
                         result['reference_retired'],result['reference_pc']))
                    if not safe:
                        self.log('WARN','DIVERGENCE OU MODÈLE NON VALIDÉ : '+str(result.get('reason')))
                    self.log('WARN','Rappel: mrve32 est RV32IMAC, vrai OSSC RV32EMC ; ADC/FPGA/HDMI absents')
                elif kind == 'catalog':
                    if alive:
                        lb = self._online_lb
                        lb.delete(0, 'end')
                        names = result or [FW122_FILENAME, 'ossc_1.12-aud.bin']
                        for name in names:
                            lb.insert('end', name)
                        lb.selection_set(0)
                        self._online_status.set(f'{len(names)} firmware(s) proposés. Choisir puis télécharger.')
                    self.log('INFO', f'Catalogue OSSC consulté : {len(result)} fichiers .bin -aud')
                elif kind == 'download':
                    filepath, metadata = result
                    self.log('OK', f'Téléchargement terminé : {filepath}')
                    loaded = self._load_firmware(filepath, metadata)
                    if alive:
                        self._online_status.set('Chargé : ' + Path(filepath).name if loaded else 'Chargement refusé')
        except queue.Empty:
            pass
        self.after(75, self._pump_async)

    def toggle_power(self):
        if self.powered:
            self.powered = False
            self.cpu_active = False
            self.log('INFO', 'POWER OFF — arrêt des tâches CPU et de la prévisualisation')
        else:
            if self.firmware is None:
                self.log('ERROR', 'POWER ON refusé : sélectionner un firmware ou M9K 1.12 partiel')
                return
            self.powered = True
            self.menu = HostMenu()
            if self.firmware_kind == 'demo':
                self.cpu = RiscvPulpinoCPU(Ossc112Bus())
                self.cpu.load_synthetic(make_guest_osd_demo())
                self.cpu.bus.inject_synthetic_aes()
                self.cpu_active = True
                self.log('OK', 'POWER ON : démonstration synthétique RV32E → OSD')
            elif self.firmware_kind in ('bin', 'jic'):
                self.cpu_active = False
                self.log('WARN', 'POWER ON : seul le conteneur FPGA est inspecté, aucun CPU 1.12 complet')
                self.log('ERROR', 'Boot stock 1.12 bloqué : RAM M9K complète pas encore reconstruite')
            else:
                try:
                    if self.firmware_kind == 'm9k_partial':
                        self.cpu = load_m9k_v19_partial(Path(__file__).resolve().parent.parent)
                    elif self.firmware_kind == 'stock122':
                        self.cpu = load_ossc122_cpu(self.firmware_path, timer_scale=FW122_GUI_TIMER_SCALE)
                    else:
                        self.cpu = RiscvPulpinoCPU(Ossc112Bus())
                        if self.firmware_kind == 'cpuhex':
                            self.cpu.load_cpu_word_hex_file(self.firmware_path)
                        elif self.firmware_kind == 'elf':
                            self.cpu.load_elf32(self.firmware_path)
                        else:
                            raise RiscvFault('Unsupported guest image mode')
                    if self.epcq_jic_path:
                        remount_epcq_checked(self.cpu, self.epcq_jic_path, self.epcq_jic_sha256)
                        self.log('INFO', 'JIC revalidé et flash XIP remonté en lecture seule')
                except (OSError, ValueError, RiscvFault) as exc:
                    self.powered = False
                    self.cpu_active = False
                    self.log('ERROR', 'POWER ON refusé : ' + str(exc))
                    self._set_power_visual()
                    return
                self.cpu_active = not bool(self.cpu.halt_reason)
                label = {'m9k_partial':'M9K 24 Kio', 'stock122':'Ibex OSSC 1.22'}.get(self.firmware_kind, 'LAB')
                self.log('INFO', 'POWER ON : CPU '+label+
                         ' pc=0x%08x' % self.cpu.pc)
                if self.firmware_kind == 'm9k_partial':
                    self.log('WARN', 'M9K partiel : arrêt sécurisé prévu à une instruction inconnue')
            self.counter = 0
        self._set_power_visual()
        self._update_menu()
        self._render_video()

    def _update_menu(self):
        self.menu_list.delete(0, 'end')
        guest=self.powered and self.firmware_kind in GUEST_FIRMWARE_KINDS and isinstance(self.cpu.bus,Ossc112Bus)
        if guest:
            bus=self.cpu.bus
            for row in range(30):
                mask = 1 << row
                if (bus.osd_lmask | bus.osd_rmask) & mask:
                    start = 32 * row
                    left = bytes(bus.osd_chars[start:start+16]).decode('cp437').rstrip('\0 ') if bus.osd_lmask & mask else ''
                    right = bytes(bus.osd_chars[start+16:start+32]).decode('cp437').rstrip('\0 ') if bus.osd_rmask & mask else ''
                    self.menu_list.insert('end', f'{left:<16}  {right}')
            if not self.menu_list.size():
                self.menu_list.insert('end','(OSD non activé par le CPU)')
            if bus.lcd.write_count:
                lcd_top, lcd_bottom = bus.lcd.lines()
                self.lcd_a.configure(text=lcd_top,fg='#77efbd')
                self.lcd_b.configure(text=lcd_bottom,fg='#77efbd')
            else:
                self.lcd_a.configure(text='LCD invité vide',fg=ORANGE)
                self.lcd_b.configure(text='Aucune écriture',fg=ORANGE)
        else:
            if self.menu.group is None:
                for label,_ in self.menu.rows():
                    self.menu_list.insert('end','▸ '+label)
            else:
                for label,item in self.menu.rows():
                    self.menu_list.insert('end',f'{label:<17} {self.menu.value(item)}')
            if self.menu_list.size():
                cur=min(self.menu.cursor,self.menu_list.size()-1)
                self.menu_list.selection_set(cur)
                self.menu_list.activate(cur)
                self.menu_list.see(cur)
            if self.powered:
                a,b=self.menu.current()
                self.lcd_a.configure(text=a[:22],fg='#77efbd')
                self.lcd_b.configure(text=b[:22],fg='#77efbd')
            else:
                self.lcd_a.configure(text='NeoOSSC  - POWER OFF',fg='#77efbd')
                self.lcd_b.configure(text='OSSC: no CPU boot',fg='#77efbd')

    def _menu_click(self, event):
        sel = self.menu_list.curselection()
        if sel and not (self.powered and self.firmware_kind in GUEST_FIRMWARE_KINDS):
            self.menu.cursor = sel[0]
            self._update_lcd_only()

    def _update_lcd_only(self):
        if self.powered:
            a, b = self.menu.current()
            self.lcd_a.configure(text=a[:22])
            self.lcd_b.configure(text=b[:22])

    def _menu_doubleclick(self, event):
        if self.powered and self.firmware_kind in GUEST_FIRMWARE_KINDS:
            if self.cpu_active and self.cpu.bus.press_remote('Return'):
                self.log('INFO', 'Entrée envoyée à PIO_1 du CPU invité')
        elif self.powered:
            self._perform_enter()

    def _perform_enter(self):
        action, name = self.menu.enter()
        if action == 'action':
            if name == 'reset':
                self.menu.reset()
                self.log('INFO', 'Menu : paramètres du modèle restaurés')
            elif name == 'flash_blocked':
                self.log('WARN', 'FLASH INTERDIT : banc en lecture seule, aucun périphérique physique connecté')
        else:
            self.log('INFO', f'Menu modèle : {name}')
        self._update_menu()
        self._render_video()

    def _key(self, event):
        if event.widget.winfo_toplevel() is not self:
            return
        if isinstance(event.widget, (tk.Entry, tk.Text)):
            return  # typing a breakpoint must not send remote/OSSC controls
        key = event.keysym
        if key == 'F5':
            self.toggle_guest_demo()
            return 'break'
        if key == 'F6':
            self.choose_m9k_checkpoint()
            return 'break'
        if key not in ('Up', 'Down', 'Left', 'Right', 'Return', 'KP_Enter', 'Escape', 'm', 'M', 'p', 'P'):
            return
        if not self.powered:
            return
        if key in ('p','P'):
            if self.firmware_kind == 'stock122':
                return 'break'
            self.menu.config['pattern']=(self.menu.config.get('pattern',0)+1)%4
            self.log('INFO','Source Neo Geo synthétique : '+('RGB','Damier','Rampe','Sprites')[self.menu.config['pattern']])
            self._render_video()
            return 'break'
        if self.firmware_kind in GUEST_FIRMWARE_KINDS and self.cpu_active:
            if self.cpu.bus.press_remote(key):
                self.log('INFO', 'Télécommande OSSC CPU via PIO_1 : ' + key)
            else:
                self.log('WARN', 'Touche non raccordée au firmware invité : ' + key)
            return 'break'
        if self.firmware_kind in GUEST_FIRMWARE_KINDS:
            self.log('WARN', 'CPU arrêté : navigation du firmware désactivée')
            return 'break'
        if key == 'Up':
            self.menu.move(-1)
        elif key == 'Down':
            self.menu.move(1)
        elif key in ('Left', 'Right'):
            by = 1 if key == 'Right' else -1
            if self.menu.adjust(by):
                label, item = self.menu.selected()
                self.log('INFO', f'Config hôte : {label} = {self.menu.value(item)}')
                self._render_video()
        elif key in ('Return', 'KP_Enter'):
            self._perform_enter()
        elif key == 'Escape':
            if self.menu.back():
                self.log('INFO', 'Retour menu principal')
        elif key.lower() == 'p':
            self.menu.config['pattern'] = (self.menu.config.get('pattern', 0) + 1) % 4
            self.log('INFO', 'Mire Neo Geo modèle : ' + ('RGB','Checkerboard','Rampe','Sprites')[self.menu.config['pattern']])
            self._render_video()
        self._update_menu()
        return 'break'

    def _render_video(self):
        try:
            display_cfg=self.menu.config
            guest=self.powered and self.firmware_kind in GUEST_FIRMWARE_KINDS and isinstance(self.cpu.bus,Ossc112Bus)
            guest_sc=False
            stock122 = guest and self.firmware_kind == 'stock122'
            if guest and not stock122:
                display_cfg,guest_sc=guest_visual_settings(display_cfg,self.cpu.bus)
            ppm = frame_ppm(self.counter, display_cfg, self.powered and not stock122)
            guest_osd = bool(guest and
                             isinstance(self.cpu.bus, Ossc112Bus) and self.cpu.bus.has_guest_osd())
            if guest_osd:
                ppm = composite_guest_osd(ppm, self.cpu.bus)
            image = tk.PhotoImage(data=ppm, format='PPM')
            self._last_image = image.zoom(2, 2)
            self.video.itemconfigure(self._image_item, image=self._last_image)
            if not self.powered:
                label, color = 'POWER OFF  •  AUCUN SIGNAL', RED
            elif stock122:
                label, color = ('OSSC 1.22  •  OSD DU FIRMWARE' if guest_osd else
                                'OSSC 1.22  •  EN ATTENTE DE L’OSD', TEAL)
            else:
                text=('OSD GUEST / CPU RV32E • SC APPROX' if guest_osd and guest_sc else
                      'OSD GUEST / CPU RV32E' if guest_osd else
                      'MODÈLE VIDÉO / PAS DE BOOT FPGA')
                label, color = (f'IMG {self.counter:05d}  •  AES 15.734kHz/59.60Hz  •  '+text, TEAL)
            self.video.itemconfigure(self.screen_caption, text=label, fill=color)
        except tk.TclError as exc:
            self.log('ERROR', 'PhotoImage/Tk vidéo : ' + str(exc))

    def _tick(self):
        stock122 = self.firmware_kind == 'stock122'
        if self.powered:
            self.counter += 1
            if self.cpu_active:
                result = self.cpu.run_until(18000 if stock122 else 80, self.cpu_breakpoints)
                if isinstance(self.cpu.bus, Ossc112Bus):
                    self.cpu.bus.tick()
                    if not stock122 and self.counter % 12 == 0 and self.cpu.bus.guest_events:
                        last = self.cpu.bus.guest_events[-1]
                        self.log('INFO', 'MMIO CPU : %s @0x%08x =0x%08x ; OSD=%d SC=%d' %
                                 (last[0],last[1],rv_u32(last[2]),
                                  self.cpu.bus.osd_writes,self.cpu.bus.scan_writes))
                if result['status'] == 'BREAKPOINT':
                    self.cpu_active = False
                    self.log('INFO', 'BREAK PC=0x%08x : CPU en pause AVANT instruction ; PAS CPU pour avancer' % self.cpu.pc)
                    self._set_power_visual()
                elif result['status'] == 'BLOCKED':
                    self.cpu_active = False
                    self.log('ERROR', 'CPU expérimental arrêté : ' + str(result['blocked_reason']))
                    for item in result['mmio_trace'][-3:]:
                        self.log('WARN', 'MMIO non implémenté : ' + json.dumps(item, ensure_ascii=False))
                    self._set_power_visual()
                elif not stock122 and self.counter % 15 == 0:
                    self.log('INFO', f'CPU LAB : {self.cpu.steps} instructions, pc=0x{self.cpu.pc:08x}')
                elif stock122 and result['firmware_1_22_booted'] and 'DÉMARRAGE' in self.cpu_label.cget('text'):
                    self.log('OK', 'Le firmware 1.22 a écrit son écran de démarrage sur le LCD.')
                    self._set_power_visual()
            if self.counter % (4 if stock122 else 2) == 0:
                if self.firmware_kind in GUEST_FIRMWARE_KINDS and isinstance(self.cpu.bus,Ossc112Bus) and self.cpu.bus.osd_writes:
                    self._update_menu()
                self._render_video()
        self._refresh_guest_status()
        self.after(55 if stock122 and self.cpu_active else 160, self._tick)

    def export_log(self):
        filename = filedialog.asksaveasfilename(parent=self, title='Exporter journal NeoOSSC',
                                                defaultextension='.log',
                                                filetypes=[('Log texte','*.log'), ('Tous', '*.*')])
        if not filename:
            return
        try:
            Path(filename).write_text(''.join(self._log_history), encoding='utf-8')
            self.log('OK', f'Log exporté : {filename}')
        except OSError as exc:
            self.log('ERROR', 'Export journal : ' + str(exc))


def offline_selftest():
    checks = []
    def test(name, fn):
        try:
            fn()
            checks.append((name, 'PASS'))
        except Exception as exc:
            checks.append((name, 'FAIL ' + repr(exc)))

    def make_updater(payload=b'hello firmware demo', minor=12):
        hdr = bytearray(512)
        hdr[:4] = b'OSSC'; hdr[4] = 1; hdr[5] = minor
        hdr[6:9] = b'aud'
        struct.pack_into('>III', hdr, 14, 26, len(payload), zlib.crc32(payload) & 0xffffffff)
        struct.pack_into('>I', hdr, 508, zlib.crc32(hdr[:26]) & 0xffffffff)
        return bytes(hdr) + payload

    def valid_updater():
        info = inspect_ossc_bin(make_updater())
        assert info['integrity'] == 'PASS' and info['version'] == '1.12'
        assert not info['sha256_known_112'] and not info['firmware_booted']
    test('OSSC updater format CRC', valid_updater)

    def corrupt_payload():
        f = bytearray(make_updater()); f[-1] ^= 1
        try: inspect_ossc_bin(f)
        except FirmwareError as exc: assert 'payload' in str(exc)
        else: raise AssertionError('CRC did not detect corruption')
    test('OSSC payload tamper rejection', corrupt_payload)

    def corrupt_header():
        f = bytearray(make_updater()); f[5] ^= 1
        try: inspect_ossc_bin(f)
        except FirmwareError as exc: assert 'en-tête' in str(exc)
        else: raise AssertionError('Header CRC did not detect corruption')
    test('OSSC header tamper rejection', corrupt_header)

    def invalid_length():
        try: inspect_ossc_bin(make_updater()[:-1])
        except FirmwareError: pass
        else: raise AssertionError('Length mismatch not detected')
    test('OSSC length rejection', invalid_length)

    def index_parser():
        html = '<a href="ossc_1.11-aud.bin">1.11</a><a href="ossc_1.12-aud.bin">1.12</a>'
        html += '<a href="ossc_1.12-aud.jic">NO</a><a href="https://attacker/o.bin">NO</a>'
        assert parse_catalog(html) == ['ossc_1.12-aud.bin', 'ossc_1.11-aud.bin']
    test('Secure online catalog', index_parser)

    def strict_url():
        try: checked_download_url('../ossc_1.12-aud.bin')
        except FirmwareError: pass
        else: raise AssertionError('Traversal URL accepted')
    test('Remote filename path traversal rejected', strict_url)

    def menu_navigation():
        m = HostMenu(); assert m.current()[0] == 'OSSC MAIN MENU'
        action, name = m.enter(); assert action == 'open'
        m.move(1); m.adjust(1); assert m.config['reverse_lpf'] == 1
        assert m.back() and m.group is None
        m.reset(); assert m.config == DEFAULT_CONFIG
    test('Keyboard menu controller', menu_navigation)

    def video_shape():
        p = frame_ppm(0, {}, True)
        assert p.startswith(b'P6\n320 224\n255\n')
        assert len(p) == len(b'P6\n320 224\n255\n') + 320*224*3
        assert frame_ppm(0, {}, False).endswith(bytes(320*224*3))
    test('Neo Geo 320x224 PPM framebuffer', video_shape)

    def core_calculation():
        cpu = RiscvPulpinoCPU()
        cpu.load_synthetic(struct.pack('<II', 0x00700093, 0x00508113))
        report = cpu.run(2)
        assert report['status'] == 'MODEL_ONLY' and cpu.x[2] == 12
    test('RV32E arithmetic smoke', core_calculation)

    def core_illegal_reg():
        cpu = RiscvPulpinoCPU()
        cpu.load_synthetic(struct.pack('<I', 0x00100813))
        report = cpu.run(1)
        assert report['status'] == 'BLOCKED' and 'x16' in report['blocked_reason']
    test('RV32E x16 forbidden', core_illegal_reg)

    def core_mmio():
        bus = RiscvBus()
        try: bus.write(0x22000,4,0)
        except RiscvFault: pass
        else: raise AssertionError('Fake MMIO ack')
        assert bus.mmio_trace[-1]['fidelity'] == 'UNIMPLEMENTED'
    test('FPGA MMIO blocked without hardware model', core_mmio)

    def no_extra_packages():
        assert 'tkinter' in globals() or tk is not None
    test('Standard library only', no_extra_packages)

    def guest_osd_registers():
        b=Ossc112Bus()
        b.write(0x24000,1,ord('A'))
        b.write(0x24001,1,ord('B'))
        b.write(0x243c0,4,5)  # enable, menu active
        b.write(0x243c4,4,1)  # left section row 0
        assert b.osd_chars[:2] == b'AB' and b.has_guest_osd()
        assert b.read(0x243c0,4)==5 and b.read(0x24000,4)==0
        rendered = composite_guest_osd(frame_ppm(0,{},True),b)
        assert len(rendered)==len(frame_ppm(0,{},True))
        assert rendered != frame_ppm(0,{},True)
    test('CPU OSD Avalon and ROM-font composition',guest_osd_registers)

    def guest_scanconverter_regs():
        b=Ossc112Bus()
        b.write(0x2200c,4,0xaabbccdd)
        b.write(0x2200d,1,0x12)
        assert b.scan_regs[3]==0xaabb12dd
        assert b.read(0x2200c,4)==0  # RTL write-only data readback zero
        assert b.scan_writes==2
    test('CPU scanconverter Avalon byte enable',guest_scanconverter_regs)

    def guest_remote_pio():
        b=Ossc112Bus()
        assert b.read(0x210d0,4) == 0x30000
        assert b.press_remote('Up')
        assert b.read(0x210d0,4) == 0x33e2d
        for _ in range(4): b.tick()
        assert b.read(0x210d0,4)==0x30000
    test('Keyboard remote code exposed to PIO guest',guest_remote_pio)

    def guest_i2c_prescaler_register_model():
        b=Ossc112Bus()
        b.write(0x21040,4,0x31)
        assert b.read(0x21040,4)==0x31
        # Register is modeled but not the attached ADC chip.
        assert not b.i2c_video.transactions
        b.write(0x21048,4,0x80)
        b.write(0x2104c,4,0xd6)
        b.write(0x21050,4,0x90)
        assert b.read(0x21050,4)&0x80  # definite NACK
    test('OpenCores I2C prescaler modeled, slave stays NACK',guest_i2c_prescaler_register_model)

    def guest_riscv_cpu_to_osd():
        # LUI x3,0x24; ADDI x1,x0,65; SB x1,0(x3)
        words=[(0x24<<12)|(3<<7)|0x37,(65<<20)|(1<<7)|0x13,
               (1<<20)|(3<<15)|0x23]
        c=RiscvPulpinoCPU(Ossc112Bus())
        c.load_synthetic(b''.join(struct.pack('<I',v) for v in words))
        assert c.run(3)['status']=='MODEL_ONLY'
        assert c.bus.osd_chars[0] == 65 and c.bus.osd_writes == 1
    test('RISC-V CPU writes OSD over real MMIO bus',guest_riscv_cpu_to_osd)

    def guest_riscv_cpu_read_pio():
        # LUI x3,0x21; ADDI x3,x3,0xd0; LW x4,0(x3)
        words=[(0x21<<12)|(3<<7)|0x37,(0xd0<<20)|(3<<15)|(3<<7)|0x13,
               (3<<15)|(2<<12)|(4<<7)|0x03]
        c=RiscvPulpinoCPU(Ossc112Bus())
        c.load_synthetic(b''.join(struct.pack('<I',v) for v in words))
        c.bus.press_remote('Return')
        assert c.run(3)['status']=='MODEL_ONLY'
        assert c.reg(4) == (0x30000|OSSC112_RC_CODES['Return'])
    test('RISC-V CPU reads keyboard from PIO MMIO',guest_riscv_cpu_read_pio)

    def neo_geo_aes_timing():
        assert NEOGEO_TOTAL_DOTS == 384 and NEOGEO_TOTAL_LINES == 264
        assert 15734 < NEOGEO_AES_HSYNC_HZ < 15735
        assert 59.59 < NEOGEO_AES_VSYNC_HZ < 59.61
    test('Neo Geo AES timing 384x264 / 59.60 Hz',neo_geo_aes_timing)

    def guest_demo_program():
        code=make_guest_osd_demo()
        cpu=RiscvPulpinoCPU(Ossc112Bus())
        cpu.load_synthetic(code)
        outcome=cpu.run(1800)
        assert outcome['status']=='MODEL_ONLY',outcome['blocked_reason']
        assert cpu.bus.osd_chars[1:5]==b'OSSC'
        assert cpu.bus.osd_lmask & 0x3ff == 0x3ff
        assert cpu.bus.has_guest_osd()
        assert cpu.bus.osd_chars[64]==ord('>')
        assert cpu.bus.osd_chars[96]==ord(' ')
        assert cpu.bus.osd_colors==1
        assert cpu.bus.osd_writes>40
    test('RV32E binary really draws ten OSD rows',guest_demo_program)

    def guest_demo_remote_navigation():
        cpu=RiscvPulpinoCPU(Ossc112Bus())
        cpu.load_synthetic(make_guest_osd_demo())
        cpu.run(1800)
        cpu.bus.press_remote('Down')
        assert cpu.run(500)['status']=='MODEL_ONLY'
        assert cpu.bus.osd_chars[64]==ord(' ')
        assert cpu.bus.osd_chars[96]==ord('>')
        assert cpu.run(100)['status']=='MODEL_ONLY'
        # The PIO key hold has not expired, so menu stays on row 3.
        assert cpu.bus.osd_chars[96]==ord('>')
        for _ in range(4): cpu.bus.tick()
        cpu.run(500)
        cpu.bus.press_remote('Up')
        cpu.run(500)
        assert cpu.bus.osd_chars[64]==ord('>')
    test('Keyboard Up Down changes guest OSD via CPU',guest_demo_remote_navigation)

    def guest_demo_scanlines():
        cpu=RiscvPulpinoCPU(Ossc112Bus())
        cpu.load_synthetic(make_guest_osd_demo())
        cpu.run(1800)
        cpu.bus.press_remote('Right')
        cpu.run(500)
        assert cpu.bus.scan_regs[12]==0x88888
        cfg,trigger=guest_visual_settings({},cpu.bus)
        assert trigger and cfg['sl_mode']==2 and cfg['sl_str']==8
        assert cpu.run(100)['status']=='MODEL_ONLY'
        for _ in range(4):cpu.bus.tick()
        cpu.run(500)
        cpu.bus.press_remote('Left')
        cpu.run(500)
        assert cpu.bus.scan_regs[12]==0
        cfg,trigger=guest_visual_settings({},cpu.bus)
        assert trigger and cfg['sl_mode']==0
    test('Guest toggles SC scanline register and preview',guest_demo_scanlines)

    def demo_video_composite():
        cpu=RiscvPulpinoCPU(Ossc112Bus())
        cpu.load_synthetic(make_guest_osd_demo())
        cpu.run(1800)
        raw=frame_ppm(0,{},True)
        out=composite_guest_osd(raw,cpu.bus)
        assert len(out)==len(raw) and out!=raw
        assert OSSC_CHAR_ROM[ord('A')*8:ord('A')*8+8]!=bytes(8)
    test('Authentic OSSC 8x8 ROM composited on RGBS',demo_video_composite)

    def clang_elf_overlapping_ptload():
        # Original ELF contains overlapping R and R-X PT_LOAD segments,
        # which the loader must map in order, with the executable segment last.
        b=zlib.decompress(_ossc_base64.b64decode('eNrtmL1y00AQx/ccIzIMhUKaNDCaQTMxBdLZ8pdSkRmgUkNJFXSWHAskW6M7O4GGIo+QJ4AnYIYCSl6GB2BID3vSCSnEDTX3k3f37vYv+fZUad8/C54TQqCmAz+hmhEYohd7ALsYh2CBAT0cG3hBmRuWGgLfcCytq6x5GintCv2VyoGp8maTt9FLu9XK26Y0Uhqoew2Vf/FdRLAFQ8UdgNw2m/Wesut702g0Go1Go9FoNBqN5v9h8oHAPiFPLjufYH+HwucL1rm84PDlHoGHH4vOCjXHh+iKhM82QO7L7/Ri4w3iQU5PMuneZdk67ecUgmT5Ji6OrCB4avUnDnWo1VsIkfMj1z1NxGLNnNkqc/lZMhdpuDx103STPc6L1et4JhxUWH3q+z4bR9QbzmOvP5170Wg8m3osith4NBmMfC+cMkYf3aiDtLyMXYA/vQPZ1bh9Tf3j152W3sS419KbqAdHxOcCHMY5OGXtTihEkbC1iHEF68jiJeb520yEDOOCi6IaVRHsc7Aj+TvhIiwEFDFfp+Jf3g1RZtQzs+qT1HRVlLXtVn0P1TNpcm3dXdUbqdelrnfjDAEeqDFV8wB16ZZ9HZYn2/AVda/UfupekGzDuGpvNQd42Mdb/tf/S/cSdQdbdL8B3TVlbw=='))
        c=RiscvPulpinoCPU(Ossc112Bus())
        info=c.load_elf32(b)
        assert info['rv32e_elf_flag'] and info['abi_flags']=='0x8'
        report=c.run(200)
        assert report['status']=='MODEL_ONLY',report['blocked_reason']
        assert c.bus.read(0x11024,4)==40
    test('Clang RV32EM ELF32 PT_LOAD overlap and MUL/STORE',clang_elf_overlapping_ptload)
    def timer_regs_start_timeout():
        b=Ossc112Bus()
        b.write(0x20008,4,7)  # PERIODL
        b.write(0x2000c,4,0)  # PERIODH
        b.write(0x20004,4,4)  # START, one-shot
        assert b.read(0x20000,4)==2
        b.clock_guest(7)
        assert b.read(0x20000,4)==2
        b.clock_guest(1)
        assert b.read(0x20000,4)==1
        b.write(0x20000,4,0)
        assert b.read(0x20000,4)==0
    test('Altera Avalon TIMER start / timeout / acknowledge',timer_regs_start_timeout)

    def timer_continuous_snapshot():
        b=Ossc112Bus(); b.write(0x20008,4,3); b.write(0x2000c,4,0)
        b.write(0x20004,4,6)  # CONT + START
        b.clock_guest(6)
        assert b.timer.running and b.timer.timeout and b.timer.counter==2
        b.write(0x20010,4,0)
        assert b.read(0x20010,4)==2
        assert b.read(0x20014,4)==0
    test('Altera TIMER continuous count and snapshot',timer_continuous_snapshot)

    def i2c_nack_and_trace():
        b=Ossc112Bus()
        b.write(0x21048,4,0x80)  # I2C video CTR enabled
        b.write(0x2104c,4,0xd6)  # deliberately ABSENT address 0x6b
        b.write(0x21050,4,0x90)  # STA+WR
        status=b.read(0x21050,4)
        assert status&0x80 and not (status&2),status
        assert b.i2c_video.transactions[-1]==('NACK_UNMODELLED_SLAVE',0x6b,0)
        b.write(0x21050,4,0x41) # STOP+IACK
        assert b.read(0x21050,4)&1==0
    test('OpenCores I2C absent address NACK, never fake ACK',i2c_nack_and_trace)

    def jtag_uart_writes():
        b=Ossc112Bus()
        b.write(0x20020,4,ord('H'))
        b.write(0x20020,4,ord('i'))
        assert b.summary()['jtag_uart_tx']=='Hi'
        assert b.read(0x20024,4) >> 16 == 64
        assert b.read(0x20020,4)==0
    test('Avalon JTAG UART TX and empty RX',jtag_uart_writes)

    def aes_frontend_synthetic_only():
        b=Ossc112Bus()
        assert b.read(0x22000,4)==0  # never assume lock on default
        b.inject_synthetic_aes()
        assert (b.read(0x22000,4)&0x7ff)==264
        assert b.read(0x22000,4)&0x1000
        assert b.read(0x22004,4)&0xfffff == round(27000000/NEOGEO_AES_VSYNC_HZ)
        report=b.summary()['signal_path']
        assert report['synthetic_sync'] and not report['fpga_rtl_cycle_accurate']
        assert report['adc_analog_model']=='NOT_IMPLEMENTED'
    test('Neo Geo AES synthetic FE_STATUS MMIO provenance',aes_frontend_synthetic_only)

    def unimplemented_pll_fail_closed():
        b=Ossc112Bus()
        try: b.write(0x28000,4,123)
        except RiscvFault as e: assert 'not implemented' in str(e)
        else: raise AssertionError('Unexpected fake PLL ACK')
        assert not b.summary()['qualified']
    test('FPGA PLL remains fail-closed and NOT QUALIFIED',unimplemented_pll_fail_closed)

    def _i2c_setup_bus():
        b=Ossc112Bus(); b.write(0x21048,4,0x80)
        return b

    def _i2c_address(b,address,read=False):
        b.write(0x2104c,4,(address<<1)|int(bool(read)))
        b.write(0x21050,4,0x90)
        return b.read(0x21050,4)

    def _i2c_write(b,data,stop=False):
        b.write(0x2104c,4,data)
        b.write(0x21050,4,0x50 if stop else 0x10)
        return b.read(0x21050,4)

    def _i2c_read(b,stop=True):
        b.write(0x21050,4,0x68 if stop else 0x20)
        return b.read(0x2104c,4)

    def ths7353_register_handshake():
        b=_i2c_setup_bus()
        assert not (_i2c_address(b,0x2c)&0x80)
        _i2c_write(b,1);_i2c_write(b,0x18,True)
        assert not (_i2c_address(b,0x2c)&0x80)
        _i2c_write(b,1,True)
        assert not (_i2c_address(b,0x2c,True)&0x80)
        assert _i2c_read(b)==0x18
        assert b.chips['THS7353'].writes==1
        assert b.read(0x21050,4)&0x40==0 # STOP clears BUSY
    test('THS7353 I2C ACK, pointer/write/read, STOP',ths7353_register_handshake)

    def it6613_vendor_banked_registers():
        b=_i2c_setup_bus()
        for reg,expect in ((1,0xca),(2,0x13)):
            _i2c_address(b,0x4c);_i2c_write(b,reg,True)
            _i2c_address(b,0x4c,True)
            assert _i2c_read(b)==expect
        _i2c_address(b,0x4c);_i2c_write(b,0x0f);_i2c_write(b,1,True)
        _i2c_address(b,0x4c);_i2c_write(b,0x61);_i2c_write(b,0x22,True)
        assert b.chips['IT6613'].bank==1
        _i2c_address(b,0x4c);_i2c_write(b,0x0f);_i2c_write(b,0,True)
        assert b.chips['IT6613'].bank==0
        _i2c_address(b,0x4c);_i2c_write(b,0x61,True)
        _i2c_address(b,0x4c,True)
        try: _i2c_read(b)
        except RiscvFault as exc: assert 'RESET UNKNOWN' in str(exc)
        else: raise AssertionError('Invented IT6613 bank-zero default')
    test('IT6613 documented ID / bank isolation / unknown defaults rejected',it6613_vendor_banked_registers)

    def pcm1862_id_and_dsp_busy():
        b=_i2c_setup_bus()
        _i2c_address(b,0x4a);_i2c_write(b,0x05,True)
        _i2c_address(b,0x4a,True)
        assert _i2c_read(b)==0x86
        _i2c_address(b,0x4a);_i2c_write(b,0);_i2c_write(b,1,True)
        _i2c_address(b,0x4a);_i2c_write(b,1);_i2c_write(b,1,True)
        _i2c_address(b,0x4a);_i2c_write(b,1,True)
        _i2c_address(b,0x4a,True)
        assert (_i2c_read(b) & 0x05)==0
        assert b.chips['PCM1862'].bank==1
    test('PCM1862 driver ID / page selection / DSP software handshake',pcm1862_id_and_dsp_busy)

    def tvp7002_register_shadow_fail_closed():
        b=_i2c_setup_bus()
        assert not (_i2c_address(b,0x5c)&0x80)
        _i2c_write(b,0x3d);_i2c_write(b,0x07,True)
        _i2c_address(b,0x5c);_i2c_write(b,0x3d,True)
        _i2c_address(b,0x5c,True)
        assert _i2c_read(b)==7
        _i2c_address(b,0x5c);_i2c_write(b,0,True)
        _i2c_address(b,0x5c,True)
        try: _i2c_read(b)
        except RiscvFault as exc: assert 'RESET UNKNOWN' in str(exc)
        else: raise AssertionError('TVP7002 revision ID invented')
    test('TVP7002 Avalon I2C write/read + chip-revision not invented',tvp7002_register_shadow_fail_closed)

    def lcd_spi_command_data_ddram():
        b=_i2c_setup_bus()
        def byte(value):
            b.write(0x2104c,4,value)
            b.write(0x21050,4,0x1c)  # WR NACK SPI master, official SPI_write()
        b.write(0x210e0,4,0) # LCD_CS_N low, RS low
        byte(0x01) # clear
        b.write(0x210e0,4,0x20) # RS high, LCD selected
        byte(ord('H'));byte(ord('i'))
        b.write(0x210e0,4,0) # RS command
        byte(0xc0) # DDRAM second line
        b.write(0x210e0,4,0x20)
        byte(ord('O'));byte(ord('K'))
        assert b.lcd.lines()[0].startswith('Hi')
        assert b.lcd.lines()[1].startswith('OK')
        assert b.lcd.command_count==2 and b.lcd.write_count==4
        b.write(0x210e0,4,0x40) # LCD deselected
        byte(ord('!'))
        assert b.lcd.write_count==4
    test('ST7032-like LCD PIO CS/RS + SPI guest DDRAM two rows',lcd_spi_command_data_ddram)

    def rv32e_instructions_drive_ths7353():
        # A genuine RV32E opcode stream writes through Avalon -> OpenCores
        # START/WR/STOP -> THS7353 register shadow (no Python-side injection).
        def addi(rd,rs,imm):
            return ((imm&0xfff)<<20)|(rs<<15)|(rd<<7)|0x13
        def sw(src,base,offset):
            return (((offset>>5)&0x7f)<<25)|(src<<20)|(base<<15)|(2<<12)|((offset&31)<<7)|0x23
        instructions=[0x000210b7,addi(1,1,0x40)]  # x1 = I2C0 0x21040
        for txr,cr in ((0x80,8),(0x58,12),(0x90,16),
                       (1,12),(0x10,16),(0x18,12),(0x50,16)):
            instructions += [addi(2,0,txr), sw(2,1,cr)]
        cpu=RiscvPulpinoCPU(Ossc112Bus())
        cpu.load_synthetic(_rvstruct.pack('<%dI'%len(instructions),*instructions))
        result=cpu.run(len(instructions))
        assert result['status']=='MODEL_ONLY',result
        chip=cpu.bus.chips['THS7353']
        assert chip.registers[(0,1)]==0x18,chip.registers
        assert chip.writes==1
        assert cpu.bus.i2c_video.transactions[-1]==('REG_WRITE',0x2c,0x18)
    test('RV32E opcodes -> Avalon MMIO -> I2C -> THS7353',rv32e_instructions_drive_ths7353)

    def unknown_chip_status_not_qualified():
        b=Ossc112Bus()
        s=b.summary()
        assert not s['qualified'] and not s['hdmi_emulated'] and not s['input_adc_emulated']
        assert s['i2c']['chip_register_models']['IT6613']['fidelity'].endswith('NOT_ANALOG_OR_PHY')
        assert s['lcd']['character_writes']==0
        assert b.i2c_video.devices[0x5c].name=='TVP7002'
        assert b.i2c_video.devices[0x2c].name=='THS7353'
    test('Chip models are register shadows, NOT 100%-qualified hardware',unknown_chip_status_not_qualified)

    def expect_fault(fn, text):
        try:
            fn()
        except RiscvFault as exc:
            assert text in str(exc), str(exc)
        else:
            raise AssertionError('Expected blocking fault: '+text)

    def spi_read_does_not_write_lcd():
        b=_i2c_setup_bus()
        b.write(0x210e0,4,0x20)
        b.write(0x2104c,4,ord('X'))
        before=(b.lcd.lines(),b.lcd.write_count,list(b.i2c_video.transactions))
        expect_fault(lambda:b.write(0x21050,4,0x2c),'SPI receive not modeled')
        assert (b.lcd.lines(),b.lcd.write_count,list(b.i2c_video.transactions))==before
    test('SPI RX blocked without stale TXR LCD side effect',spi_read_does_not_write_lcd)

    def spi_sd_absent_is_blocking():
        b=Ossc112Bus()
        b.write(0x21028,4,0x80)
        expect_fault(lambda:b.write(0x21030,4,0x1c),'SPI slave not modeled')
        assert not b.i2c_sd.spi_bytes and not b.i2c_sd.transactions
    test('Unmodeled SD SPI write blocks rather than completing',spi_sd_absent_is_blocking)

    def i2c_direction_is_enforced():
        b=_i2c_setup_bus()
        _i2c_address(b,0x2c)
        _i2c_write(b,1);_i2c_write(b,0x18,True)
        _i2c_address(b,0x2c)
        _i2c_write(b,1)
        before=(b.chips['THS7353'].pointer,b.chips['THS7353'].reads)
        expect_fault(lambda:_i2c_read(b),'direction mismatch')
        assert (b.chips['THS7353'].pointer,b.chips['THS7353'].reads)==before
        _i2c_address(b,0x2c,True)
        before=dict(b.chips['THS7353'].registers)
        expect_fault(lambda:_i2c_write(b,0xff),'direction mismatch')
        assert b.chips['THS7353'].registers==before
        assert _i2c_read(b)==0x18
    test('I2C read/write direction checked before slave side effects',i2c_direction_is_enforced)

    def i2c_repeated_start_pcm_driver():
        b=_i2c_setup_bus()
        _i2c_address(b,0x4a)
        _i2c_write(b,5)  # no STOP: official pcm1862_readreg sequence
        assert b.read(0x21050,4)&0x40
        _i2c_address(b,0x4a,True)
        assert _i2c_read(b)==0x86
        assert not b.read(0x21050,4)&0x40
        assert b.i2c_video.active_read is None
    test('PCM1862 official HAL repeated START / final NACK STOP sequence',i2c_repeated_start_pcm_driver)

    def i2c_invalid_commands_are_blocking():
        b=_i2c_setup_bus()
        before=list(b.i2c_video.transactions)
        expect_fault(lambda:b.write(0x21050,4,0x30),'simultaneous I2C RD/WR')
        expect_fault(lambda:b.write(0x21050,4,0xa0),'address requires STA+WR')
        assert list(b.i2c_video.transactions)==before
    test('Unsupported I2C command combinations block',i2c_invalid_commands_are_blocking)

    def disabled_i2c_no_side_effect():
        b=Ossc112Bus()
        b.write(0x2104c,4,0xb8)
        expect_fault(lambda:b.write(0x21050,4,0x90),'controller is disabled')
        assert b.i2c_video.active_device is None
        assert not b.i2c_video.transactions
    test('Disabled I2C controller cannot ACK or select a slave',disabled_i2c_no_side_effect)

    def report_profiles_and_cycles():
        c=RiscvPulpinoCPU(Ossc112Bus())
        c.load_synthetic(_rvstruct.pack('<I',0x00000013))
        r=c.run(1)
        assert r['board_profile']==BOARD_PROFILE and r['firmware_profile']==FW_PROFILE
        assert r['cpu_isa']=='RV32EMC' and r['evidence_level']=='MODEL_ONLY'
        assert r['model_ticks']==1 and r['hardware_cycles'] is None
        assert not r['firmware_1_12_booted'] and not r['flash_permission']
    test('Report identifies board/firmware and separates ticks from hardware cycles',report_profiles_and_cycles)

    def hex_fixture():
        memory=bytes(0x80)+_rvstruct.pack('<I',0x00000013)
        lines=[]
        for index in range(0,len(memory),4):
            word=index//4
            record=bytes((4,word>>8,word&255,0))+memory[index:index+4][::-1]
            lines.append(':'+record.hex()+('%02x'%(-sum(record)&255)))
        data=('\n'.join(lines)+'\n:00000001FF\n').encode('ascii')
        manifest=dict(format='OSSC_WORD_IHEX32',cpu_isa='RV32EMC',cpu_abi='ilp32e',
                      load_address=RV_RAM_BASE,reset_vector=RV_RESET_VECTOR,
                      ram_size=RV_RAM_SIZE,provenance_level='SYNTHETIC',
                      build_commit=RV_SOURCE_COMMIT,toolchain={'fixture':'selftest'},
                      image_source='selftest NOP at hardware reset',
                      memory_sha256=_rvhashlib.sha256(memory).hexdigest())
        return data,manifest,memory

    def cpu_hex_reset_and_provenance():
        data,manifest,memory=hex_fixture()
        decoded,info=inspect_cpu_word_hex(data,manifest)
        assert decoded==memory and not info['authenticity_verified']
        c=RiscvPulpinoCPU(Ossc112Bus())
        c.load_cpu_word_hex(data,manifest)
        assert c.pc==0x10080
        result=c.run(1)
        assert result['executed_instructions']==1 and c.pc==0x10084
        assert not result['firmware_1_12_booted'] and not result['flash_permission']
    test('OSSC word HEX endian/address decoding and hardware reset vector',cpu_hex_reset_and_provenance)

    for key,value in [('cpu_isa','RV32IMC'),('cpu_abi','ilp32'),
                      ('load_address',0),('reset_vector',0x10000),
                      ('ram_size',0x100000),('build_commit','unknown'),
                      ('provenance_level','EXTRACTED'),('memory_sha256','0'*64)]:
        def bad_manifest(key=key,value=value):
            data,manifest,_=hex_fixture()
            manifest[key]=value
            c=RiscvPulpinoCPU(Ossc112Bus())
            old_bus=c.bus
            expect_fault(lambda:c.load_cpu_word_hex(data,manifest),'CPU')
            assert c.bus is old_bus and c.pc==RV_RAM_BASE and c.steps==0
        test('CPU HEX manifest rejects '+key,bad_manifest)

    def cpu_hex_corruption():
        data,manifest,_=hex_fixture()
        for bad in (data.replace(b':04',b':05',1),data[:-14],
                    data+b':00000001FF\n',data.replace(b':040001',b':040004',1)):
            expect_fault(lambda bad=bad:inspect_cpu_word_hex(bad,manifest),'CPU HEX')
    test('CPU HEX rejects checksum, missing EOF, trailing data and byte addressing',cpu_hex_corruption)

    def make_jic_fixture():
        records=[(1,b'TEST PROGRAMMER\0'),(2,b'EP4CE15\0'),(3,b'fixture\0'),
                 (0x1b,b'EPCS16\0'),
                 (0x1c,bytes.fromhex('000000000000000000010100')+b'\xff'*0x200000),
                 (0x1e,bytes(8)),(0x1a,bytes(38))]
        data=b'JIC\0'+bytes(4)+_rvstruct.pack('<I',8)
        for tag,payload in records:data+=_rvstruct.pack('<HI',tag,len(payload))+payload
        data+=_rvstruct.pack('<HI',8,2)
        return data+_rvstruct.pack('<H',jic_crc16(data)^0xffff)

    def jic_integrity_and_flash():
        data=make_jic_fixture()
        flash,info=inspect_ossc_jic(data)
        assert flash==b'\xff'*0x200000
        assert info['device']=='EP4CE15' and info['flash_device']=='EPCS16'
        assert data[info['flash_file_offset']:info['flash_file_offset']+info['flash_size']]==flash
        assert info['integrity']=='PASS' and not info['cpu_image_extracted']
        assert not info['authenticity_verified'] and not info['flash_permission']
    test('JIC TLV CRC, EP4CE15/EPCS16 profile and exact flash slice',jic_integrity_and_flash)

    def jic_crc_known_vector():
        assert jic_crc16(b'123456789')^0xffff==0x906e
    test('JIC CRC-16/IBM-SDLC published check vector',jic_crc_known_vector)

    def jic_tampered_data():
        data=bytearray(make_jic_fixture());data[1000]^=1
        expect_fault(lambda:inspect_ossc_jic(bytes(data)),'checksum mismatch')
    test('JIC payload corruption blocked by file CRC',jic_tampered_data)

    def jic_bounds_and_footer():
        data=make_jic_fixture()
        for bad in (data[:-1],data+b'\0',data[:12]+_rvstruct.pack('<HI',1,0xffffffff)+data[18:]):
            expect_fault(lambda bad=bad:inspect_ossc_jic(bad),'JIC')
    test('JIC truncation, excess bytes and oversized TLV rejected',jic_bounds_and_footer)

    def jic_wrong_chip_with_valid_crc():
        data=make_jic_fixture().replace(b'EP4CE15\0',b'EP4CE22\0')
        data=data[:-2]+_rvstruct.pack('<H',jic_crc16(data[:-2])^0xffff)
        expect_fault(lambda:inspect_ossc_jic(data),'profile unsupported')
    test('JIC incompatible FPGA rejected even with valid CRC',jic_wrong_chip_with_valid_crc)

    def jic_duplicate_tlv():
        data=make_jic_fixture()
        first_size=int.from_bytes(data[14:18],'little')
        pos=18+first_size
        data=data[:pos]+b'\x01\0'+data[pos+2:]
        expect_fault(lambda:inspect_ossc_jic(data),'duplicate tag')
    test('JIC duplicate metadata rejected',jic_duplicate_tlv)

    def sparse_decode_known_values():
        # masks 0 (two zeros), 1/literal 5 (0005), 8/literal a (a000).
        decoded,info=decode_sparse_nibble_candidate(bytes.fromhex('1085fa'),0)
        assert decoded==bytes.fromhex('0000050000a0'),decoded.hex()
        assert info['scope']=='HYPOTHESIS_NOT_COMPLETE_RBF'
    test('Sparse nibble decoder known literal and zero cases',sparse_decode_known_values)

    def sparse_decode_limit():
        expect_fault(lambda:decode_sparse_nibble_candidate(bytes(100),0,max_output=16),'output limit')
    test('Candidate decoder enforces bounded output',sparse_decode_limit)

    def config_crc_good_and_mutation():
        # Fixed reference vector, independently generated bit-by-bit.
        frame=bytes(range(253))+bytes.fromhex('1351')
        region=frame*20
        assert crc_checked_config_region(region,0,255,20)==region
        bad=bytearray(region);bad[255+100]^=1
        expect_fault(lambda:crc_checked_config_region(bytes(bad),0,255,20),'CRC mismatch')
    test('Configuration frame CRC and single-bit mutation',config_crc_good_and_mutation)

    def config_crc_rolling_search():
        frame=bytes(range(253))+bytes.fromhex('1351')
        payload=b'prefix!'+frame*20+b'tail'
        region,proof=find_config_crc_run(payload,255,16)
        assert proof['decoded_offset']==7 and proof['frame_count']==20
        assert region==frame*20
        expect_fault(lambda:find_config_crc_run(bytes(10000),255,16),'No sufficiently long')
    test('Rolling configuration CRC search matches direct verifier',config_crc_rolling_search)

    def epcq_cpu_rdid():
        # Real RV32E guest instructions, not a host-forged register assignment.
        cpu=RiscvPulpinoCPU(Ossc112Bus())
        cpu.load_synthetic(_rvstruct.pack('<II', 0x00020737, 0x10872783))
        report=cpu.run(2)
        assert report['executed_instructions']==2 and cpu.x[15]==0x15
        assert report['status']=='MODEL_ONLY' and not report['flash_permission']
    test('RV32E guest LW reads official v1.12 EPCQ2 RDID',epcq_cpu_rdid)

    def epcq_rdid_lane_read():
        b=Ossc112Bus()
        assert b.read(0x20108,4)==0x15
        assert b.read(0x20108,1)==0x15
        assert b.read(0x20109,1)==0
        assert b.read(0x2010a,2)==0
        assert b.summary()['epcq']['expected_device']=='EPCQ16'
        assert not b.summary()['epcq']['physical_device_verified']
    test('Pinned EPCQ2 RDID and byte lanes without physical identity claim',epcq_rdid_lane_read)

    def epcq_unsupported_is_blocked():
        b=Ossc112Bus()
        for addr in (0x20100,0x20104,0x2010c,0x20110,0x2011c):
            expect_fault(lambda addr=addr:b.read(addr,4),'not modeled')
        expect_fault(lambda:b.read(0x800000,4),'not mounted')
        expect_fault(lambda:b.write(0x20108,4,0),'read-only')
        expect_fault(lambda:b.write(0x800000,4,0),'read-only')
        assert not b.summary()['epcq']['mounted']
    test('EPCQ unknown CSR, missing XIP, and writes always fail closed',epcq_unsupported_is_blocked)

    def epcq_jic_read_only():
        b=Ossc112Bus()
        data=make_jic_fixture()
        evidence=b.epcq.mount_verified_jic(data)
        assert evidence['flash_permission'] is False
        assert evidence['firmware_booted'] is False
        assert b.read(0x800000,4)==0xffffffff
        assert b.read(0x9ffffc,4)==0xffffffff
        expect_fault(lambda:b.write(0x9ffffc,4,0),'read-only')
        corrupt=bytearray(data)
        corrupt[1000] ^= 1
        other=Ossc112Bus()
        expect_fault(lambda:other.epcq.mount_verified_jic(bytes(corrupt)),'checksum mismatch')
        assert not other.epcq.describe()['mounted']
    test('JIC integrity-checked XIP read-only and corruption rejection',epcq_jic_read_only)

    return checks


def main():
    parser = argparse.ArgumentParser(description=APP_VERSION)
    parser.add_argument('--self-test', action='store_true', help='run built-in offline checks')
    parser.add_argument('--replay-m9k', action='store_true', help='verify stock 1.12 24 KiB partial guest checkpoint without GUI')
    parser.add_argument('--mrve32-crosscheck', action='store_true', help='cross-check stock M9K partial guest using optional mrve32 Rust engine')
    parser.add_argument('--trace-m9k', metavar='FILE', help='export complete 24 KiB guest execution trace JSON (creates new file)')
    parser.add_argument('--smoke-gui', action='store_true', help='short Xvfb GUI test')
    parser.add_argument('--run-ossc122', type=Path, metavar='BIN_OR_JIC',
                        help='execute the pinned official 1.22-aud guest and print a report')
    opts = parser.parse_args()
    if opts.run_ossc122:
        try:
            cpu = load_ossc122_cpu(opts.run_ossc122, timer_scale=FW122_GUI_TIMER_SCALE)
            result = cpu.run(1_000_000)
        except (OSError, FirmwareError, RiscvFault) as exc:
            print('OSSC122_ERROR:', exc)
            raise SystemExit(2)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        raise SystemExit(0 if result['firmware_1_22_booted'] and not result['blocked_reason'] else 2)
    if opts.trace_m9k:
        cpu = load_m9k_v19_partial(Path(__file__).resolve().parent.parent)
        cpu.run(10000)
        baseline = replay_m9k_v19(Path(__file__).resolve().parent.parent)
        output = cpu.full_debug_report()
        output['checkpoint_match'] = baseline['checkpoint_match']
        output['source_manifest'] = list(M9K_V19_REPLAY_BLOCKS)
        try:
            # Exclusive create: never overwrite a user diagnostic.
            with open(opts.trace_m9k, 'x', encoding='utf-8') as out:
                json.dump(output, out, indent=2, ensure_ascii=False)
                out.write('\n')
        except OSError as exc:
            print('TRACE_EXPORT_ERROR: ' + str(exc))
            raise SystemExit(2)
        print('TRACE_M9K_EXPORTED: %s; retired=%d; checkpoint_match=%s' % (
              opts.trace_m9k, cpu.steps, baseline['checkpoint_match']))
        raise SystemExit(0 if baseline['checkpoint_match'] else 2)
    if opts.mrve32_crosscheck:
        try:
            result=_neoossc_mrve32_compare(Path(__file__).resolve().parent.parent)
        except (CompatibilityError, StopBeforeUnknown, OSError) as exc:
            print('MRVE32_NOT_VALIDATED:', str(exc))
            raise SystemExit(3)
        print(json.dumps(result,indent=2,ensure_ascii=False))
        raise SystemExit(0 if result['same_checkpoint'] and
                         result['retired']==1958 and
                         result['pc']=='0x00014966' else 2)
    if opts.replay_m9k:
        result = replay_m9k_v19(Path(__file__).resolve().parent.parent)
        print(json.dumps(result, indent=2))
        raise SystemExit(0 if result['checkpoint_match'] else 2)
    if opts.self_test:
        results = offline_selftest()
        for name, state in results:
            print(state, name)
        print('SELFTEST_PASS' if all(x[1]=='PASS' for x in results) else 'SELFTEST_FAIL')
        raise SystemExit(0 if all(x[1]=='PASS' for x in results) else 2)
    app = BenchUI()
    if opts.smoke_gui:
        def smoke():
            assert app.video.find_all()
            # Synthetic updater from selftest cannot be a verified v1.12 firmware;
            # smoke checks only UI life cycle.
            app.firmware = {'version':'1.12'}
            app.firmware_kind = 'bin'
            app.toggle_power()
            app.toggle_guest_demo()
            assert app.cpu_active and app.firmware_kind=='demo'
            app.cpu.run(1200)
            assert app.cpu.bus.has_guest_osd()
            app.cpu.bus.press_remote('Down')
            app.cpu.run(450)
            assert app.cpu.bus.osd_chars[96]==ord('>')
            app._perform_enter()
            app.menu.move(1)
            app._update_menu()
            app._render_video()
            app.after(170, app.destroy)
        app.after(70, smoke)
        app.mainloop()
        print('GUI_SMOKE_PASS')
        return
    app.mainloop()


if __name__ == '__main__':
    main()
