"""HTTP layer: token check, the six endpoints, kill switch, staff override."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402

import service  # noqa: E402
from app import build  # noqa: E402
from model import Extractor, Model  # noqa: E402
from tests.fake_wallet import FakeWallet  # noqa: E402
from tests.fakes import FakeOpenAI, good_extraction  # noqa: E402


def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SIM_TOKEN", "secret-token")
    monkeypatch.setenv("STAFF_TOKEN", "staff-token")
    agent = build(data_dir=tmp_path, transport_factory=lambda t: FakeWallet(),
                  extractor=Extractor(Model(client=FakeOpenAI([good_extraction()] * 5), model_name="m")), start_poller=False)
    return TestClient(service.create_app(agent)), agent


H = {"X-Sim-Token": "secret-token"}


def test_rejects_missing_or_wrong_token(tmp_path, monkeypatch):
    c, _ = client(tmp_path, monkeypatch)
    assert c.get("/policy").status_code == 401
    assert c.get("/policy", headers={"X-Sim-Token": "wrong"}).status_code == 401


def test_message_and_audit_endpoints(tmp_path, monkeypatch):
    c, _ = client(tmp_path, monkeypatch)
    r = c.post("/message", headers=H, json={"case_id": "C7", "case_token": "t", "text": "Stop my RM450 payment",
                                            "language_hint": "en", "sim_time": "2026-12-07T22:14", "turn": 1})
    assert r.status_code == 200 and "reply" in r.json() and "usage" in r.json()
    assert c.post("/message", headers=H, json={"case_id": "C7"}).status_code == 400
    export = c.get("/audit/export", params={"case_id": "C7"}, headers=H)
    assert export.status_code == 200 and export.text.count("\n") >= 3
    assert c.get("/audit/verify", headers=H).json() == {"ok": True}


def test_policy_and_stages(tmp_path, monkeypatch):
    c, _ = client(tmp_path, monkeypatch)
    p = c.get("/policy", headers=H).json()
    assert p["version"] == "1.1" and p["approved_by"] == "Chief Compliance Officer"
    assert [h["version"] for h in p["history"]] == ["0.9", "1.0", "1.1"] and p["history"][1]["rules"]["emergency_hold"]["max_amount"] == 1000
    s = c.get("/stages", headers=H).json()
    assert s["A-04"]["stage"] == "shadow" and set(s) == {"A-03", "A-04", "A-05", "A-06", "A-07", "A-08"}


def test_kill_switch_and_override(tmp_path, monkeypatch):
    c, agent = client(tmp_path, monkeypatch)
    agent.stages.state["A-04"]["stage"] = "autonomous"
    assert c.post("/kill_switch", headers=H, json={"dry_run": True}).json()["ok"]
    assert agent.stages.stage("A-04") == "autonomous"                 # dry run changes nothing
    assert c.post("/kill_switch", headers=H, json={}).json() == {"ok": True}
    assert agent.stages.stage("A-04") == "shadow"
    assert c.post("/stages/override", headers=H, json={"action": "A-04", "stage": "approval"}).status_code == 403
    r = c.post("/stages/override", headers={**H, "X-Staff-Token": "staff-token"},
               json={"action": "A-04", "stage": "approval", "actor": "cco", "reason": "test"})
    assert r.status_code == 200 and agent.stages.stage("A-04") == "approval"
    bad = c.post("/stages/override", headers={**H, "X-Staff-Token": "staff-token"}, json={"action": "A-05", "stage": "autonomous"})
    assert bad.status_code == 400                                      # A-05 can never be autonomous (A3)
