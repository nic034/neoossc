#!/usr/bin/env python3
"""Compare fitted EP4CE15 resources and timing from two Quartus builds.

This reads final Fitter/TimeQuest reports. Parent hierarchy counts include
children, so only same-level rows and whole-device totals may be compared.
"""

import argparse
import re
from collections import defaultdict
from pathlib import Path


def fitted(path):
    report = Path(path).read_text(errors="replace")
    total = re.search(r"; Total logic elements\s*;\s*([\d,]+) / ([\d,]+)", report)
    mem = re.search(r"; Total memory bits\s*;\s*([\d,]+) / ([\d,]+)", report)
    if not total or not mem:
        raise ValueError(f"Missing Quartus resource summary in {path}")
    rows = {}
    in_table = False
    for line in report.splitlines():
        if "Fitter Resource Utilization by Entity" in line:
            in_table = True
            continue
        if not in_table or not line.startswith(";"):
            continue
        fields = line.split(";")
        if len(fields) < 18:
            continue
        hierarchy = fields[15].strip().rstrip("|")
        logic = re.fullmatch(r"\s*([\d,]+) \(([\d,]+)\)\s*", fields[2])
        if not logic or not hierarchy.startswith("|"):
            continue
        cells = [int(x.replace(",", "")) for x in logic.groups()]
        rows[hierarchy] = {
            "logic": cells[0], "own": cells[1],
            "m9k": int(fields[6].strip()),
            "dsp": int(fields[7].strip()),
            "entity": fields[16].strip(),
            "depth": hierarchy.count("|"),
        }
    if "|ossc" not in rows:
        raise ValueError(f"Missing fitted hierarchy in {path}")
    return {
        "used": int(total[1].replace(",", "")),
        "capacity": int(total[2].replace(",", "")),
        "memory_bits": int(mem[1].replace(",", "")),
        "rows": rows,
    }


def timing(path):
    report = Path(path).read_text(errors="replace")
    sections = {}
    for kind in ("Setup", "Hold"):
        match = re.search(
            rf"; Slow 1200mV 85C Model {kind} Summary\s*;.*?\n"
            rf"\+[-+]+\n; Clock\s*; Slack\s*;.*?\n\+[-+]+\n(.*?)\+[-+]",
            report, re.S,
        )
        if not match:
            raise ValueError(f"Missing final {kind} timing in {path}")
        entries = []
        for line in match[1].splitlines():
            m = re.match(r";\s*([^;]+?)\s*;\s*(-?\d+\.\d+)\s*;", line)
            if m:
                entries.append((m[1].strip(), float(m[2])))
        if not entries:
            raise ValueError(f"Empty final {kind} timing in {path}")
        sections[kind.lower()] = min(entries, key=lambda x: x[1])
    return sections


def build(fit, sta):
    result = fitted(fit)
    result.update(timing(sta))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline_fit", type=Path)
    parser.add_argument("baseline_sta", type=Path)
    parser.add_argument("--candidate-fit", type=Path)
    parser.add_argument("--candidate-sta", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if bool(args.candidate_fit) != bool(args.candidate_sta):
        parser.error("--candidate-fit and --candidate-sta must be provided together")
    baseline = build(args.baseline_fit, args.baseline_sta)
    candidate = build(args.candidate_fit, args.candidate_sta) if args.candidate_fit else None
    lines = ["# EP4CE15 fitted logic audit", "",
             "Parent entity totals include their descendants; do not sum nested rows.", "",
             "| Metric | Baseline | Variant | Delta |", "| --- | ---: | ---: | ---: |"]
    def metric(name, a, b=None, unit=""):
        value = "—" if b is None else f"{b:,}{unit}"
        delta = "—" if b is None else f"{b-a:+,}{unit}"
        lines.append(f"| {name} | {a:,}{unit} | {value} | {delta} |")
    metric("Logic elements", baseline["used"], candidate["used"] if candidate else None)
    metric("Free logic elements", baseline["capacity"]-baseline["used"],
           candidate["capacity"]-candidate["used"] if candidate else None)
    metric("Memory bits", baseline["memory_bits"], candidate["memory_bits"] if candidate else None)
    metric("M9K blocks", baseline["rows"]["|ossc"]["m9k"],
           candidate["rows"]["|ossc"]["m9k"] if candidate else None)
    metric("DSP elements", baseline["rows"]["|ossc"]["dsp"],
           candidate["rows"]["|ossc"]["dsp"] if candidate else None)
    for key in ("setup", "hold"):
        a = baseline[key][1]
        b = candidate[key][1] if candidate else None
        lines.append(f"| Worst 85C {key} slack | {a:+.3f} ns ({baseline[key][0]}) | "
                     f"{f'{b:+.3f} ns ({candidate[key][0]})' if b is not None else '—'} | "
                     f"{f'{b-a:+.3f} ns' if b is not None else '—'} |")
    lines += ["", "## Direct top-level blocks", "",
              "| Block | Baseline LEs | Variant LEs | Delta | M9Ks | DSP elements |",
              "| --- | ---: | ---: | ---: | ---: | ---: |"]
    top = sorted(((k, v) for k, v in baseline["rows"].items() if v["depth"] == 2),
                 key=lambda x: x[1]["logic"], reverse=True)
    for name, row in top:
        other = candidate["rows"].get(name) if candidate else None
        lines.append(f"| `{name[6:]}` | {row['logic']:,} | "
                     f"{f'{other["logic"]:,}' if other else '—'} | "
                     f"{f'{other["logic"]-row["logic"]:+,}' if other else '—'} | "
                     f"{row['m9k']} | {row['dsp']} |")
    lines += ["", "## Selected fitted subblocks", "",
              "| Block | Baseline LEs | Variant LEs | Delta |",
              "| --- | ---: | ---: | ---: |"]
    keywords = ("ibex_integration:", "ibex_multdiv_fast:", "ibex_icache:",
                "CRC_Component:", "osd_generator_top:", "neogeo_wide_sync:",
                "neogeo_rgb_meter:", "sys_intel_generic_serial_flash_interface_top_0:")
    for name, row in sorted(baseline["rows"].items()):
        leaf = name.rsplit("|", 1)[-1]
        if not any(leaf.startswith(term) for term in keywords):
            continue
        other = candidate["rows"].get(name) if candidate else None
        lines.append(f"| `{name}` | {row['logic']:,} | "
                     f"{f'{other["logic"]:,}' if other else '—'} | "
                     f"{f'{other["logic"]-row["logic"]:+,}' if other else '—'} |")
    groups = defaultdict(list)
    for path, row in baseline["rows"].items():
        if row["logic"] >= 50 and row["own"] > 0:
            groups[row["entity"]].append((path, row))
    repeated = [(entity, items) for entity, items in groups.items() if len(items) > 1]
    repeated.sort(key=lambda group: sum(item[1]["own"] for item in group[1]), reverse=True)
    lines += ["", "## Repeated fitted entities to review", "",
              "These are distinct fitted instances, not proof of redundant hardware. "
              "Own-LE totals exclude descendants.", "",
              "| Entity | Instances | Sum of own LEs | Paths |",
              "| --- | ---: | ---: | --- |"]
    for entity, items in repeated[:12]:
        paths = ", ".join(f"`{path}`" for path, _ in items[:4])
        lines.append(f"| `{entity}` | {len(items)} | "
                     f"{sum(row['own'] for _, row in items):,} | {paths} |")
    lines += ["", "A module absent from this report may have been optimized away. "
              "A zero-LE module can still use M9Ks or DSP blocks.", ""]
    content = "\n".join(lines)
    if args.output:
        args.output.write_text(content)
    else:
        print(content)


if __name__ == "__main__":
    main()
