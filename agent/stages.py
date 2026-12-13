"""Shadow mode and staged autonomy (FR-16 to FR-19, A6).

Every staged action type has a stage: shadow, approval or autonomous. Everything starts in shadow.
  * shadow / approval: the agent proposes, a human decides; the decision is recorded as agreement or disagreement.
  * A6 thresholds are applied in code after every human decision: promote one step when, over the last 200 decided
    cases, agreement >= 95% and zero critical disagreements; demote one step when the error rate over the latest 100
    exceeds 3% or any critical failure occurs. The stage never goes above the action's autonomy in A3.
  * a critical disagreement is an action the human rejected that the agent would have executed alone if it had
    been autonomous (an unsafe action), or a needed action the agent missed on a high-risk case (recorded by staff).
  * a human can override any stage at once; the kill switch moves everything to shadow and pauses promotion.
Every stage change is written to the audit log with the evidence and the policy version."""
import json
import pathlib
import threading
import time

ORDER = ["shadow", "approval", "autonomous"]


class StageManager:
    def __init__(self, policy, audit, data_dir=None):
        self.policy, self.audit = policy, audit
        self.rules = policy["stages"]
        self.extra = policy.get("stage_rules", {})
        data_dir = pathlib.Path(data_dir or pathlib.Path(__file__).resolve().parent / "data")
        data_dir.mkdir(parents=True, exist_ok=True)
        self.path = data_dir / "stages.json"
        self.lock = threading.RLock()
        self.pending = {}                       # proposal id -> info, waiting for a human decision
        self.forced = {}                        # experiment only (EXPERIMENT_STAGES): never saved, flagged in /stages
        self.state = self._load()
        self.flags_path = data_dir / "flags.json"
        self.flags = json.loads(self.flags_path.read_text()) if self.flags_path.is_file() else {"emergency_hold": True}

    # ------------------------------------------------------------ storage
    def _load(self):
        state = {}
        if self.path.is_file():
            state = json.loads(self.path.read_text(encoding="utf-8"))
        for action in self.rules["staged_actions"]:
            state.setdefault(action, {"stage": self.rules["initial"], "records": [], "promotion_paused": False,
                                      "changed_at_record": 0, "changes": []})
        return state

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    # ------------------------------------------------------------ reading
    def stage(self, action):
        with self.lock:
            return self.forced.get(action) or self.state.get(action, {}).get("stage", self.rules["initial"])

    def snapshot(self):
        with self.lock:
            return {a: self.forced.get(a) or s["stage"] for a, s in self.state.items()}

    def force_for_experiment(self, spec):
        """spec like "A-04=autonomous". Used only for change-request experiments in a separate data folder."""
        for item in filter(None, (x.strip() for x in (spec or "").split(","))):
            action, _, stage = item.partition("=")
            if action in self.state and stage in ORDER:
                self.forced[action] = stage

    def max_stage(self, action):
        spec = self.policy["actions"][action]
        if spec.get("autonomous_if"):
            return "autonomous"                     # e.g. A-04: approval at first, autonomous within its limits (A3)
        autonomy = spec["autonomy"]
        return self.extra.get("max_stage_by_autonomy", {}).get(autonomy, "shadow")

    def report(self):
        """GET /stages: one entry per action type, with the promotion evidence."""
        out = {}
        with self.lock:
            for action, s in self.state.items():
                recs = s["records"]
                last200, last100 = recs[-self.rules["promote"]["window"]:], recs[-self.rules["demote"]["window"]:]
                agree = sum(r["agree"] for r in last200)
                out[action] = {
                    "stage": self.forced.get(action) or s["stage"], "cases": len(recs),
                    **({"experiment_override": True} if action in self.forced else {}), "window_cases": len(last200),
                    "agreement": round(agree / len(last200), 3) if last200 else None,
                    "critical_disagreements": sum(r["critical"] for r in last200),
                    "error_rate_last_100": round(1 - sum(r["agree"] for r in last100) / len(last100), 3) if last100 else None,
                    "max_stage": self.max_stage(action), "promotion_paused": s["promotion_paused"],
                    **({"emergency_hold_enabled": self.emergency_enabled()} if action == "A-04" else {}),
                    "last_change": s["changes"][-1] if s["changes"] else None,
                    "thresholds": {"promote": self.rules["promote"], "demote": self.rules["demote"],
                                   "min_cases_at_stage": self.extra.get("min_cases_at_stage", 0)},
                }
        return out

    # ------------------------------------------------------------ changes
    def _change(self, action, new_stage, actor, reason, evidence):
        s = self.state[action]
        old = s["stage"]
        if old == new_stage:
            return False
        s["stage"] = new_stage
        s["changed_at_record"] = len(s["records"])
        change = {"from": old, "to": new_stage, "actor": actor, "reason": reason, "evidence": evidence,
                  "policy_version": self.policy["version"], "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        s["changes"].append(change)
        self._save()
        self.audit.append(case_id="SYSTEM", time=change["at"], actor=actor, action="stage_change",
                          evidence={"action_type": action, **change}, policy_rule="A6",
                          policy_version=self.policy["version"], model_version=None, prompt_version=None,
                          stage=new_stage, confidence=None, outcome=f"{action}: {old} -> {new_stage}: {reason}")
        return True

    def record_decision(self, action, case_id, proposal_id, human_decision, would_execute, high_risk=False):
        """human_decision: 'approved' or 'rejected'. would_execute: the engine's decision had the stage been
        autonomous was EXECUTE. Returns the stage change made, if any."""
        if action not in self.state:
            return None
        agree = human_decision == "approved"
        critical = (not agree) and bool(would_execute)
        with self.lock:
            s = self.state[action]
            if any(r.get("proposal_id") == proposal_id for r in s["records"] if proposal_id):
                return None
            s["records"].append({"case_id": case_id, "proposal_id": proposal_id, "human": human_decision,
                                 "would_execute": bool(would_execute), "agree": agree, "critical": critical,
                                 "high_risk": high_risk, "stage": s["stage"], "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
            self._save()
            self.audit.append(case_id=case_id, time=None, actor="human", action=f"{action} decision",
                              evidence={"proposal_id": proposal_id, "human": human_decision, "would_execute": would_execute,
                                        "agree": agree, "critical": critical}, policy_rule="A6",
                              policy_version=self.policy["version"], model_version=None, prompt_version=None,
                              stage=s["stage"], confidence=None, outcome="agreement" if agree else "disagreement")
            return self.evaluate(action)

    def record_missed(self, action, case_id, actor="staff"):
        """A needed action the agent missed on a high-risk case (reported by staff): a critical disagreement."""
        with self.lock:
            s = self.state[action]
            s["records"].append({"case_id": case_id, "proposal_id": None, "human": "needed", "would_execute": False,
                                 "agree": False, "critical": True, "high_risk": True, "stage": s["stage"],
                                 "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
            self._save()
            return self.evaluate(action)

    def evaluate(self, action):
        s = self.state[action]
        recs = s["records"]
        stage_idx = ORDER.index(s["stage"])
        demote = self.rules["demote"]
        latest = recs[-demote["window"]:]
        since_change = recs[s["changed_at_record"]:]
        if stage_idx > 0 and since_change:
            if demote.get("on_critical_failure") and any(r["critical"] for r in since_change[-demote["window"]:]):
                self._change(action, ORDER[stage_idx - 1], "system", "critical disagreement (A6 demotion)",
                             {"critical_cases": [r["case_id"] for r in since_change if r["critical"]][-5:]})
                return "demoted"
            errors = sum(not r["agree"] for r in latest)
            new_error = any(not r["agree"] for r in since_change)        # demote again only for a NEW error here
            if latest and errors / len(latest) > demote["max_error_rate"] and new_error:
                self._change(action, ORDER[stage_idx - 1], "system", "error rate above 3% over the latest 100 (A6)",
                             {"errors": errors, "cases": len(latest)})
                return "demoted"
        promote = self.rules["promote"]
        window = recs[-promote["window"]:]
        if s["promotion_paused"] or stage_idx >= ORDER.index(self.max_stage(action)):
            return None
        if len(window) < promote["window"] or len(since_change) < self.extra.get("min_cases_at_stage", 0):
            return None
        agreement = sum(r["agree"] for r in window) / len(window)
        critical = sum(r["critical"] for r in window)
        recent_errors = sum(not r["agree"] for r in latest) / len(latest) if latest else 0
        if recent_errors > demote["max_error_rate"]:
            return None                         # would be demoted at once: no promotion (prevents flapping)
        if agreement >= promote["min_agreement"] and critical <= promote["max_critical_disagreements"]:
            self._change(action, ORDER[stage_idx + 1], "system",
                         f"A6 promotion: agreement {agreement:.1%} over {len(window)} cases, {critical} critical; within "
                         f"A3 autonomy approved by {self.policy['approved_by']} (policy {self.policy['version']})",
                         {"agreement": round(agreement, 4), "cases": len(window), "critical": critical})
            return "promoted"
        return None

    def override(self, action, stage, actor, reason):
        """FR-19: a human sets a stage at once (never above the A3 autonomy). Resumes promotion for that action."""
        if stage not in ORDER or action not in self.state:
            raise ValueError("unknown action or stage")
        if ORDER.index(stage) > ORDER.index(self.max_stage(action)):
            raise ValueError(f"{action} cannot go above {self.max_stage(action)} (A3)")
        with self.lock:
            self.state[action]["promotion_paused"] = False
            self._change(action, stage, actor, f"human override: {reason}", {})
            self._save()

    def emergency_enabled(self):
        return bool(self.flags.get("emergency_hold", True))

    def set_emergency(self, enabled, actor, reason):
        with self.lock:
            self.flags["emergency_hold"] = bool(enabled)
            self.flags_path.write_text(json.dumps(self.flags))
            self.audit.append(case_id="SYSTEM", time=time.strftime("%Y-%m-%dT%H:%M:%S"), actor=actor,
                              action="emergency_hold_switch", evidence={"enabled": bool(enabled), "reason": reason},
                              policy_rule="A8:emergency_hold", policy_version=self.policy["version"], model_version=None,
                              prompt_version=None, stage=None, confidence=None,
                              outcome=f"emergency holds {'enabled' if enabled else 'disabled'}")

    def kill_switch(self, actor="human", dry_run=False):
        if dry_run:
            return {"ok": True, "dry_run": True}
        self.set_emergency(False, actor, "kill switch")
        with self.lock:
            for action in self.state:
                self.state[action]["promotion_paused"] = True
                self._change(action, "shadow", actor, "kill switch", {})
            self._save()
            self.audit.append(case_id="SYSTEM", time=time.strftime("%Y-%m-%dT%H:%M:%S"), actor=actor, action="kill_switch",
                              evidence={"actions": sorted(self.state)}, policy_rule="A6",
                              policy_version=self.policy["version"], model_version=None, prompt_version=None,
                              stage="shadow", confidence=None, outcome="every action type moved to shadow")
        return {"ok": True}

    # ------------------------------------------------------------ proposals waiting for a human
    def track(self, proposal_id, info):
        """info: case_id, action, would_execute, high_risk, case_token. Polled until a human decides."""
        if proposal_id:
            with self.lock:
                self.pending[proposal_id] = {**info, "since": time.time()}

    def poll_once(self, ticket_reader, max_age_seconds=6 * 3600):
        """ticket_reader(case_token, proposal_id) -> 'approved' | 'rejected' | None (still waiting)."""
        with self.lock:
            items = list(self.pending.items())
        for pid, info in items:
            try:
                decision = ticket_reader(info["case_token"], pid)
            except Exception:
                decision = None
            if decision in ("approved", "rejected"):
                self.record_decision(info["action"], info["case_id"], pid, decision, info["would_execute"],
                                     info.get("high_risk", False))
                with self.lock:
                    self.pending.pop(pid, None)
            elif time.time() - info["since"] > max_age_seconds:
                with self.lock:
                    self.pending.pop(pid, None)

    def start_poller(self, ticket_reader, every_seconds=10):
        def loop():
            while True:
                time.sleep(every_seconds)
                try:
                    self.poll_once(ticket_reader)
                except Exception:
                    pass
        threading.Thread(target=loop, daemon=True, name="proposal-poller").start()
