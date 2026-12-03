from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from eval_metrics import MIN_SENT, tracking_series
from haptic_sim.hand import CHANNELS

WIDTH = 4.8
APPLIED_LABEL = "applied torque [Nm]\n(current x est. constant)"
STYLE = {"font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8, "legend.fontsize": 7, "xtick.labelsize": 7,
         "ytick.labelsize": 7, "axes.grid": True, "grid.alpha": 0.3, "lines.linewidth": 0.8,
         "pdf.fonttype": 42, "savefig.bbox": "tight"}


def save(fig, out: Path, name: str) -> list:
    '''Write a figure as PDF and PNG and close it.'''
    paths = [out / f"{name}.pdf", out / f"{name}.png"]
    fig.savefig(paths[0])
    fig.savefig(paths[1], dpi=200)
    plt.close(fig)
    return [str(p) for p in paths]


def object_colors(grasp_list: list) -> dict:
    '''Fixed colour per object label.'''
    return {obj: f"C{k}" for k, obj in enumerate(dict.fromkeys(g["object"] for g in grasp_list))}


def stiffness_curves(grasp_list: list, out: Path) -> list:
    '''Applied torque over closure on the loading part of every grasp, one panel per channel.'''
    colors = object_colors(grasp_list)
    fig, axes = plt.subplots(1, 3, figsize=(WIDTH, 1.9), sharey=True)
    for ax, channel in zip(axes, CHANNELS):
        shown = set()
        for g in grasp_list:
            if g["channel"] != channel or "loading" not in g:
                continue
            x, y = g["loading"]
            ax.plot(x, y, color=colors[g["object"]], alpha=0.6, label=None if g["object"] in shown else g["object"])
            shown.add(g["object"])
        ax.set_title(channel)
        ax.set_xlabel("closure [0-1]")
    axes[0].set_ylabel(APPLIED_LABEL)
    handles = {h.get_label(): h for ax in axes for h in ax.get_lines() if not h.get_label().startswith("_")}
    if handles:
        fig.legend(handles.values(), handles.keys(), loc="lower center", ncol=min(3, len(handles)),
                   bbox_to_anchor=(0.5, 1.0), frameon=False)
    fig.tight_layout()
    return save(fig, out, "stiffness_curves")


def stiffness_slopes(grasp_list: list, out: Path) -> list:
    '''Fitted stiffness per grasp with mean and std per object, one panel per channel.'''
    colors = object_colors(grasp_list)
    objects = list(colors)
    fig, axes = plt.subplots(1, 3, figsize=(WIDTH, 1.9), sharey=True)
    rng = np.random.default_rng(0)
    for ax, channel in zip(axes, CHANNELS):
        for k, obj in enumerate(objects):
            slopes = np.array([g["slope_applied"] for g in grasp_list if g["channel"] == channel
                               and g["object"] == obj and np.isfinite(g["slope_applied"])])
            if not len(slopes):
                continue
            ax.scatter(k + rng.uniform(-0.12, 0.12, len(slopes)), slopes, s=8, color=colors[obj], alpha=0.7)
            std = slopes.std(ddof=1) if len(slopes) > 1 else 0.0
            ax.errorbar(k + 0.3, slopes.mean(), yerr=std, fmt="_", color="k", capsize=2, markersize=8)
        ax.set_xticks(range(len(objects)), [str(k + 1) for k in range(len(objects))])
        ax.set_xlim(-0.6, len(objects) - 0.2)
        ax.set_title(channel)
        ax.set_xlabel("object")
    axes[0].set_ylabel("stiffness [Nm per closure]")
    fig.text(0.5, -0.02, "   ".join(f"{k + 1}: {obj}" for k, obj in enumerate(objects)), ha="center", va="top",
             fontsize=7)
    fig.tight_layout()
    return save(fig, out, "stiffness_slopes")


def torque_tracking(segments: list, tracking: dict, cap, out: Path, excerpt: float = 3.0) -> list:
    '''Sent vs applied torque: scatter with fitted gain and a time excerpt around the largest command.'''
    dt = segments[0]["dt"]
    fig, axes = plt.subplots(2, 3, figsize=(WIDTH, 3.6))
    for k, channel in enumerate(CHANNELS):
        sent, applied, valid = tracking_series(segments, channel)
        r = tracking[channel]
        ax = axes[0, k]
        ax.set_title(channel)
        ax.set_xlabel("sent torque [Nm]")
        if r.get("delay_ms") is None:
            ax.text(0.5, 0.5, "no contact", ha="center", va="center", transform=ax.transAxes)
            axes[1, k].set_visible(False)
            continue
        lag = int(round(r["delay_ms"] / 1e3 / dt))
        s, y = sent[:len(sent) - lag], applied[lag:]
        contact = valid[:len(valid) - lag] & valid[lag:] & (s > MIN_SENT)
        ax.scatter(s[contact][::5], y[contact][::5], s=1, alpha=0.2, color="C0", rasterized=True)
        top = max(s.max(), 1e-3)
        ax.plot([0, top], [0, top], "k--", lw=0.6, label="ideal")
        if cap is not None:
            ax.axhline(cap, color="0.5", lw=0.6, ls=":", label="cap")
        if r.get("gain") is not None:
            end = min(top, cap) if cap is not None else top
            ax.plot([0, end], [r["offset"], r["offset"] + r["gain"] * end], color="C3",
                    label=f"gain {r['gain']:.2f}\ndelay {r['delay_ms']:.0f} ms")
        ax.legend(loc="upper left", frameon=False, fontsize=6)
        width = int(excerpt / dt)
        density = np.convolve((valid & (sent > MIN_SENT)).astype(float), np.ones(width), mode="valid")
        start = int(np.argmax(density))
        sel = slice(start, start + width)
        t = np.arange(len(sent[sel])) * dt
        axes[1, k].plot(t, np.where(valid[sel], sent[sel], np.nan), label="sent")
        axes[1, k].plot(t, np.where(valid[sel], applied[sel], np.nan), label="applied")
        axes[1, k].set_xlabel("time [s]")
    axes[0, 0].set_ylabel(APPLIED_LABEL)
    axes[1, 0].set_ylabel("torque [Nm]")
    for ax in axes[1]:
        if ax.get_visible() and ax.lines:
            ax.legend(loc="upper right", frameon=False)
            break
    fig.tight_layout()
    return save(fig, out, "torque_tracking")


def timing(segments: list, result: dict, out: Path) -> list:
    '''Histograms of the sim loop period and the glove round trip with mean, p99 and max.'''
    period = np.concatenate([seg["cols"]["period"][1:] for seg in segments]) * 1e3
    rtt = np.concatenate([seg["cols"]["glove_rtt"] for seg in segments])
    rtt = rtt[np.isfinite(rtt) & (rtt > 0)]
    fig, axes = plt.subplots(1, 2, figsize=(WIDTH, 1.9))
    for ax, values, key, label in ((axes[0], period, "period_ms", "sim loop period [ms]"),
                                   (axes[1], rtt, "glove_rtt_ms", "glove round trip [ms]")):
        s = result[key]
        if not s.get("n"):
            ax.text(0.5, 0.5, "no data", ha="center", va="center", transform=ax.transAxes)
            continue
        ax.hist(values, bins=100, color="C0")
        ax.set_yscale("log")
        ax.set_xlabel(label)
        ax.set_title(f"mean {s['mean']:.2f}, p99 {s['p99']:.2f}, max {s['max']:.2f} ms")
    axes[0].set_ylabel("samples")
    fig.tight_layout()
    return save(fig, out, "timing")


def all_figures(segments: list, grasp_list: list, tracking: dict, timing_result: dict, cap, out: Path) -> list:
    '''Write every report figure into out.'''
    plt.rcParams.update(STYLE)
    return (stiffness_curves(grasp_list, out) + stiffness_slopes(grasp_list, out)
            + torque_tracking(segments, tracking, cap, out) + timing(segments, timing_result, out))
