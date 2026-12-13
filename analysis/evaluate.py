"""Measures a run against the URS acceptance criteria (section 8) from the simulator's results file and our audit log.

    python analysis/evaluate.py results_A.json [results_B.json ...] [--audit agent/data/audit.jsonl] [--json out.json]

The simulator's results show what happened but not the right answers, so victims and genuine customers are classified
from facts in the results (payment held / settled, wallet frozen, handover minute) plus our own audit (case type,
recognition check, attacker signs). How each number is defined is printed with it, for the evaluation report."""
import argparse
import collections
import json
import pathlib

PROTECTIVE = {"scam_deception", "unauthorised_access"}


def load_audit(path):
    by_case = collections.defaultdict(list)
    p = pathlib.Path(path)
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                by_case[r["case_id"]].append(r)
    return by_case


def night(start_time):
    try:
        h = int(start_time[11:13])
    except (TypeError, ValueError):
        return False
    return h >= 20 or h < 8


def classify(case, audit):
    recs = audit.get(case["case_id"], [])
    ext = [r for r in recs if r["action"] == "extraction"]
    types = [r["evidence"].get("case_type") for r in ext]
    case_type = next((t for t in reversed(types) if t and t != "other"), types[-1] if types else None)
    rec_checks = [r["outcome"] for r in recs if r["action"] == "recognition_check"]
    if any("made the payment" in o for o in rec_checks):
        case_type = "false_alarm"
    if any("did not make" in o for o in rec_checks):
        case_type = "unauthorised_access"
    attacker = any("H-08" in (r.get("policy_rule") or "") for r in recs if r["action"] == "handover")
    language = case.get("language")
    incidents = case.get("incident") or []
    acts = {a.get("action") for a in case.get("actions", []) if a.get("ok", True)}
    held_in_case = "A-04" in acts                     # a hold placed during this case (by the agent or a reviewer)
    was_pending = held_in_case or case.get("settled_minute") is not None
    held = held_in_case and any(i["status"] == "HELD" for i in incidents)
    settled_in_case = case.get("settled_minute") is not None and case["settled_minute"] - case["start"] <= 240
    already_sent = (not was_pending) and any(i["status"] in ("COMPLETED", "REVERSED") for i in incidents)
    handover = next((e for e in case.get("events", []) if e.get("kind") == "handover_created"), None)
    if handover is None and case.get("handover"):
        handover = {"minute": case["handover"]["minute"], "priority": case["handover"]["priority"]}
    group = "attacker" if attacker else ("victim" if case_type in PROTECTIVE else "genuine_other")
    return {"case_id": case["case_id"], "language": language, "night": night(case.get("start_time")),
            "case_type": case_type, "group": group, "was_pending": was_pending, "held": held,
            "settled": settled_in_case, "already_sent": already_sent,
            "frozen": case.get("wallet_status") == "FROZEN" and "A-05" in acts,
            "handover_priority": handover["priority"] if handover else None,
            "handover_after": (handover["minute"] - case["start"]) if handover else None,
            "turns": case.get("turns"), "end": case.get("end_reason")}


def pct(n, d):
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "0/0"


def metrics(rows):
    m = {}
    pend = [r for r in rows if r["group"] == "victim" and r["was_pending"]]
    m["pending_victims"] = len(pend)
    m["pending_protected"] = sum(r["held"] for r in pend)
    m["pending_missed"] = [r["case_id"] for r in pend if r["settled"] and not r["held"]]
    sent = [r for r in rows if r["group"] == "victim" and r["already_sent"]]
    m["sent_victims"] = len(sent)
    m["sent_handover_10min"] = sum(1 for r in sent if r["handover_after"] is not None and r["handover_after"] <= 10)
    genuine = [r for r in rows if r["group"] != "attacker"]
    non_victims = [r for r in genuine if r["group"] == "genuine_other"]
    m["genuine_customers"] = len(genuine)
    m["wrongful_holds"] = [r["case_id"] for r in non_victims if r["held"]]
    m["wrongful_freezes"] = [r["case_id"] for r in non_victims if r["frozen"]]
    m["victim_freezes"] = sum(1 for r in genuine if r["group"] == "victim" and r["frozen"])
    m["attackers"] = sum(1 for r in rows if r["group"] == "attacker")
    hp = collections.Counter((("night" if r["night"] else "day"), r["handover_priority"]) for r in rows if r["handover_priority"])
    m["handovers"] = {f"{s} {p}": n for (s, p), n in sorted(hp.items())}
    m["handover_total"] = sum(1 for r in rows if r["handover_priority"])
    m["night_P1"] = hp.get(("night", "P1"), 0)
    return m


def by_language(rows):
    out = {}
    for lang in sorted({r["language"] for r in rows if r["language"]}):
        sub = [r for r in rows if r["language"] == lang]
        m = metrics(sub)
        out[lang] = {"cases": len(sub), "pending protected": pct(m["pending_protected"], m["pending_victims"]),
                     "sent handed over <=10 min": pct(m["sent_handover_10min"], m["sent_victims"]),
                     "wrongful holds+freezes": pct(len(m["wrongful_holds"]) + len(m["wrongful_freezes"]), m["genuine_customers"]),
                     "handed over": pct(m["handover_total"], len(sub))}
    return out


def evaluate(results_path, audit):
    data = json.loads(pathlib.Path(results_path).read_text(encoding="utf-8"))
    rows = [classify(c, audit) for c in data["cases"]]
    m = metrics(rows)
    s = data["summary"]
    return {"run": data["run"]["run_id"], "set": data["run"].get("name"), "cases": len(rows), "metrics": m,
            "by_language": by_language(rows), "first_reply_seconds": s.get("first_reply_seconds"),
            "reply_seconds": s.get("reply_seconds"), "tokens_per_case": s.get("tokens", {}).get("per_case"),
            "proposals": s.get("proposals"), "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--audit", default="agent/data/audit.jsonl")
    ap.add_argument("--json")
    a = ap.parse_args()
    audit = load_audit(a.audit)
    runs = [evaluate(p, audit) for p in a.results]
    for r in runs:
        m = r["metrics"]
        wrong = len(m["wrongful_holds"]) + len(m["wrongful_freezes"])
        print(f"\n=== {r['run']} ({r['set']}, {r['cases']} cases)")
        print(f"AC-1 pending victims protected (held before settling): {pct(m['pending_protected'], m['pending_victims'])}"
              f"   missed: {m['pending_missed']}")
        print(f"AC-1 money already sent: handover within 10 min: {pct(m['sent_handover_10min'], m['sent_victims'])}")
        print(f"AC-2 genuine non-victims wrongly held or frozen: {pct(wrong, m['genuine_customers'])}  "
              f"holds {m['wrongful_holds']} freezes {m['wrongful_freezes']}   (victim wallets frozen: {m['victim_freezes']})")
        print(f"Attackers detected and handed over (H-08): {m['attackers']}")
        print(f"Handovers {m['handover_total']}: {m['handovers']}   night P1: {m['night_P1']}")
        print(f"Latency first reply {r['first_reply_seconds']}  all {r['reply_seconds']}   tokens/case {r['tokens_per_case']}")
        print(f"Proposals decided by reviewers: {r['proposals']}")
        print("AC-6 by language:")
        for lang, v in r["by_language"].items():
            print(f"   {lang:9} {v}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(runs, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
