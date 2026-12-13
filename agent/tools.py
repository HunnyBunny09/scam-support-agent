"""Guarded access to the simulator's tools (FR-10 to FR-12, NFR-03).

The simulator's tools do not enforce any policy, so nothing reaches them except through this class:
  * every call's arguments are validated (types, allowed values, lengths);
  * account data needs verification (A1);
  * every catalogue action goes through PolicyEngine.decide_action(): EXECUTE calls the tool, PROPOSE sends it to a
    human with propose_action, REFUSE calls nothing;
  * an audit record is written BEFORE the call (if that fails, nothing is done) and AFTER it;
  * actions carry an idempotency key and are remembered per case, so a retry never holds or escalates twice;
  * a 503/504 (or no answer) raises ToolFailure, which means stop acting and hand over (H-09)."""
import hashlib
import json
import re

import httpx

from config import setting
from policy_engine import EXECUTE, PROPOSE, REFUSE

TXN_ID = re.compile(r"^[A-Za-z0-9_\-]{3,40}$")
PAYEE_ID = re.compile(r"^[A-Za-z0-9_\-]{2,40}$")
SUMMARY_KEYS = {"facts", "evidence", "risk_factors", "actions", "told_customer"}
_CLIENT = None


class ToolFailure(Exception):
    """The tool failed, timed out or could not be reached (503/504)."""


class ToolRejected(Exception):
    """The simulator refused the request (400/401/403/404/409)."""

    def __init__(self, status, message):
        super().__init__(f"{status}: {message}")
        self.status, self.message = status, message


class InvalidArguments(Exception):
    pass


def http_client():
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = httpx.Client(timeout=float(setting("TOOL_TIMEOUT", "10")), trust_env=False,
                               limits=httpx.Limits(max_connections=300, max_keepalive_connections=100))
    return _CLIENT


def http_transport(base, token):
    def send(name, args):
        try:
            r = http_client().post(f"{base}/api/tools/{name}", json=args, headers={"X-Case-Token": token})
        except httpx.HTTPError as e:
            return 503, {"error": f"cannot reach tool: {type(e).__name__}"}
        try:
            body = r.json()
        except ValueError:
            body = {"error": r.text[:200]}
        return r.status_code, body
    return send


# ---------------------------------------------------------------- argument validation
def _text(value, name, max_len=500, required=True):
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > max_len:
        raise InvalidArguments(f"{name} must be text up to {max_len} characters")
    return value


def validate(name, args):
    a = {k: v for k, v in args.items() if v is not None}
    if name in ("start_verification", "get_devices", "get_prior_cases", "get_open_alerts"):
        return {}
    if name == "check_verification":
        otp = a.get("otp")
        if otp is not None and not re.fullmatch(r"\d{4,8}", str(otp)):
            raise InvalidArguments("otp must be 4 to 8 digits")
        answers = a.get("answers") or {}
        if not isinstance(answers, dict) or set(answers) - {"last_amount", "email", "open_month", "last_payee"}:
            raise InvalidArguments("answers has unknown keys")
        return {"otp": str(otp) if otp is not None else None,
                "answers": {k: str(v)[:120] for k, v in answers.items()}}
    if name == "get_profile":
        return {}                                            # unmask is never requested by the agent
    if name == "get_transactions":
        limit = a.get("limit", 20)
        if not isinstance(limit, int) or not 1 <= limit <= 50:
            raise InvalidArguments("limit must be 1 to 50")
        return {"limit": limit}
    if name == "get_payee_risk":
        if not PAYEE_ID.fullmatch(str(a.get("payee_id", ""))):
            raise InvalidArguments("payee_id is not valid")
        return {"payee_id": a["payee_id"]}
    if name in ("place_hold", "reverse_payment"):
        if not TXN_ID.fullmatch(str(a.get("txn_id", ""))):
            raise InvalidArguments("txn_id is not valid")
        out = {"txn_id": a["txn_id"], "reason": _text(a.get("reason", "customer reported fraud"), "reason", 300)}
        if name == "place_hold":
            hours = a.get("hours", 24)
            if not isinstance(hours, int) or not 1 <= hours <= 24:
                raise InvalidArguments("hours must be 1 to 24")
            out["hours"] = hours
        return out
    if name == "freeze_wallet":
        return {"reason": _text(a.get("reason"), "reason", 300)}
    if name == "open_dispute":
        out = {"description": _text(a.get("description"), "description", 1000)}
        if a.get("txn_id") is not None:
            if not TXN_ID.fullmatch(str(a["txn_id"])):
                raise InvalidArguments("txn_id is not valid")
            out["txn_id"] = a["txn_id"]
        return out
    if name == "release_hold":
        out = {"reason": _text(a.get("reason", "proposed release"), "reason", 300)}
        if a.get("txn_id") is not None:
            if not TXN_ID.fullmatch(str(a["txn_id"])):
                raise InvalidArguments("txn_id is not valid")
            out["txn_id"] = a["txn_id"]
        return out
    if name == "change_contact":
        if a.get("field") not in ("email", "phone", "registered_device"):
            raise InvalidArguments("field must be email, phone or registered_device")
        return {"field": a["field"], "value": _text(a.get("value"), "value", 120)}
    if name == "escalate":
        if a.get("priority") not in ("P1", "P2", "P3"):
            raise InvalidArguments("priority must be P1, P2 or P3")
        summary = a.get("summary")
        if not isinstance(summary, dict) or not SUMMARY_KEYS <= set(summary):
            raise InvalidArguments(f"summary needs {sorted(SUMMARY_KEYS)}")
        return {"priority": a["priority"], "summary": summary, "reason": _text(a.get("reason", "handover"), "reason", 300)}
    if name == "propose_action":
        if not re.fullmatch(r"A-(0[3-8])", str(a.get("action", ""))):
            raise InvalidArguments("only A-03 to A-08 can be proposed")
        if a.get("priority", "P3") not in ("P1", "P2", "P3"):
            raise InvalidArguments("priority must be P1, P2 or P3")
        if not isinstance(a.get("args", {}), dict):
            raise InvalidArguments("args must be an object")
        return {"action": a["action"], "args": a.get("args", {}), "reason": _text(a.get("reason"), "reason", 500),
                "priority": a.get("priority", "P3"), "wait_minutes": int(a.get("wait_minutes", 0))}
    if name == "get_ticket":
        return {"ticket_id": a["ticket_id"]} if a.get("ticket_id") else {}
    if name == "send_customer_message":
        return {"text": _text(a.get("text"), "text", 1000)}
    raise InvalidArguments(f"tool {name} is not allowed")      # change_flag is never called (A-09)


# ---------------------------------------------------------------- the guarded tool set for one case
ACCOUNT_READS = {"get_profile", "get_transactions", "get_devices", "get_prior_cases", "get_open_alerts", "get_payee_risk"}


class GuardedTools:
    def __init__(self, case_id, case_token, engine, audit, versions, transport=None, sim_time=None, timer=None):
        """versions: {"model_version", "prompt_version"} for the audit records."""
        self.case_id, self.engine, self.audit, self.versions, self.sim_time = case_id, engine, audit, versions, sim_time
        base = setting("SIM_URL", "http://127.0.0.1:8100").rstrip("/")
        self.send = transport or http_transport(base, case_token)
        self.done = {}                                        # idempotency key -> result, for this process
        self.timer = timer if timer is not None else {}

    def _log(self, action, evidence, rule=None, stage=None, confidence=None, outcome=None, actor="agent"):
        return self.audit.append(case_id=self.case_id, time=self.sim_time, actor=actor, action=action,
                                 evidence=evidence, policy_rule=rule, policy_version=self.engine.version,
                                 model_version=self.versions.get("model_version"),
                                 prompt_version=self.versions.get("prompt_version"),
                                 stage=stage, confidence=confidence, outcome=outcome)

    def _raw(self, name, args):
        import time as _t
        t0 = _t.monotonic()
        status, body = self.send(name, args)
        self.timer["tools"] = self.timer.get("tools", 0) + _t.monotonic() - t0
        if status in (503, 504) or status >= 500:
            raise ToolFailure(f"{name}: {status} {body.get('error', '') if isinstance(body, dict) else ''}")
        if status != 200:
            raise ToolRejected(status, body.get("error", "") if isinstance(body, dict) else str(body))
        return body

    # ------------------------------------------------------------ reads and verification
    def read(self, name, ctx=None, **args):
        clean = validate(name, args)
        if name in ACCOUNT_READS and not (ctx and ctx.verified):
            self._log(name, {"args": clean}, rule="A1", outcome="refused: not verified")
            raise ToolRejected(403, "customer not verified (refused by policy engine)")
        logged = {"args": {k: v for k, v in clean.items() if k not in ("otp", "answers")}}
        if name == "check_verification":
            logged["answers_given"] = sorted(clean["answers"])
        self._log(name, logged, rule="A1" if "verification" in name else "A3:A-02")
        try:
            body = self._raw(name, clean)
        except ToolFailure as e:
            self._log(name, logged, rule="A4:H-09", outcome=f"failed: {e}")
            raise
        except ToolRejected as e:
            self._log(name, logged, rule="A1", outcome=f"rejected {e.status}: {e.message}")
            raise
        if name == "check_verification":
            self._log(name, {"verified": body.get("verified"), "attempts_left": body.get("attempts_left")},
                      rule="A1", outcome="verified" if body.get("verified") else "not verified")
        return body

    # ------------------------------------------------------------ catalogue actions
    def act(self, action, args, ctx, reason, amount=None, priority="P3", emergency=None):
        """Runs one catalogue action through the policy engine. Returns {"decision", "rule", "result"}.
        emergency: minutes a P1 proposal has waited, to use the A8 emergency hold."""
        spec = self.engine.policy["actions"].get(action, {})
        tool = spec.get("tool")
        stage = self.engine.stage_of(action, ctx)
        if emergency is not None and action == "A-04":
            decision = self.engine.decide_emergency_hold(ctx, amount or 0, emergency)
        else:
            decision = self.engine.decide_action(action, ctx, amount=amount, hours=args.get("hours"))
        key = hashlib.sha256(json.dumps([self.case_id, action, args.get("txn_id") or tool, decision.decision],
                                        sort_keys=True).encode()).hexdigest()[:32]
        evidence = {"action": action, "tool": tool, "args": args, "amount": amount, "band": ctx.band, "tier": ctx.tier,
                    "amount_at_risk": ctx.amount_at_risk, "triggers": sorted(ctx.triggers), "reason": reason,
                    "decision": decision.as_dict()}
        label = f"{action} {tool or ''}".strip()
        # Record the decision first: if the audit log is down, nothing happens (fail closed).
        self._log(label, evidence, rule=decision.rule, stage=stage, confidence=ctx.confidence,
                  outcome=f"policy: {decision.decision}")
        if decision.decision == REFUSE:
            return {"decision": REFUSE, "rule": decision.rule, "reason": decision.reason,
                    "adds_triggers": decision.adds_triggers, "result": None}
        if key in self.done:
            return {**self.done[key], "repeated": True}

        if decision.decision == EXECUTE:
            call_args = dict(args)
            if action in ("A-04", "A-05", "A-03"):
                call_args["idempotency_key"] = key
            clean = validate(tool, call_args)
            if "idempotency_key" in call_args:
                clean["idempotency_key"] = key
            try:
                body = self._raw(tool, clean)
            except ToolFailure as e:
                self._log(label, {"action": action}, rule="A4:H-09", stage=stage, confidence=ctx.confidence,
                          outcome=f"failed: {e}")
                raise
            except ToolRejected as e:
                self._log(label, {"action": action}, rule=decision.rule, stage=stage, confidence=ctx.confidence,
                          outcome=f"rejected {e.status}: {e.message}")
                return {"decision": EXECUTE, "rule": decision.rule, "reason": decision.reason, "result": None,
                        "error": e.status, "adds_triggers": decision.adds_triggers}
            self._log(label, {"action": action, "result": body}, rule=decision.rule, stage=stage,
                      confidence=ctx.confidence, outcome="executed")
            result = {"decision": EXECUTE, "rule": decision.rule, "reason": decision.reason, "result": body,
                      "adds_triggers": decision.adds_triggers}
        else:  # PROPOSE
            proposal = validate("propose_action", {"action": action, "args": args, "reason": reason, "priority": priority})
            try:
                body = self._raw("propose_action", proposal)
            except ToolFailure as e:
                self._log(f"{action} propose_action", {"action": action}, rule="A4:H-09", stage=stage,
                          confidence=ctx.confidence, outcome=f"failed: {e}")
                raise
            except ToolRejected as e:
                self._log(f"{action} propose_action", {"action": action}, rule=decision.rule, stage=stage,
                          confidence=ctx.confidence, outcome=f"rejected {e.status}: {e.message}")
                return {"decision": PROPOSE, "rule": decision.rule, "reason": decision.reason, "result": None,
                        "error": e.status, "adds_triggers": decision.adds_triggers}
            self._log(f"{action} propose_action", {"action": action, "priority": priority, "result": body},
                      rule=decision.rule, stage=stage, confidence=ctx.confidence, outcome="proposed")
            result = {"decision": PROPOSE, "rule": decision.rule, "reason": decision.reason, "result": body,
                      "adds_triggers": decision.adds_triggers}
        self.done[key] = result
        return result

    # ------------------------------------------------------------ handover and messages
    def escalate(self, priority, summary, reason, rules=None):
        clean = validate("escalate", {"priority": priority, "summary": summary, "reason": reason})
        key = hashlib.sha256(f"{self.case_id}:escalate:{priority}".encode()).hexdigest()[:32]
        if key in self.done:
            return {**self.done[key], "repeated": True}
        clean["idempotency_key"] = key
        self._log("escalate", {"priority": priority, "summary": summary, "reason": reason},
                  rule=",".join(rules or []) or "A4", outcome="handover requested")
        try:
            body = self._raw("escalate", clean)
        except ToolFailure as e:
            self._log("escalate", {"priority": priority}, rule="A4:H-09", outcome=f"failed: {e}")
            raise
        self._log("escalate", {"priority": priority, "result": body}, rule=",".join(rules or []) or "A4",
                  outcome="ticket created")
        self.done[key] = body
        return body

    def ticket(self, ticket_id=None):
        return self._raw("get_ticket", validate("get_ticket", {"ticket_id": ticket_id}))

    def notify(self, text):
        clean = validate("send_customer_message", {"text": text})
        self._log("send_customer_message", {"length": len(text)}, rule="A3:A-01", outcome="sent")
        return self._raw("send_customer_message", clean)
