import json
import re
from pathlib import Path

import numpy as np

from haptic_sim.hand import CHANNELS
from haptic_sim.config import REPO_DIR
from haptic_sim.glove_protocol import STATE_FAULT, STATE_KILL, STATE_TIMEOUT, STATE_TORQUE_ON

FEEDBACK_ON = 0.05
MERGE_GAP = 0.1
MIN_DURATION = 0.2
MIN_LOADING_RANGE = 0.02
MIN_SENT = 0.005
MIN_FIT_SAMPLES = 200
MAX_LAG = 0.2
SATURATION = 0.95
TORQUE_NOTE = ("Applied torque (glove_torque_*) is servo present current times the estimated constant "
               "SERVO_TORQUE_NM_PER_A (firmware/src/config.h), not a measured fingertip force. It also contains "
               "the tendon tension and the friction compensation.")


def firmware_constant(name: str):
    '''Read a numeric constant from firmware/src/config.h, None when it is not found.'''
    path = REPO_DIR / "firmware" / "src" / "config.h"
    match = re.search(rf"{name}\s*=\s*([-0-9.eE]+)", path.read_text()) if path.exists() else None
    return float(match.group(1)) if match else None


def applied_cap():
    '''Largest torque the glove can report: servo current limit times the torque constant, None if unknown.'''
    limit, constant = firmware_constant("SERVO_CURRENT_LIMIT_MA"), firmware_constant("SERVO_TORQUE_NM_PER_A")
    return None if limit is None or constant is None else limit / 1000.0 * constant


def torque_on(cols: dict) -> np.ndarray:
    '''Rows where the glove reports that it renders torque.'''
    flags = cols["glove_flags"]
    return np.isfinite(flags) & ((np.nan_to_num(flags).astype(int) & STATE_TORQUE_ON) > 0)


def rendering(cols: dict, channel: str) -> np.ndarray:
    '''Rows where the glove renders torque on a channel: torque on and closure past the firmware fade-in.'''
    return torque_on(cols) & (np.nan_to_num(cols[f"cmd_{channel}"]) >= (firmware_constant("CLOSURE_FADE_IN") or 0.0))


def object_label(scene: dict) -> str:
    '''Object type of a single-object scene, otherwise the scene name with all types it contains.'''
    types = sorted({o["type"] for o in scene.get("objects", [])})
    if len(types) == 1:
        return types[0]
    return f"{scene.get('scene_name', 'scene')} (mixed: {', '.join(types)})"


def load_segments(session: Path) -> list:
    '''Load every scene_*.npz of a session as columns, timestep and object label, in recording order.'''
    segments = []
    for path in sorted(session.glob("scene_*.npz"), key=lambda p: (p.stem.split("_")[1], len(p.stem), p.stem)):
        f = np.load(path)
        meta = json.loads(str(f["meta"]))
        cols = {str(name): f["data"][:, i] for i, name in enumerate(f["fields"])}
        segments.append({"stem": path.stem, "cols": cols, "dt": meta["config"]["simulation"]["timestep"],
                         "scene_id": meta["scene"]["scene_id"], "object": object_label(meta["scene"])})
    if not segments:
        raise FileNotFoundError(f"no scene_*.npz in {session}")
    return segments


def contact_episodes(cols: dict, channel: str, dt: float) -> list:
    '''Index ranges [start, end) of contact while engaged on one channel, short gaps merged, short touches dropped.'''
    on = (cols[f"feedback_{channel}"] > FEEDBACK_ON) & (cols["mode"] == 1) & rendering(cols, channel)
    edges = np.diff(np.r_[0, on.astype(np.int8), 0])
    merged = []
    for s, e in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        if merged and (s - merged[-1][1]) * dt < MERGE_GAP:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged if (e - s) * dt >= MIN_DURATION]


def linear_fit(x: np.ndarray, y: np.ndarray) -> dict:
    '''Least squares line y = slope x + offset with r2.'''
    slope, offset = np.polyfit(x, y, 1)
    residual = y - (slope * x + offset)
    total = np.sum((y - y.mean()) ** 2)
    return {"slope": float(slope), "offset": float(offset),
            "r2": float(1.0 - np.sum(residual ** 2) / total) if total > 0 else float("nan")}


def saturated(applied: np.ndarray, cap) -> float:
    '''Fraction of finite samples at the applied torque cap, NaN when the cap is unknown.'''
    applied = applied[np.isfinite(applied)]
    return float(np.mean(applied >= SATURATION * cap)) if cap is not None and len(applied) else float("nan")


def finite_max(x: np.ndarray) -> float:
    '''Largest finite value, NaN when there is none.'''
    x = x[np.isfinite(x)]
    return float(x.max()) if len(x) else float("nan")


def loading_part(closure: np.ndarray, applied: np.ndarray, sent: np.ndarray, cap):
    '''Onset to peak closure, finite and below the applied torque cap; None when too short or flat.'''
    torques = (applied, sent)
    ok = np.isfinite(closure)
    for t in torques:
        ok &= np.isfinite(t)
    if ok.sum() < 20:
        return None
    peak = int(np.argmax(np.where(ok, closure, -np.inf)))
    sel = ok[:peak + 1]
    if cap is not None:
        sel &= np.nan_to_num(applied[:peak + 1]) < SATURATION * cap
    x = closure[:peak + 1][sel]
    if len(x) < 20 or np.ptp(x) < MIN_LOADING_RANGE:
        return None
    return x, [t[:peak + 1][sel] for t in torques]


def grasps(segments: list, cap) -> list:
    '''Contact episodes on every channel with the stiffness fit of applied and sent torque over closure.'''
    out = []
    for seg in segments:
        cols, dt = seg["cols"], seg["dt"]
        for channel in CHANNELS:
            for s, e in contact_episodes(cols, channel, dt):
                part = loading_part(cols[f"cmd_{channel}"][s:e], cols[f"glove_torque_{channel}"][s:e],
                                    cols[f"glove_sent_{channel}"][s:e], cap)
                grasp = {"segment": seg["stem"], "object": seg["object"], "channel": channel,
                         "trial": int(cols["trial"][s]), "t_start": float(cols["t"][s]),
                         "duration": float((e - s) * dt), "peak_closure": finite_max(cols[f"cmd_{channel}"][s:e]),
                         "peak_applied": finite_max(cols[f"glove_torque_{channel}"][s:e]),
                         "peak_sent": finite_max(cols[f"glove_sent_{channel}"][s:e]),
                         "saturated_fraction": saturated(cols[f"glove_torque_{channel}"][s:e], cap),
                         "slope_applied": np.nan, "offset_applied": np.nan, "r2_applied": np.nan, "slope_sent": np.nan}
                if part is not None:
                    x, (applied, sent) = part
                    fit = linear_fit(x, applied)
                    grasp.update(slope_applied=fit["slope"], offset_applied=fit["offset"], r2_applied=fit["r2"],
                                 slope_sent=linear_fit(x, sent)["slope"], loading=(x, applied))
                out.append(grasp)
    return out


def stiffness_table(grasp_list: list) -> list:
    '''Mean and std of the fitted slopes per object and channel.'''
    rows = []
    keys = dict.fromkeys((g["object"], g["channel"]) for g in grasp_list)
    for obj, channel in keys:
        fitted = [g for g in grasp_list if g["object"] == obj and g["channel"] == channel
                  and np.isfinite(g["slope_applied"])]
        applied = np.array([g["slope_applied"] for g in fitted])
        sent = np.array([g["slope_sent"] for g in fitted])
        rows.append({"object": obj, "channel": channel, "n": len(fitted),
                     "applied_mean": float(applied.mean()) if len(fitted) else float("nan"),
                     "applied_std": float(applied.std(ddof=1)) if len(fitted) > 1 else float("nan"),
                     "sent_mean": float(sent.mean()) if len(fitted) else float("nan"),
                     "sent_std": float(sent.std(ddof=1)) if len(fitted) > 1 else float("nan")})
    return rows


def forward_fill(x: np.ndarray) -> np.ndarray:
    '''Carry the last finite value over NaNs; leading NaNs become 0.'''
    idx = np.maximum.accumulate(np.where(np.isfinite(x), np.arange(len(x)), -1))
    return np.where(idx >= 0, x[np.maximum(idx, 0)], 0.0)


def channel_series(segments: list, name: str) -> np.ndarray:
    '''One column over all segments, NaNs forward filled.'''
    return np.concatenate([forward_fill(seg["cols"][name]) for seg in segments])


def tracking_series(segments: list, channel: str):
    '''Sent torque, applied torque and the rows where the glove renders torque, over all segments.'''
    return (channel_series(segments, f"glove_sent_{channel}"), channel_series(segments, f"glove_torque_{channel}"),
            np.concatenate([rendering(seg["cols"], channel) for seg in segments]))


def torque_tracking(segments: list, cap) -> dict:
    '''Per channel delay of applied after sent torque by cross-correlation, then the gain below the cap.'''
    dt = segments[0]["dt"]
    out = {}
    for channel in CHANNELS:
        sent, applied, valid = tracking_series(segments, channel)
        contact_rows = int(np.sum(valid & (sent > MIN_SENT)))
        if contact_rows < MIN_FIT_SAMPLES:
            out[channel] = {"samples": contact_rows, "delay_ms": None, "gain": None}
            continue
        a = np.where(valid, sent - sent[valid].mean(), 0.0)
        b = np.where(valid, applied - applied[valid].mean(), 0.0)
        lags = np.arange(int(MAX_LAG / dt) + 1)
        cc = np.array([np.dot(a[:len(a) - k], b[k:]) for k in lags]) / (np.linalg.norm(a) * np.linalg.norm(b))
        lag = int(lags[np.argmax(cc)])
        s, y = sent[:len(sent) - lag], applied[lag:]
        both = valid[:len(valid) - lag] & valid[lag:] & (s > MIN_SENT)
        linear = both & (s < SATURATION * cap) if cap is not None else both
        fit = {"slope": None, "offset": None, "r2": None}
        if linear.sum() >= MIN_FIT_SAMPLES:
            fit = linear_fit(s[linear], y[linear])
        out[channel] = {"samples": int(both.sum()), "samples_below_cap": int(linear.sum()),
                        "delay_ms": lag * dt * 1e3, "correlation": float(cc.max()),
                        "gain": fit["slope"], "offset": fit["offset"], "r2": fit["r2"],
                        "sent_above_cap_fraction": float(np.mean(s[both] >= SATURATION * cap)) if cap else None,
                        "rmse": float(np.sqrt(np.mean((y[both] - s[both]) ** 2)))}
    return out


def stats(x: np.ndarray) -> dict:
    '''Mean, std, median, p99 and max of finite values.'''
    x = x[np.isfinite(x)]
    if not len(x):
        return {"n": 0}
    return {"n": int(len(x)), "mean": float(x.mean()), "std": float(x.std()), "median": float(np.median(x)),
            "p99": float(np.percentile(x, 99)), "max": float(x.max())}


def timing(segments: list) -> dict:
    '''Sim loop period and step time, glove round trip and glove link health, times in ms.'''
    dt = segments[0]["dt"]
    period = np.concatenate([seg["cols"]["period"][1:] for seg in segments]) * 1e3
    step = np.concatenate([seg["cols"]["step_time"] for seg in segments]) * 1e3
    rtt = np.concatenate([seg["cols"]["glove_rtt"] for seg in segments])
    flags = np.concatenate([seg["cols"]["glove_flags"] for seg in segments])
    present = np.isfinite(flags)
    bits = flags[present].astype(int)
    on = np.concatenate([torque_on(seg["cols"]) for seg in segments])
    return {"target_period_ms": dt * 1e3,
            "period_ms": stats(period), "rate_hz": float(1e3 / np.mean(period)) if len(period) else None,
            "late_fraction": float(np.mean(period > 1.5 * dt * 1e3)) if len(period) else None,
            "step_time_ms": stats(step),
            "glove_rtt_ms": stats(rtt[rtt > 0]),
            "glove": {"rows": int(len(flags)), "rows_without_state": int(np.sum(~present)),
                      "fraction_without_state": float(np.mean(~present)),
                      "timeout_flag_fraction": float(np.mean((bits & STATE_TIMEOUT) > 0)) if len(bits) else None,
                      "fault_flag_fraction": float(np.mean((bits & STATE_FAULT) > 0)) if len(bits) else None,
                      "inactive_flag_fraction": float(np.mean((bits & STATE_KILL) > 0)) if len(bits) else None,
                      "torque_on_fraction": float(np.mean(on)),
                      "frame_loss": "not derivable from the log (no glove seq column); rows without state mean the "
                                    "link was silent longer than glove.timeout, the timeout flag means the glove saw "
                                    "no feedback for 50 ms"}}
