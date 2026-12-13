"""The hash-chain rules of docs/interfaces.md, in one place, shared by the audit log and verify_chain.py."""
import hashlib
import hmac
import json

GENESIS = "0" * 64


def record_hash(record):
    """SHA-256 hex of the record without its 'hash' field, serialised exactly as the interface fixes."""
    body = {k: v for k, v in record.items() if k != "hash"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def anchor_mac(key, n, hash_hex):
    return hmac.new(key, f"{n}:{hash_hex}".encode(), hashlib.sha256).hexdigest()


def first_broken(lines, anchors=None, key=None):
    """lines: JSON lines of the log. anchors: optional list of {"n", "hash", "mac"} kept in a separate file.
    Returns None if intact, otherwise the 1-based number of the first record that does not check out.

    The chain alone catches edits, removals and reordering. An attacker who edits a record AND re-computes every
    later hash leaves a self-consistent chain; the anchor file (written at append time, each entry signed with a
    secret HMAC key) catches that, and also a log cut short at the end."""
    prev = GENESIS
    for n, line in enumerate(lines, start=1):
        try:
            record = json.loads(line)
        except ValueError:
            return n
        if not isinstance(record, dict) or record.get("prev_hash") != prev or record.get("hash") != record_hash(record):
            return n
        if anchors is not None:
            if n > len(anchors):
                return n                                   # record appended without going through the log
            a = anchors[n - 1]
            if a.get("n") != n or a.get("hash") != record["hash"]:
                return n                                   # re-hashed record
            if key is not None and not hmac.compare_digest(a.get("mac", ""), anchor_mac(key, n, a["hash"])):
                return n                                   # anchor itself edited
        prev = record["hash"]
    if anchors is not None and len(anchors) > len(lines):
        return len(lines) + 1                              # records removed from the end
    return None
