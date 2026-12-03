import glob
import json
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
LOGS = REPO / "logs"
FIG = HERE / "figures"
CHANNELS = ("thumb", "index", "middle")
COLORS = {"thumb": "#257de0", "index": "#f47230", "middle": "#00b894", "soft": "#257de0", "hard": "#f47230"}
GRASP_SESSION = "20261203_150639"
SOFT_SESSION = "20261203_152151"
HARD_SESSION = "20261203_152339"
PROBE_TIMES = {"hard, 0.003 s": 0.003, "soft old, 0.015 s": 0.015, "soft new, 0.04 s": 0.04}


def style(ax) -> None:
    '''Recessive grid and spines.'''
    ax.grid(alpha=0.25, linewidth=0.6)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def load_log(session: str):
    '''Rows and a column getter of the first scene log of a session.'''
    z = np.load(glob.glob(str(LOGS / session / "*.npz"))[0], allow_pickle=True)
    data, fields = z["data"], list(z["fields"])
    return data, lambda name: data[:, fields.index(name)]


def grasp_lift() -> None:
    '''Hand height and finger contacts over the four lifts in a row.'''
    data, col = load_log(GRASP_SESSION)
    t = np.arange(len(data)) / 1000.0
    window = (t > 50) & (t < 76)
    fig, (ax_z, ax_c) = plt.subplots(2, 1, figsize=(8, 4.2), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    z = col("tracked_z")
    ax_z.plot(t[window], 100 * (z[window] - np.nanmin(z[window])), color="#257de0", linewidth=1.5)
    ax_z.set_ylabel("hand height [cm]")
    style(ax_z)
    for i, ch in enumerate(CHANNELS):
        on = (col("contact_" + ch) > 0) & window
        ax_c.fill_between(t, i + 0.1, i + 0.9, where=on, color=COLORS[ch], linewidth=0, step="mid")
    ax_c.set_yticks([0.5, 1.5, 2.5], CHANNELS)
    ax_c.set_ylim(0, 3)
    ax_c.set_xlabel("time [s]")
    ax_c.set_title("finger contact", fontsize=9, loc="left")
    style(ax_c)
    fig.tight_layout()
    fig.savefig(FIG / "grasp_lift.png", dpi=150)


def slopes() -> None:
    '''Rendered stiffness per grasp for the soft and the hard ball.'''
    fig, ax = plt.subplots(figsize=(6, 3.6))
    for k, (label, session) in enumerate((("soft", SOFT_SESSION), ("hard", HARD_SESSION))):
        res = json.loads((LOGS / session / "evaluation" / "results.json").read_text())
        for i, ch in enumerate(CHANNELS):
            s = np.array([g["slope_applied"] for g in res["grasps"] if g["channel"] == ch and g["slope_applied"] is not None])
            x = i + (k - 0.5) * 0.3
            ax.scatter(np.full(len(s), x) + np.random.default_rng(0).uniform(-0.05, 0.05, len(s)), s, s=18,
                       color=COLORS[label], alpha=0.6, label=label if i == 0 else None)
            if len(s):
                ax.hlines(s.mean(), x - 0.1, x + 0.1, color="#333333", linewidth=2)
    ax.set_xticks(range(3), CHANNELS)
    ax.set_ylabel("applied torque / closure [Nm]")
    ax.axhline(0, color="#999999", linewidth=0.8)
    ax.legend(frameon=False)
    style(ax)
    fig.tight_layout()
    fig.savefig(FIG / "soft_vs_hard_stiffness.png", dpi=150)


def probe() -> None:
    '''Sim feedback over commanded closure past contact for the soft ball at several contact times.'''
    sys.path.insert(0, str(REPO / "sim"))
    sys.path.insert(0, str(REPO / "sim" / "tools"))
    from haptic_sim.config import CONFIG_DIR, load_object_library, load_scene, load_sim_config
    from haptic_sim.hand import make_hand
    from haptic_sim.scene import build_model
    from probe_grasp import probe_object

    cfg = load_sim_config()
    lib = load_object_library(cfg["objects"])
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.2), sharey=True)
    for (label, ct), color in zip(PROBE_TIMES.items(), ("#f47230", "#9c9c9c", "#257de0")):
        lib["ball_soft"].contact_time = ct
        scene = load_scene(CONFIG_DIR / "scenes/single_ball_soft.yaml", lib)
        model = build_model(cfg, scene)
        rows, _ = probe_object(model, make_hand(model, cfg), "dexterous", scene.objects[0])
        for i, ch in enumerate(CHANNELS):
            fb = rows[:, 4 + i]
            on = np.argmax(fb > 0.02)
            axes[i].plot(rows[on:, 0] - rows[on, 0], fb[on:], color=color, linewidth=2, label=label)
    for i, ch in enumerate(CHANNELS):
        axes[i].set_title(ch, fontsize=10)
        axes[i].set_xlabel("closure past contact")
        axes[i].set_xlim(0, 0.5)
        style(axes[i])
    axes[0].set_ylabel("sim feedback [Nm]")
    axes[-1].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "contact_time_probe.png", dpi=150)


def main() -> None:
    '''Render all figures of this result into figures/.'''
    FIG.mkdir(exist_ok=True)
    grasp_lift()
    slopes()
    probe()


if __name__ == "__main__":
    main()
