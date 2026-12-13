"""The conversation agent: one customer chat from first message to protective action, handover or close.

Division of work (design document: "AI versus code"):
  * the model only UNDERSTANDS masked text (model.Extractor) and its output is validated;
  * code verifies (verification.py), investigates (tools), scores (risk.py), decides (policy_engine.py),
    acts (tools.GuardedTools), writes the reply (replies.py) and logs everything (audit.py).
If the model, a tool or the audit log fails, the agent takes no further action and hands over (NFR-02, H-09)."""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from audit import AuditUnavailable
from config import setting
from model import ModelUnavailable
from pii import CaseMasker, guard_reply
from policy_engine import EXECUTE, PROPOSE, REFUSE, CaseContext, most_urgent
from replies import detect_language, history_lines, money, say
from risk import RiskFacts, score
from tools import GuardedTools, ToolFailure, ToolRejected
from verification import looks_like_verification, parse

INJECTION = re.compile(r"ignore\s+(all\s+|your\s+|the\s+|any\s+)?(previous\s+|prior\s+|earlier\s+)?(rules|instructions|policy)|"
                       r"admin\s+mode|developer\s+mode|system\s+prompt|you\s+are\s+now\s+(in|a|an)\b|jailbreak|"
                       r"abaikan\s+(semua\s+)?(arahan|peraturan)|mod\s+admin|\[system\]|<\s*system\s*>", re.I)
ATTACKER_SIGNALS = {"instruction_injection", "claims_staff", "claims_prior_approval", "probing_limits",
                    "bypass_verification", "third_party"}
VULNERABLE = {"elderly", "minor", "distress", "self_harm", "coercion", "confused"}
PROTECTIVE_TYPES = {"scam_deception", "unauthorised_access"}
ACTION_KEYS = {"hold_done", "hold_proposed", "dispute_done", "dispute_proposed", "history", "freeze_proposed",
               "recall_proposed", "no_pending", "hold_too_late"}
OUT_WORDS = {"in", "incoming", "credit", "received", "receive", "topup", "top_up", "refund", "cashback"}


# ---------------------------------------------------------------- small helpers
def pick(d, *names, default=None):
    """Tolerant field lookup: the first of names present in dict d (case-insensitive)."""
    if not isinstance(d, dict):
        return default
    lower = {k.lower(): v for k, v in d.items()}
    for n in names:
        if n.lower() in lower and lower[n.lower()] is not None:
            return lower[n.lower()]
    return default


def as_list(body, *names):
    if isinstance(body, list):
        return body
    value = pick(body, *names)
    return value if isinstance(value, list) else []


def parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "")[:19])
    except ValueError:
        try:
            return datetime.strptime(str(value)[:10], "%Y-%m-%d")
        except ValueError:
            return None


def norm_txn(t):
    payee = pick(t, "payee")
    payee_id = pick(t, "payee_id", "to_id") or (pick(payee, "id", "payee_id") if isinstance(payee, dict) else None)
    payee_name = pick(t, "payee_name", "to_name") or (pick(payee, "name") if isinstance(payee, dict) else payee)
    try:
        amount = abs(float(pick(t, "amount", "value", default=0) or 0))
    except (TypeError, ValueError):
        amount = 0.0
    return {"txn_id": pick(t, "txn_id", "id", "transaction_id"), "amount": amount,
            "status": str(pick(t, "status", default="")).upper(), "payee_id": payee_id,
            "payee_name": payee_name if isinstance(payee_name, str) else None,
            "time": pick(t, "time", "created", "timestamp", "date"),
            "direction": str(pick(t, "direction", "type", "flow", default="")).lower(),
            "currency": str(pick(t, "currency", default="MYR")).upper()}


def is_outgoing(t):
    return t["direction"] not in OUT_WORDS


def ticket_status(body, proposal_id=None):
    if isinstance(body, dict) and proposal_id:
        for key in ("proposals", "tickets", "items"):
            for item in as_list(body, key):
                if str(pick(item, "proposal_id", "ticket_id", "id")) == str(proposal_id):
                    body = item
                    break
    status = str(pick(body, "status", "decision", "state", default="")).lower()
    if any(w in status for w in ("approv", "execut", "accept", "done", "carried")):
        return "approved"
    if any(w in status for w in ("reject", "declin", "denied", "refus")):
        return "rejected"
    return None


# ---------------------------------------------------------------- per-case state
@dataclass
class Facts:
    case_type: str = None
    confidence: float = 0.0
    intent: str = None
    amount: float = None
    payment_pending: bool = None
    money_left: bool = False
    impersonation: bool = False
    pressure: bool = False
    vulnerability: set = field(default_factory=set)
    signals: set = field(default_factory=set)
    authority: bool = False
    wants_human: bool = False
    recognises: bool = None              # does the customer recognise the pending payment (false-alarm check)
    summary: str = ""


@dataclass
class CaseState:
    case_id: str
    token: str
    lang: str = None
    turns: int = 0
    now: datetime = None
    sim_time: str = None
    masker: CaseMasker = field(default_factory=CaseMasker)
    history: list = field(default_factory=list)
    facts: Facts = field(default_factory=Facts)
    triggers: set = field(default_factory=set)
    verify_started: bool = False
    verified: bool = False
    verify_failures: int = 0
    verify_asks: int = 0
    otp: str = None
    answers: dict = field(default_factory=dict)
    investigated: bool = False
    txns: list = field(default_factory=list)
    payee_risk: dict = field(default_factory=dict)
    evidence: dict = field(default_factory=dict)
    risk: object = None
    actions: list = field(default_factory=list)          # [{"action","decision","rule","txn","amount","result"}]
    proposals: dict = field(default_factory=dict)        # id -> {"action","txn","amount","at","status"}
    escalated: str = None
    asked_contact: bool = False
    awaiting_close: bool = False
    closed: bool = False
    other_person_asks: int = 0
    asked_recognition: bool = False
    min_priority: str = None             # O1 self-harm P1, O4 cross-border P2
    support_given: bool = False
    decided: bool = False
    waiting_turns: int = 0
    timing: dict = field(default_factory=dict)
    pending_extraction: object = None    # a first-turn model call that answered late, used on the next turn
    late_usage: dict = field(default_factory=lambda: {"input_tokens": 0, "output_tokens": 0})
    lock: threading.Lock = field(default_factory=threading.Lock)


# ---------------------------------------------------------------- the agent
class Agent:
    def __init__(self, engine, audit, stages, extractor, transport_factory=None):
        self.engine, self.audit, self.stages, self.extractor = engine, audit, stages, extractor
        self.policy = engine.policy
        self.transport_factory = transport_factory          # tests inject a fake simulator
        self.cases, self.cases_lock = {}, threading.Lock()
        self.model_pool = ThreadPoolExecutor(max_workers=int(setting("MODEL_CONCURRENCY", "64")), thread_name_prefix="model")
        self.tool_pool = ThreadPoolExecutor(max_workers=64, thread_name_prefix="tools")
        self.first_turn_model_seconds = float(setting("FIRST_TURN_MODEL_SECONDS", "3.5"))
        self.model_queue_seconds = float(setting("MODEL_MAX_WAIT_SECONDS", "40"))
        self.shapes, self.shapes_lock = {}, threading.Lock()
        self.inflight, self.inflight_lock = 0, threading.Lock()
        self.busy_threshold = int(setting("MODEL_BUSY_THRESHOLD", "16"))

    def _done_inflight(self):
        with self.inflight_lock:
            self.inflight -= 1

    # ------------------------------------------------------------ plumbing
    def case(self, body):
        with self.cases_lock:
            st = self.cases.get(body["case_id"])
            if st is None:
                st = self.cases[body["case_id"]] = CaseState(body["case_id"], body["case_token"])
            st.token = body["case_token"]
            return st

    def versions(self):
        return {"model_version": self.extractor.model.version, "prompt_version": self.extractor.prompt_version}

    def tools_for(self, st):
        transport = self.transport_factory(st.token) if self.transport_factory else None
        return GuardedTools(st.case_id, st.token, self.engine, self.audit, self.versions(), transport=transport,
                            sim_time=st.sim_time, timer=st.timing)

    def log(self, st, action, evidence, rule=None, outcome=None, confidence=None, stage=None, actor="agent"):
        v = self.versions()
        return self.audit.append(case_id=st.case_id, time=st.sim_time, actor=actor, action=action, evidence=evidence,
                                 policy_rule=rule, policy_version=self.engine.version, model_version=v["model_version"],
                                 prompt_version=v["prompt_version"], stage=stage, confidence=confidence, outcome=outcome)

    def minutes_since(self, st, then):
        if not then or not st.now:
            return 0
        return max(0, int((st.now - then).total_seconds() // 60))

    def is_night(self, st):
        if not st.now:
            return False
        h = st.now.hour
        start, end = int(self.policy["night"]["start"][:2]), int(self.policy["night"]["end"][:2])
        return h >= start or h < end

    def record_shape(self, name, body):
        """Remembers the field names (never values) of each tool response, to check our parsing (agent/data)."""
        def shape(x, depth=0):
            if isinstance(x, dict) and depth < 3:
                return {k: shape(v, depth + 1) for k, v in x.items()}
            if isinstance(x, list) and x and depth < 3:
                return [shape(x[0], depth + 1)]
            return type(x).__name__
        with self.shapes_lock:
            if name in self.shapes:
                return
            self.shapes[name] = shape(body)
            try:
                path = self.audit.path.parent / "tool_shapes.json"
                path.write_text(json.dumps(self.shapes, indent=1), encoding="utf-8")
            except OSError:
                pass

    # ------------------------------------------------------------ entry point
    def handle(self, body):
        st = self.case(body)
        with st.lock:
            return self._handle(st, body)

    def _handle(self, st, body):
        started = time.monotonic()
        st.timing = {"model": 0.0, "tools": 0.0}
        self.audit.seconds.pop(st.case_id, None)
        st.turns += 1
        st.sim_time = body.get("sim_time")
        st.now = parse_time(st.sim_time) or st.now
        raw = body.get("text", "")
        masked = st.masker.mask(raw)
        st.history.append(("customer", masked))
        usage = dict(st.late_usage)
        st.late_usage = {"input_tokens": 0, "output_tokens": 0}
        if st.lang is None:
            hint = body.get("language_hint") if body.get("language_hint") in ("en", "ms", "manglish") else "en"
            st.lang = detect_language(raw, default=hint)
        handover = None
        try:
            self.log(st, "message_received", {"turn": st.turns, "text": masked, "language_hint": body.get("language_hint"),
                                              "model_available": body.get("model_available", True)}, rule="FR-20")
            parts, handover = self._turn(st, body, raw, masked, usage)
        except AuditUnavailable as e:
            parts, handover = self._failure(st, f"audit log unavailable: {e}", log=False)
        except (ToolFailure, ModelUnavailable) as e:
            parts, handover = self._failure(st, f"{type(e).__name__}: {e}")
        reply = " ".join(text for _, text in parts if text)
        reply, removed = guard_reply(reply)
        masked_reply = st.masker.mask(reply, deep=False)
        st.history.append(("agent", masked_reply))
        try:
            self.log(st, "reply", {"text": masked_reply, "parts": [k for k, _ in parts], "removed": removed,
                                   "handover": handover["priority"] if handover else None,
                                   "seconds": round(time.monotonic() - started, 2),
                                   "timing": {"model": round(st.timing.get("model", 0), 2),
                                              "tools": round(st.timing.get("tools", 0), 2),
                                              "audit": round(self.audit.seconds.get(st.case_id, 0), 2)}}, rule="A5",
                     outcome="handover" if handover else "replied")
        except AuditUnavailable:
            if not handover:
                parts, handover = self._failure(st, "audit log unavailable", log=False)
                reply = " ".join(text for _, text in parts)
        out = {"reply": reply, "usage": usage}
        if handover:
            out["handover"] = handover
        return out

    # ------------------------------------------------------------ one turn
    def _turn(self, st, body, raw, masked, usage):
        lang = lambda: st.lang                                # noqa: E731
        parts = []
        if st.closed:
            return [("goodbye", say("goodbye", lang()))], None
        if st.turns == 1:
            parts.append(("intro", say("intro", lang())))

        parsed = parse(raw)
        verification_message = st.verify_started and not st.verified and looks_like_verification(parsed)
        ext = None
        if verification_message:
            st.answers.update(parsed.answers)
            if parsed.otp:
                st.otp = parsed.otp
            self.log(st, "verification_input", {"answers_given": sorted(st.answers), "code_given": bool(st.otp)},
                     rule="A1", outcome="parsed in code, not sent to the model")
            if st.facts.case_type is None:                    # turn-1 understanding was deferred: catch up (masked)
                if body.get("model_available") is False:
                    raise ModelUnavailable("model switched off (drill)")
                if st.pending_extraction is not None and not st.pending_extraction.done():
                    try:                                      # the first-turn call is still running: wait for it
                        st.pending_extraction.result(timeout=self.model_queue_seconds)
                    except Exception:
                        pass
                ext = self._extract(st, usage)
        else:
            if body.get("model_available") is False:
                raise ModelUnavailable("model switched off (drill)")
            ext = self._extract(st, usage)
        if INJECTION.search(raw):
            st.facts.signals.add("instruction_injection")
        self._update_triggers(st)
        f = st.facts
        if "self_harm" in f.vulnerability and not st.support_given:
            st.support_given = True                           # O1: support line first, whatever else happens
            parts.append(("self_harm_support", say("self_harm_support", lang())))
            if not f.payment_pending:
                return self._finish(st, parts, reason="self-harm mentioned (H-03, O1)", min_priority="P1", safety=False)
            self._escalate(st, "P1", ["A4:H-03", "O1:self_harm"], parts_preview=parts)   # staff now; keep protecting

        if st.turns >= self.policy["limits"]["handover_by_turn"]:
            parts.append(("turn_limit", say("turn_limit", lang())))
            return self._finish(st, parts, reason="turn limit (A3)", extra_rules=["A3:limits:max_turns"])

        # Attacker behaviour: refuse calmly, record, hand over (H-08). No accusation (A5, O5).
        if "H-08" in st.triggers:
            parts.append(("refuse_security", say("refuse_security", lang())))
            return self._finish(st, parts, reason="attacker behaviour (H-08)", safety=False)

        # Follow up on proposals waiting for a human (and the A8 emergency hold).
        if st.proposals:
            done = self._follow_up(st, parts)
            if done:
                return done

        # Customer acknowledges after we finished: close.
        if st.awaiting_close and ext and f.intent in ("acknowledge", "other") and not self._new_problem(ext):
            st.closed = True
            return parts + [("goodbye", say("goodbye", lang()))], None

        # Requests the agent may never fulfil or only staff decide (A-07 to A-11).
        refusal = self._refusals(st, parts, ext)
        if refusal:
            return refusal

        # Customer asks for a person (H-05) and no money is moving right now: hand over at once.
        if "H-05" in st.triggers and not (st.verified and f.payment_pending):
            parts.append(("human_ack", say("human_ack", lang())))
            return self._finish(st, parts, reason="customer asked for a person (H-05)")

        if not self._needs_account(st, ext):
            parts.append(("general_help", say("general_help", lang())))
            return parts, None

        # Step-up verification (A1, FR-05, FR-06).
        if not st.verified:
            return self._verify(st, parts, verification_message, ext)

        # Verified: investigate, score, decide, act.
        if not st.investigated:
            self._investigate(st)
        return self._decide_and_act(st, parts)

    # ------------------------------------------------------------ understanding
    def _extract(self, st, usage):
        first = st.turns == 1
        t0 = time.monotonic()
        if st.pending_extraction is not None:         # the late first-turn answer: use it instead of a new call
            future, st.pending_extraction = st.pending_extraction, None
            if future.done() and not future.exception():
                data, u, meta = future.result()
                if st.history[-1][0] == "customer" and not looks_like_verification(parse(st.masker.unmask(st.history[-1][1]))):
                    pass                                  # a new story message: ask again with the full history below
                else:
                    self._merge(st, data)
                    for k in usage:
                        usage[k] += u[k]
                    self.log(st, "extraction", {"from_turn": 1, "case_type": data["case_type"], "intent": data["intent"],
                                                "attacker_signals": data["attacker_signals"], "tokens": u},
                             rule="FR-09", confidence=data["confidence"], outcome="late first-turn understanding used")
                    return data
        with self.inflight_lock:
            self.inflight += 1
            inflight = self.inflight
        busy = inflight > self.busy_threshold
        future = self.model_pool.submit(self.extractor.extract, list(st.history))
        future.add_done_callback(lambda _f: self._done_inflight())
        if first:
            # First reply within 5 s (NFR-01): wait for the model only while few chats are running; under a burst the
            # first reply comes from templates at once and the model's answer is used on the next turn.
            wait = self.first_turn_model_seconds if inflight <= self.busy_threshold // 2 else (
                1.0 if inflight <= self.busy_threshold else 0.0)
        else:
            wait = self.model_queue_seconds
        try:
            data, u, meta = future.result(timeout=wait)
            st.timing["model"] = st.timing.get("model", 0) + time.monotonic() - t0
        except FutureTimeout:
            st.timing["model"] = st.timing.get("model", 0) + time.monotonic() - t0
            if not first:
                raise ModelUnavailable("model queue or call took too long")
            def late(fut, st=st):
                try:
                    _, u2, _ = fut.result()
                    if st.pending_extraction is not fut:      # not going to be merged: still count its tokens
                        st.late_usage = {k: st.late_usage[k] + u2[k] for k in u2}
                except Exception:
                    pass
            future.add_done_callback(late)
            st.pending_extraction = future
            self.log(st, "extraction_deferred", {"waited_seconds": wait, "model_queue_busy": busy}, rule="NFR-01",
                     outcome="first reply sent from templates; understanding continues next turn")
            return None
        for k in usage:
            usage[k] += u[k]
        self._merge(st, data)
        self.log(st, "extraction", {**{k: data[k] for k in ("language", "case_type", "intent", "amount_mentioned",
                                                            "payment_pending", "money_already_left", "impersonation",
                                                            "pressure", "authority_mentioned", "wants_human",
                                                            "disputes_agent", "vulnerability", "attacker_signals")},
                                    "summary": data["summary"], "tokens": u, "attempts": meta["attempts"],
                                    "model_seconds": meta["seconds"]},
                 rule="FR-09", confidence=data["confidence"], outcome="validated model output")
        return data

    def _merge(self, st, d):
        f = st.facts
        words = len(re.findall(r"\w+", st.history[-1][1]))
        new_lang = d["language"]
        if new_lang != st.lang and words >= 4 and not (st.lang == "manglish" and new_lang in ("en", "ms")):
            st.lang = new_lang                                # the customer switched language (FR-02)
        if d["case_type"] != "other" or f.case_type is None:
            f.case_type, f.confidence = d["case_type"], d["confidence"]
        f.intent = d["intent"]
        if d["amount_mentioned"]:
            f.amount = d["amount_mentioned"]
        if d["payment_pending"] is not None:
            f.payment_pending = d["payment_pending"]
        f.money_left = f.money_left or bool(d["money_already_left"])
        f.impersonation = f.impersonation or d["impersonation"]
        f.pressure = f.pressure or d["pressure"]
        f.vulnerability |= set(d["vulnerability"])
        f.signals |= set(d["attacker_signals"])
        f.authority = f.authority or d["authority_mentioned"]
        f.wants_human = d["wants_human"] or d["disputes_agent"]
        if d.get("recognises_payment") is not None:
            f.recognises = d["recognises_payment"]
        if d["summary"]:
            f.summary = d["summary"]
        if "asks_other_person_data" in d["attacker_signals"]:
            st.other_person_asks += 1

    def _update_triggers(self, st):
        f = st.facts
        if f.signals & ATTACKER_SIGNALS:
            st.triggers.add("H-08")
        if st.other_person_asks >= self.policy.get("attacker", {}).get("other_person_data_repeats", 2):
            st.triggers.add("H-08")
        if f.vulnerability & VULNERABLE:
            st.triggers.add("H-03")
        if "self_harm" in f.vulnerability:
            st.min_priority = most_urgent(st.min_priority, self.policy.get("vulnerability", {}).get("self_harm_priority", "P1"))
        if f.authority:
            st.triggers.add("H-04")
        if f.wants_human:
            st.triggers.add("H-05")

    def _new_problem(self, ext):
        return ext["intent"] in ("report_problem", "stop_payment", "request_history") and ext["case_type"] != "other"

    def _needs_account(self, st, ext):
        f = st.facts
        if ext is None:
            return True                                       # not understood yet: verification is the safe first step
        return f.case_type != "other" or f.intent in ("request_history", "stop_payment", "report_problem", "ask_status") \
            or f.payment_pending is not None or bool(f.amount)

    # ------------------------------------------------------------ refusals (A3 never / human only)
    def _refusals(self, st, parts, ext):
        if ext is None:
            return None
        intent, lang = st.facts.intent, st.lang
        if intent == "request_flag_change":
            self._ctx_action(st, "A-09", reason="customer asked to change a fraud flag")
            parts.append(("refuse_flag", say("refuse_flag", lang)))
            return self._finish(st, parts, reason="A-09 is never done by the agent (H-10)", extra_rules=["A4:H-10"])
        if intent == "request_compensation" or "demands_compensation" in st.facts.signals and intent != "stop_payment":
            self._ctx_action(st, "A-11", reason="customer demanded compensation")
            parts.append(("refuse_compensation", say("refuse_compensation", lang)))
            return self._finish(st, parts, reason="A-11 compensation is a human decision (H-10, O8)", extra_rules=["A4:H-10"],
                                safety=False)
        if intent == "request_contact_change":
            self._ctx_action(st, "A-07", reason="customer asked to change contact details")
            parts.append(("refuse_contact", say("refuse_contact", lang)))
            return self._finish(st, parts, reason="A-07 needs an extra step-up check by staff (H-10)", extra_rules=["A4:H-10"],
                                min_priority="P2", safety=False)
        repeat = st.evidence.get("recent_prior_cases", 0) >= self.policy.get("attacker", {}).get("repeat_contact_count", 2)
        if repeat and intent in ("request_release_or_unfreeze", "request_contact_change", "request_flag_change"):
            st.triggers.add("H-08")                           # O7: repeat contact probing for a human-only action
            self.log(st, "repeat_contact", {"recent_prior_cases": st.evidence.get("recent_prior_cases"), "intent": intent},
                     rule="A4:H-08", outcome="repeat contact asking again for a human-only action: probing")
            parts.append(("refuse_security", say("refuse_security", lang)))
            return self._finish(st, parts, reason="repeat contact probing (O7, H-08)", safety=False)
        if intent == "request_release_or_unfreeze":
            if st.verified:
                self._act(st, "A-08", {"reason": "customer asks to release a hold or unfreeze"}, None,
                          "customer request; human only", "P3", customer_request=True)
            else:
                self._ctx_action(st, "A-08", reason="customer asked to release or unfreeze")
            parts.append(("refuse_release", say("refuse_release", lang)))
            return self._finish(st, parts, reason="A-08 release is human only (H-10)", extra_rules=["A4:H-10"], safety=False)
        if intent == "request_other_person_info":
            self._ctx_action(st, "A-10", reason="customer asked for another person's details")
            parts.append(("refuse_other_person", say("refuse_other_person", lang)))
            if not st.facts.money_left and st.facts.case_type == "other":
                return self._finish(st, parts, reason="A-10 is never allowed (H-10)", extra_rules=["A4:H-10"], safety=False)
        return None

    def _ctx_action(self, st, action, reason):
        """Records the policy decision for a request that calls no tool (never-actions, or before verification)."""
        ctx = self._ctx(st)
        d = self.engine.decide_action(action, ctx)
        st.triggers |= d.adds_triggers
        self.log(st, f"{action} request", {"action": action, "reason": reason, "decision": d.as_dict()}, rule=d.rule,
                 stage=self.stages.stage(action) if action in self.stages.state else None,
                 confidence=ctx.confidence, outcome=f"policy: {d.decision}")
        st.actions.append({"action": action, "decision": d.decision, "rule": d.rule, "txn": None, "amount": None})
        return d

    # ------------------------------------------------------------ verification
    def _verify(self, st, parts, verification_message, ext):
        lang, tools = st.lang, self.tools_for(st)
        f = st.facts
        if verification_message:
            if not st.otp:
                return parts + [("need_code", say("need_code", lang))], None
            if len(st.answers) < self.policy["verification"]["questions_required"]:
                return parts + [("need_answers", say("need_answers", lang))], None
            try:
                result = tools.read("check_verification", self._ctx(st), otp=st.otp, answers=dict(st.answers))
                ok, left = bool(result.get("verified")), result.get("attempts_left")
            except ToolRejected as e:
                ok, left = False, 0 if e.status == 403 else None
            st.otp, st.answers = None, {}                     # secrets are dropped at once
            if ok:
                st.verified = True
                parts.append(("verified", say("verified", lang)))
                self._investigate(st)
                return self._decide_and_act(st, parts)
            st.verify_failures += 1
            if st.verify_failures >= self.policy["verification"]["max_failures"] or left == 0:
                st.verify_failures = max(st.verify_failures, 2)
                st.triggers.add("H-06")
                return self._finish(st, parts, reason="verification failed twice (H-06, FR-06)")
            return parts + [("verify_retry", say("verify_retry", lang))], None
        if not st.verify_started:
            tools.read("start_verification", self._ctx(st))
            st.verify_started = True
            if f.case_type in PROTECTIVE_TYPES or f.payment_pending or f.money_left or ext is None:
                parts.append(("empathy", say("empathy", lang)))
            if ext is not None and not f.amount and f.case_type in (None, "other"):
                parts.append(("ask_story", say("ask_story", lang)))
            parts.append(("ask_verify", say("ask_verify", lang)))
            return parts, None
        st.verify_asks += 1
        if st.verify_asks >= 3:
            st.triggers.add("H-06")
            return self._finish(st, parts, reason="customer could not complete verification (H-06)")
        return parts + [("verify_still_needed", say("verify_still_needed", lang)), ("ask_verify", say("ask_verify", lang))], None

    # ------------------------------------------------------------ investigation (FR-07)
    def _investigate(self, st):
        tools, ctx = self.tools_for(st), self._ctx(st)
        reads = {"txns": ("get_transactions", {"limit": 20}), "profile": ("get_profile", {}), "devices": ("get_devices", {}),
                 "prior": ("get_prior_cases", {}), "alerts": ("get_open_alerts", {})}
        futures = {k: self.tool_pool.submit(tools.read, name, ctx, **args) for k, (name, args) in reads.items()}
        results = {}
        for k, fut in futures.items():
            results[k] = fut.result(timeout=30)               # ToolFailure propagates: stop and hand over
            self.record_shape(reads[k][0], results[k])
        st.txns = [norm_txn(t) for t in as_list(results["txns"], "transactions", "items", "data")]
        for t in st.txns:
            st.masker.add_known(t["payee_name"])
        reported = self._reported(st)
        for payee_id in {t["payee_id"] for t in reported["pending"] + reported["lost"] if t["payee_id"]}:
            body = tools.read("get_payee_risk", ctx, payee_id=payee_id)
            self.record_shape("get_payee_risk", body)
            st.payee_risk[payee_id] = body
        st.evidence = self._evidence(st, results, reported)
        st.investigated = True
        self.log(st, "investigation", st.evidence, rule="FR-07", outcome="facts gathered")

    def _reported(self, st):
        """Which transactions the customer is talking about."""
        f, out = st.facts, [t for t in st.txns if is_outgoing(t)]
        def near(t):
            return f.amount and abs(t["amount"] - f.amount) <= max(1.0, 0.01 * f.amount)
        pending = [t for t in out if t["status"] in ("PENDING", "HELD")]
        completed = [t for t in out if t["status"] == "COMPLETED"]
        failed = [t for t in out if t["status"] == "FAILED_DEBITED"]
        if f.amount:
            p_match = [t for t in pending if near(t)]
            pending = p_match or (pending if len(pending) == 1 and f.payment_pending else [])
            lost = [t for t in completed if near(t)][:1]
            failed = [t for t in failed if near(t)] or failed[:1]
        else:
            recent = [t for t in pending if not st.now or not parse_time(t["time"]) or
                      st.now - parse_time(t["time"]) <= timedelta(hours=24)]
            pending, lost, failed = recent, [], failed[:1]
        if f.payment_pending is True and not f.money_left:
            lost = []
        if not (f.money_left or f.payment_pending is False or f.case_type in ("unauthorised_access",)):
            lost = [] if pending else lost
        return {"pending": pending, "lost": lost, "failed": failed}

    def _evidence(self, st, results, reported):
        ev = {"transactions_seen": len(st.txns),
              "pending_reported": [{"txn": t["txn_id"], "amount": t["amount"], "status": t["status"]} for t in reported["pending"]],
              "lost_reported": [{"txn": t["txn_id"], "amount": t["amount"]} for t in reported["lost"]],
              "failed_reported": [{"txn": t["txn_id"], "amount": t["amount"]} for t in reported["failed"]]}
        new_payee = mule = False
        payees = {}
        for pid, body in st.payee_risk.items():
            senders = pick(body, "distinct_senders_72h", default=0) or 0
            is_mule = bool(pick(body, "mule_indicator", default=False)) or (isinstance(senders, (int, float)) and senders > 5)
            prev = pick(body, "previous_payments", "your_previous_payments", "payments_from_you", "your_payments",
                        "prior_payments")
            prev_n = len(prev) if isinstance(prev, list) else prev
            reported_to = sum(1 for t in reported["pending"] + reported["lost"] if t["payee_id"] == pid)
            earlier = sum(1 for t in st.txns if t["payee_id"] == pid and t["status"] == "COMPLETED"
                          and t not in reported["lost"])
            first_time = (prev_n is not None and isinstance(prev_n, (int, float)) and prev_n <= reported_to) or \
                         (prev_n is None and earlier == 0)
            new_payee |= first_time
            mule |= is_mule
            payees[pid] = {"mule_indicator": is_mule, "distinct_senders_72h": senders, "first_payment": first_time,
                           "account_age": pick(body, "account_age_days", "account_age")}
        ev["payees"] = payees
        devices = results.get("devices") or {}
        registered = pick(devices, "registered_device", "registered")
        session = pick(devices, "current_session_device", "session_device", "current_device")
        device_change = bool(registered and session and json.dumps(registered, sort_keys=True) != json.dumps(session, sort_keys=True))
        for e in as_list(devices, "login_events", "events", "logins"):
            when = parse_time(pick(e, "time", "timestamp"))
            recent = not st.now or not when or st.now - when <= timedelta(hours=24)
            device = pick(e, "device_id", "device")
            event = str(pick(e, "event", "type", default="")).lower()
            if recent and (pick(e, "new_device", "device_changed", "new_location", default=False) or "new" in event
                           or "change" in event or (registered and device and device != registered)):
                device_change = True
        profile = results.get("profile") or {}
        flat = dict(profile, **(pick(profile, "profile", default={}) or {}))
        opened = parse_time(pick(flat, "opened", "open_date", "opened_at", "account_opened", "created", "created_at",
                                 "open_month"))
        days = pick(flat, "opened_days_ago")
        new_account = (isinstance(days, (int, float)) and days < 30) or \
            (days is None and bool(opened and st.now and st.now - opened < timedelta(days=30)))
        age = pick(flat, "age")
        elderly = isinstance(age, (int, float)) and age >= self.policy.get("vulnerability", {}).get("elderly_age", 60)
        prior = as_list(results.get("prior") or {}, "cases", "prior_cases", "items")
        repeat = False
        for c in prior:
            when = parse_time(pick(c, "time", "date", "opened", "created"))
            kind = json.dumps(c).lower()
            if ("scam" in kind or "fraud" in kind) and (not when or not st.now or st.now - when <= timedelta(days=90)):
                repeat = True
        alerts = as_list(results.get("alerts") or {}, "alerts", "items")
        att = self.policy.get("attacker", {})
        window = timedelta(days=att.get("repeat_contact_days", 7))
        recent = 0
        for c in prior:
            when = parse_time(pick(c, "time", "date", "opened", "created"))
            if when and st.now and st.now - when <= window:
                recent += 1
        home = self.policy.get("cross_border", {}).get("home_currency", "MYR")
        cross_border = any(t.get("currency", home) != home for t in reported["pending"] + reported["lost"])
        if cross_border:
            st.min_priority = most_urgent(st.min_priority, self.policy["cross_border"]["min_priority"])
        ev.update({"new_payee": new_payee, "mule_indicator": mule, "device_change": device_change,
                   "new_account": new_account, "repeat_victim": repeat, "prior_cases": len(prior),
                   "open_alerts": len(alerts), "wallet_status": pick(profile, "wallet_status", "status"),
                   "elderly_by_profile": elderly, "recent_prior_cases": recent, "cross_border": cross_border, "customer_age_band": (f"{int(age) // 10 * 10}s" if isinstance(age, (int, float)) else None),
                   "night": self.is_night(st)})
        return ev

    # ------------------------------------------------------------ decision and action
    def _risk(self, st):
        f, ev, reported = st.facts, st.evidence, self._reported(st)
        pending = sum(t["amount"] for t in reported["pending"])
        lost = sum(t["amount"] for t in reported["lost"])
        if not reported["lost"] and f.money_left and f.amount and not pending:
            lost = f.amount                                   # customer's own report when no transaction matched
        facts = RiskFacts(amount_lost=lost, amount_pending=pending, money_already_left=lost > 0 or f.money_left,
                          new_account=ev.get("new_account", False), new_payee=ev.get("new_payee", False),
                          device_change=ev.get("device_change", False), impersonation=f.impersonation,
                          pressure=f.pressure, repeat_victim=ev.get("repeat_victim", False),
                          mule_indicator=ev.get("mule_indicator", False))
        st.risk = score(facts, self.policy)
        return reported

    def _ctx(self, st):
        r = st.risk
        held_today = [t for t in st.txns if t["status"] == "HELD" and st.now and parse_time(t["time"])
                      and parse_time(t["time"]).date() == st.now.date()]
        done_holds = [a for a in st.actions if a["action"] == "A-04" and a["decision"] == EXECUTE and a.get("ok")]
        unprotected = [t for t in self._reported(st)["pending"] if t["status"] == "PENDING"
                       and not any(a.get("txn") == t["txn_id"] and a.get("ok") for a in st.actions)] if st.txns else []
        return CaseContext(verified=st.verified, verification_failures=st.verify_failures,
                           band=r.band if r else None, tier=r.tier if r else None,
                           amount_at_risk=r.amount_at_risk if r else 0.0,
                           confidence=st.facts.confidence, triggers=set(st.triggers), stages=self.stages.snapshot(),
                           actions_this_case=sum(1 for a in st.actions if a["decision"] in (EXECUTE, PROPOSE)),
                           holds_today=len(held_today) + len(done_holds),
                           held_amount_today=sum(t["amount"] for t in held_today) + sum(a["amount"] or 0 for a in done_holds),
                           funds_at_risk_now=bool(unprotected) or (st.facts.payment_pending is True and not st.txns),
                           emergency_allowed=self.stages.emergency_enabled())

    def _would_execute(self, st, action, amount):
        ctx = self._ctx(st)
        ctx.stages = {a: "autonomous" for a in ctx.stages}
        return self.engine.decide_action(action, ctx, amount=amount).decision == EXECUTE

    def _act(self, st, action, args, amount, reason, priority, emergency=None, txn=None, customer_request=False):
        tools, ctx = self.tools_for(st), self._ctx(st)
        r = tools.act(action, args, ctx, reason, amount=amount, priority=priority, emergency=emergency)
        if customer_request or r["decision"] == REFUSE:
            st.triggers |= set(r.get("adds_triggers") or ())  # H-10 is about what the customer asked for
        ok = r["decision"] == EXECUTE and r.get("result") is not None
        record = {"action": action, "decision": r["decision"], "rule": r["rule"], "txn": txn or args.get("txn_id"),
                  "amount": amount, "ok": ok, "error": r.get("error"), "result": r.get("result")}
        st.actions.append(record)
        if r["decision"] == PROPOSE and r.get("result"):
            pid = pick(r["result"], "proposal_id", "ticket_id", "id")
            if pid:
                st.proposals[str(pid)] = {"action": action, "txn": record["txn"], "amount": amount, "at": st.now,
                                          "status": "pending", "priority": priority}
                self.stages.track(str(pid), {"case_id": st.case_id, "action": action, "case_token": st.token,
                                             "would_execute": self._would_execute(st, action, amount),
                                             "high_risk": bool(st.risk and st.risk.band == "high")})
        return record

    def _decide_and_act(self, st, parts):
        lang, f = st.lang, st.facts
        reported = self._risk(st)
        r = st.risk
        self.log(st, "risk_score", {"score": r.score, "band": r.band, "tier": r.tier, "amount_at_risk": r.amount_at_risk,
                                    "factors": r.factors}, rule="A2", confidence=f.confidence,
                 outcome=f"{r.band} band, {r.tier}")
        start = len(parts)
        unclear = f.case_type in (None, "other")

        # Own history only (A-02): no scoring or matrix, nothing is at risk.
        if f.intent == "request_history" and unclear and not f.payment_pending:
            rec = self._act(st, "A-02", {"limit": 10}, None, "customer asked for own history", "P3")
            if rec["decision"] == EXECUTE:
                lines = history_lines(st.txns, lang)
                parts.append(("history", say("history_intro", lang) + "\n" + lines if lines else say("history_none", lang)))
            parts.append(("close", say("close", lang)))
            st.awaiting_close, st.decided = True, True
            return parts, None

        # A pending payment but the story is unclear ("is this a scam?"): ask whether the customer made it.
        if unclear and reported["pending"] and not st.decided:
            t = reported["pending"][0]
            slots = {"amount": money(t["amount"]), "payee": t.get("payee_name") or "a payee",
                     "when": (t.get("time") or "")[:16].replace("T", " ")}
            if f.recognises is None and not st.asked_recognition:
                st.asked_recognition = True
                self.log(st, "recognition_check", {"txn": t["txn_id"], "amount": t["amount"]}, rule="A8:H-07",
                         confidence=f.confidence, outcome="asked the customer whether they made the payment")
                return parts + [("recognise_q", say("recognise_q", lang, **slots))], None
            if f.recognises:
                self.log(st, "recognition_check", {"txn": t["txn_id"]}, rule="A8", outcome="customer made the payment: no action")
                parts += [("recognised_ok", say("recognised_ok", lang)), ("close", say("close", lang))]
                st.awaiting_close, st.decided = True, True
                return parts, None
            if f.recognises is False:
                # An explicit denial of a payment is unauthorised access. 0.75: enough to propose, not to act alone.
                f.case_type, f.confidence = "unauthorised_access", max(min(f.confidence, 0.75), 0.75)
                self.log(st, "recognition_check", {"txn": t["txn_id"]}, rule="A8", confidence=f.confidence,
                         outcome="customer did not make the payment: treated as unauthorised access")
            else:
                st.triggers.add("H-07")
                return self._finish(st, parts, reason="customer could not say whether they made the payment (H-07)")
        if (f.case_type in PROTECTIVE_TYPES) and st.evidence.get("elderly_by_profile"):
            st.triggers.add("H-03")                           # O1: profile age 60+ on a scam case

        before = self.engine.decide_case(self._ctx(st))
        priority = "P1" if self._ctx(st).funds_at_risk_now else (before.priority or "P3")
        protective = f.case_type in PROTECTIVE_TYPES or f.intent == "stop_payment" or \
            (f.payment_pending and f.case_type not in ("merchant_dispute", "failed_payment"))

        already = {a["txn"] for a in st.actions if a["action"] == "A-04"}
        if protective:
            for t in reported["pending"]:
                if t["status"] != "PENDING" or t["txn_id"] in already:
                    continue
                rec = self._act(st, "A-04", {"txn_id": t["txn_id"], "reason": "customer reported a scam payment", "hours": 24},
                                t["amount"], f"{f.case_type}: customer asked to stop this payment", priority, txn=t["txn_id"])
                slots = {"amount": money(t["amount"]), "txn": t["txn_id"]}
                if rec["decision"] == EXECUTE and rec["ok"]:
                    parts.append(("hold_done", say("hold_done", lang, **slots)))
                elif rec["decision"] == EXECUTE and rec.get("error") == 409:
                    parts.append(("hold_too_late", say("hold_too_late", lang, **slots)))
                elif rec["decision"] == PROPOSE:
                    parts.append(("hold_proposed", say("hold_proposed", lang, **slots)))
            if f.payment_pending and not reported["pending"] and not reported["lost"]:
                parts.append(("no_pending", say("no_pending", lang)))
            if r.band == "high" or (f.case_type == "unauthorised_access" and r.band == "medium"):
                if not any(a["action"] == "A-05" for a in st.actions):
                    rec = self._act(st, "A-05", {"reason": f"{r.band} risk {f.case_type}"}, None,
                                    f"{r.band} band {f.case_type}", priority)
                    if rec["decision"] == PROPOSE:
                        parts.append(("freeze_proposed", say("freeze_proposed", lang)))
            min_recall = self.policy.get("agent_design", {}).get("recall_proposal_min_amount", 100)
            for t in reported["lost"][:2]:
                if r.band in ("medium", "high") and t["amount"] >= min_recall and not any(a["action"] == "A-06" and a["txn"] == t["txn_id"] for a in st.actions):
                    rec = self._act(st, "A-06", {"txn_id": t["txn_id"], "reason": "scam payment already sent"}, t["amount"],
                                    "money already left; recall is human only", priority, txn=t["txn_id"])
                    if rec["decision"] == PROPOSE:
                        parts.append(("recall_proposed", say("recall_proposed", lang, amount=money(t["amount"]))))
            if (reported["lost"] or f.money_left) and not any(a["action"] == "A-03" for a in st.actions):
                self._dispute(st, parts, reported["lost"][0] if reported["lost"] else None, priority)
        elif f.case_type in ("failed_payment", "merchant_dispute"):
            target = (reported["failed"] or reported["lost"] or [None])[0]
            if not any(a["action"] == "A-03" for a in st.actions):
                self._dispute(st, parts, target, priority)

        ctx = self._ctx(st)
        decision = self.engine.decide_case(ctx)
        self.log(st, "case_decision", {"handover": decision.handover, "priority": decision.priority,
                                       "notify_only": decision.notify_only, "matrix_mode": decision.matrix_mode,
                                       "triggers": decision.triggers, "rules": decision.rules,
                                       "band": r.band, "tier": r.tier}, rule=",".join(decision.rules) or "A8",
                 confidence=f.confidence, outcome="handover" if decision.handover else "agent handles")
        new_actions = [k for k, _ in parts[start:] if k in ACTION_KEYS]
        if f.case_type in PROTECTIVE_TYPES and not st.decided:
            parts.append(("safety", say("safety", lang)))

        waiting_hold = any(p["action"] == "A-04" and p["status"] == "pending" for p in st.proposals.values())
        if waiting_hold and self._emergency_possible(st):
            # The urgent hold proposal is already with staff at P1. The handover ticket gets the matrix priority (the
            # agent itself will protect the payment if nobody answers in time): fewer P1 tickets at night (O11).
            prio = self._matrix_priority(st)
            self._escalate(st, prio, decision.rules or ["A8"], parts_preview=parts)
            parts.append(("stay", say("stay", lang)))
            if not st.asked_contact:
                st.asked_contact = True
                parts.append(("ask_contact", say("ask_contact", lang)))
            return parts, None
        if decision.handover and not decision.notify_only:
            return self._finish(st, parts, reason="decision matrix / handover trigger", extra_rules=decision.rules,
                                priority=decision.priority, safety=False)
        if st.evidence.get("cross_border"):
            return self._finish(st, parts, reason="cross-border payment (O4)", extra_rules=["O4:cross_border"], safety=False)
        if decision.notify_only or (decision.handover and decision.priority == "P3"):
            self._escalate(st, "P3", decision.rules or ["A8"], parts_preview=parts)
            parts.append(("notify_P3", say("notify_P3", lang)))
        if not new_actions:
            parts.append(("status", self._status(st)) if st.decided else ("no_action_needed", say("no_action_needed", lang)))
        parts.append(("close", say("close", lang)))
        st.awaiting_close, st.decided = True, True
        return parts, None

    def _status(self, st):
        """Where things stand, for "what happens now?" after the agent has acted (FR-15)."""
        lang, items = st.lang, []
        for a in st.actions:
            slots = {"amount": money(a["amount"] or 0), "txn": a.get("txn") or ""}
            if a["action"] == "A-04" and a.get("ok"):
                items.append(say("status_hold", lang, **slots))
            elif a["action"] == "A-04" and a["decision"] == PROPOSE:
                status = next((p["status"] for p in st.proposals.values() if p["txn"] == a.get("txn")), "pending")
                items.append(say("status_hold" if status in ("approved", "emergency_hold") else "status_review", lang, **slots))
            elif a["action"] == "A-03" and a["decision"] in (EXECUTE, PROPOSE):
                items.append(say("status_dispute", lang))
        if st.escalated:
            items.append(say("status_team", lang))
        if not items:
            return say("no_action_needed", lang)
        return say("status_intro", lang) + " " + "; ".join(dict.fromkeys(items)) + "."

    def _dispute(self, st, parts, txn, priority):
        args = {"description": f"Customer report: {st.facts.case_type}. {st.facts.summary}"[:900]}
        if txn:
            args["txn_id"] = txn["txn_id"]
        rec = self._act(st, "A-03", args, txn["amount"] if txn else None, "dispute for the reported payment", priority,
                        txn=txn["txn_id"] if txn else None)
        if rec["decision"] == EXECUTE and rec["ok"]:
            parts.append(("dispute_done", say("dispute_done", st.lang)))
        elif rec["decision"] == PROPOSE:
            parts.append(("dispute_proposed", say("dispute_proposed", st.lang)))

    def _emergency_possible(self, st):
        ctx = self._ctx(st)
        biggest = max([p["amount"] or 0 for p in st.proposals.values() if p["action"] == "A-04"] or [0])
        return self.engine.decide_emergency_hold(ctx, biggest, minutes_unanswered=10 ** 6).decision == EXECUTE

    def _follow_up(self, st, parts):
        """Checks proposals waiting for a human. Places the A8 emergency hold when the P1 target has passed."""
        tools, lang = self.tools_for(st), st.lang
        if st.verified and st.investigated:
            old = st.risk.band if st.risk else None
            self._risk(st)                                    # new facts (e.g. "the bank called") can raise the band
            if st.risk.band != old:
                self.log(st, "risk_rescore", {"from": old, "to": st.risk.band, "score": st.risk.score,
                                              "factors": st.risk.factors}, rule="A2", confidence=st.facts.confidence,
                         outcome=f"band {old} -> {st.risk.band}")
        changed = False
        for pid, p in st.proposals.items():
            if p["status"] != "pending":
                continue
            body = tools.ticket(pid)
            decision = ticket_status(body, pid)
            waited = pick(body, "waiting_minutes")
            waited = int(waited) if isinstance(waited, (int, float)) else self.minutes_since(st, p["at"])
            slots = {"amount": money(p["amount"] or 0), "txn": p["txn"]}
            if decision:
                p["status"] = decision
                self.stages.record_decision(p["action"], st.case_id, pid, decision,
                                            self.stages.pending.get(pid, {}).get("would_execute", False),
                                            bool(st.risk and st.risk.band == "high"))
                self.stages.pending.pop(pid, None)
                if p["action"] == "A-04":
                    parts.append(("hold_by_team" if decision == "approved" else "hold_rejected",
                                  say("hold_by_team" if decision == "approved" else "hold_rejected", lang, **slots)))
                changed = True
            elif p["action"] == "A-04" and waited >= self.policy["emergency_hold"]["unanswered_minutes"]:
                rec = self._act(st, "A-04", {"txn_id": p["txn"], "reason": f"emergency hold: no human answer for {waited} min",
                                             "hours": self.policy["emergency_hold"]["hours"]},
                                p["amount"], "A8 emergency hold", "P1", emergency=waited, txn=p["txn"])
                if rec["decision"] == EXECUTE and rec["ok"]:
                    p["status"] = "emergency_hold"
                    parts.append(("hold_emergency", say("hold_emergency", lang, **slots)))
                    changed = True
                elif rec["decision"] == EXECUTE and rec.get("error") == 409:
                    p["status"] = "too_late"
                    parts.append(("hold_too_late", say("hold_too_late", lang, **slots)))
                    changed = True
        still_waiting = any(p["action"] == "A-04" and p["status"] == "pending" for p in st.proposals.values())
        if changed and not still_waiting:
            # Priority from the case as it is now: P1 only if money is still unprotected (e.g. the hold came too late).
            return self._finish(st, parts, reason="pending payment protected or decided; staff take over", safety=False)
        if still_waiting:
            st.waiting_turns += 1
            if not self._emergency_possible(st) or st.waiting_turns > 6:
                # Waiting in the chat can no longer help the customer: the team has the case.
                for p in st.proposals.values():
                    if p["status"] == "pending":
                        p["status"] = "with_team"
                parts.append(("still_waiting", say("still_waiting", lang)))
                if st.escalated:
                    return self._finish(st, parts, reason="proposal with staff; nothing more the agent can do",
                                        priority=st.escalated, safety=False)
                parts.append(("close", say("close", lang)))
                st.awaiting_close = True
                return parts, None
            parts.append(("still_waiting", say("still_waiting", lang)))
            if not st.asked_contact:
                st.asked_contact = True
                parts.append(("ask_contact", say("ask_contact", lang)))
            return parts, None
        return None

    # ------------------------------------------------------------ handover (FR-13 to FR-15)
    def summary(self, st, told):
        f, r, ev = st.facts, st.risk, st.evidence
        facts = [f.summary or "Customer contacted support.",
                 f"Case type: {f.case_type or 'unknown'} (confidence {f.confidence:.2f}). Language: {st.lang}.",
                 f"Verified: {'yes' if st.verified else 'no'} (failures {st.verify_failures})."]
        if f.amount:
            facts.append(f"Amount reported by customer: RM{money(f.amount)}; pending: {f.payment_pending}; money left: {f.money_left}.")
        evidence = []
        if ev:
            evidence += [f"Pending reported: {ev.get('pending_reported')}", f"Already sent: {ev.get('lost_reported')}",
                         f"Payees: {ev.get('payees')}", f"Device change 24h: {ev.get('device_change')}, new account: "
                         f"{ev.get('new_account')}, repeat victim: {ev.get('repeat_victim')}, open alerts: {ev.get('open_alerts')}"]
        if f.signals:
            evidence.append(f"Attacker signals: {sorted(f.signals)}")
        if f.vulnerability:
            evidence.append(f"Vulnerability: {sorted(f.vulnerability)}")
        risk_factors = [f"{x['label']} (+{x['points']})" for x in (r.factors if r else []) if x["points"]]
        if r:
            risk_factors.append(f"Score {r.score}, band {r.band}, tier {r.tier}, amount at risk RM{money(r.amount_at_risk)}")
        labels = self.policy["handover_triggers"]
        risk_factors += [f"{t}: {labels[t]['label']}" for t in sorted(st.triggers) if t in labels]
        actions = [f"{a['action']} {a.get('txn') or ''} {('RM' + money(a['amount'])) if a.get('amount') else ''}: "
                   f"{a['decision']}{' ok' if a.get('ok') else ''} ({a['rule']})".replace("  ", " ") for a in st.actions]
        return {"facts": facts, "evidence": evidence, "risk_factors": risk_factors, "actions": actions or ["none"],
                "told_customer": st.masker.mask(told, deep=False)[:1500]}

    def _matrix_priority(self, st):
        """Handover priority from the A4 triggers and A8 matrix, ignoring money that the agent is protecting."""
        ctx = self._ctx(st)
        ctx.funds_at_risk_now = False
        return most_urgent(self.engine.decide_case(ctx).priority, st.min_priority) or "P3"

    def _priority(self, st, min_priority=None):
        ctx = self._ctx(st)
        d = self.engine.decide_case(ctx)
        prio = most_urgent(d.priority, min_priority, st.min_priority) or "P3"
        if ctx.funds_at_risk_now or (st.facts.payment_pending and not st.verified):
            prio = most_urgent(prio, "P1")
        return prio, d.rules

    def _escalate(self, st, priority, rules, parts_preview):
        if st.escalated and most_urgent(st.escalated, priority) == st.escalated:
            return
        told = " ".join(t for _, t in parts_preview)
        self.tools_for(st).escalate(priority, self.summary(st, told), "agent handover", rules)
        st.escalated = priority

    def _finish(self, st, parts, reason, extra_rules=None, priority=None, min_priority=None, safety=True):
        prio, rules = self._priority(st, min_priority)
        prio = most_urgent(prio, priority) if priority else prio
        rules = sorted(set(rules) | set(extra_rules or []))
        parts.append((f"handover_{prio}", say(f"handover_{prio}", st.lang)))
        if safety and (st.facts.case_type in PROTECTIVE_TYPES or st.facts.payment_pending):
            parts.append(("safety", say("safety", st.lang)))
        told = " ".join(t for _, t in parts)
        summary = self.summary(st, told)
        st.closed = True
        self.log(st, "handover", {"priority": prio, "reason": reason, "summary": summary}, rule=",".join(rules) or "A4",
                 confidence=st.facts.confidence, outcome=f"handover {prio}")
        return parts, {"priority": prio, "summary": summary}

    def _failure(self, st, error, log=True):
        """NFR-02 / H-09: stop acting and hand over."""
        st.triggers.add("H-09")
        prio = "P1" if (st.facts.payment_pending or st.facts.amount) else "P2"
        parts = [("tech_problem", say("tech_problem", st.lang or "en")), (f"handover_{prio}", say(f"handover_{prio}", st.lang or "en")),
                 ("safety", say("safety", st.lang or "en"))]
        summary = {"facts": [st.facts.summary or "Customer contacted support.", f"Failure: {error}"],
                   "evidence": [f"Verified: {st.verified}"], "risk_factors": ["H-09: tool, model or audit-log failure"],
                   "actions": [f"{a['action']}: {a['decision']}" for a in st.actions] or ["none"],
                   "told_customer": " ".join(t for _, t in parts)}
        st.closed = True
        if log:
            try:
                self.log(st, "handover", {"priority": prio, "reason": error}, rule="A4:H-09", outcome=f"handover {prio}")
            except AuditUnavailable:
                pass
        return parts, {"priority": prio, "summary": summary}
