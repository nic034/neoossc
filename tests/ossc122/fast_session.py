"""Interactive OSSC firmware with a functional model of the peripherals."""

import ctypes
from functools import lru_cache
import json
from pathlib import Path
import runpy
from time import perf_counter, sleep

from live_menu import DEMO_PATTERN, LiveControls

CLOCK_HZ = 27_000_000
FPS = 60
CPU_SLICE = 100
KEY_HOLD_FRAMES = 6
DEMO_INTRO_FRAMES = 2 * FPS
DEMO_PHASES = 24
DEMO_HEADER = b"P6\n320 224\n255\n"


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
            cpu_image = self.model["load_ossc122_cpu"](firmware, timer_scale=self.timer_scale)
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
        self.pattern = None
        self.pattern_start = 0
        self.rasters = {}
        self.images = {}

    def render(self, frame, pattern=0, processed=True):
        model, bus = self.machine.model, self.machine.bus
        config, _ = model["guest_visual_settings"]({"pattern": pattern}, bus)
        if not processed:
            config["sl_mode"] = 0
        if pattern != self.pattern:
            self.pattern = pattern
            self.pattern_start = frame
        if pattern == DEMO_PATTERN:
            elapsed = frame - self.pattern_start - DEMO_INTRO_FRAMES
            phase = -1 if elapsed < 0 else elapsed // 4 % DEMO_PHASES
        else:
            phase = (frame // 18) % 2
        config_key = (pattern, config.get("sl_mode"), config.get("sl_str"))
        if config_key != self.config_key:
            self.rasters.clear()
            self.images.clear()
            self.config_key = config_key
        if phase not in self.rasters:
            if pattern == DEMO_PATTERN:
                self.rasters[phase] = demo_frame(phase, config, model["OSSC_CHAR_ROM"])
            else:
                self.rasters[phase] = model["frame_ppm"](phase * 18, config, True)
        active = bus.has_guest_osd()
        osd_key = (bus.osd_config, bus.osd_lmask, bus.osd_rmask, bus.osd_colors, bytes(bus.osd_chars)) if active else ()
        if osd_key != self.osd_key:
            self.images.clear()
            self.osd_key = osd_key
        if phase not in self.images:
            self.images[phase] = model["composite_guest_osd"](self.rasters[phase], bus)
        return self.images[phase], active


def demo_frame(phase, config, font):
    """Original animated RGBS test card with a short intro."""
    width, height = 320, 224
    stride = width * 3
    pixels = bytearray(b"\x11\x18\x31" * (width * height))

    def rectangle(x, y, w, h, color):
        row = bytes(color) * w
        for y_pos in range(y, y + h):
            start = y_pos * stride + x * 3
            pixels[start:start + len(row)] = row

    def text(x, y, label, scale, color):
        for i, code in enumerate(label.encode("ascii")):
            x0 = x + i * 8 * scale
            for row in range(8):
                bits = font[code * 8 + 7 - row]
                for col in range(8):
                    if bits & (128 >> col):
                        rectangle(x0 + col * scale, y + row * scale, scale, scale, color)

    cyan, gold, purple = (91, 231, 221), (255, 206, 116), (164, 147, 246)
    palette = ((246, 105, 124), gold, (150, 233, 129), cyan, (110, 158, 255), purple)
    rectangle(6, 6, 308, 2, cyan)
    rectangle(6, 216, 308, 2, cyan)
    if phase < 0:
        text(76, 91, "NEOOSSC", 3, gold)
        text(128, 130, "DEMO CRT", 1, cyan)
        for i, color in enumerate(palette):
            rectangle(64 + 32 * i, 160, 30, 12, color)
    else:
        text(11, 12, "NEOOSSC / DEMO CRT", 1, cyan)
        for i, color in enumerate(palette):
            rectangle(20 + i * 47, 98, 44, 18, color)
            gray = 36 + i * 39
            rectangle(20 + i * 47, 120, 44, 11, (gray, gray, gray))
        rectangle(20, 138, 279, 50, (30, 44, 76))
        for y in range(140, 188, 8):
            for x in range(20 + ((y - 140) // 8 % 2) * 8, 292, 16):
                rectangle(x, y, 8, 8, (43, 63, 102))
        step = phase if phase <= DEMO_PHASES // 2 else DEMO_PHASES - phase
        x = 26 + step * 19
        rectangle(x, 149, 36, 28, purple)
        rectangle(x + 2, 151, 32, 24, (21, 29, 60))
        rectangle(x + 7, 156, 22, 14, cyan)
        for line in range(200, 206, 2):
            rectangle(20, line, 279, 1, gold)

    if config.get("sl_mode"):
        multiplier = 255 - (60 + min(15, config.get("sl_str", 0)) * 11)
        table = bytes(value * multiplier // 255 for value in range(256))
        for start in range(stride, len(pixels), 2 * stride):
            end = start + stride
            pixels[start:end] = pixels[start:end].translate(table)
    return DEMO_HEADER + pixels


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
            image, active = preview.render(frame, controls.preview_pattern, controls.preview_processed)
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
                controls.frame(image, 320, 224, active)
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
