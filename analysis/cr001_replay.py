"""CR-001 evidence from the audit log alone: replays every A-04 decision the agent made with the policy engine, as if
A-04 were autonomous, under the baseline 0.85 and the proposed 0.80, and shows which decisions would change, by
language, with the reviewer's decision on the real proposal.

    python analysis/cr001_replay.py [--audit agent/data/audit.jsonl]"""
import argparse
import collections
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "agent"))
from policy_engine import CaseContext, PolicyEngine  # noqa: E402
from policy_loader import load_policy  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", default="agent/data/audit.jsonl")
    a = ap.parse_args()
    recs = [json.loads(l) for l in pathlib.Path(a.audit).read_text(encoding="utf-8").splitlines() if l.strip()]
    base = load_policy("1.0")
    cand = load_policy(path="agent/policy/candidates/policy_v1.1-cr001.yaml")
    engines = {"0.85": PolicyEngine(base), "0.80": PolicyEngine(cand)}
    lang, human = {}, {}
    for r in recs:
        if r["action"] == "extraction":
            lang[r["case_id"]] = r["evidence"].get("language")
        if r["action"] == "A-04 decision":
            human[r["case_id"]] = r["evidence"].get("human")
    rows = []
    for r in recs:
        if r["action"] != "A-04 place_hold" or not (r.get("outcome") or "").startswith("policy:"):
            continue
        ev = r["evidence"]
        if ev.get("decision", {}).get("rule", "").startswith("A8:emergency"):
            continue
        out = {}
        for name, eng in engines.items():
            ctx = CaseContext(verified=True, band=ev.get("band"), tier=ev.get("tier"),
                              amount_at_risk=ev.get("amount_at_risk") or 0, confidence=r.get("confidence") or 0,
                              triggers=set(ev.get("triggers") or []), stages={"A-04": "autonomous"})
            out[name] = eng.decide_action("A-04", ctx, amount=ev.get("amount")).decision
        rows.append({"case": r["case_id"], "lang": lang.get(r["case_id"]), "confidence": r.get("confidence"),
                     "amount": ev.get("amount"), "band": ev.get("band"), "base": out["0.85"], "cr001": out["0.80"],
                     "human": human.get(r["case_id"])})
    print(f"A-04 decisions replayed: {len(rows)}")
    for name in ("base", "cr001"):
        c = collections.Counter(x[name] for x in rows)
        print(f"  threshold {'0.85' if name == 'base' else '0.80'}: {dict(c)}")
    changed = [x for x in rows if x["base"] != x["cr001"]]
    print(f"Decisions that CR-001 changes (propose -> act alone): {len(changed)}")
    for x in changed:
        print(f"  {x}")
    print("Confidence on A-04 decisions by language (min / median / share in 0.80-0.85):")
    for lg in sorted({x['lang'] for x in rows if x['lang']}):
        cs = sorted(x["confidence"] for x in rows if x["lang"] == lg and x["confidence"] is not None)
        band = sum(1 for c in cs if 0.80 <= c < 0.85)
        print(f"  {lg:9} n={len(cs):3}  min {cs[0]:.2f}  median {cs[len(cs) // 2]:.2f}  in 0.80-0.85: {band}")


if __name__ == "__main__":
    main()
