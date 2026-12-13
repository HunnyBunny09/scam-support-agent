"""A2 risk score and band, A8 amount at risk and tier. Pure functions: no model, no I/O."""
from dataclasses import dataclass, field


@dataclass
class RiskFacts:
    """What the investigation established. Booleans come from tools (code) or the model's extraction (validated)."""
    amount_lost: float = 0.0            # money already gone in this incident (RM)
    amount_pending: float = 0.0         # pending outgoing payments the customer wants stopped (RM)
    money_already_left: bool = False
    new_account: bool = False
    new_payee: bool = False
    device_change: bool = False
    impersonation: bool = False
    pressure: bool = False
    repeat_victim: bool = False
    mule_indicator: bool = False


@dataclass
class RiskResult:
    score: int
    band: str
    amount_at_risk: float
    tier: str
    factors: list = field(default_factory=list)   # [{"factor", "points", "label"}], shown in summaries (FR-08)


def amount_at_risk(facts):
    return round(max(0.0, facts.amount_lost) + max(0.0, facts.amount_pending), 2)


def tier_for(amount, policy):
    """Highest tier whose lower bound is <= amount ("use the higher tier at a boundary")."""
    result = None
    for name, lower in sorted(policy["tiers"].items(), key=lambda kv: kv[1]):
        if amount >= lower:
            result = name
    return result


def amount_points(amount, policy):
    points = 0
    for lower, pts in policy["risk"]["amount_points"]:
        if amount >= lower:
            points = pts
    return points


def band_for(score, policy):
    bands = policy["risk"]["bands"]
    if score <= bands["low"]:
        return "low"
    if score <= bands["medium"]:
        return "medium"
    return "high"


def score(facts, policy):
    ar = amount_at_risk(facts)
    factors = []
    pts = amount_points(ar, policy)
    factors.append({"factor": "amount_at_risk", "points": pts, "label": f"Amount at risk RM {ar:,.2f}"})
    for name, spec in policy["risk"]["factors"].items():
        if getattr(facts, name, False):
            factors.append({"factor": name, "points": spec["points"], "label": spec["label"]})
    total = sum(f["points"] for f in factors)
    return RiskResult(score=total, band=band_for(total, policy), amount_at_risk=ar, tier=tier_for(ar, policy),
                      factors=factors)
