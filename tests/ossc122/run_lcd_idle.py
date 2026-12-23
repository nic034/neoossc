#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the real RISC-V LCD path with remote control and synthetic signal changes."""
import argparse
import json
from pathlib import Path
import runpy
import check_rgb_modes as bench
from fast_session import CLOCK_HZ, FPS, run_fast

studio = runpy.run_path(str(bench.ROOT / "tools/lcd-layout/NeoOSSC_LCD.pyw"))
rows = ("AV1_RGBS 264-p", "Nic034 / Delta Island")
rate = "15.73kHz 59.59Hz"


STATUS_FRAMES = 5 * FPS
MENU_OPEN = 12 * FPS
MENU_CLOSE = MENU_OPEN + 6 * FPS
LOSS = MENU_CLOSE + 7 * FPS
INTERLACED = LOSS + 7 * FPS
RETURN = INTERLACED + 6 * FPS
END = RETURN + 7 * FPS


class Trace(bench.Controls):
    def __init__(self):
        super().__init__(("OSSC fw. 1.22n4s", rows[1][:16]), (), (264, False, 59.59))
        self.samples = []

    def poll(self, bus, cycle, remote_ready, log):
        frame = round(cycle * FPS / CLOCK_HZ)
        if frame in (MENU_OPEN, MENU_CLOSE):
            self.remote.put_nowait(bench.KEY_MENU)
        if frame == LOSS:
            bus.scan_status[0] = 0
        if frame == INTERLACED:
            bus.scan_status[0] = 525 | (1 << 11) | (1 << 12)
        if frame == RETURN:
            bus.scan_status[0] = 264 | (1 << 12)
        first, second = bus.lcd.lines()
        self.samples.append((first.strip(), second, bool(bus.pio_output & 2)))
        return super().poll(bus, cycle, remote_ready, log)


def capture(path, output, frames):
    output.mkdir(parents=True, exist_ok=True)
    trace = Trace()
    run_fast(path, trace, output, frames=frames)
    return trace.samples


def verify(args):
    trace = capture(args.firmware, args.output, END)
    active = next(i for i, (a, b, v) in enumerate(trace) if a == rows[0] and b == rate and v)
    assert ("OSSC fw. 1.22n4s", rows[1][:16], False) in trace[:active]
    if args.baseline:
        old = capture(args.baseline, args.output / "baseline", 140)
        original = next(i for i, (a, b, v) in enumerate(old) if a == rows[0] and b == rate and v)
        assert abs(active - original) <= 1, (active, original)
        print(f"First complete input status at frame {active}, baseline {original}, {FPS} Hz model")
    # Ignore partial LCD transfers sampled for a single frame.
    stable = [(i, a, b) for i,(a,b,v) in enumerate(trace[1:], 1) if i < MENU_OPEN - 1 and
              a == rows[0] and trace[i-1] != trace[i] and trace[i] == trace[i+1] and b != rate]
    expected = [studio["windows"](rows, i)[1] for i in range(25)]
    assert [b for _,_,b in stable[:25]] == expected, stable
    assert studio["STATUS_MS"] == 5000
    assert all(9 <= b[0]-a[0] <= 13 for a,b in zip(stable,stable[1:])), stable
    assert all(a == rows[0] and video for a,b,video in trace[active:MENU_OPEN])
    menu = trace[MENU_OPEN+30:MENU_CLOSE]
    assert len(set(menu)) == 1 and menu[0][0] in ("Video input >", "RGBS source >"), menu[0]
    assert all(b == "Progressive only" and not v for a,b,v in trace[INTERLACED+20:RETURN])
    durations = {}
    for name,start,end,video in (
        ("initial",active,MENU_OPEN,True), ("menu_exit",MENU_CLOSE,LOSS,True),
        ("no_sync",LOSS,INTERLACED,False), ("reacquired",RETURN,END,True)
    ):
        status = rate if video else "NO SYNC"
        first = next(i for i in range(start,end) if trace[i][1].strip()==status and trace[i][2]==video)
        idle = next(i for i in range(first,end) if trace[i][1]==expected[0])
        assert abs(idle-first-STATUS_FRAMES)<=2, (name,first,idle)
        assert all(b.strip()==status for _,b,_ in trace[first:idle-1]), name
        assert all(a==(rows[0] if video else "AV1_RGBS NO SYNC") and v==video
                   for a,_,v in trace[idle:end]), name
        durations[name]=idle-first
    print("Status durations at 60 Hz:",durations)
    summary = {"first_video_status_frame": active, "first_scroll_frame": stable[0][0],
               "status_frames":durations, "loop_samples": stable[:25], "menu": menu[0],
               "no_sync":trace[INTERLACED-30], "interlaced":trace[RETURN-30], "reacquired":trace[RETURN+40]}
    (args.output/"lcd.json").write_text(json.dumps(summary,indent=2)+"\n")
    print("PASS LCD loop, menu hold and return, loss, interlace warning and 264p reacquisition")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--baseline", type=Path)
    verify(parser.parse_args())
