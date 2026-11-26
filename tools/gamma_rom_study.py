#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare an isolated P2 study. Never edit a Git working tree or emit a BIN."""
import hashlib
from pathlib import Path
import shutil

ROM_SHA256 = "55f463fd4591ed2e28ada03a5b06cb1f0a94ba49896585868f0a56efeb626578"
PIXEL_BLOB = "3785f8711b465383ea69af519cd278d558dbceb7"

def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Gamma study source anchor absent/ambiguous: {old}")
    return text.replace(old, new)

def integrate(source):
    text = replace_once(source, "neogeo_pixel neogeo_pixel_u (",
        'neogeo_pixel_rom_candidate #(.INIT_FILE("rtl/neogeo_gamma_study.hex")) neogeo_pixel_u (')
    # The ROM consumes the old source-select register cycle. Softening now
    # follows that read combinationally, so the first RGB stage is a wire.
    # Do not assign a mixture of procedural and continuous array elements.
    for ch in "RGB":
        text = replace_once(text, f"reg [7:0] {ch}_pp[PP_SRCSEL_END:PP_PL_END]",
                                  f"reg [7:0] {ch}_pp[PP_SRCSEL_END+1:PP_PL_END]")
        text = replace_once(text, f".dataa({ch}_pp[PP_SHMASK_START+1]),", f".dataa({ch}_ng),")
        text = replace_once(text, f"{ch}_pp[PP_SRCSEL_END] <= {ch}_ng;",
                                  f"{ch}_pp[PP_SRCSEL_END+1] <= {ch}_ng;")
    for ch in "RB":
        text = replace_once(text, f"{ch}_pp[PP_Y_CALC_START]", f"{ch}_ng")
    text = replace_once(text, "for (pp_idx = PP_SRCSEL_END+1; pp_idx <= PP_PL_END;",
                             "for (pp_idx = PP_SRCSEL_END+2; pp_idx <= PP_PL_END;")
    text = replace_once(text, "/* ---------- Source selection (1 cycle) ---------- */",
                             "/* ---------- Source selection ROM output -> next stage ---------- */")
    if any(f"{ch}_pp[PP_SRCSEL_END]" in text or f"{ch}_pp[PP_SHMASK_START+1]" in text
           or f"{ch}_pp[PP_Y_CALC_START]" in text for ch in "RGB"):
        raise ValueError("Unmigrated source stage consumer")
    return text

def prepare(source, destination, *, quartus=False):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if (destination / ".git").exists():
        raise ValueError("Refusing to edit a Git working tree")
    if quartus and source != destination:
        raise ValueError("Quartus study must run in an isolated source snapshot")
    if source == destination and not quartus:
        raise ValueError("Simulation study requires an independent directory")
    pixel = (source/"rtl/neogeo_pixel.v").read_bytes()
    blob = hashlib.sha1(f"blob {len(pixel)}\0".encode()+pixel).hexdigest()
    if blob != PIXEL_BLOB:
        raise ValueError("Gamma reference RTL changed: regenerate and requalify ROM")
    study = source/"tests/optimization/gamma"
    if hashlib.sha256((study/"gamma.hex").read_bytes()).hexdigest() != ROM_SHA256:
        raise ValueError("Gamma ROM differs from qualified prototype")
    rtl = destination/"rtl"
    rtl.mkdir(parents=True, exist_ok=True)
    converted = integrate((source/"rtl/scanconverter.v").read_text(encoding="utf-8"))
    (rtl/"scanconverter.v").write_text(converted,encoding="utf-8")
    files = [rtl/"scanconverter.v"]
    for name in ("neogeo_gamma_lut.v","neogeo_pixel_rom_candidate.v"):
        target = rtl/name
        shutil.copyfile(study/name,target)
        files.append(target)
    shutil.copyfile(study/"gamma.hex",rtl/"neogeo_gamma_study.hex")
    if quartus:
        qsf = destination/"ossc.qsf"
        text = qsf.read_text(encoding="utf-8")
        text = replace_once(text,"set_global_assignment -name VERILOG_FILE rtl/neogeo_pixel.v",
            "set_global_assignment -name VERILOG_FILE rtl/neogeo_pixel.v\n"
            "set_global_assignment -name VERILOG_FILE rtl/neogeo_gamma_lut.v\n"
            "set_global_assignment -name VERILOG_FILE rtl/neogeo_pixel_rom_candidate.v")
        qsf.write_text(text,encoding="utf-8")
    return files
