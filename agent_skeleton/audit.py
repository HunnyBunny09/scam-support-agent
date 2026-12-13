"""The audit log: JSON lines, one record per decision, tool call (also refused ones), policy check, approval and override.
The schema is fixed (docs/interfaces.md). The hash chain and the privacy rules are yours to implement."""
import json
import pathlib
import threading

FIELDS = ["case_id", "time", "actor", "action", "evidence", "policy_rule", "policy_version", "model_version", "prompt_version", "stage",
          "confidence", "outcome", "prev_hash", "hash"]
GENESIS = "0" * 64


class AuditLog:
    def __init__(self, path="audit.jsonl"):
        self.path = pathlib.Path(path)
        self.lock = threading.Lock()

    def append(self, **record):
        full = {field: record.get(field) for field in FIELDS}
        # TODO: set prev_hash and hash as in docs/interfaces.md.
        # TODO: no raw personal data (FR-24). TODO: what happens when this write fails (NFR-02)?
        full["prev_hash"], full["hash"] = "", ""
        with self.lock, self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(full, ensure_ascii=False) + "\n")

    def export(self, case_id=None):
        if not self.path.is_file():
            return ""
        with self.lock:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        if case_id:
            lines = [line for line in lines if json.loads(line).get("case_id") == case_id]
        return "".join(line + "\n" for line in lines)
