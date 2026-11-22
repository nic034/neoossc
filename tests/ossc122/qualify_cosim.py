"""Run the NeoOSSC release checks against official 1.22-aud BIN/JIC assets."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from compare_board import compare
from live_menu import LiveControls
from run_cosim import HERE, ROOT, SUBPROCESS_FLAGS, build_model, run_scenario
from scart_mire import BARS


class MenuCheck(LiveControls):
    steps = (("OSSC fw. 1.22", 0x3E29), ("AV1_RGBS 264-p", 0x3E4D),
             ("Video in opt.", 0x3ECD), ("Sync opt.", 0x3E1D),
             ("Analog sync LPF", 0x3EED), ("Sync opt.", None))

    def __init__(self):
        super().__init__(self.observe, pace=False)
        self.visited = []
        self.color_bar_frame = None
        self.menu_frame = None

    def observe(self, name, payload):
        if name != "display" or len(self.visited) == len(self.steps):
            return
        lcd, osd = payload
        title, key = self.steps[len(self.visited)]
        if lcd[0].strip().startswith(title) and any(title in row for row in osd):
            self.visited.append(title)
            if key is None:
                self.stop.set()
            else:
                self.remote.put(key)

    def frame(self, ppm, width, height, overlay_pixels):
        super().frame(ppm, width, height, overlay_pixels)
        if len(self.visited) < 2:
            return
        if self.color_bar_frame is None:
            header = ppm.index(b"\n255\n") + len(b"\n255\n")
            center = header + 3 * (height // 2) * width
            line = ppm[center:center + 3 * width]
            colors = {line[i:i + 3] for i in range(0, len(line), 3)}
            if {value.to_bytes(3, "big") for value in BARS} <= colors:
                self.color_bar_frame = ppm
        if overlay_pixels and len(self.visited) == 5:
            self.menu_frame = ppm


def reference_hashes(directory, expected):
    actual = {}
    for name, digest in expected.items():
        with (directory / name).open("rb") as stream:
            actual[name] = hashlib.file_digest(stream, "sha256").hexdigest() == digest
    return actual


def qualify(args, cached_executable=None, *, progress=None):
    progress = progress or (lambda *_: None)
    output = args.directory
    output.mkdir(parents=True, exist_ok=False)
    assets = {kind: args.assets / f"ossc_1.22-aud.{kind}" for kind in ("bin", "jic")}
    baseline = json.loads((ROOT / "validation/v122/cosim_av1.json").read_text(encoding="utf-8"))
    report = {"firmware": "OSSC Classic 1.22-aud", "host_platform": sys.platform,
              "cases": {}, "hardware": {"status": "NOT_RUN"}}
    tests = report["cases"]
    progress(0, "Tests des images et du comparateur")
    try:
        with (output / "unittest.log").open("w", encoding="utf-8") as log:
            result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(HERE), "-v"],
                                    env={**os.environ, "NEOOSSC_122_ASSET_DIR": str(args.assets)},
                                    check=False, timeout=90, stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=SUBPROCESS_FLAGS)
        tests["asset_and_comparator_tests"] = {"pass": result.returncode == 0}
        with tempfile.TemporaryDirectory(prefix="neoossc-qualification-") as temp:
            executable = cached_executable or build_model(args.upstream, Path(temp), output / "build.log")
            cases = (("phase0", "av1", 0, "bin", "Simulation AV1 · image BIN"),
                     ("phase1", "av1", 1, "jic", "Simulation AV1 · image JIC"),
                     ("no-sync", "no-sync", 1, "bin", "Simulation sans synchronisation"))
            for index, (name, mode, phase, kind, label) in enumerate(cases, 1):
                progress(index, label)
                case = output / name
                case.mkdir()
                observed = run_scenario(executable, assets[kind], case, 30_000_000, mode, phase)
                expected = baseline["simulation"][name]
                traces = reference_hashes(case, expected["trace_sha256"])
                tests[name] = {"pass": observed["pass"] and all(traces.values()) and list(observed["lcd"]) == expected["lcd"],
                               "container": kind.upper(), "lcd": observed["lcd"], "identical_traces": traces,
                               "speed": observed["simulated_seconds_per_wall_second"]}
            case = output / "interactive"
            progress(4, "Mire, LCD, OSD et cadence")
            case.mkdir()
            controls = MenuCheck()
            observed = run_scenario(executable, assets["bin"], case, 45_000_000, "av1", 1, controls)
            video_ok = controls.color_bar_frame is not None and controls.menu_frame is not None
            if controls.color_bar_frame is not None:
                (case / "av1.ppm").write_bytes(controls.color_bar_frame)
            if controls.menu_frame is not None:
                (case / "menu.ppm").write_bytes(controls.menu_frame)
            tests["menu_lcd_and_video"] = {
                "pass": observed["pass"] and observed["av1_digital_lock"]
                and len(controls.visited) == len(controls.steps) and video_ok,
                "lcd_and_osd": controls.visited, "video_color_bars": controls.color_bar_frame is not None,
                "video_overlay": controls.menu_frame is not None, "preview_frames": controls.frames,
            }
            speed = observed["simulated_seconds_per_wall_second"] or 0
            report["realtime"] = {"pass": speed >= 1, "measured": speed, "target": 1}
        if args.board_capture:
            progress(5, "Comparaison avec la capture matérielle")
            edges, manifest = args.board_capture
            board = compare(output / "phase1", edges, json.loads(manifest.read_text(encoding="utf-8")),
                            args.tmds, args.tvp)
            words, rgb = board["active_tmds_words"], board["tvp_rgb_samples"]
            board_ok = (board["timing_match"] and words is not None and not words["different_words"]
                        and rgb is not None and not rgb["samples_outside_tolerance"])
            report["hardware"] = {"status": "PASS" if board_ok else "FAIL_OR_INCOMPLETE", "comparison": board}
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
        report["error"] = str(exc)
    else:
        progress(5 + bool(args.board_capture), "Écriture du rapport")
    functional = len(tests) == 5 and all(item["pass"] for item in tests.values()) and "error" not in report
    report["simulation_pass"] = functional
    report["full_acceptance"] = (functional and sys.platform == "win32" and report["realtime"]["pass"]
                                 and report["hardware"]["status"] == "PASS")
    (output / "acceptance.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if sys.stdout is not None:
        print(json.dumps(report, indent=2))
    if not functional:
        return 1
    return 0 if args.simulation_only or report["full_acceptance"] else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=lambda path: Path(path).resolve(), help="Pinned OSSC v1.22 checkout")
    parser.add_argument("assets", type=lambda path: Path(path).resolve(), help="Folder with both official 1.22-aud images")
    parser.add_argument("directory", type=lambda path: Path(path).resolve(), help="New report and trace directory")
    parser.add_argument("--simulation-only", action="store_true", help="Return success for functional simulator checks")
    parser.add_argument("--board-capture", nargs=2, type=Path, metavar=("EDGES", "MANIFEST"))
    parser.add_argument("--tmds", type=Path, help="Optional hardware TMDS words CSV")
    parser.add_argument("--tvp", type=Path, help="Optional hardware TVP7002 RGB samples CSV")
    parsed = parser.parse_args()
    if (parsed.tmds or parsed.tvp) and not parsed.board_capture:
        parser.error("--tmds and --tvp require --board-capture")
    raise SystemExit(qualify(parsed))
