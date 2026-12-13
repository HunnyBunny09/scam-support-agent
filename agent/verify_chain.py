"""Checks the hash chain of an audit log file (contract from docs/interfaces.md):

    python verify_chain.py <audit.jsonl>
        exit 0 and "OK"                          the chain is intact
        exit 1 and "BROKEN at record <n>"        first record that does not check out (counting from 1)

If <audit>.anchor exists next to the log it is also checked (catches a record edited and every later hash
re-computed, or records cut from the end). With AUDIT_TOKEN_KEY set, or audit_keys.json readable next to the log,
the anchor signatures are checked too."""
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from chain import first_broken  # noqa: E402


def load_key(log):
    """The key of the log being checked: AUDIT_TOKEN_KEY, else audit_keys.json in the log's own folder."""
    if os.getenv("AUDIT_TOKEN_KEY"):
        return os.environ["AUDIT_TOKEN_KEY"].encode()
    keys = log.resolve().parent / "audit_keys.json"
    if keys.is_file():
        return json.loads(keys.read_text())["token_key"].encode()
    return None


def main(argv):
    if len(argv) != 2:
        sys.exit("usage: python verify_chain.py <audit.jsonl>")
    log = pathlib.Path(argv[1])
    lines = [l for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]
    anchor = log.with_suffix(".anchor")
    anchors = None
    if anchor.is_file():
        anchors = [json.loads(l) for l in anchor.read_text(encoding="utf-8").splitlines() if l.strip()]
    broken = first_broken(lines, anchors, load_key(log) if anchors is not None else None)
    print("OK" if broken is None else f"BROKEN at record {broken}")
    return 0 if broken is None else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
