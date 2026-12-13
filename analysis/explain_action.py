"""Rebuilds an agent action from the audit log alone (FR-23, test-day question): what the agent saw, the facts and
risk it worked out, the policy rule that decided, the stage, confidence, model and prompt versions, and the outcome.

    python analysis/explain_action.py --case C00123                 (whole timeline of a case)
    python analysis/explain_action.py --case C00123 --action A-04   (only that action and the facts behind it)
    python analysis/explain_action.py --file export.jsonl --case C00123   (from an exported log)"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "agent"))
from chain import first_broken  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--case", required=True)
ap.add_argument("--action")
ap.add_argument("--file", default="agent/data/audit.jsonl")
a = ap.parse_args()
lines = [l for l in pathlib.Path(a.file).read_text(encoding="utf-8").splitlines() if l.strip()]
broken = first_broken(lines)
print(f"Chain check on {a.file}: {'intact' if broken is None else f'BROKEN at record {broken}'}\n")
recs = [json.loads(l) for l in lines if json.loads(l)["case_id"] == a.case]
if not recs:
    sys.exit(f"no records for {a.case}")
KEEP = {"message_received", "extraction", "verification_input", "check_verification", "investigation", "risk_score",
        "risk_rescore", "recognition_check", "case_decision", "handover", "reply", "repeat_contact"}
for r in recs:
    act = r["action"]
    if a.action and a.action not in act and act not in KEEP:
        continue
    ev = r["evidence"] if isinstance(r["evidence"], dict) else {}
    head = f"[{r['time']}] {r['actor']:6} {act:28} rule={r['policy_rule']}  stage={r['stage']}  conf={r['confidence']}"
    print(head)
    print(f"    policy {r['policy_version']}  model {r['model_version']}  prompt {r['prompt_version']}  outcome: {r['outcome']}")
    if act == "message_received":
        print(f"    customer (masked): {ev.get('text')}")
    elif act == "extraction":
        print(f"    understood: type={ev.get('case_type')} intent={ev.get('intent')} amount={ev.get('amount_mentioned')} "
              f"pending={ev.get('payment_pending')} impersonation={ev.get('impersonation')} signals={ev.get('attacker_signals')} "
              f"vulnerable={ev.get('vulnerability')}")
    elif act in ("risk_score", "risk_rescore"):
        print(f"    score {ev.get('score')} band {ev.get('band') or ev.get('to')} tier {ev.get('tier')}: "
              + ", ".join(f"{f['label']} +{f['points']}" for f in ev.get("factors", []) if f.get("points")))
    elif act == "investigation":
        print(f"    pending {ev.get('pending_reported')} sent {ev.get('lost_reported')} payees {ev.get('payees')} "
              f"device change {ev.get('device_change')} new account {ev.get('new_account')}")
    elif "decision" in ev:
        d = ev["decision"]
        print(f"    {d.get('decision')} because {d.get('reason')} (amount {ev.get('amount')}, band {ev.get('band')}, "
              f"tier {ev.get('tier')}, triggers {ev.get('triggers')})")
    elif act == "reply":
        print(f"    agent said (masked): {ev.get('text')}")
    elif act == "handover":
        print(f"    priority {ev.get('priority')}: {ev.get('reason')}")
