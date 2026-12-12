# Haptic Glove

Force-feedback glove for dexterous teleoperation. The operator's hand drives a simulated robot hand in MuJoCo, and when the simulated fingers touch an object, servo-driven tendons on the back of the hand resist closing the thumb, index and middle finger. This way grasp force can be felt instead of only guessed from the video.

![System overview](docs/figures/system_overview.png)

## How it works

| Part | Runs on | Rate | Role |
|---|---|---|---|
| `firmware/` | ESP32-S3, 3x Dynamixel XL330, LSM6DS3 IMUs | 500 Hz | Reads finger closure from the servos and the IMUs, applies the feedback torque in current mode, handles all safety |
| `sim/` | Python + MuJoCo | 1 kHz | Hand and scene simulation, contact torque per finger, wrist pose from a Vive Tracker, logging |
| `rendering/HapticGlove/` | Unreal Engine (Windows) | headset rate | Operator view in VR, gaze and voice commands, session video |

The glove is the clock. It sends a state frame at 500 Hz, and the sim answers every frame with the latest torques and echoes its timestamp, so the glove measures the round trip itself (about 2 ms over USB). The firmware does not apply the sim torque directly: it adds contact damping, a slew limit, a clamp and a soft start after torque is re-enabled, so a finger that is closed deep into an object is not snapped open.

The thumb tendon runs around the side of the hand, so it barely changes length during opposition. That's why the thumb closure can also come from the rotation of a thumb IMU relative to a palm IMU (`glove.thumb_source: tendon | imu | max`), calibrated with an open and a pinch pose per session. Details are in [`sim/README.md`](sim/README.md).

![Operator view in VR](docs/results/2026-12-03_task1_tracker_6d/figures/vr_grasp_frame.png)

*Operator view in VR while grasping the ball with the glove and the tracker.*

## Safety

Every failure ends in zero torque, and this is handled on the glove, not on the host.

| Event | Response |
|---|---|
| Glove button pressed while active | Torque and tendon tension off within one cycle |
| Sim stopped or link lost | Resisting torque off within 50 ms (feedback timeout) |
| ESP reset or USB unplugged | Servos stop within 100 ms (servo bus watchdog) |
| Servo lost or hardware alert | Fault, all torque off, automatic re-init |

Above 55 C servo temperature the torque fades out. Without servos the firmware runs a stub with simulated fingers, so the full loop can also be tested on a bare ESP32.

## Getting started

```
cd sim
pip install -r requirements.txt
mjpython -m haptic_sim --fingers glove --pose viewer --port /dev/cu.usbmodemXXXX   # macOS
python -m haptic_sim --fingers glove --pose vive --port COM4                       # Windows with SteamVR
```

- Firmware build, pins, button states and bench tests: [`firmware/README.md`](firmware/README.md)
- Sim setup, input sources, tracking calibration, commands and logs: [`sim/README.md`](sim/README.md)
- Without hardware: set `glove.transport: udp` and run `python tools/fake_glove.py` next to the sim
- Glove alone (rate, round trip, IMU rates): `python tools/glove_monitor.py --port <port>`

## Protocols

- [`protocol/glove_serial.md`](protocol/glove_serial.md): glove and sim, binary frames with CRC over USB serial (state, feedback, IMU samples)
- [`protocol/unreal_udp.md`](protocol/unreal_udp.md): sim and renderer, state at 250 Hz, scene description, commands back

## Repository layout

```
firmware/              ESP32-S3 firmware (PlatformIO, Arduino framework) and bench sketches
sim/                   MuJoCo simulation and tools (glove monitor, fake glove, evaluation, plots)
rendering/             Unreal Engine project for the operator view, UI icons
config/                Sim settings, object library, scenes
protocol/              Wire protocols between glove, sim and renderer
docs/                  Figures, concept drawings, result notes, references
```

## License

MIT, see [LICENSE](LICENSE).
