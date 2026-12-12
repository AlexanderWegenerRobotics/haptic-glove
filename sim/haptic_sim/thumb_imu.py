import time

import numpy as np

PALM, THUMB = 0, 1
UP = np.array([0.0, 0.0, 1.0])
U32 = 1 << 32
MAX_GAP_S = 0.05


def hat(v: np.ndarray) -> np.ndarray:
    '''Skew-symmetric matrix of a 3-vector.'''
    return np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])


def so3_exp(v: np.ndarray) -> np.ndarray:
    '''Rotation matrix of a rotation vector (Rodrigues).'''
    theta = np.linalg.norm(v)
    k = hat(v)
    if theta < 1e-9:
        return np.eye(3) + k
    return np.eye(3) + np.sin(theta) / theta * k + (1.0 - np.cos(theta)) / theta**2 * k @ k


def so3_log(r: np.ndarray) -> np.ndarray:
    '''Rotation vector of a rotation matrix.'''
    theta = np.arccos(np.clip((np.trace(r) - 1.0) / 2.0, -1.0, 1.0))
    w = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]])
    if theta < 1e-6:
        return 0.5 * w
    if theta > np.pi - 1e-4:
        axis = np.sqrt(np.clip((np.diag(r) + 1.0) / 2.0, 0.0, None))
        axis *= np.where(w >= 0, 1.0, -1.0)
        return theta * axis / np.linalg.norm(axis)
    return theta / (2.0 * np.sin(theta)) * w


def tilt(accel: np.ndarray) -> np.ndarray:
    '''Body-to-world rotation that turns the measured gravity direction to world up, zero yaw.'''
    a = accel / np.linalg.norm(accel)
    axis = np.cross(a, UP)
    s = np.linalg.norm(axis)
    if s < 1e-9:
        return np.eye(3) if a[2] > 0 else np.diag([1.0, -1.0, -1.0])
    return so3_exp(axis / s * np.arctan2(s, a @ UP))


class Attitude:
    '''Orientation of one IMU: gyro integration with proportional accelerometer tilt correction (Mahony without integral term).'''

    def __init__(self, gain: float, gate: float):
        '''Set the tilt correction gain in 1/s and the accel norm window around 1 g in which it acts.'''
        self.gain, self.gate = gain, gate
        self.r = None
        self.t_us = None
        self.gyro = np.zeros(3)

    def update(self, gyro: np.ndarray, accel: np.ndarray, t_us: int) -> None:
        '''Advance with one bias-corrected gyro sample in rad/s and accel in g; a gap over MAX_GAP_S is skipped.'''
        self.gyro = gyro
        norm = np.linalg.norm(accel)
        if self.r is None:
            if norm > 0.5:
                self.r, self.t_us = tilt(accel), t_us
            return
        dt = ((t_us - self.t_us) % U32) * 1e-6
        self.t_us = t_us
        if dt <= 0.0 or dt > MAX_GAP_S:
            return
        w = gyro.copy()
        if abs(norm - 1.0) < self.gate:
            w += self.gain * np.cross(accel / norm, self.r.T @ UP)
        self.r = self.r @ so3_exp(w * dt)


class ThumbImu:
    '''Thumb closure from the rotation of the thumb IMU relative to the palm IMU, with two-pose calibration and open-hand reset.'''

    def __init__(self, gcfg: dict):
        '''Read the thumb_imu settings from the glove config.'''
        p = gcfg["thumb_imu"]
        self.p = p
        self.filters = [Attitude(p["filter_gain"], p["accel_gate"]) for _ in (PALM, THUMB)]
        self.bias = [np.zeros(3), np.zeros(3)]
        self.bias_sum = [np.zeros(3), np.zeros(3)]
        self.bias_n = [0, 0]
        self.bias_set = False
        self.was_calibrating = False
        self.seen = [-np.inf, -np.inf]
        self.r0 = None
        self.axis = None
        self.phi1 = None
        self.offset = np.eye(3)
        self.still_since = None
        self.locked = False
        self.resets = 0
        self.closure = np.nan
        self.closure_raw = np.nan

    @property
    def calibrated(self) -> bool:
        '''Open and pinch pose are both stored.'''
        return self.axis is not None

    def fresh(self, now: float) -> bool:
        '''Both IMUs delivered a sample within the stale time and have an orientation.'''
        return all(now - s < self.p["stale"] for s in self.seen) and all(f.r is not None for f in self.filters)

    def relative_raw(self) -> np.ndarray:
        '''Thumb orientation in the palm frame, R_PT = R_WP^T R_WT, without reset.'''
        return self.filters[PALM].r.T @ self.filters[THUMB].r

    def relative(self) -> np.ndarray:
        '''Thumb orientation in the palm frame after the open-hand resets.'''
        return self.relative_raw() @ self.offset

    def closure_of(self, r_pt: np.ndarray) -> float:
        '''Rotation from the open pose along the calibrated axis, scaled so the pinch pose is 1, clipped to [0, 1].'''
        return float(np.clip(self.axis @ so3_log(self.r0.T @ r_pt) / self.phi1, 0.0, 1.0))

    def update(self, samples: list, tendon: float, calibrating: bool, now: float) -> None:
        '''Run the filters on new (receive time, sample) pairs, collect the gyro bias while calibrating, apply the reset and update the closures.'''
        if calibrating and not self.was_calibrating:
            self.bias_sum, self.bias_n = [np.zeros(3), np.zeros(3)], [0, 0]
        for received, s in samples:
            if s.index not in (PALM, THUMB):
                continue
            if calibrating and np.linalg.norm(s.gyro) < self.p["bias_gyro_max"]:
                self.bias_sum[s.index] += s.gyro
                self.bias_n[s.index] += 1
            self.filters[s.index].update(s.gyro - self.bias[s.index], s.accel, s.t_us)
            self.seen[s.index] = received
        if self.was_calibrating and not calibrating:
            self._commit_bias()
        self.was_calibrating = calibrating
        if not (self.calibrated and self.fresh(now)):
            self.closure = self.closure_raw = np.nan
            self.still_since, self.locked = None, False
            return
        self._reset(tendon, now)
        self.closure = self.closure_of(self.relative())
        self.closure_raw = self.closure_of(self.relative_raw())

    def capture(self, step: str, now: float) -> dict | None:
        '''Store the open (R0) or pinch (R1) pose; after the pinch return the calibration for the session log.'''
        if not self.fresh(now):
            print("thumb imu: no recent samples from palm and thumb IMU")
            return None
        if step == "open":
            self.r0, self.offset, self.axis, self.phi1 = self.relative_raw(), np.eye(3), None, None
            print("thumb imu: open pose stored, now pinch and send p")
            return None
        if self.r0 is None:
            print("thumb imu: store the open pose first (o)")
            return None
        rot = so3_log(self.r0.T @ self.relative())
        phi = float(np.linalg.norm(rot))
        if phi < np.radians(self.p["min_angle"]):
            print(f"thumb imu: pinch only {np.degrees(phi):.1f} deg from open, need {self.p['min_angle']}; try again")
            return None
        self.axis, self.phi1 = rot / phi, phi
        if not self.bias_set:
            print("thumb imu: no gyro bias yet, press through the glove calibrate step while the sim runs")
        print(f"thumb imu calibrated: open to pinch {np.degrees(phi):.1f} deg about {np.round(self.axis, 2)}")
        return {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "r0": self.r0.tolist(), "axis": self.axis.tolist(),
                "phi1_deg": float(np.degrees(phi)), "bias_set": self.bias_set,
                "gyro_bias_dps": {"palm": np.degrees(self.bias[PALM]).tolist(),
                                  "thumb": np.degrees(self.bias[THUMB]).tolist()},
                "settings": dict(self.p)}

    def _commit_bias(self) -> None:
        '''Take the mean gyro of the calibrate step as bias if both IMUs delivered enough still samples.'''
        if min(self.bias_n) < self.p["bias_min_samples"]:
            print(f"thumb imu: gyro bias not updated, still samples palm {self.bias_n[PALM]} thumb {self.bias_n[THUMB]}")
            return
        self.bias = [self.bias_sum[i] / self.bias_n[i] for i in (PALM, THUMB)]
        self.bias_set = True
        print(f"thumb imu: gyro bias palm {np.round(np.degrees(self.bias[PALM]), 2)} "
              f"thumb {np.round(np.degrees(self.bias[THUMB]), 2)} deg/s")

    def _reset(self, tendon: float, now: float) -> None:
        '''Pull R_PT back to R0 while the tendon says open, both IMUs are still and the IMU closure is small.'''
        still = (np.isfinite(tendon) and tendon < self.p["reset_closure"]
                 and all(np.linalg.norm(f.gyro) < self.p["reset_gyro"] for f in self.filters)
                 and self.closure_of(self.relative()) < self.p["reset_max_imu"])
        if not still:
            self.still_since, self.locked = None, False
            return
        self.still_since = now if self.still_since is None else self.still_since
        if now - self.still_since < self.p["reset_still"]:
            return
        self.offset = self.relative_raw().T @ self.r0
        if not self.locked:
            self.resets += 1
            self.locked = True


_thumbs: dict = {}


def thumb_imu_for(link, gcfg: dict) -> ThumbImu:
    '''Return the thumb estimator of a glove link, kept with the link across scene rebuilds.'''
    if id(link) not in _thumbs:
        _thumbs[id(link)] = ThumbImu(gcfg)
    return _thumbs[id(link)]
