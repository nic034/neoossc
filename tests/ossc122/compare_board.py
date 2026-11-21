"""Compare an OSSC 1.8 capture with the stable portion of the 1.22 co-simulation."""

import argparse
from bisect import bisect_left
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import median

SIM_SIGNALS = {"tvp_hs", "tvp_vs", "parallel_hs", "parallel_vs", "parallel_de"}
BOARD_SIGNALS = {"rgbs_csync", "tvp_dataclk", "tvp_hs", "tvp_vs",
                 "tmds_clock", "tmds_hs", "tmds_vs", "tmds_de"}
TMDS_CONTROL = {0b1101010100, 0b0010101011, 0b0101010100, 0b1010101011}


def decode_active_word(word):
    if not 0 <= word < 1024 or word in TMDS_CONTROL:
        raise ValueError("Invalid TMDS word in an active video interval")
    transitions = word & 255
    if word & 512:
        transitions ^= 255
    xor_bits = (transitions ^ (transitions << 1)) & 255
    return xor_bits if word & 256 else xor_bits ^ 254


def read_reference_line(path):
    result = {}
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["x", "y", "rgb", "d0", "d1", "d2"]:
            raise ValueError("Unexpected reference TMDS columns")
        for row in reader:
            x, y, rgb, *lanes = (int(row[name]) for name in reader.fieldnames)
            if (x, y) in result:
                raise ValueError("Duplicate reference pixel")
            decoded = sum(decode_active_word(word) << (8 * i) for i, word in enumerate(lanes))
            if rgb != decoded:
                raise ValueError(f"Reference TMDS decoding disagrees with parallel RGB at {x},{y}")
            result[x, y] = tuple(lanes)
    return result


def compare_tvp_line(reference, hardware, metadata):
    with hardware.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != metadata["tvp_capture_sha256"]:
        raise ValueError("The TVP7002 RGB capture checksum differs from its metadata")
    tolerance = metadata["tvp_rgb_tolerance_lsb"]
    if type(tolerance) is not int or not 0 <= tolerance <= 255:
        raise ValueError("TVP7002 channel tolerance must be an integer from 0 to 255")

    def read_pixels(path):
        pixels = []
        with path.open(newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            if reader.fieldnames != ["x", "r", "g", "b"]:
                raise ValueError("Expected x,r,g,b for the sampled TVP7002 line")
            for row in reader:
                rgb = tuple(int(row[key]) for key in ("r", "g", "b"))
                if int(row["x"]) != len(pixels) or any(not 0 <= value <= 255 for value in rgb):
                    raise ValueError("Invalid sample coordinate or non-8-bit TVP7002 component")
                pixels.append(rgb)
        return pixels

    want, actual = read_pixels(reference), read_pixels(hardware)
    if not want or len(want) != len(actual):
        raise ValueError("Measured and reference TVP7002 lines must have the same sample count")
    errors = [tuple(abs(a - b) for a, b in zip(p, q)) for p, q in zip(want, actual)]
    return {"capture_sha256": digest, "samples": len(errors), "tolerance_lsb": tolerance,
            "max_error_rgb_lsb": [max(channel) for channel in zip(*errors)],
            "mean_error_rgb_lsb": [sum(channel) / len(channel) for channel in zip(*errors)],
            "samples_outside_tolerance": sum(max(point) > tolerance for point in errors)}


def compare_symbol_line(reference, hardware, metadata):
    with hardware.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != metadata["symbol_capture_sha256"]:
        raise ValueError("The TMDS word capture checksum differs from its metadata")
    if metadata["pixel_repetition"] != 1:
        raise ValueError("Direct TMDS video-word comparison requires 1x pixel repetition")
    expected = read_reference_line(reference)
    actual = {}
    with hardware.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["x", "y", "d0", "d1", "d2"]:
            raise ValueError("Expected x,y,d0,d1,d2 for active TMDS words")
        for row in reader:
            x, y, *lanes = (int(row[name]) for name in reader.fieldnames)
            if (x, y) in actual:
                raise ValueError("Duplicate measured TMDS pixel")
            actual[x, y] = tuple(lanes)
    if not expected or actual.keys() != expected.keys():
        raise ValueError("Measured and reference TMDS lines must have identical active coordinates")
    word_differences = pixel_differences = 0
    for position, lanes in actual.items():
        want = expected[position]
        word_differences += sum(a != b for a, b in zip(lanes, want, strict=True))
        pixel_differences += any(decode_active_word(a) != decode_active_word(b)
                                 for a, b in zip(lanes, want, strict=True))
    return {"capture_sha256": digest, "active_pixels": len(actual),
            "different_words": word_differences, "different_pixels": pixel_differences}


def load_events(path, signals, window):
    start, stop = window
    if type(start) is not int or type(stop) is not int or not 0 <= start < stop:
        raise ValueError("Capture window must contain increasing picosecond bounds")
    events = {signal: [] for signal in signals}
    last = -1
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["time_ps", "signal", "level"]:
            raise ValueError(f"{path}: expected time_ps,signal,level")
        for row in reader:
            time = int(row["time_ps"])
            signal = row["signal"]
            level = int(row["level"])
            if time < last or level not in (0, 1) or signal not in events:
                raise ValueError(f"{path}:{reader.line_num}: invalid or unordered edge")
            last = time
            if start <= time < stop:
                edges = events[signal]
                if edges and time <= edges[-1][0]:
                    raise ValueError(f"{path}:{reader.line_num}: duplicate signal timestamp")
                if not edges or level != edges[-1][1]:
                    edges.append((time, level))
    return events


def pulses(edges, active_level, minimum):
    leading = []
    widths = []
    active_at = None
    for time, level in edges:
        if level == active_level:
            active_at = time
            leading.append(time)
        elif active_at is not None:
            widths.append(time - active_at)
            active_at = None
    periods = [b - a for a, b in zip(leading, leading[1:])]
    if len(periods) < minimum or len(widths) < minimum:
        raise ValueError(f"Found {len(periods)} periods and {len(widths)} pulses; need {minimum}")
    return periods, widths


def recurring_h_period(periods):
    typical = median(periods)
    # CSYNC may contain shorter equalizing pulses or have missing
    # horizontal edges in vertical blanking. Use recurring line intervals.
    periods = [period for period in periods if abs(period - typical) <= typical / 10]
    if len(periods) < 96:
        raise ValueError("Insufficient recurring horizontal periods on RGBS CSYNC")
    return median(periods)


def sync_phase(edges, polarities):
    horizontal = [time for time, level in edges["tvp_hs"] if level == polarities["tvp_hs"]]
    vertical = [time for time, level in edges["tvp_vs"] if level == polarities["tvp_vs"]]
    phases = []
    for time in vertical:
        index = bisect_left(horizontal, time)
        if 0 < index < len(horizontal):
            nearest = min(horizontal[index - 1:index + 1], key=lambda hs: abs(time - hs))
            phases.append(time - nearest)
    if len(phases) < 3:
        raise ValueError("TVP phase measurement requires three VS fronts bracketed by HS")
    return median(phases)


def output_metrics(events, polarities, measured):
    h, h_width = pulses(events["tvp_hs"], polarities["tvp_hs"], 96)
    v, v_width = pulses(events["tvp_vs"], polarities["tvp_vs"], 3)
    prefix = "tmds" if measured else "parallel"
    out_h, out_h_width = pulses(events[f"{prefix}_hs"], polarities[f"{prefix}_hs"], 96)
    out_v, out_v_width = pulses(events[f"{prefix}_vs"], polarities[f"{prefix}_vs"], 3)
    _, de_width = pulses(events[f"{prefix}_de"], 1, 96)
    metrics = {
        "tvp_h_period_ps": median(h), "tvp_h_pulse_ps": median(h_width),
        "tvp_v_period_ps": median(v), "tvp_v_pulse_ps": median(v_width),
        "tvp_lines_per_frame": round(median(v) / median(h)),
        "tvp_vs_phase_from_hs_ps": sync_phase(events, polarities),
        "output_h_period_ps": median(out_h), "output_h_pulse_ps": median(out_h_width),
        "output_v_period_ps": median(out_v), "output_v_pulse_ps": median(out_v_width),
        "output_lines_per_frame": round(median(out_v) / median(out_h)),
        "output_de_pulse_ps": median(de_width),
    }
    if measured:
        csync, _ = pulses(events["rgbs_csync"], polarities["rgbs_csync"], 96)
        dataclk, _ = pulses(events["tvp_dataclk"], 1, 32)
        tmds_clock, _ = pulses(events["tmds_clock"], 1, 32)
        metrics.update(rgbs_h_period_ps=recurring_h_period(csync),
                       tvp_dataclk_period_ps=median(dataclk), tmds_clock_period_ps=median(tmds_clock))
    return metrics


def compare(simulation, board_edges, metadata, board_symbols=None, board_tvp=None):
    if (metadata["source"] != "hardware" or metadata["pcb_revision"] != "1.8"
            or metadata["mode"] != "av1" or not metadata["acquisition_id"].strip()
            or not metadata["instrument"].strip()):
        raise ValueError("The comparison requires an identified OSSC 1.8 AV1 hardware capture")
    report = json.loads((simulation / "cosim.json").read_text(encoding="utf-8"))
    if report.get("interactive") or not report["pass"] or not report["av1_digital_lock"] or report["mode"] != "av1":
        raise ValueError("The simulator must complete a successful AV1 run first")
    if metadata["firmware_cpu_sha256"] != report["firmware_sha256"]:
        raise ValueError("The board must use the same decoded firmware program")
    if board_symbols is not None or board_tvp is not None:
        if not report.get("source_raster_sha256") or metadata["source_raster_sha256"] != report["source_raster_sha256"]:
            raise ValueError("RGB comparisons require the same color bars and raster phase")
    with board_edges.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != metadata["capture_sha256"]:
        raise ValueError("The capture checksum differs from its metadata")
    ppm = float(metadata["timing_tolerance_ppm"])
    uncertainty = float(metadata["edge_uncertainty_ps"])
    if not math.isfinite(ppm) or not math.isfinite(uncertainty) or ppm < 0 or uncertainty < 0:
        raise ValueError("Tolerance and timing uncertainty must be finite nonnegative values")
    polarities = metadata["active_levels"]
    if any(type(polarities[key]) is not int or polarities[key] not in (0, 1)
           for key in ("rgbs_csync", "tvp_hs", "tvp_vs", "tmds_hs", "tmds_vs")):
        raise ValueError("Sync polarities must be logic 0 or 1")
    repetition = report["it6613_register_model"]["pixel_repetition"]
    if repetition is None or repetition != metadata["pixel_repetition"]:
        raise ValueError("Pixel repetition mismatch between the IT6613 register model and the measurement")
    window = metadata.get("simulation_window_ps", report["stable_window_ps"])
    stable = report["stable_window_ps"]
    if not stable or not stable[0] <= window[0] < window[1] <= stable[1]:
        raise ValueError("Comparison window overlaps the firmware's video setup")
    candidate = load_events(simulation / "edges.csv", SIM_SIGNALS, window)
    board = load_events(board_edges, BOARD_SIGNALS, metadata["hardware_window_ps"])
    sim_metrics = output_metrics(candidate,
                                 dict.fromkeys(("tvp_hs", "tvp_vs", "parallel_hs", "parallel_vs"), 0),
                                 measured=False)
    board_metrics = output_metrics(board, polarities, measured=True)
    totals = report["totals"]
    sim_metrics.update(rgbs_h_period_ps=sim_metrics["tvp_h_period_ps"],
                       tvp_dataclk_period_ps=totals["last_tvp_dataclk_period_ps"],
                       tmds_clock_period_ps=totals["last_output_pclk_period_ps"] / repetition)
    if "frontend_reported_vtotal" in metadata:
        sim_metrics["frontend_reported_vtotal"] = totals["frontend_status"] & 2047
        board_metrics["frontend_reported_vtotal"] = int(metadata["frontend_reported_vtotal"])

    results = {}
    for key, simulated in sim_metrics.items():
        measured = board_metrics[key]
        tolerance = max(2 * uncertainty, abs(simulated) * ppm / 1_000_000) if key.endswith("_ps") else 0
        delta = measured - simulated
        results[key] = {"board": measured, "simulation": simulated, "delta": delta,
                        "tolerance": tolerance, "within_tolerance": abs(delta) <= tolerance}
    words = None if board_symbols is None else compare_symbol_line(
        simulation / "tmds_reference_line.csv", board_symbols, metadata
    )
    rgb = None if board_tvp is None else compare_tvp_line(
        simulation / "tvp_reference_line.csv", board_tvp, metadata
    )
    return {"capture_sha256": digest, "acquisition_id": metadata["acquisition_id"],
            "scope": "Sync and clock timing; TMDS H/V/DE from a decoder; no electrical/packet validation",
            "metrics": results, "timing_match": all(row["within_tolerance"] for row in results.values()),
            "active_tmds_words": words, "tvp_rgb_samples": rgb}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("simulation", type=Path, help="Completed AV1 co-simulation directory")
    parser.add_argument("board_edges", type=Path, help="Physical capture CSV")
    parser.add_argument("manifest", type=Path, help="Physical capture metadata JSON")
    parser.add_argument("--board-tmds-words", type=Path, help="Optional active RGB 8-bit TMDS word capture")
    parser.add_argument("--board-tvp-rgb", type=Path, help="Optional TVP7002 8-bit RGB pin sample capture")
    args = parser.parse_args()
    try:
        result = compare(args.simulation, args.board_edges, json.loads(args.manifest.read_text()),
                         args.board_tmds_words, args.board_tvp_rgb)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    words = result["active_tmds_words"]
    rgb = result["tvp_rgb_samples"]
    passed = (result["timing_match"] and (words is None or not words["different_words"])
              and (rgb is None or not rgb["samples_outside_tolerance"]))
    raise SystemExit(0 if passed else 2)
