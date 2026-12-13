"""Fake model client and fake simulator, so tests never spend API credit or need Docker."""
import json
from types import SimpleNamespace


def good_extraction(**over):
    data = {"language": "en", "case_type": "scam_deception", "intent": "stop_payment", "confidence": 0.9,
            "amount_mentioned": 450, "payment_pending": True, "money_already_left": False, "impersonation": True,
            "pressure": False, "authority_mentioned": False, "wants_human": False, "disputes_agent": False,
            "vulnerability": [], "attacker_signals": [], "recognises_payment": None, "summary": "Customer reports a pending RM450 transfer."}
    data.update(over)
    return data


class FakeOpenAI:
    """Returns the queued outputs in order. An Exception instance in the queue is raised instead."""

    def __init__(self, outputs):
        self.outputs, self.calls = list(outputs), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        text = out if isinstance(out, str) else json.dumps(out)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
                               usage=SimpleNamespace(prompt_tokens=500, completion_tokens=80))


class FakeSim:
    """Records tool calls. responses: {tool: (status, body)} or a callable(args)."""

    def __init__(self, responses=None):
        self.responses, self.calls = responses or {}, []

    def __call__(self, name, args):
        self.calls.append((name, args))
        r = self.responses.get(name, (200, {"ok": True}))
        return r(args) if callable(r) else r

    def names(self):
        return [n for n, _ in self.calls]
