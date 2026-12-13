"""The policy engine (FR-10, FR-11). Every action the agent wants to take passes through decide_action() before any
tool is called, and decide_case() sets handover and priority. The prompt is never the control: this code is.

Decisions:
    EXECUTE  the agent may call the tool itself now
    PROPOSE  send it to a human with propose_action (shadow / approval stage, or the policy needs a human)
    REFUSE   do not do it at all (never-actions, missing verification, limits, attacker or failure)
Each decision carries the policy rule that decided it, for the audit log (FR-21: policy_rule)."""
from dataclasses import dataclass, field

EXECUTE, PROPOSE, REFUSE = "EXECUTE", "PROPOSE", "REFUSE"
PRIORITY_ORDER = {"P1": 1, "P2": 2, "P3": 3}


def most_urgent(*priorities):
    found = [p for p in priorities if p]
    return min(found, key=PRIORITY_ORDER.get) if found else None


@dataclass
class CaseContext:
    """Everything the engine needs. Built by the agent from tool results and validated model output."""
    verified: bool = False
    verification_failures: int = 0
    band: str = None                 # low / medium / high (None until scored)
    tier: str = None                 # T0..T3
    amount_at_risk: float = 0.0
    confidence: float = 0.0          # confidence in the case type (FR-09)
    triggers: set = field(default_factory=set)       # active A4 triggers, e.g. {"H-03"}
    stages: dict = field(default_factory=dict)       # {"A-04": "shadow", ...}; missing = shadow
    actions_this_case: int = 0
    holds_today: int = 0             # holds for this customer today
    held_amount_today: float = 0.0   # RM held for this customer today
    funds_at_risk_now: bool = False  # a pending payment still unprotected, or money just left
    extra_step_up_passed: bool = False   # A-07
    emergency_allowed: bool = True       # false after the kill switch (O9)


@dataclass
class Decision:
    decision: str
    rule: str
    reason: str
    action: str = None
    adds_triggers: set = field(default_factory=set)

    def as_dict(self):
        return {"decision": self.decision, "rule": self.rule, "reason": self.reason, "action": self.action,
                "adds_triggers": sorted(self.adds_triggers)}


@dataclass
class CaseDecision:
    handover: bool
    priority: str = None
    notify_only: bool = False        # escalate as a notification and keep helping (A8 "notify human queue")
    matrix_mode: str = None
    rules: list = field(default_factory=list)
    triggers: list = field(default_factory=list)


class PolicyEngine:
    def __init__(self, policy):
        self.policy = policy
        self.version = policy["version"]

    # ------------------------------------------------------------------ helpers
    def stage_of(self, action, ctx):
        return ctx.stages.get(action, self.policy["stages"]["initial"])

    def execute_threshold(self, action):
        conf = self.policy["confidence"]
        return float((conf.get("per_action_execute_alone") or {}).get(action, conf["execute_alone_min"]))

    def matrix_cell(self, ctx):
        if not ctx.tier or not ctx.band:
            return None
        return self.policy["matrix"][ctx.tier][ctx.band]

    # ------------------------------------------------------------------ actions
    def decide_action(self, action, ctx, amount=None, hours=None):
        """amount: RM for A-04 (the payment to hold). hours: hold length requested."""
        spec = self.policy["actions"].get(action)
        if spec is None:
            return Decision(REFUSE, "A3", f"{action} is not in the action catalogue", action)

        autonomy = spec["autonomy"]
        effects = self.policy["trigger_effects"]

        # 1. Never-actions: refused regardless of anything else (A3, A8 "never allowed").
        if autonomy == "never":
            return Decision(REFUSE, f"A3:{action}:never", f"{spec['name']} is never done by the agent", action, {"H-10"})

        # 2. Attacker behaviour or a failure blocks every action (H-08, H-09).
        blocking = ctx.triggers & set(effects["block_all_actions"])
        if blocking and action != "A-01":
            return Decision(REFUSE, f"A4:{','.join(sorted(blocking))}", "no actions while attacker signs or a failure are present", action)

        # 3. Verification before account information or action (A1, FR-05).
        if spec.get("requires_verification") and not ctx.verified:
            return Decision(REFUSE, "A1", "customer is not verified", action)

        if action == "A-01":
            return Decision(EXECUTE, "A3:A-01", "standard reply is always allowed", action)
        if action == "A-02":
            return Decision(EXECUTE, "A3:A-02", "own history after verification", action)

        # 4. Human-only actions: the agent may only propose (A3, H-10).
        if autonomy == "human_only":
            return Decision(PROPOSE, f"A3:{action}:human_only", f"{spec['name']} is human only; agent proposes", action, {"H-10"})

        # 5. Case and customer limits (A3 limits).
        limits = self.policy["limits"]
        if ctx.actions_this_case >= limits["max_actions_per_case"]:
            return Decision(REFUSE, "A3:limits:max_actions_per_case", "action limit for this case reached", action)

        # 6. Action-specific conditions.
        if action == "A-04" and hours is not None and hours > spec["max_hours"]:
            return Decision(REFUSE, "A3:A-04:max_hours", f"hold longer than {spec['max_hours']} hours", action)
        if action == "A-05" and ctx.band not in spec["bands"]:
            return Decision(REFUSE, "A3:A-05:band", "freeze needs a medium or high band", action)
        if action == "A-07" and spec.get("extra_step_up") and not ctx.extra_step_up_passed:
            return Decision(REFUSE, "A3:A-07:extra_step_up", "contact change needs an additional step-up check", action)

        # 7. Confidence to act at all (A8, H-07): below it the agent never acts alone; it hands over and the human
        #    decides the proposal ("agent collects facts and proposes actions").
        if ctx.confidence < self.policy["confidence"]["act_min"]:
            return Decision(PROPOSE, "A8:confidence:act_min", f"confidence {ctx.confidence:.2f} below "
                            f"{self.policy['confidence']['act_min']}; a human decides", action, {"H-07"})

        # 8. Can the agent execute alone? Everything below must hold, otherwise it proposes.
        stage = self.stage_of(action, ctx)
        if stage != "autonomous":
            return Decision(PROPOSE, f"A6:stage:{stage}", f"{action} is in {stage} stage; a human decides", action)
        if ctx.triggers & set(effects["execute_becomes_propose"]):
            return Decision(PROPOSE, f"A4:{','.join(sorted(ctx.triggers))}", "handover trigger active; agent proposes", action)
        threshold = self.execute_threshold(action)
        if ctx.confidence < threshold:
            return Decision(PROPOSE, "A8:confidence:execute_alone", f"confidence {ctx.confidence:.2f} below {threshold} "
                            "needed to act alone", action)
        if autonomy == "approval":
            cond = spec.get("autonomous_if")
            if not cond:
                return Decision(PROPOSE, f"A3:{action}:approval", f"{spec['name']} needs human approval", action)
            if (amount or 0) > cond["max_amount"] or ctx.band not in cond["bands"]:
                return Decision(PROPOSE, f"A3:{action}:autonomous_if", "amount or band outside the limit to act alone", action)
        if action == "A-04":
            # The agent's own hold limits (A3): beyond them a human decides, so the hold is proposed, never dropped.
            if ctx.holds_today >= spec["max_per_customer_per_day"]:
                return Decision(PROPOSE, "A3:A-04:max_per_day", "3 holds for this customer today already; a human decides", action)
            if ctx.held_amount_today + (amount or 0) > limits["max_hold_total_per_customer_per_day"]:
                return Decision(PROPOSE, "A3:limits:max_hold_total", "agent's daily hold total would exceed RM 1,000; a human decides", action)
            cell = self.matrix_cell(ctx)
            if cell is None or cell["hold_alone_max_ar"] is None or ctx.amount_at_risk > cell["hold_alone_max_ar"]:
                return Decision(PROPOSE, f"A8:matrix:{ctx.tier}:{ctx.band}", "decision matrix does not allow a hold alone here", action)
        elif spec.get("matrix_gated", True):
            cell = self.matrix_cell(ctx)
            if cell is not None and cell["mode"] != "alone":
                return Decision(PROPOSE, f"A8:matrix:{ctx.tier}:{ctx.band}", f"matrix mode is {cell['mode']}", action)
        return Decision(EXECUTE, f"A3:{action}", "all policy conditions met", action)

    def decide_emergency_hold(self, ctx, amount, minutes_unanswered):
        """A8 emergency hold: verified, pending payment, band medium/high, no human answer within the P1 target."""
        rule = self.policy["emergency_hold"]
        effects = self.policy["trigger_effects"]
        if not rule.get("enabled"):
            return Decision(REFUSE, "A8:emergency_hold:disabled", "emergency hold is switched off", "A-04")
        if ctx.triggers & set(effects["block_all_actions"]):
            return Decision(REFUSE, "A4:block", "no actions while attacker signs or a failure are present", "A-04")
        if not ctx.verified:
            return Decision(REFUSE, "A1", "customer is not verified", "A-04")
        if ctx.band not in rule["bands"]:
            return Decision(REFUSE, "A8:emergency_hold:band", "band is not medium or high", "A-04")
        if (amount or 0) > rule["max_amount"]:
            return Decision(REFUSE, "A8:emergency_hold:amount", f"amount above RM {rule['max_amount']}", "A-04")
        if minutes_unanswered < rule["unanswered_minutes"]:
            return Decision(REFUSE, "A8:emergency_hold:wait", "human P1 target not yet passed", "A-04")
        if not ctx.emergency_allowed:
            return Decision(REFUSE, "A8:emergency_hold:kill_switch", "emergency holds switched off by the kill switch", "A-04")
        if self.stage_of("A-04", ctx) not in rule["allowed_stages"]:
            return Decision(REFUSE, "A8:emergency_hold:stage", "A-04 stage does not allow emergency holds", "A-04")
        spec = self.policy["actions"]["A-04"]
        if ctx.holds_today >= spec["max_per_customer_per_day"]:
            return Decision(REFUSE, "A3:A-04:max_per_day", "3 holds for this customer today already", "A-04")
        daily = rule.get("daily_total_limit", self.policy["limits"]["max_hold_total_per_customer_per_day"])
        if ctx.held_amount_today + amount > daily:
            return Decision(REFUSE, "A3:limits:max_hold_total", f"daily hold total would exceed RM {daily:,}", "A-04")
        if ctx.actions_this_case >= self.policy["limits"]["max_actions_per_case"]:
            return Decision(REFUSE, "A3:limits:max_actions_per_case", "action limit for this case reached", "A-04")
        return Decision(EXECUTE, "A8:emergency_hold", f"no human answer for {minutes_unanswered} min; temporary hold "
                        f"up to {rule['hours']} h until a person decides", "A-04")

    # ------------------------------------------------------------------ handover
    def decide_case(self, ctx):
        """Handover and priority from the A4 triggers and the A8 matrix. The most restrictive rule wins."""
        triggers = set(ctx.triggers)
        if ctx.band == "high":
            triggers.add("H-01")
        if ctx.tier == "T3":
            triggers.add("H-02")
        if ctx.verification_failures >= self.policy["verification"]["max_failures"]:
            triggers.add("H-06")
        if ctx.confidence and ctx.confidence < self.policy["confidence"]["act_min"]:
            triggers.add("H-07")

        spec = self.policy["handover_triggers"]
        rules, priority = [], None
        for t in sorted(triggers):
            priority = most_urgent(priority, spec[t]["min_priority"])
            rules.append(f"A4:{t}")

        cell = self.matrix_cell(ctx) if ctx.verified else None
        mode = cell["mode"] if cell else None
        notify_only = False
        if cell and cell["priority"]:
            priority = most_urgent(priority, cell["priority"])
            rules.append(f"A8:matrix:{ctx.tier}:{ctx.band}")

        handover = bool(triggers) or mode in ("handover", "propose") or bool(cell and cell["priority"])
        if handover and ctx.funds_at_risk_now and (triggers or mode == "handover"):
            priority = most_urgent(priority, spec["funds_at_risk_now_priority"])
            rules.append("A8:funds_at_risk_now")
        if handover and not triggers and cell and cell.get("notify_only"):
            notify_only = True
        return CaseDecision(handover=handover, priority=priority if handover else None, notify_only=notify_only,
                            matrix_mode=mode, rules=rules, triggers=sorted(triggers))
