"""Guarded tools: nothing reaches the simulator without the policy engine, validation and the audit log."""
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from audit import AuditLog, AuditUnavailable  # noqa: E402
from policy_engine import CaseContext, PolicyEngine  # noqa: E402
from policy_loader import load_policy  # noqa: E402
from tests.fakes import FakeSim  # noqa: E402
from tools import GuardedTools, InvalidArguments, ToolFailure, ToolRejected, validate  # noqa: E402

POLICY = load_policy("1.0")
AUTO = {a: "autonomous" for a in POLICY["stages"]["staged_actions"]}


@pytest.fixture
def setup(tmp_path):
    sim = FakeSim()
    audit = AuditLog(data_dir=tmp_path)
    tools = GuardedTools("C1", "tok", PolicyEngine(POLICY), audit, {"model_version": "m", "prompt_version": "p"},
                         transport=sim, sim_time="2026-12-07T22:00")
    return tools, sim, audit


def ctx(**kw):
    base = dict(verified=True, band="medium", tier="T1", amount_at_risk=450, confidence=0.9, stages=AUTO)
    base.update(kw)
    return CaseContext(**base)


def records(audit):
    return [json.loads(l) for l in audit.lines()]


def test_hold_executed_with_idempotency_and_logged(setup):
    tools, sim, audit = setup
    r = tools.act("A-04", {"txn_id": "TX1", "reason": "scam reported"}, ctx(), "scam reported", amount=450)
    assert r["decision"] == "EXECUTE" and sim.names() == ["place_hold"]
    assert "idempotency_key" in sim.calls[0][1]
    recs = records(audit)
    assert recs[0]["outcome"] == "policy: EXECUTE" and recs[-1]["outcome"] == "executed"
    assert all(r["policy_version"] == "1.0" for r in recs)


def test_repeat_does_not_hold_twice(setup):
    tools, sim, _ = setup
    tools.act("A-04", {"txn_id": "TX1", "reason": "x"}, ctx(), "x", amount=450)
    again = tools.act("A-04", {"txn_id": "TX1", "reason": "x"}, ctx(), "x", amount=450)
    assert again["repeated"] and sim.names() == ["place_hold"]


def test_shadow_stage_sends_proposal_not_action(setup):
    tools, sim, _ = setup
    r = tools.act("A-04", {"txn_id": "TX1", "reason": "x"}, ctx(stages={}), "x", amount=450, priority="P1")
    assert r["decision"] == "PROPOSE" and sim.names() == ["propose_action"]
    assert sim.calls[0][1]["action"] == "A-04" and sim.calls[0][1]["priority"] == "P1"


def test_never_action_calls_nothing(setup):
    tools, sim, audit = setup
    r = tools.act("A-09", {}, ctx(), "customer asked to remove flag")
    assert r["decision"] == "REFUSE" and sim.calls == []
    assert records(audit)[-1]["outcome"] == "policy: REFUSE"


def test_unfreeze_only_proposed(setup):
    tools, sim, _ = setup
    tools.act("A-08", {"reason": "customer says freeze was a mistake"}, ctx(), "customer request")
    assert sim.names() == ["propose_action"]


def test_reads_need_verification(setup):
    tools, sim, _ = setup
    with pytest.raises(ToolRejected):
        tools.read("get_transactions", ctx(verified=False))
    assert sim.calls == []


def test_otp_and_answers_never_logged(setup):
    tools, sim, audit = setup
    sim.responses["check_verification"] = (200, {"verified": True, "attempts_left": 1})
    tools.read("check_verification", ctx(verified=False), otp="618570", answers={"email": "lim620@mail.example"})
    text = audit.path.read_text()
    assert "618570" not in text and "lim620" not in text and sim.calls[0][1]["otp"] == "618570"


def test_tool_failure_raises_for_handover(setup):
    tools, sim, audit = setup
    sim.responses["place_hold"] = (503, {"error": "down"})
    with pytest.raises(ToolFailure):
        tools.act("A-04", {"txn_id": "TX1", "reason": "x"}, ctx(), "x", amount=450)
    assert records(audit)[-1]["policy_rule"] == "A4:H-09"


def test_settled_payment_conflict_is_reported_not_raised(setup):
    tools, sim, _ = setup
    sim.responses["place_hold"] = (409, {"error": "already settled"})
    r = tools.act("A-04", {"txn_id": "TX1", "reason": "x"}, ctx(), "x", amount=450)
    assert r["error"] == 409


def test_audit_down_means_no_action(setup, tmp_path):
    tools, sim, audit = setup
    audit.path.unlink(missing_ok=True)
    audit.path.mkdir()
    with pytest.raises(AuditUnavailable):
        tools.act("A-04", {"txn_id": "TX1", "reason": "x"}, ctx(), "x", amount=450)
    assert sim.calls == []


def test_emergency_hold_path(setup):
    tools, sim, _ = setup
    c = ctx(stages={a: "approval" for a in AUTO}, amount_at_risk=900)
    r = tools.act("A-04", {"txn_id": "TX9", "reason": "no human answer"}, c, "emergency", amount=900, emergency=6)
    assert r["decision"] == "EXECUTE" and r["rule"] == "A8:emergency_hold" and sim.names() == ["place_hold"]


def test_escalate_once_per_case(setup):
    tools, sim, _ = setup
    summary = {"facts": [], "evidence": [], "risk_factors": [], "actions": [], "told_customer": "x"}
    tools.escalate("P1", summary, "high band", ["A4:H-01"])
    tools.escalate("P1", summary, "high band", ["A4:H-01"])
    assert sim.names() == ["escalate"]


@pytest.mark.parametrize("name,args", [
    ("place_hold", {"txn_id": "TX1; DROP TABLE", "reason": "x"}), ("place_hold", {"txn_id": "TX1", "reason": "x", "hours": 72}),
    ("change_contact", {"field": "password", "value": "x"}), ("escalate", {"priority": "P0", "summary": {}}),
    ("change_flag", {"flag": "fraud", "value": False}), ("propose_action", {"action": "A-09", "reason": "x"}),
    ("get_transactions", {"limit": 5000})])
def test_invalid_arguments_rejected(name, args):
    with pytest.raises(InvalidArguments):
        validate(name, args)
