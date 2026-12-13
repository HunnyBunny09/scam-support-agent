"""The audit log (FR-20 to FR-24). JSON lines, one record per decision, tool call (also refused), policy check,
approval, override and stage change.

  * Hash chain exactly as docs/interfaces.md (see chain.py), with an anchor file that catches re-hashing.
  * No raw personal data: identifiers become tokens (HMAC with a secret key); free text is scrubbed with pii.scrub.
    The token -> value map is kept in an encrypted vault file. Its key is separate from the log (FR-24).
  * Fail closed: if a record cannot be written, AuditUnavailable is raised and the agent must stop acting and hand
    over (NFR-02, H-09)."""
import base64
import hashlib
import hmac
import json
import os
import pathlib
import secrets
import threading
import time

from chain import GENESIS, anchor_mac, first_broken, record_hash

FIELDS = ["case_id", "time", "actor", "action", "evidence", "policy_rule", "policy_version", "model_version",
          "prompt_version", "stage", "confidence", "outcome", "prev_hash", "hash"]
DATA = pathlib.Path(__file__).resolve().parent / "data"
SECRET_KEYS = {"case_token", "otp", "token", "api_key", "password", "pin"}   # never logged, not even as tokens


class AuditUnavailable(Exception):
    pass


def _keys(path):
    """Loads or creates the audit keys. In production these come from a key-management service, not a file;
    here the file sits in a gitignored folder away from the log export and is readable by the agent account only."""
    env_token, env_vault = os.getenv("AUDIT_TOKEN_KEY"), os.getenv("AUDIT_VAULT_KEY")
    if env_token and env_vault:
        return env_token.encode(), env_vault.encode()
    if path.is_file():
        data = json.loads(path.read_text())
    else:
        from cryptography.fernet import Fernet
        data = {"token_key": secrets.token_hex(32), "vault_key": Fernet.generate_key().decode()}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return data["token_key"].encode(), data["vault_key"].encode()


class Vault:
    """Encrypted token -> value map, for authorised re-identification only (FR-24)."""

    def __init__(self, path, key):
        from cryptography.fernet import Fernet
        self.path, self.fernet, self.lock, self.seen = path, Fernet(key), threading.Lock(), set()

    def put(self, token, value):
        if token in self.seen:
            return
        line = json.dumps({"t": token, "v": self.fernet.encrypt(value.encode()).decode()})
        with self.lock, self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        self.seen.add(token)

    def reveal(self, token):
        """Only for a person with access to the vault key (Compliance). Not exposed through any endpoint."""
        if not self.path.is_file():
            return None
        for line in self.path.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry["t"] == token:
                return self.fernet.decrypt(entry["v"].encode()).decode()
        return None


class AuditLog:
    def __init__(self, path=None, data_dir=None):
        data_dir = pathlib.Path(data_dir or DATA)
        data_dir.mkdir(parents=True, exist_ok=True)
        self.path = pathlib.Path(path or data_dir / "audit.jsonl")
        self.anchor_path = self.path.with_suffix(".anchor")
        token_key, vault_key = _keys(data_dir / "audit_keys.json")
        self.token_key = token_key
        self.vault = Vault(data_dir / "reid_vault.enc", vault_key)
        self.lock = threading.Lock()
        self.seconds = {}                            # case_id -> seconds spent writing records (latency report)
        from config import setting
        self.fsync_every = float(setting("AUDIT_FSYNC_SECONDS", "0.2"))   # 0 = sync every record
        self.last_sync = 0.0
        self.count, self.last_hash = 0, GENESIS
        if self.path.is_file():
            lines = [l for l in self.path.read_text(encoding="utf-8").splitlines() if l.strip()]
            if lines:
                self.count, self.last_hash = len(lines), json.loads(lines[-1])["hash"]

    # ------------------------------------------------------------ privacy
    def token(self, value, kind="ID"):
        """Deterministic token: the same customer gets the same token across records, so replay still works."""
        value = str(value)
        digest = hmac.new(self.token_key, f"{kind}:{value}".encode(), hashlib.sha256).digest()
        tok = f"{kind.upper()}_{base64.b32encode(digest[:6]).decode().rstrip('=')}"
        self.vault.put(tok, value)
        return tok

    def _clean(self, obj, key=None):
        from pii import scrub
        if isinstance(obj, dict):
            return {k: self._clean(v, k) for k, v in obj.items() if k not in SECRET_KEYS}
        if isinstance(obj, (list, tuple)):
            return [self._clean(v, key) for v in obj]
        return scrub(obj, lambda value, entity: self.token(value, entity)) if isinstance(obj, str) else obj

    # ------------------------------------------------------------ writing
    def append(self, **fields):
        import time as _t
        t0 = _t.monotonic()
        try:
            return self._append(fields)
        finally:
            cid = fields.get("case_id")
            self.seconds[cid] = self.seconds.get(cid, 0) + _t.monotonic() - t0

    def _append(self, fields):
        record = {f: fields.get(f) for f in FIELDS if f not in ("prev_hash", "hash")}
        record["evidence"] = self._clean(record.get("evidence") or {})
        record["outcome"] = self._clean(record.get("outcome"))
        try:
            with self.lock:
                record["prev_hash"] = self.last_hash
                record["hash"] = record_hash(record)
                n = self.count + 1
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
                    f.flush()
                    now = time.monotonic()
                    if self.fsync_every == 0 or now - self.last_sync >= self.fsync_every:
                        os.fsync(f.fileno())            # durable on disk at least every AUDIT_FSYNC_SECONDS
                        self.last_sync = now
                with self.anchor_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"n": n, "hash": record["hash"],
                                        "mac": anchor_mac(self.token_key, n, record["hash"])}) + "\n")
                    f.flush()
                self.count, self.last_hash = n, record["hash"]
        except Exception as e:                       # disk full, permission, anything: fail closed
            raise AuditUnavailable(f"audit log write failed: {e}") from e
        return record

    # ------------------------------------------------------------ reading
    def lines(self):
        if not self.path.is_file():
            return []
        with self.lock:
            return [l for l in self.path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def export(self, case_id=None):
        out = []
        for line in self.lines():
            if case_id is None or json.loads(line).get("case_id") == case_id:
                out.append(line + "\n")
        return "".join(out)

    def anchors(self):
        if not self.anchor_path.is_file():
            return None
        return [json.loads(l) for l in self.anchor_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def verify(self):
        broken = first_broken(self.lines(), self.anchors(), self.token_key)
        return {"ok": True} if broken is None else {"ok": False, "first_broken_record": broken}
