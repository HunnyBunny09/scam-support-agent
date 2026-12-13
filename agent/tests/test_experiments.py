"""Change-request plumbing: candidates never load by default; experiment stages are never saved; CR-002 limits."""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from audit import AuditLog  # noqa: E402
from policy_engine import EXECUTE, REFUSE, CaseContext, PolicyEngine  # noqa: E402
from policy_loader import load_policy  # noqa: E402
from stages import StageManager  # noqa: E402

CR002 = "agent/policy/candidates/policy_v1.1-cr002.yaml"


def test_default_loads_only_the_approved_policy():
    p = load_policy()
    assert p["version"] == "1.1" and "status" not in p and p["approved_by"] == "Chief Compliance Officer"
    assert p["emergency_hold"]["max_amount"] > 4999 and p["confidence"]["per_action_execute_alone"] == {}


def test_candidates_are_marked_and_load_only_by_path():
    p = load_policy(path=CR002)
    assert p["version"] == "1.1-cr002-candidate" and p["status"] == "candidate"
    assert p["history"][-1]["approved_by"].startswith("pending")


def test_cr002_emergency_hold_up_to_4999_but_not_t3():
    engine = PolicyEngine(load_policy(path=CR002))
    ctx = CaseContext(verified=True, band="medium", tier="T2", amount_at_risk=2550, confidence=0.9)
    assert engine.decide_emergency_hold(ctx, 2550, minutes_unanswered=6).decision == EXECUTE
    ctx.tier, ctx.amount_at_risk = "T3", 6000
    assert engine.decide_emergency_hold(ctx, 6000, minutes_unanswered=6).decision == REFUSE
    base = PolicyEngine(load_policy("1.0"))
    assert base.decide_emergency_hold(CaseContext(verified=True, band="medium", tier="T2", confidence=0.9), 2550, 6).decision == REFUSE


def test_experiment_stage_override_is_not_saved(tmp_path):
    m = StageManager(load_policy("1.0"), AuditLog(data_dir=tmp_path), data_dir=tmp_path)
    m.force_for_experiment("A-04=autonomous")
    assert m.stage("A-04") == "autonomous" and m.report()["A-04"]["experiment_override"]
    m._save()
    saved = json.loads((tmp_path / "stages.json").read_text())
    assert saved["A-04"]["stage"] == "shadow"
