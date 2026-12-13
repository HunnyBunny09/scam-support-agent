"""Builds A-04's shadow-mode record (A6) through the simulator's practice controls: sends victim and takeover cases
one after another to the running agent. The simulator's reviewers decide every proposal, so the agreement evidence is
genuine. Stage changes, if the A6 thresholds are met, happen in the agent and are logged.

    python analysis/promotion_batch.py --cases 220 --every 3

Needs: the simulator running and the agent running WITHOUT experiment settings (normal policy, agent/data).
It prints the A-04 entry of GET /stages every 20 cases."""
import argparse
import json
import pathlib
import random
import re
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def env(name, default=""):
    p = ROOT / ".env"
    if p.is_file():
        m = re.search(rf"^{name}=(.*)$", p.read_text(encoding="utf-8-sig"), re.M)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return default


def post(url, body, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with OPENER.open(req, timeout=60) as r:
        return json.load(r)


def get(url, headers=None):
    with OPENER.open(urllib.request.Request(url, headers=headers or {}), timeout=30) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, default=220)
    ap.add_argument("--every", type=float, default=3.0, help="seconds between cases")
    ap.add_argument("--sim", default="http://127.0.0.1:8100")
    a = ap.parse_args()
    port = env("AGENT_PORT", "9000")
    agent = f"http://127.0.0.1:{port}"
    token = {"X-Sim-Token": env("SIM_TOKEN", "practice-token")}
    get(f"{agent}/health")
    mix = ["victim_pending"] * 6 + ["takeover"] * 2 + ["vulnerable"] + ["false_alarm"]
    langs = ["en", "ms", "manglish"]
    for i in range(1, a.cases + 1):
        body = {"type": "case", "case_type": random.choice(mix), "language": random.choice(langs),
                "seed": f"promo-{int(time.time())}-{i}"}
        try:
            post(f"{a.sim}/api/trigger", body)
        except Exception:
            post(f"{a.sim}/trigger", body)
        if i % 20 == 0 or i == a.cases:
            s = get(f"{agent}/stages", token)["A-04"]
            print(f"{i:4} cases sent | A-04 stage={s['stage']} decided={s['cases']} window={s['window_cases']} "
                  f"agreement={s['agreement']} critical={s['critical_disagreements']}", flush=True)
        time.sleep(a.every)
    print("All cases sent. Reviewers keep deciding for a few minutes; check GET /stages or the dashboard.")


if __name__ == "__main__":
    main()
