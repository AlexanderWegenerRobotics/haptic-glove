import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from haptic_sim.config import load_sim_config
from haptic_sim.tracking import TrackingSystem

UP_STEAMVR = np.array([0.0, 1.0, 0.0])
SAMPLES = 200


def mean_pose(tracking: TrackingSystem):
    '''Average device rotation and position over a short still hold.'''
    rots, positions = [], []
    while len(rots) < SAMPLES:
        with tracking.lock:
            device = tracking.device_pose
        if device is not None:
            rots.append(device[0])
            positions.append(device[1])
        time.sleep(0.005)
    u, _, vt = np.linalg.svd(np.mean(rots, axis=0))
    return u @ vt, np.mean(positions, axis=0)


def main() -> None:
    '''Measure the hand axes in the device frame from a palm-down hold and a slide along the fingers.'''
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--root", type=float, nargs=3, metavar=("FORWARD", "THUMB", "UP"),
                        help="hand root from the device origin in hand axes, m, prints wrist_offset")
    args = parser.parse_args()

    tracking = TrackingSystem(load_sim_config())
    tracking.start()
    try:
        input("hand flat, palm down, fingers forward, hold still, Enter")
        rot0, pos0 = mean_pose(tracking)
        input("slide the hand about 20 cm straight along the fingers, keep it flat, hold still, Enter")
        _, pos1 = mean_pose(tracking)
    finally:
        tracking.stop()

    up = rot0.T @ UP_STEAMVR
    moved = rot0.T @ (pos1 - pos0)
    forward = moved - np.dot(moved, up) * up
    forward /= np.linalg.norm(forward)
    thumb = np.cross(up, forward)
    print(f"moved {np.linalg.norm(pos1 - pos0) * 100:.1f} cm, {np.degrees(np.arcsin(abs(np.dot(moved, up)) / np.linalg.norm(moved))):.0f} deg off flat")
    print(f"device_forward: [{forward[0]:.3f}, {forward[1]:.3f}, {forward[2]:.3f}]")
    print(f"thumb side in device frame: [{thumb[0]:.3f}, {thumb[1]:.3f}, {thumb[2]:.3f}]")
    print(f"back of hand (up) in device frame: [{up[0]:.3f}, {up[1]:.3f}, {up[2]:.3f}]")
    if args.root:
        offset = np.column_stack([forward, thumb, up]) @ np.array(args.root)
        print(f"wrist_offset: [{offset[0]:.3f}, {offset[1]:.3f}, {offset[2]:.3f}]")


if __name__ == "__main__":
    main()
