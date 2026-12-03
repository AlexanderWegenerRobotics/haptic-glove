import argparse
import csv
import json
import socket
import sys
import time
from math import comb
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from haptic_sim.config import CONFIG_DIR, load_sim_config

ANSWERS = {"s": "soft", "h": "hard"}
PROMPT = "[s] soft, [h] hard, [r] redraw without answering, [q] quit: "


def p_value(correct: int, trials: int) -> float:
    '''One-sided binomial probability of at least this many correct answers when guessing at chance (p = 0.5).'''
    return sum(comb(trials, k) for k in range(correct, trials + 1)) / 2 ** trials if trials else float("nan")


def newest_session(logs: Path) -> Path:
    '''Newest session folder, which is the one of the running sim.'''
    sessions = sorted(p for p in logs.iterdir() if (p / "session.json").exists())
    if not sessions:
        raise FileNotFoundError(f"no session in {logs}, start the sim first")
    return sessions[-1]


def truth_of(description: dict) -> tuple[str, str]:
    '''Object type and soft or hard from a blind scene with exactly one object.'''
    objects = description["objects"]
    if len(objects) != 1:
        raise ValueError(f"blind scene needs exactly one object, got {len(objects)}; run the sim with "
                         "--scene scenes/blind_ball.yaml")
    kind = objects[0]["type"].rsplit("_", 1)[-1]
    if kind not in ("soft", "hard"):
        raise ValueError(f"object type '{objects[0]['type']}' does not end in _soft or _hard")
    return objects[0]["type"], kind


class SimCommands:
    '''Sends JSON commands to the sim command port and waits for the scene the sim writes into the session folder.'''

    def __init__(self, host: str, port: int, session: Path):
        '''Open the socket and remember which scene files already exist.'''
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addr = (host, port)
        self.session = session
        self.seq = int(time.time())
        self.known = set(session.glob("scene_*.json"))

    def new_draw(self, timeout: float) -> tuple[str, dict]:
        '''Ask for reset_new and return the stem and description of the scene it creates.'''
        self.seq += 1
        self.sock.sendto(json.dumps({"seq": self.seq, "command": "reset_new"}).encode(), self.addr)
        deadline = time.time() + timeout
        while time.time() < deadline:
            new = sorted(set(self.session.glob("scene_*.json")) - self.known)
            if new:
                self.known.update(new)
                time.sleep(0.2)
                return new[-1].stem, json.loads(new[-1].read_text())
            time.sleep(0.1)
        raise TimeoutError(f"no new scene within {timeout:.0f} s; is the sim running with unreal.enabled "
                           f"(command port {self.addr[1]}) and recording on?")


def ask(trial: int, total: int) -> str:
    '''Read one answer key from the experimenter.'''
    while True:
        line = input(f"trial {trial}/{total}: grasp the ball, then {PROMPT}")
        key = line.strip().lower()[:1]
        if key in ("s", "h", "r", "q"):
            return key
        print("unknown answer")


def save(session: Path, rows: list, started: str) -> Path:
    '''Write the per-trial table and the summary into the session folder.'''
    correct = sum(r["correct"] for r in rows)
    summary = {"started": started, "trials": len(rows), "correct": correct,
               "accuracy": correct / len(rows) if rows else None, "p_value": p_value(correct, len(rows)),
               "test": "one-sided binomial against chance (0.5)", "rows": rows}
    stem = session / f"blind_test_{started.replace(':', '').replace('-', '')}"
    stem.with_suffix(".json").write_text(json.dumps(summary, indent=2))
    with open(stem.with_suffix(".csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["trial"])
        writer.writeheader()
        writer.writerows(rows)
    return stem


def main() -> None:
    '''Run the blind soft/hard test against a running sim; the truth is printed only at the end.'''
    p = argparse.ArgumentParser()
    p.add_argument("--trials", type=int, default=20)
    p.add_argument("--session", help="session folder, default the newest in the recording directory")
    p.add_argument("--config", default=str(CONFIG_DIR / "sim.yaml"))
    p.add_argument("--timeout", type=float, default=20.0, help="s to wait for the sim to build the new scene")
    args = p.parse_args()

    cfg = load_sim_config(args.config)
    session = Path(args.session) if args.session else newest_session(Path(cfg["recording"]["directory"]))
    host = cfg["unreal"]["command_host"]
    sim = SimCommands("127.0.0.1" if host == "0.0.0.0" else host, cfg["unreal"]["command_port"], session)
    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    print(f"blind test, {args.trials} trials, session {session.name}")
    rows = []
    while len(rows) < args.trials:
        stem, description = sim.new_draw(args.timeout)
        object_type, truth = truth_of(description)
        key = ask(len(rows) + 1, args.trials)
        if key == "q":
            break
        if key == "r":
            continue
        answer = ANSWERS[key]
        rows.append({"trial": len(rows) + 1, "scene": stem, "scene_id": description["scene_id"],
                     "object": object_type, "truth": truth, "answer": answer, "correct": answer == truth,
                     "answered_unix": time.time()})
    if not rows:
        print("no trials answered, nothing saved")
        return
    stem = save(session, rows, started)
    print(f"\n{'trial':>5} {'truth':>5} {'answer':>6} correct")
    for r in rows:
        print(f"{r['trial']:>5} {r['truth']:>5} {r['answer']:>6} {'yes' if r['correct'] else 'no'}")
    correct = sum(r["correct"] for r in rows)
    print(f"accuracy {correct}/{len(rows)} = {correct / len(rows):.2f}, one-sided binomial p = "
          f"{p_value(correct, len(rows)):.4f}")
    print(f"saved {stem}.json and .csv")


if __name__ == "__main__":
    main()
