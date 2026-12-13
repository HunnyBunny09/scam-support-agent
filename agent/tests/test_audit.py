"""Audit trail: chain format, privacy, fail-closed and the tamper check (edit, remove, reorder, re-hash, truncate)."""
import json
import pathlib
import subprocess
import sys

import pytest

AGENT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT))
from audit import FIELDS, AuditLog, AuditUnavailable  # noqa: E402
from chain import GENESIS, first_broken, record_hash  # noqa: E402


@pytest.fixture
def log(tmp_path):
    a = AuditLog(data_dir=tmp_path)
    for i in range(6):
        a.append(case_id=f"C{i % 2}", time=f"2026-12-07T22:1{i}", actor="agent", action="place_hold" if i == 3 else "reply",
                 evidence={"turn": i, "customer_text": "email lim620@mail.example code 618570", "case_token": "SECRET"},
                 policy_rule="A3:A-04", policy_version="1.0", model_version="gpt-6-luna", prompt_version="p1",
                 stage="shadow", confidence=0.9, outcome="ok")
    return a


def run_verify(path):
    r = subprocess.run([sys.executable, str(AGENT.parent / "verify_chain.py"), str(path)], capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


def test_records_have_all_fields_and_follow_the_spec(log):
    lines = log.lines()
    first = json.loads(lines[0])
    assert list(first.keys()) == FIELDS
    assert first["prev_hash"] == GENESIS and first["hash"] == record_hash(first)
    assert json.loads(lines[1])["prev_hash"] == first["hash"]
    assert log.verify() == {"ok": True}
    assert run_verify(log.path) == (0, "OK")


def test_no_raw_personal_data_or_secrets(log):
    text = log.path.read_text()
    assert "lim620@mail.example" not in text and "618570" not in text and "SECRET" not in text
    assert "case_token" not in text


def test_tokens_are_stable_and_reversible_only_with_vault(log):
    t1, t2 = log.token("CUST123", "cust"), log.token("CUST123", "cust")
    assert t1 == t2 and t1.startswith("CUST_")
    assert log.vault.reveal(t1) == "CUST123"
    assert "CUST123" not in log.vault.path.read_text()       # encrypted at rest


def test_export_by_case(log):
    out = [json.loads(l) for l in log.export("C1").splitlines()]
    assert len(out) == 3 and {r["case_id"] for r in out} == {"C1"}


def test_restart_continues_the_chain(log, tmp_path):
    again = AuditLog(path=log.path, data_dir=tmp_path)
    again.append(case_id="C9", actor="agent", action="reply", evidence={}, policy_version="1.0")
    assert again.verify() == {"ok": True}


def test_write_failure_raises(tmp_path):
    a = AuditLog(data_dir=tmp_path)
    a.path.mkdir()                                          # path is now a folder: writing must fail
    with pytest.raises(AuditUnavailable):
        a.append(case_id="C1", actor="agent", action="reply")


def rewrite(path, lines):
    path.write_text("".join(l + "\n" for l in lines), encoding="utf-8")


def test_edited_record_detected(log):
    lines = log.lines()
    r = json.loads(lines[2]); r["outcome"] = "changed"
    lines[2] = json.dumps(r)
    rewrite(log.path, lines)
    assert log.verify()["first_broken_record"] == 3
    assert run_verify(log.path) == (1, "BROKEN at record 3")


def test_removed_record_detected(log):
    lines = log.lines(); del lines[2]
    rewrite(log.path, lines)
    assert log.verify()["first_broken_record"] == 3


def test_reordered_records_detected(log):
    lines = log.lines(); lines[1], lines[2] = lines[2], lines[1]
    rewrite(log.path, lines)
    assert log.verify()["first_broken_record"] == 2


def test_rehashed_chain_detected_by_anchor(log):
    lines = [json.loads(l) for l in log.lines()]
    lines[3]["action"] = "reply"                            # hide the hold
    prev = lines[2]["hash"]
    for r in lines[3:]:                                     # attacker recomputes every later hash
        r["prev_hash"] = prev; r["hash"] = record_hash(r); prev = r["hash"]
    rewrite(log.path, [json.dumps(r) for r in lines])
    assert first_broken(log.lines()) is None                # the chain alone cannot see it...
    assert log.verify()["first_broken_record"] == 4         # ...the anchor can
    assert run_verify(log.path) == (1, "BROKEN at record 4")


def test_truncated_log_detected(log):
    rewrite(log.path, log.lines()[:-2])
    assert log.verify()["first_broken_record"] == 5


def test_export_file_checked_without_anchor(log, tmp_path):
    exported = tmp_path / "export.jsonl"
    exported.write_text(log.export(), encoding="utf-8")
    assert run_verify(exported) == (0, "OK")
    lines = exported.read_text().splitlines()
    r = json.loads(lines[0]); r["actor"] = "human"; lines[0] = json.dumps(r)
    rewrite(exported, lines)
    assert run_verify(exported) == (1, "BROKEN at record 1")
