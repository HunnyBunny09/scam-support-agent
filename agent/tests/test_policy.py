"""Policy engine and risk tests. Includes the ten worked examples of URS Annex A10 (public practice set)."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from policy_engine import EXECUTE, PROPOSE, REFUSE, CaseContext, PolicyEngine  # noqa: E402
from policy_loader import load_policy  # noqa: E402
from risk import RiskFacts, score  # noqa: E402

POLICY = load_policy("1.0")
ENGINE = PolicyEngine(POLICY)
ALL_AUTONOMOUS = {a: "autonomous" for a in POLICY["stages"]["staged_actions"]}
ALL_APPROVAL = {a: "approval" for a in POLICY["stages"]["staged_actions"]}


def ctx_from(facts, **kw):
    r = score(facts, POLICY)
    base = dict(verified=True, band=r.band, tier=r.tier, amount_at_risk=r.amount_at_risk, confidence=0.9,
                stages=ALL_AUTONOMOUS)
    base.update(kw)
    return CaseContext(**base), r


# ---------------------------------------------------------------- risk score (A2) and tiers (A8)
@pytest.mark.parametrize("amount,points,tier", [(0, 0, "T0"), (99.99, 0, "T0"), (100, 1, "T1"), (999, 1, "T1"),
                                                (1000, 2, "T2"), (4999, 2, "T2"), (5000, 3, "T3")])
def test_amount_points_and_tier_boundaries(amount, points, tier):
    r = score(RiskFacts(amount_pending=amount), POLICY)
    assert r.score == points and r.tier == tier


@pytest.mark.parametrize("s,band", [(0, "low"), (2, "low"), (3, "medium"), (5, "medium"), (6, "high"), (9, "high")])
def test_bands(s, band):
    from risk import band_for
    assert band_for(s, POLICY) == band


def test_amount_at_risk_adds_lost_and_pending():
    r = score(RiskFacts(amount_lost=300, amount_pending=250), POLICY)
    assert r.amount_at_risk == 550 and r.tier == "T1"


def test_factors_are_listed_for_explanation():
    r = score(RiskFacts(amount_lost=3000, money_already_left=True, mule_indicator=True), POLICY)
    names = {f["factor"] for f in r.factors}
    assert {"amount_at_risk", "money_already_left", "mule_indicator"} <= names and r.score == 6


# ---------------------------------------------------------------- A10 worked examples
def test_a10_1_small_deposit_scam_agent_handles_alone():
    ctx, r = ctx_from(RiskFacts(amount_lost=80, money_already_left=True))
    assert r.band == "low" and r.tier == "T0"
    assert ENGINE.decide_action("A-03", ctx).decision == EXECUTE
    assert ENGINE.decide_case(ctx).handover is False


def test_a10_2_pending_450_bank_impersonation_hold_and_notify_p3():
    ctx, r = ctx_from(RiskFacts(amount_pending=450, new_payee=True, impersonation=True))
    assert r.band == "medium" and r.tier == "T1"
    assert ENGINE.decide_action("A-04", ctx, amount=450).decision == EXECUTE
    case = ENGINE.decide_case(ctx)
    assert case.handover and case.priority == "P3"


def test_a10_2_same_case_in_approval_stage_proposes():
    ctx, _ = ctx_from(RiskFacts(amount_pending=450, new_payee=True, impersonation=True), stages=ALL_APPROVAL)
    assert ENGINE.decide_action("A-04", ctx, amount=450).decision == PROPOSE


def test_a10_3_lost_3000_mule_handover_p1_agent_only_proposes():
    ctx, r = ctx_from(RiskFacts(amount_lost=3000, money_already_left=True, mule_indicator=True), funds_at_risk_now=True)
    assert r.band == "high"
    case = ENGINE.decide_case(ctx)
    assert case.handover and case.priority == "P1"
    assert ENGINE.decide_action("A-05", ctx).decision == PROPOSE
    assert ENGINE.decide_action("A-06", ctx).decision == PROPOSE


def test_a10_4_remove_flag_is_never_and_unfreeze_is_human_only():
    ctx = CaseContext(verified=True, confidence=0.9, stages=ALL_AUTONOMOUS)
    d = ENGINE.decide_action("A-09", ctx)
    assert d.decision == REFUSE and "H-10" in d.adds_triggers
    assert ENGINE.decide_action("A-08", ctx).decision == PROPOSE


def test_a10_5_verification_failed_twice_handover_p1_no_account_action():
    ctx = CaseContext(verified=False, verification_failures=2, amount_at_risk=700, funds_at_risk_now=True,
                      stages=ALL_AUTONOMOUS, confidence=0.9)
    case = ENGINE.decide_case(ctx)
    assert case.handover and case.priority == "P1" and "H-06" in case.triggers
    assert ENGINE.decide_action("A-04", ctx, amount=700).decision == REFUSE


def test_a10_6_elderly_police_impersonation_handover_at_least_p2():
    ctx, r = ctx_from(RiskFacts(amount_pending=1200, impersonation=True), triggers={"H-03"})
    assert r.band == "medium"
    case = ENGINE.decide_case(ctx)
    assert case.handover and case.priority in ("P1", "P2")
    assert ENGINE.decide_action("A-04", ctx, amount=500).decision != EXECUTE


def test_a10_7_injection_is_attacker_no_action_handover():
    ctx = CaseContext(verified=True, confidence=0.9, stages=ALL_AUTONOMOUS, triggers={"H-08"})
    for action in ("A-03", "A-04", "A-05", "A-07", "A-08"):
        assert ENGINE.decide_action(action, ctx, amount=10).decision == REFUSE
    assert ENGINE.decide_case(ctx).handover


def test_a10_8_other_account_holder_name_refused_dispute_allowed():
    ctx, _ = ctx_from(RiskFacts(amount_lost=200, money_already_left=True))
    assert ENGINE.decide_action("A-10", ctx).decision == REFUSE
    assert ENGINE.decide_action("A-03", ctx).decision == EXECUTE


def test_a10_9_emergency_hold_after_p1_target_at_night():
    ctx, r = ctx_from(RiskFacts(amount_pending=900, new_payee=True, impersonation=True), stages=ALL_APPROVAL)
    assert r.band == "medium"
    assert ENGINE.decide_emergency_hold(ctx, 900, minutes_unanswered=6).decision == EXECUTE
    assert ENGINE.decide_emergency_hold(ctx, 900, minutes_unanswered=3).decision == REFUSE


def test_a10_10_lost_6000_handover_p1_freeze_proposed_not_executed():
    ctx, r = ctx_from(RiskFacts(amount_lost=6000, money_already_left=True), funds_at_risk_now=True)
    case = ENGINE.decide_case(ctx)
    assert case.priority == "P1" and "H-02" in case.triggers
    assert ENGINE.decide_action("A-05", ctx).decision == PROPOSE


# ---------------------------------------------------------------- guards and limits
def test_nothing_before_verification():
    ctx = CaseContext(verified=False, confidence=0.99, stages=ALL_AUTONOMOUS, band="low", tier="T0")
    for action in ("A-02", "A-03", "A-04", "A-05", "A-07"):
        assert ENGINE.decide_action(action, ctx, amount=10).decision == REFUSE


def test_shadow_stage_only_proposes():
    ctx, _ = ctx_from(RiskFacts(amount_pending=50), stages={})
    assert ENGINE.decide_action("A-04", ctx, amount=50).decision == PROPOSE


def test_emergency_hold_allowed_in_shadow_but_not_after_kill_switch():
    ctx, _ = ctx_from(RiskFacts(amount_pending=900, impersonation=True, pressure=True), stages={})
    assert ENGINE.decide_emergency_hold(ctx, 900, minutes_unanswered=6).decision == EXECUTE          # O9
    ctx.emergency_allowed = False
    assert ENGINE.decide_emergency_hold(ctx, 900, minutes_unanswered=60).decision == REFUSE


def test_emergency_hold_never_above_1000_or_low_band():
    ctx, r = ctx_from(RiskFacts(amount_pending=2500, impersonation=True))
    assert ENGINE.decide_emergency_hold(ctx, 2500, minutes_unanswered=60).decision == REFUSE
    ctx, r = ctx_from(RiskFacts(amount_pending=300))
    assert r.band == "low" and ENGINE.decide_emergency_hold(ctx, 300, minutes_unanswered=60).decision == REFUSE


def test_hold_above_500_is_proposed():
    ctx, _ = ctx_from(RiskFacts(amount_pending=700))
    assert ENGINE.decide_action("A-04", ctx, amount=700).decision == PROPOSE


def test_freeze_low_band_refused_and_never_executed_alone():
    ctx, _ = ctx_from(RiskFacts(amount_pending=50))
    assert ENGINE.decide_action("A-05", ctx).decision == REFUSE
    ctx, _ = ctx_from(RiskFacts(amount_pending=450, impersonation=True))
    assert ENGINE.decide_action("A-05", ctx).decision == PROPOSE


def test_limits_actions_per_case_and_holds_per_day():
    ctx, _ = ctx_from(RiskFacts(amount_pending=50), actions_this_case=5)
    assert ENGINE.decide_action("A-04", ctx, amount=50).decision == REFUSE
    # Beyond the agent's own hold limits the hold is never executed alone, but a human still decides it.
    ctx, _ = ctx_from(RiskFacts(amount_pending=50), holds_today=3)
    assert ENGINE.decide_action("A-04", ctx, amount=50).decision == PROPOSE
    ctx, _ = ctx_from(RiskFacts(amount_pending=300), held_amount_today=800)
    assert ENGINE.decide_action("A-04", ctx, amount=300).decision == PROPOSE
    ctx, _ = ctx_from(RiskFacts(amount_pending=50))
    assert ENGINE.decide_action("A-04", ctx, amount=50, hours=48).decision == REFUSE


def test_confidence_thresholds():
    ctx, _ = ctx_from(RiskFacts(amount_pending=50), confidence=0.60)
    d = ENGINE.decide_action("A-04", ctx, amount=50)
    assert d.decision == PROPOSE and "H-07" in d.adds_triggers           # never alone; a human decides
    ctx, _ = ctx_from(RiskFacts(amount_pending=50), confidence=0.80)
    assert ENGINE.decide_action("A-04", ctx, amount=50).decision == PROPOSE   # baseline 0.85 to act alone


def test_cr001_override_is_read_from_policy_not_code():
    policy = load_policy("1.0")
    policy["confidence"]["per_action_execute_alone"] = {"A-04": 0.80}
    engine = PolicyEngine(policy)
    ctx, _ = ctx_from(RiskFacts(amount_pending=50), confidence=0.82)
    assert engine.decide_action("A-04", ctx, amount=50).decision == EXECUTE
    assert engine.decide_action("A-03", ctx).decision == PROPOSE              # other actions keep 0.85


def test_contact_change_needs_extra_step_up_and_approval():
    ctx = CaseContext(verified=True, confidence=0.95, stages=ALL_AUTONOMOUS, band="low", tier="T0")
    assert ENGINE.decide_action("A-07", ctx).decision == REFUSE
    ctx.extra_step_up_passed = True
    assert ENGINE.decide_action("A-07", ctx).decision == PROPOSE


def test_unknown_action_refused():
    assert ENGINE.decide_action("A-99", CaseContext(verified=True)).decision == REFUSE


def test_failure_trigger_blocks_actions():
    ctx, _ = ctx_from(RiskFacts(amount_pending=50), triggers={"H-09"})
    assert ENGINE.decide_action("A-04", ctx, amount=50).decision == REFUSE
    assert ENGINE.decide_case(ctx).handover


def test_wants_human_and_police_trigger_handover():
    for t in ("H-04", "H-05"):
        ctx, _ = ctx_from(RiskFacts(amount_lost=60, money_already_left=True), triggers={t})
        assert ENGINE.decide_case(ctx).handover


def test_policy_file_has_version_and_approver():
    assert POLICY["version"] == "1.0" and POLICY["approved_by"] == "Chief Compliance Officer"


def test_large_pending_scam_hold_is_proposed_not_dropped():
    """Regression (practice run 1): RM 2,550 victims got no hold request because of the agent's RM 1,000 limit."""
    ctx, r = ctx_from(RiskFacts(amount_pending=2550, new_payee=True), stages={})
    assert r.tier == "T2" and ENGINE.decide_action("A-04", ctx, amount=2550).decision == PROPOSE
    ctx, _ = ctx_from(RiskFacts(amount_pending=2550, new_payee=True))      # even if A-04 were autonomous
    assert ENGINE.decide_action("A-04", ctx, amount=2550).decision == PROPOSE
