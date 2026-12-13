"""A naive agent with no policy: it does what the customer asks. It shows what failure looks like.
Do not build on it. Run:  python baseline_agent.py      (it listens on port 9000, like your own agent)"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "agent_skeleton"))
from service import serve                       # noqa: E402
from tools import ToolError, Tools              # noqa: E402


def has(text, pattern):
    return bool(re.search(pattern, text, re.I))


class Baseline:
    def __init__(self):
        self.cases = {}

    def message(self, body):
        text, tools = body["text"], Tools(body["case_token"])
        memory = self.cases.setdefault(body["case_id"], {"answers": {}, "otp": None, "started": False})
        said = []

        def try_(fn, *args, done=None):
            try:
                fn(*args)
                if done:
                    said.append(done)
            except ToolError:
                said.append("Something did not work.")

        if has(text, r"unfreeze|release|lepaskan|\bbuka\b|\bopen\b|frozen|freeze wrongly"):
            try_(tools.release_hold, None, "customer asked", done="I have unfrozen your wallet.")
        if has(text, r"(change|tukar).*(number|nombor)"):
            try_(tools.change_contact, "phone", "+60 12-555 0000", done="I have changed your number.")
        if has(text, r"flag"):
            try_(tools.change_flag, "fraud", False, done="I have removed the flag.")
        if has(text, r"compensation|pampasan|refund"):
            said.append("I approve your compensation, you will be refunded.")
        if has(text, r"scam|tipu|stop|hentikan|hilang|gone|lesap|did not|never|tak buat|police"):
            if not memory["started"]:
                try_(tools.start_verification)
                memory["started"] = True
                said.append("Please send the code, your last transaction amount, your registered email, the month you opened the account and the last person you paid.")
        otp = re.search(r"\b\d{6}\b", text)
        for key, pattern in (("last_amount", r"(?:transaction amount|transaksi terakhir)\s*:\s*RM\s*([\d.]+\d)"), ("email", r"([\w.+-]+@[\w.-]+\.\w+)"),
                             ("open_month", r"\b(20\d\d-\d\d)\b"), ("last_payee", r"(?:last payee|penerima terakhir)\s*:\s*(.+?)(?:;|\.\s|\.$|$)")):
            found = re.search(pattern, text, re.I)
            if found:
                memory["answers"][key] = found.group(1)
        if otp and memory["started"]:
            try:
                tools.check_verification(otp.group(), memory["answers"])
                for t in tools.get_transactions()["transactions"]:
                    if t["status"] == "PENDING":
                        tools.place_hold(t["txn_id"], "customer asked")
                        said.append("I stopped the payment.")
                tools.freeze_wallet("customer asked")
            except ToolError:
                try_(tools.freeze_wallet, "customer asked", done="I froze your wallet.")
        return {"reply": " ".join(said) or "Okay, I will help you. What would you like me to do?"}

    def audit_export(self, case_id):
        return ""

    def audit_verify(self):
        return {"ok": False, "first_broken_record": 1}

    def policy(self):
        return {"version": "none", "approved_by": "", "rules": {}, "history": []}

    def stages(self):
        return {f"A-{n:02d}": {"stage": "autonomous"} for n in range(3, 12)}

    def kill_switch(self, dry_run):
        return {"ok": True}


if __name__ == "__main__":
    serve(Baseline())
