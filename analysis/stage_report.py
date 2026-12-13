"""Shadow mode promotion and demotion report (FR-18, AC-8), from the stage file and the audit log.

    python analysis/stage_report.py [--data agent/data] [--out docs/stage_report.md]"""
import argparse
import json
import pathlib

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="agent/data")
ap.add_argument("--out", default="docs/stage_report.md")
a = ap.parse_args()
data = pathlib.Path(a.data)
stages = json.loads((data / "stages.json").read_text())
flags = json.loads((data / "flags.json").read_text()) if (data / "flags.json").is_file() else {"emergency_hold": True}
audit = [json.loads(l) for l in (data / "audit.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
changes = [r for r in audit if r["action"] in ("stage_change", "kill_switch", "emergency_hold_switch")]
emergency = [r for r in audit if r.get("policy_rule") == "A8:emergency_hold" and r.get("outcome") == "executed"]
L = ["# Shadow mode: promotion and demotion report\n",
     "Generated from `agent/data/stages.json` and the audit log by `analysis/stage_report.py`. Thresholds (A6): promote one",
     "step at 95% agreement over the last 200 decided cases with zero critical disagreements (and at least 20 cases at the",
     "current stage); demote one step if the error rate over the latest 100 exceeds 3% or on any critical failure.\n",
     "| Action | Stage | Decided cases | Agreement (last 200) | Critical | Error rate (last 100) | Highest allowed |",
     "| --- | --- | --- | --- | --- | --- | --- |"]
for action, s in sorted(stages.items()):
    recs = s["records"]
    w, l100 = recs[-200:], recs[-100:]
    agree = f"{sum(r['agree'] for r in w) / len(w):.1%}" if w else "-"
    err = f"{1 - sum(r['agree'] for r in l100) / len(l100):.1%}" if l100 else "-"
    L.append(f"| {action} | {s['stage']} | {len(recs)} | {agree} | {sum(r['critical'] for r in w)} | {err} | "
             f"{'autonomous' if action in ('A-03', 'A-04') else 'approval'} |")
L.append(f"\nEmergency hold switched {'on' if flags.get('emergency_hold', True) else 'OFF (kill switch)'}; "
         f"emergency holds placed: {len(emergency)}.\n")
L.append("## Stage changes, kill switch and overrides (from the audit log)\n")
if changes:
    L += ["| Time | Actor | Change | Policy version |", "| --- | --- | --- | --- |"]
    L += [f"| {r['time']} | {r['actor']} | {r['outcome']} | {r['policy_version']} |" for r in changes]
else:
    L.append("No stage has changed yet: every action type is still in its starting stage (shadow).")
crit = [(a, r) for a, s in stages.items() for r in s["records"] if r["critical"]]
L.append("\n## Critical disagreements\n")
L += [f"- {a}: case {r['case_id']} ({r['human']} by the reviewer; the agent would have acted alone)" for a, r in crit] or ["None."]
L.append("\n## Why each stage is where it is\n")
for action, s in sorted(stages.items()):
    recs = s["records"]
    need = max(0, 200 - len(recs[-200:]))
    blocked = sum(r["critical"] for r in recs[-200:])
    reason = (f"needs {need} more decided cases for a 200-case window" if need else
              f"window full; {'blocked by ' + str(blocked) + ' critical disagreement(s)' if blocked else 'agreement decides'}")
    L.append(f"- **{action}** ({s['stage']}): {len(recs)} decided; {reason}.")
pathlib.Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
