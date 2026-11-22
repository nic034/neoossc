"""Interactive OSSC firmware with a functional model of the peripherals."""

import ctypes
from functools import lru_cache
import json
from pathlib import Path
import runpy
from time import perf_counter, sleep

from live_menu import LiveControls

CLOCK_HZ = 27_000_000
FPS = 60
CPU_SLICE = 100
KEY_HOLD_FRAMES = 6


@lru_cache(maxsize=1)
def firmware_model():
    bench = Path(__file__).resolve().parents[2] / "tools/neoossc_riscv_bench.pyw"
    return runpy.run_path(str(bench))


def is_simulation_firmware(path):
    magic = firmware_model()["FW122_SIM_MAGIC"]
    with path.open("rb") as firmware:
        return firmware.read(len(magic)) == magic


class FirmwareMachine:
    def __init__(self, firmware):
        from unicorn import UC_ARCH_RISCV, UC_HOOK_CODE, UC_MODE_RISCV32, UC_PROT_ALL, UC_PROT_EXEC, UC_PROT_READ, Uc
        from unicorn.riscv_const import UC_RISCV_REG_PC

        self.model = firmware_model()
        self.timer_scale = self.model["FW122_GUI_TIMER_SCALE"]
        self.bus = self.model["load_ossc122_cpu"](firmware, timer_scale=self.timer_scale).bus
        self.pc_reg = UC_RISCV_REG_PC
        self.cpu = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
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
            self.cpu.emu_start(self.cpu.reg_read(self.pc_reg), 0, count=count)
            if self.fault is not None:
                raise self.fault
            self.instructions += count
            self.bus.clock_guest(count)


class VideoPreview:
    def __init__(self, machine):
        self.machine = machine
        self.config_key = self.osd_key = None
        self.rasters = {}
        self.images = {}

    def render(self, frame, pattern=0):
        model, bus = self.machine.model, self.machine.bus
        config, _ = model["guest_visual_settings"]({"pattern": pattern}, bus)
        # The two phases of the existing moving motif repeat every 36 frames.
        # Keep both rasters for the current scanline configuration.
        phase = (frame // 18) % 2
        config_key = (pattern, config.get("sl_mode"), config.get("sl_str"))
        if config_key != self.config_key:
            self.rasters.clear()
            self.images.clear()
            self.config_key = config_key
        if phase not in self.rasters:
            self.rasters[phase] = model["frame_ppm"](phase * 18, config, True)
        active = bus.has_guest_osd()
        osd_key = (bus.osd_config, bus.osd_lmask, bus.osd_rmask, bus.osd_colors, bytes(bus.osd_chars)) if active else ()
        if osd_key != self.osd_key:
            self.images.clear()
            self.osd_key = osd_key
        if phase not in self.images:
            self.images[phase] = model["composite_guest_osd"](self.rasters[phase], bus)
        return self.images[phase], active


def run_fast(firmware, controls, directory, *, frames=None):
    machine = FirmwareMachine(firmware)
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
            image, active = preview.render(frame, controls.preview_pattern)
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
