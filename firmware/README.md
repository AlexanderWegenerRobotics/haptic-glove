# firmware

ESP32-S3 glove controller, PlatformIO with the Arduino framework. Speaks the glove protocol (`protocol/glove_serial.md`) at 500 Hz on both USB ports.

## Build and flash

Open this `firmware` folder in VS Code (PlatformIO needs `platformio.ini` at the workspace root), set `upload_port` / `monitor_port` in `platformio.ini`, then Upload. If it hangs at `Connecting...`: hold BOOT, tap RESET, release BOOT.

The serial monitor shows binary frames now, not text. Use `sim/tools/glove_monitor.py` instead and close it before the next upload, both need the port.

## Pins

| Pin | Use |
|---|---|
| GPIO 5 | servo bus TX, through 1 kOhm to the servo DATA line |
| GPIO 6 | servo bus RX, directly on the servo DATA line |
| GPIO 7 | on/off button to GND (internal pull-up); `KILL_SWITCH_NC` picks normally open or normally closed |
| GPIO 13 | I2C SCL to the TCA9548A |
| GPIO 14 | I2C SDA to the TCA9548A |
| GPIO 48 | onboard RGB LED for status (38 on DevKitC-1 v1.1 boards) |

Servos: 3x XL330-M077-T on a 5 V supply whose GND is shared with the ESP. All DATA wires, the resistor end and GPIO 6 meet at the servo connector. Do not use the board pins labeled TX/RX (GPIO 43/44, UART0 to the USB bridge).

Pins, rates, torque limit, servo mapping, IMU channels and stub settings are in `src/config.h`.

IMUs: `IMU_TCA_CHANNELS` gives the TCA9548A channel of the palm, thumb, index and middle IMU (-1 not used). Find the channels with the `board_check` env (key `s` scans). With palm and thumb only, each is read at 250 Hz; index and middle halve that. `glove_monitor.py` shows the rate per IMU, the read time and the cycle busy time (servo exchange plus IMU read); if busy gets near 2 ms, set `IMU_EVERY_N_CYCLES = 2`.

## Files

- `src/main.cpp` fixed-rate loop, watchdog, LED
- `src/glove_mode.*` button state machine off -> calibrate -> active, calibration settling, tendon tension ramp and compensation ramp
- `src/friction_comp.*` gear friction compensation in the direction of motion from the servo velocity register
- `src/protocol.*` frames, CRC, parser
- `src/imu.*` LSM6DS3 IMUs behind the TCA9548A: set up at 416 Hz, ±2 g, ±2000 dps, I2C at 400 kHz; one IMU read per state period, the configured IMUs take turns; an IMU that fails `IMU_LOST_READS` reads in a row is dropped and retried once per `IMU_RETRY_MS`, so IMUs can be plugged in while running
- `src/torque_shaper.*` contact damping, slew limit and clamping of the host torque (parameters arrive in every feedback frame), soft start over `ENABLE_RAMP_S` whenever torque is enabled again (kill switch released, link back, fault cleared, sim engaged), so a finger closed deep into an object is not snapped open
- `src/dxl_bus.*` Dynamixel protocol 2.0 on the half-duplex bus without buffer chip (echo discarded, bulk reads, sync read/write)
- `src/servos_xl330.*` real servos: current mode, closure from position, resisting torque to goal current, no torque below open and a fade-in over the first 5 % of closure (`CLOSURE_FADE_IN`), so the push never switches on in one step; beyond closed it keeps pushing toward open, a tendon tension toward open at any closure (`CALIB_TENSION_NM` while calibrating, `TENDON_TENSION_NM` while active), which winds up slack when the hand opens, fade above 55 C, bus watchdog 100 ms, fault on a lost servo or hardware alert with automatic re-init or reboot
- `src/servos.h` servo interface, `src/servos_stub.*` stand-in without hardware: mass-spring-damper operator fingers (stiffness 0.5 Nm per unit closure, 5 Hz, damping ratio 0.7) closing and opening every 3 s, pushed back by the applied torque

## Status LEDs

Onboard RGB LED.

| LED | State |
|---|---|
| red fast blink | servo fault: a servo lost or reporting a hardware error, torque off until it recovers |
| red slow blink | servos not found yet, running the stub (retries every second) |
| red solid | glove off |
| orange fast blink | calibrating, waiting for the hand to hold still |
| orange solid | calibrated, press to engage |
| green solid | active, torque on, sim hand engaged |
| green slow blink | active, host connected, waiting (sim hand not engaged or stopped) |
| green short flash every 2 s | active, no host |

## Button and calibration

One button on GPIO 7 steps through three states:

1. **Off** at start: zero torque and no tendon tension, so the glove can be put on.
2. **Press: calibrate.** The tendons are pulled taut with `CALIB_TENSION_NM`. Hold the hand open and still; once all closures stay within `CALIB_STILL_CLOSURE` for `CALIB_SETTLE_S`, the positions are stored as closure 0. Presses before that are ignored.
3. **Press: active.** The tension ramps down to `TENDON_TENSION_NM` and the sim torque fades in over `ENABLE_RAMP_S`.
4. **Press: off.** Everything drops to zero at once.

The host sees every state but active as the `KILL` flag. A small two-contact button between GPIO 7 and GND works with `KILL_SWITCH_NC = false`. A broken button wire does not switch the glove off, so keep the VR UI emergency stop as the second way out. The IMU gyro bias is estimated by the sim from the samples it receives while the glove is calibrating (hand open and still), so the sim should be running when you press through calibrate.

## Friction compensation

Backdriving the XL330 gearbox is what tires the operator; back-EMF is already cancelled by the servo's current loop. While active, `friction_comp` adds a torque in the direction of motion from the servo's present velocity (low-passed at `FRICTION_VELOCITY_HZ`): `FRICTION_COULOMB_NM * tanh(w / FRICTION_SMOOTH_RAD_S) + FRICTION_VISCOUS_NMS * w`, clamped to `FRICTION_COMP_LIMIT_NM`. Closing feels lighter and the tendon is taken up faster when the hand opens. It ramps in with the state change and is zero while off, calibrating or on a fault.

Tuning, glove on and active, without the sim: raise `FRICTION_COULOMB_NM` in small steps (0.001 Nm) until moving the fingers feels light. Too much shows as the finger being pulled along or a horn creeping or buzzing on its own; then step back. Add `FRICTION_VISCOUS_NMS` only if fast movements still feel heavy.

## Servo setup

The servos need IDs 1-3, 1 Mbps and Return Delay 0 in their EEPROM (done once with the bench sketches `servo_id` and `servo_bus`). The firmware pings IDs 1-3 at boot and then every second until all three answer; until then it runs the stub and sets the STUB flag, so the servo supply can be switched on before or after the ESP. `USE_STUB = true` forces the stub.

Per channel in `config.h`: `SERVO_IDS` (channel order thumb, index, middle), `SERVO_CLOSE_DIR`, open position and `SERVO_RANGE_DEG`. Without the glove mechanics `SERVO_OPEN_AT_BOOT = true` takes the horn position at the moment the servos are found (ESP reset or servo supply on) as open, and closed is `SERVO_RANGE_DEG` further in the closing direction. `SERVO_TORQUE_NM_PER_A` is an estimate until measured. `SERVO_CURRENT_LIMIT_MA` should match the Current Limit in the servo EEPROM.

## Test with servos, without mechanics

1. Switch on the servo supply, put the glove on, press the button once and hold the hand open until the LED turns solid orange, then press again.
2. `python tools/glove_monitor.py --port COM4 --torque 0.05`: flags show no stub, closures follow the horns when turned by hand (0 at boot position, 1 after `SERVO_RANGE_DEG`). If a closure goes negative when closing, flip that channel's `SERVO_CLOSE_DIR`.
3. With torque on the horn pushes toward open; a free horn turns back to open and the push fades out over the last 5 % before it. Hold the horn and close it by hand to feel the push. `--torque 0` first to just check that closures follow the horns. Press the kill button: the push stops at once.
4. Sim with finger source `glove`: turn the horns to close the sim fingers on an object and feel the contact torque.

## Safety tests

Run each during contact with the sim running and check the log (`glove_torque_*`, `glove_flags`) afterwards.

| Test | Expected |
|---|---|
| Press the button while active | glove off: torque and tendon tension 0 within one cycle (after 30 ms debounce), red solid |
| Stop the sim (`s`) or close it | resisting torque 0 within 50 ms (feedback timeout), only the tendon tension stays while active, green slow blink or heartbeat |
| Reset the ESP or unplug its USB | servos stop within 100 ms (bus watchdog) |
| Unplug one servo's data or power | fault within 50 ms, all torque 0, red fast blink; plug it back in and it recovers by itself. A lost servo can make the servos after it in the ID order look lost as well, since sync read replies come in ID order. |

## Test without servos

```
cd sim
python tools/glove_monitor.py --port COM4 --torque 0.05
```

Prints rate, lost frames, round trip (mean, p99, max), closures and flags once per second. With the stub the closures settle torque / 0.5 lower while torque is on. Press the kill button and `torque on` should go away. `--out rtt.npy` saves all round trips.
