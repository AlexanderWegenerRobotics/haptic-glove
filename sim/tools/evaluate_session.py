import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import eval_figures
import eval_metrics

GRASP_COLUMNS = ["segment", "object", "channel", "trial", "t_start", "duration", "peak_closure", "peak_sent",
                 "peak_applied", "saturated_fraction", "slope_applied", "offset_applied", "r2_applied", "slope_sent"]
STIFFNESS_COLUMNS = ["object", "channel", "n", "applied_mean", "applied_std", "sent_mean", "sent_std"]


def clean(value):
    '''Turn NaN into None and numpy scalars into plain numbers for json.'''
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, (float, np.floating)):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, np.integer):
        return int(value)
    return value


def write_csv(path: Path, rows: list, columns: list) -> None:
    '''Write rows as csv with the given columns.'''
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def blind_results(session: Path) -> list:
    '''Summaries of the blind tests saved in the session folder.'''
    out = []
    for path in sorted(session.glob("blind_test_*.json")):
        result = json.loads(path.read_text())
        out.append({"file": path.name, **{k: result[k] for k in ("trials", "correct", "accuracy", "p_value")}})
    return out


def print_summary(stiffness: list, tracking: dict, timing: dict, blind: list, cap) -> None:
    '''Print the headline numbers.'''
    print("stiffness [Nm per closure], applied (sent):")
    for r in stiffness:
        if r["n"]:
            print(f"  {r['object']:<28} {r['channel']:<7} n {r['n']:<3} {r['applied_mean']:.3f} +- "
                  f"{r['applied_std']:.3f}  ({r['sent_mean']:.3f} +- {r['sent_std']:.3f})")
    print("torque tracking:")
    for channel, r in tracking.items():
        if r.get("delay_ms") is None:
            print(f"  {channel:<7} no contact")
        elif r.get("gain") is None:
            print(f"  {channel:<7} delay {r['delay_ms']:.0f} ms, too few samples below the cap for a gain")
        else:
            print(f"  {channel:<7} gain {r['gain']:.2f} offset {r['offset']:.3f} Nm delay {r['delay_ms']:.0f} ms "
                  f"r2 {r['r2']:.2f}, sent above cap {r['sent_above_cap_fraction'] * 100:.0f}%")
    if cap is not None:
        print(f"applied torque cap (current limit x constant): {cap:.3f} Nm")
    p, rtt = timing["period_ms"], timing["glove_rtt_ms"]
    print(f"sim period [ms]: mean {p['mean']:.3f} p99 {p['p99']:.3f} max {p['max']:.3f}, "
          f"late {timing['late_fraction'] * 100:.2f}%")
    if rtt.get("n"):
        print(f"glove rtt [ms]: mean {rtt['mean']:.2f} p99 {rtt['p99']:.2f} max {rtt['max']:.2f}, "
              f"rows without glove state {timing['glove']['fraction_without_state'] * 100:.2f}%, "
              f"torque on {timing['glove']['torque_on_fraction'] * 100:.0f}%")
    for b in blind:
        print(f"blind test {b['file']}: {b['correct']}/{b['trials']} correct, p {b['p_value']:.4f}")
    print(f"note: {eval_metrics.TORQUE_NOTE}")


def main() -> None:
    '''Turn a session folder into the report figures, grasp and stiffness tables and results.json.'''
    p = argparse.ArgumentParser()
    p.add_argument("session", help="session folder logs/<YYYYmmdd_HHMMSS>")
    p.add_argument("--out", help="output folder, default <session>/evaluation")
    args = p.parse_args()

    session = Path(args.session)
    out = Path(args.out) if args.out else session / "evaluation"
    out.mkdir(parents=True, exist_ok=True)
    segments = eval_metrics.load_segments(session)
    cap = eval_metrics.applied_cap()
    grasps = eval_metrics.grasps(segments, cap)
    stiffness = eval_metrics.stiffness_table(grasps)
    tracking = eval_metrics.torque_tracking(segments, cap)
    timing = eval_metrics.timing(segments)
    blind = blind_results(session)
    figures = eval_figures.all_figures(segments, grasps, tracking, timing, cap, out)

    write_csv(out / "grasps.csv", grasps, GRASP_COLUMNS)
    write_csv(out / "stiffness.csv", stiffness, STIFFNESS_COLUMNS)
    results = {"session": session.name, "torque_note": eval_metrics.TORQUE_NOTE, "applied_torque_cap_nm": cap,
               "segmentation": {"feedback_on": eval_metrics.FEEDBACK_ON, "merge_gap_s": eval_metrics.MERGE_GAP,
                                "min_duration_s": eval_metrics.MIN_DURATION,
                                "min_loading_range": eval_metrics.MIN_LOADING_RANGE,
                                "rows": "engaged (mode 1), glove torque-on flag set, closure past CLOSURE_FADE_IN",
                                "stiffness_fit": "contact onset to peak closure, applied torque below 95 % of the cap"},
               "segments": [{"stem": s["stem"], "scene_id": s["scene_id"], "object": s["object"],
                             "duration_s": float(len(s["cols"]["t"]) * s["dt"])} for s in segments],
               "grasps": [{k: g[k] for k in GRASP_COLUMNS} for g in grasps],
               "stiffness": stiffness, "torque_tracking": tracking, "timing": timing, "blind_test": blind,
               "figures": figures}
    (out / "results.json").write_text(json.dumps(clean(results), indent=2))
    print_summary(stiffness, tracking, timing, blind, cap)
    print(f"results: {out}")


if __name__ == "__main__":
    main()
