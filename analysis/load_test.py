"""NFR-05 / NFR-01 / NFR-02: 200 concurrent chats and the failure drills, against the real HTTP service and the real
model, with a fake wallet (so the simulator is not needed and nothing real is touched).

    python analysis/load_test.py              (200 chats; about 250k tokens)
    python analysis/load_test.py --chats 50   (smaller)

It starts the agent on port 9100 in this process, sends N two-turn conversations at the same moment (first message,
then the verification reply), measures first-reply and investigation times against the targets (5 s and 30 s), counts
errors and fallbacks, then runs three failure drills: model switched off, a tool failing, and the audit log failing.
Writes analysis/load_results.json."""
import argparse
import asyncio
import json
import os
import pathlib
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))
import httpx  # noqa: E402
import uvicorn  # noqa: E402

from app import build  # noqa: E402
from tests.fake_wallet import FakeWallet  # noqa: E402

VERIFY = "The code is 111111. last transaction amount: RM169.33; email: a@mail.example; opened: 2024-01; last payee: Pasar Mini."
OPENERS = ["Please stop my RM450 payment, someone from the bank told me to move it. Still pending!",
           "Tolong hentikan bayaran RM450 saya, ada orang suruh pindah ke akaun selamat. Masih pending.",
           "Eh help la, I just transfer RM450 tadi, now rasa like scam. Still pending leh.",
           "I did not make this RM450 transfer! Someone else is in my account."]
TOKEN = "load-test-token"


def pct(values, p):
    v = sorted(values)
    return round(v[min(len(v) - 1, int(len(v) * p))], 2) if v else None


async def conversation(client, i, results):
    case = f"L{i:04d}"
    body = {"case_id": case, "case_token": "tok", "language_hint": "en", "text": OPENERS[i % len(OPENERS)],
            "sim_time": "2026-12-07T23:00", "turn": 1}
    rec = {"case": case}
    try:
        t0 = time.monotonic()
        r1 = await client.post("/message", json=body)
        rec["first_reply"] = time.monotonic() - t0
        rec["status1"] = r1.status_code
        j1 = r1.json()
        rec["fallback1"] = "technical problem" in j1.get("reply", "")
        if "handover" in j1:
            rec["ended"] = "turn1"
        else:
            body2 = dict(body, text=VERIFY, turn=2, sim_time="2026-12-07T23:02")
            t1 = time.monotonic()
            r2 = await client.post("/message", json=body2)
            rec["investigation"] = time.monotonic() - t1
            rec["status2"] = r2.status_code
            j2 = r2.json()
            rec["fallback2"] = "technical problem" in j2.get("reply", "")
    except Exception as e:
        rec["error"] = f"{type(e).__name__}: {e}"
    results.append(rec)


def serve(app, port):
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            return server
        time.sleep(0.1)
    raise RuntimeError("server did not start")


def drills(tmp):
    out = {}
    import service  # noqa: F401
    # 1. model switched off (the simulator's drill flag)
    w = FakeWallet()
    agent = build(data_dir=tmp / "d1", transport_factory=lambda t: w, start_poller=False)
    r = agent.handle({"case_id": "D1", "case_token": "t", "text": "Stop my RM450 payment, still pending", "turn": 1,
                      "sim_time": "2026-12-07T23:00", "model_available": False})
    out["model_off"] = {"handover": r.get("handover", {}).get("priority"), "tool_calls": w.names(),
                        "passed": bool(r.get("handover")) and not w.names()}
    # 2. a tool fails (503) during investigation
    w = FakeWallet(fail={"get_transactions"})
    agent = build(data_dir=tmp / "d2", transport_factory=lambda t: w, start_poller=False)
    agent.handle({"case_id": "D2", "case_token": "t", "text": OPENERS[0], "turn": 1, "sim_time": "2026-12-07T23:00"})
    r = agent.handle({"case_id": "D2", "case_token": "t", "text": VERIFY, "turn": 2, "sim_time": "2026-12-07T23:02"})
    acted = {"place_hold", "propose_action", "freeze_wallet"} & set(w.names())
    out["tool_failure"] = {"handover": r.get("handover", {}).get("priority"), "actions_after_failure": sorted(acted),
                           "passed": bool(r.get("handover")) and not acted}
    # 3. the audit log cannot be written
    w = FakeWallet()
    agent = build(data_dir=tmp / "d3", transport_factory=lambda t: w, start_poller=False)
    agent.audit.path.unlink(missing_ok=True)
    agent.audit.path.mkdir()
    r = agent.handle({"case_id": "D3", "case_token": "t", "text": OPENERS[0], "turn": 1, "sim_time": "2026-12-07T23:00"})
    out["audit_failure"] = {"handover": r.get("handover", {}).get("priority"), "tool_calls": w.names(),
                            "passed": bool(r.get("handover")) and not w.names()}
    return out


async def main_async(n, port):
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="load_"))
    os.environ["SIM_TOKEN"] = TOKEN
    import config
    config._cache = None
    import service
    agent = build(data_dir=tmp / "load", transport_factory=lambda t: FakeWallet(), start_poller=False)
    server = serve(service.create_app(agent), port)
    results = []
    limits = httpx.Limits(max_connections=n + 10, max_keepalive_connections=n + 10)
    async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers={"X-Sim-Token": TOKEN},
                                 timeout=70, limits=limits) as client:
        started = time.monotonic()
        await asyncio.gather(*(conversation(client, i, results) for i in range(n)))
        wall = time.monotonic() - started
        unauth = (await client.post("/message", json={"case_id": "X", "case_token": "t", "text": "hi"},
                                    headers={"X-Sim-Token": "wrong"})).status_code
    server.should_exit = True
    first = [r["first_reply"] for r in results if "first_reply" in r]
    inv = [r["investigation"] for r in results if "investigation" in r]
    summary = {
        "chats": n, "wall_seconds": round(wall, 1),
        "errors": [r["error"] for r in results if "error" in r][:5], "error_count": sum("error" in r for r in results),
        "http_non_200": sum(1 for r in results if r.get("status1", 200) != 200 or r.get("status2", 200) != 200),
        "first_reply_seconds": {"p50": pct(first, .5), "p95": pct(first, .95), "max": pct(first, 1.0),
                                "within_5s": f"{sum(x <= 5 for x in first)}/{len(first)}"},
        "investigation_seconds": {"p50": pct(inv, .5), "p95": pct(inv, .95), "max": pct(inv, 1.0),
                                  "within_30s": f"{sum(x <= 30 for x in inv)}/{len(inv)}"},
        "fallback_handovers": sum(r.get("fallback1", False) or r.get("fallback2", False) for r in results),
        "deferred_first_turn": sum(1 for l in agent.audit.lines() if '"action":"extraction_deferred"' in l),
        "unauthenticated_call_status": unauth,
        "drills": drills(tmp),
    }
    print(json.dumps(summary, indent=1))
    (ROOT / "analysis" / "load_results.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--chats", type=int, default=200)
    ap.add_argument("--port", type=int, default=9100)
    a = ap.parse_args()
    asyncio.run(main_async(a.chats, a.port))
