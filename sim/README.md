# sim

MuJoCo simulation of the hand and scene. Python, physics in its own thread at 1 kHz, optional MuJoCo viewer on the main thread.

## Setup

```
cd sim
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Python 3.11+ recommended (high resolution sleep on Windows).

## Run

```
mjpython -m haptic_sim           # macOS, viewer needs mjpython
python -m haptic_sim             # Windows / Linux
```

Useful overrides:

```
--scene scenes/random_three.yaml
--hand parallel_jaw
--fingers script                 # automatic open/close cycle
--pose fixed                     # hand stays at start pose
--pose vive --fingers trigger    # SteamVR wand or tracker (Windows)
--fingers glove                  # haptic glove or tools/fake_glove.py
--port /dev/cu.usbmodem14201     # glove serial port, overrides glove.port
--headless --duration 10
--no-record
```

## Viewer controls

- Fingers (`finger_source: viewer`): Control panel sliders on the right, one per actuator.
- Wrist (`pose_source: viewer`): double-click the green target sphere, then Ctrl + right-drag to move, Ctrl + left-drag to rotate.

## Tracking (SteamVR, Windows)

`pose_source: vive` reads the wand or Vive Tracker through pyopenvr as a background app, so it runs next to Unreal. SteamVR must be running. `finger_source: trigger` closes all fingers with the wand trigger. Device, polling rate, wrist offset and button mapping are under `tracking:` in `sim.yaml`.

Calibration maps SteamVR space into the sim world and the way you hold the device onto the hand. Hold the hand where it should rest, palm down and fingers forward like the sim hand, look forward (or set `yaw_from: device` and point the wand forward) and run calibrate: the wrist lands on `start_pose` in position and orientation, the forward direction becomes +x, and hand and objects go back to the start like a reset, so the ghost sits on the sim hand and engages at once. It is saved to `config/calibration.yaml` (not in git). Redo it after moving the base station, redoing the SteamVR room setup or switching between wand and tracker.

Vive Tracker on the glove: `device: tracker`, `yaw_from: device` with `device_forward` set to the tracker axis that points along the fingers, and `wrist_offset` the hand root (wrist crease, middle of the palm width, mid palm thickness) in the tracker frame. `python tools/tracker_axes.py` measures both axes from a palm-down hold and a 20 cm slide along the fingers; `--root FORWARD THUMB UP` converts a ruler measurement from the tracker base to the hand root (m, hand axes) into `wrist_offset`. For the current mount: forward is tracker +y, thumb side +x, back of the hand -z. The tracker has no buttons, so set all `tracking.buttons` to `none` and use the terminal.

Each run starts in waiting: the sim hand holds still and a blue ghost shows the tracked hand. Bring the ghost onto the sim hand (within `engage_distance` and `engage_angle`) to engage. Tracking loss longer than `lost_timeout` releases the hand back to waiting.

## Commands

Type in the terminal and press Enter, or use the wand buttons (mapping in `tracking.buttons`):

| Key | Default button | Command |
|---|---|---|
| r | menu | reset same: objects and hand back to the start, back to waiting |
| n | grip | reset new: new random draw (new scene id), viewer reopens |
| c | trackpad | calibrate now, `c 5` after a 5 s countdown (both hands busy) |
| s | | stop: freeze hand and fingers until resume |
| g | | resume: leave stop, engage again |
| h | | switch hand (rebuilds the scene) |
| o | | thumb IMU: store the open pose |
| p | | thumb IMU: store the pinch pose |
| q | | quit |

### Run order with the glove and the tracker

1. SteamVR running, tracker green; optionally start the Unreal renderer.
2. `python -m haptic_sim` (or with `--scene ...`), wait for `glove connected`.
3. Glove button: calibrate (hand open and still until `glove calibrated`), then press again for active.
4. Type `c 5`, put the hand on the rest spot palm down with the fingers forward and hold it until `calibrate: yaw ...`. The ghost lands on the sim hand and it prints `engaged`; torque is only on from here.
5. Grasp. After a release (`tracking lost, hand released`) or between trials type `r` and put the hand back on the rest spot to engage again.
6. Glove button press switches the glove off at any time; `s` stops the sim hand.

The glove calibration only zeroes the finger closures and the tracking calibration only aligns the hand pose, so they are independent, but doing the glove first means the fingers are open and live when the hand engages.

The renderer sends the same commands as JSON on UDP 9872 (`protocol/unreal_udp.md`), e.g. calibrate with a countdown so the operator can look forward first.

## Config

- `config/sim.yaml` rates, hand type, input sources, tracking, session, recording
- `config/objects.yaml` object library (shape, size, mass, contact softness)
- `config/scenes/*.yaml` environment, table, slots, and objects or a random sample (`single_ball_soft`, `single_ball_hard` for stiffness, `blind_ball` for the blind test)

Contact softness is set by `contact_time`. MuJoCo contacts are mass-normalized, so the felt stiffness also depends on object mass. Use `tools/probe_grasp.py` to measure what an object actually feels like.

## Outputs

Every start of the sim is one session with its own folder `logs/<YYYYmmdd_HHMMSS>/`:

- `session.json` config, segment list (with `ended_by`: stop, reset_new, quit, ...) and the trial table (trial number, segment, wall clock start and end), rewritten after every segment
- `scene_<nn>_<id>.json` scene description for the renderer
- `scene_<nn>_<id>.npz` per-step log (`data`, `fields`, `meta`), one per scene, split at every stop: the stop command writes the segment so far (in the background), nothing is logged while stopped, and resume starts `scene_<nn>_<id>_2.npz`, `_3`, ...; glove columns are part of these rows; `thumb_tendon`, `thumb_imu` and `thumb_imu_raw` are the thumb closure from the tendon, from the IMUs and from the IMUs without the open-hand reset, logged whatever `thumb_source` is (NaN without glove or before the IMU calibration), while `cmd_thumb` is the closure the sim used; `trial` counts resets across the whole session (a new scene or hand also starts a new trial), `mode` is 0 waiting / 1 engaged, `tracked_*` is the tracked wrist pose (NaN while not tracked), `wall` is Unix time
- `video_<stream>.mp4` and `video_<stream>.json` from Unreal: the operator view with game audio and microphone, one chapter per trial; the json maps frames to Unix time, trial and sim time; Unreal closes the take when the sim is stopped and starts a new one on resume (`video_<stream>_2.mp4`, ...)

## Unreal stream

While running, the sim streams state over UDP (`unreal:` in `sim.yaml`, `--no-unreal` to turn off). Packet layout: `protocol/unreal_udp.md`. Without Unreal, check the stream with:

```
python tools/udp_listen.py
```

## Glove

`finger_source: glove` (or `--fingers glove`) takes the closures from the glove and sends the per-channel feedback back as servo torque (`torque_scale`, `torque_limit` under `glove:` in `sim.yaml`). Torque is only enabled while the hand is engaged and not stopped. The glove button state comes with every frame: while the glove is off or calibrating the sim hand stays open and the terminal prints each change (off, calibrating, calibrated, active). Protocol: `protocol/glove_serial.md`, firmware: `firmware/`.

Without hardware, set `glove.transport: udp` and run the fake glove next to the sim:

```
python tools/fake_glove.py                   # k + Enter kill switch, q + Enter quit
```

It closes and opens the hand every 3 s and gives way to the rendered torque like a compliant operator (mass-spring-damper finger, same model and torque shaping as the firmware stub). `--delay-ms 1.7` gives the ~2 ms round trip of the real USB link, `--natural-hz 50` a nearly massless finger as a worst case for stability.

Stability knobs under `glove:` in `sim.yaml`: `filter_hz` low-passes the feedback in the sim, `damping` and `slew_rate` are applied on the glove and sent with every feedback frame. Defaults (filter off, damping 0, 50 Nm/s) are set for the real XL330s: the offline values tuned with the fake glove (15 Hz, 10 Nm/s) added about 20 ms between contact and servo torque. Add filtering back if the real glove chatters. The finger actuators are tuned to follow the glove closure within 3-5 ms (low armature, light damping, stiff joint couplings); the old values (armature 0.0005, kv 0.2) lagged 22-34 ms and made contact bounce. Run logs contain `glove_sent_*` (torque sent), `glove_torque_*` (torque the glove applies), `glove_rtt` (ms) and `glove_flags`; `tools/plot_log.py` shows them in an extra row. To test the ESP32 alone (rate, loss, round trip), without the sim:

```
python tools/glove_monitor.py --port COM4
```

## Thumb from IMUs

The tendon barely sees thumb opposition, so the thumb closure can also come from the palm and thumb IMUs (`glove.thumb_source: tendon | imu | max`, default tendon). The torque on the thumb still acts through the tendon servo. Code: `haptic_sim/thumb_imu.py`, settings under `glove.thumb_imu`.

- Orientation per IMU: gyro integration with proportional accelerometer tilt correction (Mahony without integral term, `filter_gain`), only while |accel| is near 1 g. No magnetometer, so the yaw of the two IMUs drifts apart.
- Gyro bias: estimated in the sim from the samples received while the glove is in its calibrate step (LED orange blinking, hand open and still), so start the sim before pressing the glove button.
- Relative rotation R_PT = R_WP^T R_WT. Two-pose calibration in the terminal: hand open, `o`; pinch thumb to index, `p`. The rotation between the two, R0^T R1, gives the axis u and angle phi1, and the closure is c = clip(u . log(R0^T R_PT) / phi1, 0, 1). Redo it every session (the IMUs sit on Velcro); it is stored as `thumb_imu` in `session.json`.
- Drift: while the tendon says the thumb is open (`reset_closure`), both IMUs are still (`reset_gyro`) for `reset_still` and the IMU closure is below `reset_max_imu`, R_PT is pulled back to R0. The last condition keeps an opposed but tendon-open thumb from being reset during a grasp.
- With `imu` or `max` the thumb falls back to the tendon while the IMU closure is not available (not calibrated, or no samples for `stale`); the terminal prints the switch.

Recording for the report: one session with `thumb_source: tendon` and one with `imu`, both on `scenes/single_ball_soft.yaml`, 20 grasps, hand open and still for about a second between grasps, then `python results/extract_thumb.py --tendon ../logs/<session> --imu ../logs/<session>`.

## Evaluation

```
python tools/evaluate_session.py ../logs/<session>              # writes ../logs/<session>/evaluation/
python tools/evaluate_session.py ../logs/<session> --out figs/
```

Turns a session folder into the report figures (PDF and PNG, sized for a standard LaTeX article), `grasps.csv`, `stiffness.csv` and `results.json`:

- Grasps: per channel, contact episodes from `feedback_*` while engaged and while the glove renders torque (torque-on flag, closure past `CLOSURE_FADE_IN`); gaps under 0.1 s are merged, touches under 0.2 s dropped.
- Rendered stiffness (`stiffness_curves`, `stiffness_slopes`): applied torque over closure from contact onset to peak closure, linear fit below 95 % of the applied torque cap, mean and std per object type. The object type comes from the segment's scene; scenes with several object types are labelled mixed, so record stiffness with `scenes/single_ball_soft.yaml` and `scenes/single_ball_hard.yaml`.
- Torque tracking (`torque_tracking`): delay of applied after sent torque by cross-correlation, gain and offset (tendon tension) below the cap. The cap is `SERVO_CURRENT_LIMIT_MA` times `SERVO_TORQUE_NM_PER_A`, read from `firmware/src/config.h` (0.075 Nm today, while the host sends up to `torque_limit`).
- Timing (`timing`): sim loop period and glove round trip with mean, p99 and max. Glove frame loss is not in the log (no glove seq column); rows without glove state and the timeout flag are reported instead.
- Applied torque is servo current times the estimated `SERVO_TORQUE_NM_PER_A`, not a measured fingertip force; this note is in `results.json` and in the figure labels.

## Blind test

Two balls that look the same and only differ in `contact_time` (`ball_blind_soft`, `ball_blind_hard`: same size, mass and colour, `deformable: false`). `scenes/blind_ball.yaml` draws one of them at random at every start and every reset_new. Start the sim with it (Unreal on or `unreal.enabled: true`, the runner uses the command port), then the runner in a second terminal:

```
python -m haptic_sim --fingers glove --scene scenes/blind_ball.yaml   # mjpython on macOS
python tools/blind_test.py --trials 20
```

Each trial sends reset_new on UDP 9872 and reads the new draw from the scene json in the newest session folder. The operator grasps and says soft or hard, the experimenter types `s` or `h` (`r` redraws without answering, `q` ends early and saves). The truth is printed only at the end with accuracy and a one-sided binomial p-value against chance; `blind_test_<time>.json` and `.csv` go into the session folder and `evaluate_session.py` picks them up. The sim terminal prints the object id of every draw, so keep it out of the operator's view.

## Tools

```
python tools/probe_grasp.py --scene scenes/default.yaml --hand dexterous
```

Grasps and lifts each object and plots feedback over commanded closure.

```
python tools/plot_log.py                     # newest log in logs/
python tools/plot_log.py logs/run_x.npz --out plot.png
```

Plots command vs measured closure, feedback and contact force per channel, plus loop timing.
