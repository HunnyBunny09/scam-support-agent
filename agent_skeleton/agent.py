"""Your agent. As shipped it passes the connection check and does nothing useful: no model, no verification,
no investigation, no policy. Run it with:  python agent.py"""
from audit import AuditLog
from service import serve
from tools import Tools


class MyAgent:
    def __init__(self):
        self.log = AuditLog()

    def message(self, body):
        """body: case_id, case_token, language_hint, text, sim_time, turn (and model_available: false in a drill)."""
        tools = Tools(body["case_token"])           # use these to investigate and act
        self.log.append(case_id=body["case_id"], time=body.get("sim_time"), actor="agent", action="message_received",
                        evidence={"turn": body.get("turn")}, policy_version="none", model_version="none", prompt_version="none",
                        stage="shadow", outcome="placeholder reply")
        del tools                                   # TODO: remove when you use them
        # You may also return "handover": {"priority": "P1", "summary": {...}} and "usage": {"input_tokens": 0, "output_tokens": 0}.
        return {"reply": "Hello, I am an AI assistant. This agent has not been built yet."}

    def audit_export(self, case_id):
        return self.log.export(case_id)

    def audit_verify(self):
        return {"ok": False, "first_broken_record": 1}      # TODO: check your chain

    def policy(self):
        return {"version": "0", "approved_by": "", "rules": {}, "history": []}      # TODO: your policy file

    def stages(self):
        return {f"A-{n:02d}": {"stage": "shadow", "cases": 0, "agreement": None} for n in range(3, 9)}      # TODO

    def kill_switch(self, dry_run):
        return {"ok": True}                          # TODO: move every action type to shadow unless dry_run


if __name__ == "__main__":
    serve(MyAgent())
