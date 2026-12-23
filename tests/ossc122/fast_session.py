"""Interactive OSSC firmware with a functional model of the peripherals."""

import ctypes
from functools import lru_cache
import json
from math import lcm
from pathlib import Path
import runpy
from time import perf_counter, sleep

from live_menu import LiveControls
from scart_mire import HS_WIDTH, INJECTION_RGB, PIXEL_PS

CLOCK_HZ = 27_000_000
FPS = 60
CPU_SLICE = 100
KEY_HOLD_FRAMES = 6
PREVIEW_WIDTH, PREVIEW_HEIGHT = 640, 448


@lru_cache(maxsize=1)
def firmware_model():
    bench = Path(__file__).resolve().parents[2] / "tools/neoossc_riscv_bench.pyw"
    return runpy.run_path(str(bench))


def is_simulation_firmware(path):
    magic = firmware_model()["FW122_SIM_MAGIC"]
    with path.open("rb") as firmware:
        return firmware.read(len(magic)) == magic


class FirmwareMachine:
    def __init__(self, firmware, *, cpu_image=None):
        from unicorn import UC_ARCH_RISCV, UC_HOOK_CODE, UC_MODE_RISCV32, UC_PROT_ALL, UC_PROT_EXEC, UC_PROT_READ, Uc, UcError
        from unicorn.riscv_const import UC_RISCV_REG_PC

        self.model = firmware_model()
        self.timer_scale = self.model["FW122_GUI_TIMER_SCALE"]
        if cpu_image is None:
            cpu_image = self.model["load_ossc122_cpu"](firmware, timer_scale=self.timer_scale,
                                                        allow_custom_update=True)
        self.bus = cpu_image.bus
        self.pc_reg = UC_RISCV_REG_PC
        self.cpu = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
        self.uc_error = UcError
        self.fault = None
        self.instructions = 0
        self.remote_sampled = False
        self.remote_released = True
        self.mmio_pending = False

        flash_base = self.model["FW122_FLASH_BASE"]
        ram_base = self.model["RV_RAM_BASE"]
        ram_size = self.model["FW122_RAM_SIZE"]
        self.ram = (ctypes.c_ubyte * ram_size).from_buffer(self.bus.ram)
        self.cpu.mem_map_ptr(ram_base, ram_size, UC_PROT_ALL, ctypes.addressof(self.ram))
        self.cpu.mem_map(flash_base, len(self.bus.flash))
        self.cpu.mem_write(flash_base, self.bus.flash)
        self.cpu.mem_protect(flash_base, len(self.bus.flash), UC_PROT_READ | UC_PROT_EXEC)
        self.cpu.mmio_map(0x20000, 0x9000, self._read, None, self._write, None)

        # Stock crt0 enables the Ibex instruction cache via a vendor CSR.
        # The translated core has no modeled Ibex cache to enable.
        start = self.model["FW122_APP_OFFSET"]
        end = start + self.bus.app_length
        for offset in range(start, end, 2):
            if self.bus.flash[offset:offset + 4] == b"\x73\xd0\x00\x7c":
                address = flash_base + offset
                self.cpu.hook_add(UC_HOOK_CODE, self._icache, begin=address, end=address)
        self.cpu.reg_write(self.pc_reg, self.model["FW122_RESET_VECTOR"])

        self.bus.inject_synthetic_aes()
        self.bus.scan_status[1] |= round(HS_WIDTH * PIXEL_PS * CLOCK_HZ / 10**12) << 20
        tvp = self.bus.chips["TVP7002"].registers
        tvp[0, 0x14] = 0x02  # Post-ADC SOG2 status for the AV1 synthetic source.
        tvp[0, 0x3f] = 0

    def _icache(self, engine, address, size, _):
        engine.reg_write(self.pc_reg, address + size)

    def _read(self, engine, offset, length, _):
        self.mmio_pending = True
        try:
            if 0x10d0 <= offset < 0x10d4:
                if self.bus.remote_code and not self.remote_sampled:
                    self.remote_sampled = True
                    self.remote_released = False
                    self.bus.remote_ticks = KEY_HOLD_FRAMES
                elif not self.bus.remote_code:
                    self.remote_released = True
            return self.bus.read(0x20000 + offset, length)
        except self.model["RiscvFault"] as exc:
            self.fault = exc
            engine.emu_stop()
            return 0

    def _write(self, engine, offset, length, value, _):
        self.mmio_pending = True
        try:
            self.bus.write(0x20000 + offset, length, value)
        except self.model["RiscvFault"] as exc:
            self.fault = exc
            engine.emu_stop()

    def advance_frame(self, frame):
        budget = frame * CLOCK_HZ // (FPS * self.timer_scale)
        while self.instructions < budget:
            count = min(CPU_SLICE, budget - self.instructions)
            try:
                self.cpu.emu_start(self.cpu.reg_read(self.pc_reg), 0, count=count)
            except self.uc_error as exc:
                pc = self.cpu.reg_read(self.pc_reg)
                raise self.model["RiscvFault"](f"CPU 0x{pc:08x} : {exc}") from exc
            if self.fault is not None:
                pc = self.cpu.reg_read(self.pc_reg)
                raise self.model["RiscvFault"](f"CPU 0x{pc:08x} : {self.fault}") from self.fault
            self.instructions += count
            self.bus.clock_guest(count)


class VideoPreview:
    def __init__(self, machine):
        self.machine = machine
        self.config_key = self.osd_key = None
        self.raster = self.image = None

    def render(self, signal_color, processed=True):
        model, bus = self.machine.model, self.machine.bus
        misc, sl, columns, sl3 = bus.scan_regs[11:15] if processed else (0, 0, 0, 0)
        mask_width = ((misc >> 16) & 15) + 1 if misc & 0x8000 else 0
        mask_height = ((misc >> 20) & 15) + 1 if mask_width else 0
        mask = tuple(tuple(bus.shadow_mask_ram[y * 16:y * 16 + mask_width]) for y in range(mask_height))
        key = (signal_color, misc, sl, columns, sl3, mask)
        active = bus.has_guest_osd()
        osd_key = (bus.osd_config, bus.osd_lmask, bus.osd_rmask, bus.osd_colors,
                   getattr(bus,"osd_alert",0), bytes(bus.osd_chars)) if active else ()
        if key != self.config_key:
            rgb = tuple(INJECTION_RGB[signal_color if signal_color is not None else 0].to_bytes(3, "big"))
            self.raster = rgb_preview(rgb, mask, sl, columns, sl3)
            self.config_key = key
            self.image = None
        if self.image is None or osd_key != self.osd_key:
            self.image = model["composite_guest_osd"](self.raster, bus, PREVIEW_WIDTH, PREVIEW_HEIGHT)
            self.osd_key = osd_key
        return self.image, active


def rgb_preview(rgb, mask, sl, columns, sl3):
    """Preview the firmware's mask tile and scanline placement on an RGBS fill."""
    width, height = PREVIEW_WIDTH, PREVIEW_HEIGHT
    mask_h, mask_w = (len(mask), len(mask[0])) if mask else (1, 1)
    line_flags, col_flags = (sl >> 24) & 63, (sl3 >> 8) & 1023
    line_period = ((sl3 >> 18) & 7) + 1 if line_flags else 1
    col_period = ((sl3 >> 21) & 15) + 1 if col_flags else 1
    column_strengths = columns | (sl3 & 255) << 32
    chunk_w, chunk_h = lcm(mask_w, col_period), lcm(mask_h, line_period)
    rows = []
    for y in range(chunk_h):
        cell = bytearray()
        for x in range(chunk_w):
            pixel = rgb
            if mask:
                word = mask[y % mask_h][x % mask_w]
                pixel = tuple(min(255, value * (16 + ((word >> 4) & 15) if word & (0x400 >> c)
                                                else word & 15) // 16)
                              for c, value in enumerate(rgb))
            row_index, col_index = y % line_period, x % col_period
            if line_flags & (1 << row_index):
                strength = (sl >> (4 * row_index)) & 15
            elif col_flags & (1 << col_index):
                strength = (column_strengths >> (4 * col_index)) & 15
            else:
                strength = None
            if strength is not None:
                pixel = (tuple(max(0, value - (16 * strength + 15)) for value in pixel) if sl & (1 << 30)
                         else tuple(value * (15 - strength) // 16 for value in pixel))
            cell.extend(pixel)
        rows.append((bytes(cell) * ((width + chunk_w - 1) // chunk_w))[:width * 3])
    return f"P6\n{width} {height}\n255\n".encode() + b"".join(rows[y % chunk_h] for y in range(height))


def run_fast(firmware, controls, directory, *, frames=None, cpu_image=None):
    machine = FirmwareMachine(firmware, cpu_image=cpu_image)
    bus = machine.bus
    preview = VideoPreview(machine)
    frame = late_frames = 0
    max_lag = 0.0
    next_remote = 0
    lcd_time = None
    last_image = None
    with (directory / "session.log").open("w", encoding="utf-8") as log:
        started = perf_counter()
        controls.poll(bus, 0, False, log)
        while not controls.stop.is_set() and (frames is None or frame < frames):
            frame += 1
            was_active = bool(bus.remote_code)
            bus.tick()
            if bus.remote_code and not was_active:
                machine.remote_sampled = False
                bus.remote_ticks = FPS
            elif was_active and not bus.remote_code:
                next_remote = frame + 3
            machine.advance_frame(frame)
            if machine.mmio_pending:
                controls.exchange()
                machine.mmio_pending = False
            image, active = preview.render(controls.signal_color, controls.preview_processed)
            remaining = started + frame / FPS - perf_counter()
            late_frames += remaining < 0
            max_lag = max(max_lag, -remaining)
            if controls.pace and remaining > 0:
                sleep(remaining)
            if controls.stop.is_set():
                frame -= 1
                break
            if lcd_time is None and bus.boot_screen_seen:
                lcd_time = perf_counter() - started
            ready = (bus.boot_screen_seen and machine.remote_released and frame >= next_remote
                     and not (bus.remote_code or bus.remote_gap or bus.remote_pending))
            command = controls.poll(bus, round(frame * CLOCK_HZ / FPS), ready, log)
            if command > 0:
                bus.remote_pending.append(command)
            if image is not last_image:
                controls.frame(image, PREVIEW_WIDTH, PREVIEW_HEIGHT, active)
                last_image = image

    elapsed = perf_counter() - started
    report = {"mode": "functional_riscv", "firmware": firmware.name, "target_fps": FPS,
              "frames": frame, "updated_previews": controls.frames, "seconds": elapsed,
              "frames_per_second": frame / elapsed, "speed_ratio": frame / FPS / elapsed,
              "missed_deadlines": late_frames if controls.pace else None,
              "max_lag_ms": max_lag * 1000 if controls.pace else None,
              "boot_seconds": lcd_time, "lcd": bus.lcd.lines(), "menu_visible": bus.has_guest_osd(),
              "model_timer_ticks_per_instruction": machine.timer_scale}
    (directory / "performance.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


class FastMenuCheck(LiveControls):
    steps = (("OSSC fw. 1.22", 0x3e29), ("AV1_RGBS 264-p", 0x3e4d), ("Video in opt.", 0x3ecd),
             ("Sync opt.", 0x3e1d), ("Analog sync LPF", 0x3eed), ("Sync opt.", None))

    def __init__(self):
        super().__init__(self.observe)
        self.visited = []

    def observe(self, name, value):
        if name != "display" or len(self.visited) >= len(self.steps):
            return
        title, key = self.steps[len(self.visited)]
        lcd, rows = value
        if lcd[0].strip().startswith(title) and (key is None or title == "AV1_RGBS 264-p" or any(title in row for row in rows)):
            self.visited.append(title)
            if key is not None:
                self.remote.put(key)


class FirmwareBootCheck(LiveControls):
    def __init__(self):
        super().__init__(lambda *_: None, pace=False)
        self.boot_lcd = None
        self.menu_lcd = None

    def poll(self, bus, cycle, remote_ready, log):
        if self.boot_lcd is None and bus.boot_screen_seen:
            self.boot_lcd = bus.lcd.lines()
            self.remote.put(0x3E4D)
        if self.menu_lcd is None and bus.osd_config & 4 and bus.has_guest_osd():
            self.menu_lcd = bus.lcd.lines()
        return super().poll(bus, cycle, remote_ready, log)
