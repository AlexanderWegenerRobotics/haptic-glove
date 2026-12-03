# Task 1: Vive tracker 6D with the glove (Dec 3, 2026)

Goal: the Vive Tracker 3.0 on the glove moves the sim hand in 6D while the glove drives the fingers and renders contact torque. Recorded on the Windows PC (SteamVR, one base station), glove on native USB (COM4), MuJoCo at 1 kHz, runs with the MuJoCo viewer and with the Unreal VR renderer.

## Setup

| Setting | Value |
|---|---|
| `tracking.device` | `tracker` |
| `tracking.yaw_from` | `device`, with `device_forward: [0.054, 0.998, 0.026]` |
| `tracking.wrist_offset` | `[0.020, -0.112, 0.039]` m (hand root in the tracker frame) |
| `session.lost_timeout` | 0.5 s (was 0.2 s) |
| `glove.torque_scale` | 0.04 Nm per unit of sim feedback (was 0.1) |
| `glove.torque_limit` | 0.075 Nm, equal to the firmware cap 500 mA x 0.15 Nm/A (was 0.2) |
| `contact_time` | ball_hard 0.003 s, ball_soft 0.04 s (was 0.015 s), blind balls the same |

Tracker axes, measured twice with `sim/tools/tracker_axes.py` (palm-down hold, then a 16 to 18 cm slide along the fingers, the two runs agree within 1.5 deg): fingers forward is tracker +y, thumb side +x, back of the hand -z. The mount is tilted about 13 deg about the finger axis, which the calibrated grip rotation absorbs. The default wand forward axis (-z) points up on this mount, so `yaw_from: device` needed the configurable forward axis. The wrist offset combines the measured 11 cm from the tracker back to the wrist crease with an estimated 3.5 cm toward the thumb and 3.5 cm down.

## Grasp and lift

Session `20261203_150639` (single_ball_hard, VR renderer): engaged without a release during the grasps, 1.6 % of rows untracked, four grasps in a row with thumb and fingers in contact while the hand moved up: 56 s (held 4.8 s, 9.7 cm), 63 s (2.6 s, 10.8 cm), 69 s (1.0 s, 5.0 cm), 71 s (1.2 s, 6.2 cm). The thumb now makes contact (13 to 21 s per run), it had none in the first evaluation with the hand fixed.

![grasp and lift](figures/grasp_lift.png)

Operator view of the same four lifts: [video/vr_grasp_lift_150639.mp4](video/vr_grasp_lift_150639.mp4) (22 s, cut from the Unreal session recording at log time 55 to 77 s, no audio).

![VR operator view](figures/vr_grasp_frame.png)

Grasping with only the MuJoCo viewer was harder (no clear lift in `20261203_150500`); with the headset the reach and grasp were intuitive.

## Torque scaling

Before (log `20261203_141836`, scale 0.1, limit 0.2 Nm) 19 % of the index and middle contact samples were sent above the 0.075 Nm cap. After the change, share of contact samples at the cap:

| Session | Object | Thumb | Index | Middle |
|---|---|---|---|---|
| 150639 | hard | 29 % | 4 % | 7 % |
| 152151 | soft | 0 % | 3 % | 5 % |
| 152339 | hard | 1 % | 6 % | 42 % |

Normal grasps stay below the cap; a firm squeeze of the hard ball reaches it, so the cap acts as the wall of the hard object. Below the cap the applied torque tracks the sent torque with gain 0.98 to 1.00, delay 10 to 11 ms and an offset of 0.005 Nm (tendon tension and friction compensation).

![torque tracking](figures/torque_tracking.png)

## Soft vs hard

With `contact_time` 0.015 s the soft ball felt the same as the hard one. The sim probe shows why: the sim finger is a position actuator in series with the contact, so the old soft ball was only about 2x softer than the hard one at the same closure. At 0.04 s it is about 5x softer and still lifts 9.8 cm in the probe.

![contact time probe](figures/contact_time_probe.png)

On the glove (sessions `20261203_152151` soft, `20261203_152339` hard, applied torque over closure from contact onset, fit below 95 % of the cap):

| Finger | Soft [Nm/closure] | Hard [Nm/closure] |
|---|---|---|
| thumb | 0.15 +- 0.05 (n 4) | 0.30 (n 1) |
| index | 0.09 +- 0.08 (n 15) | 0.77 +- 0.62 (n 6) |
| middle | 0.01 +- 0.09 (n 15) | 0.51 +- 0.16 (n 6) |

![soft vs hard stiffness](figures/soft_vs_hard_stiffness.png)

In open trials Alex could tell soft from hard, but not crisply. These are short and mixed squeezes; the stiffness numbers for the report come from the data session with slow 1 to 2 s squeezes.

Per-session curves: [soft](figures/stiffness_curves_soft.png), [hard](figures/stiffness_curves_hard.png).

## Timing

Session `20261203_150639` with Unreal on the same PC: sim period mean 1.001 ms, p99 1.65 ms, max 16.7 ms; glove round trip mean 2.17 ms, p99 2.56 ms (0.56 ms on the Mac). Two single stalls of 430 to 660 ms happened in other runs before engage, likely when the viewer window opens.

![timing](figures/timing.png)

## Limitations

- One base station: occlusions longer than 0.5 s release the hand, the operator resets with `r` and goes back to the rest spot.
- The thumb reaches the torque cap on firm hard squeezes (29 % of thumb contact samples in 150639).
- Grasps do not feel like a ball: three dorsal tendons only resist single finger closure, and the servo mounts lift under load.
- Applied torque is servo current times the estimated 0.15 Nm/A, not a measured fingertip force, and contains about 0.005 Nm of tension and friction compensation.
- The wrist offset is partly estimated (thumb and up components).

## Files

- `figures/`: `grasp_lift`, `soft_vs_hard_stiffness`, `contact_time_probe` from `make_figures.py`; the other figures are copied from `sim/tools/evaluate_session.py` output.
- `data/results_<session>.json`: evaluation results per session.
- `video/`: short clip from the Unreal operator recording. The full recordings (30 to 130 MB) stay in `logs/<session>/video_operator.mp4` with chapters per trial in `video_operator.json`.
- `make_figures.py`: regenerates the three own figures from `logs/` (the logs are not in git).
