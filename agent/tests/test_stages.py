"""A6 promotion and demotion applied in code."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from audit import AuditLog  # noqa: E402
from policy_loader import load_policy  # noqa: E402
from stages import StageManager  # noqa: E402


def manager(tmp_path):
    return StageManager(load_policy("1.0"), AuditLog(data_dir=tmp_path), data_dir=tmp_path)


def feed(m, action, n, approve_every=None, would_execute=True, start=0):
    for i in range(start, start + n):
        decision = "rejected" if approve_every and i % approve_every == 0 else "approved"
        m.record_decision(action, f"C{i}", f"P{action}{i}", decision, would_execute)


def test_everything_starts_in_shadow(tmp_path):
    assert set(manager(tmp_path).snapshot().values()) == {"shadow"}


def test_promotes_after_200_with_95_percent_and_no_critical(tmp_path):
    m = manager(tmp_path)
    feed(m, "A-04", 199)
    assert m.stage("A-04") == "shadow"
    feed(m, "A-04", 1, start=199)
    assert m.stage("A-04") == "approval"
    feed(m, "A-04", 19, start=200)
    assert m.stage("A-04") == "approval"                              # 20 cases at the new stage first
    feed(m, "A-04", 1, start=219)
    assert m.stage("A-04") == "autonomous"


def test_critical_disagreement_blocks_promotion(tmp_path):
    m = manager(tmp_path)
    m.record_decision("A-04", "C0", "PX", "rejected", would_execute=True)     # unsafe action rejected: critical
    feed(m, "A-04", 199, start=1)
    assert m.stage("A-04") == "shadow" and m.report()["A-04"]["critical_disagreements"] == 1


def test_non_critical_rejection_allows_promotion_at_95(tmp_path):
    m = manager(tmp_path)
    feed(m, "A-04", 200, approve_every=40, would_execute=False)        # 5 rejections = 97.5%, latest 100 at most 3%
    assert m.stage("A-04") == "approval"


def test_no_promotion_when_it_would_be_demoted_at_once(tmp_path):
    """Regression (promotion batch): 96% over 200 but 4% errors in the latest 100 used to promote then demote."""
    m = manager(tmp_path)
    feed(m, "A-04", 200, approve_every=25, would_execute=False)        # 8 rejections: 96% / 4% in the latest 100
    assert m.stage("A-04") == "shadow"


def test_one_demotion_per_new_error(tmp_path):
    """Regression (promotion batch): the same old errors demoted twice in one second (autonomous -> shadow)."""
    m = manager(tmp_path)
    feed(m, "A-04", 96)
    for i in range(4):
        m.record_decision("A-04", f"E{i}", f"PE{i}", "rejected", False)   # 4% errors in the latest 100
    m.state["A-04"]["stage"] = "autonomous"
    m.state["A-04"]["changed_at_record"] = len(m.state["A-04"]["records"])
    m.record_decision("A-04", "E9", "PE9", "rejected", False)              # one new error at autonomous
    assert m.stage("A-04") == "approval"
    m.record_decision("A-04", "OK1", "POK1", "approved", False)            # no new error at approval
    assert m.stage("A-04") == "approval"


def test_demotion_on_critical_failure(tmp_path):
    m = manager(tmp_path)
    m.state["A-04"]["stage"] = "autonomous"
    m.record_decision("A-04", "C1", "PZ", "rejected", would_execute=True)
    assert m.stage("A-04") == "approval"


def test_never_above_a3_autonomy(tmp_path):
    m = manager(tmp_path)
    feed(m, "A-05", 300)
    assert m.stage("A-05") == "approval"
    feed(m, "A-08", 300)
    assert m.stage("A-08") == "approval"


def test_kill_switch_pauses_promotion_and_is_logged(tmp_path):
    m = manager(tmp_path)
    m.state["A-04"]["stage"] = "autonomous"
    m.kill_switch()
    assert m.stage("A-04") == "shadow"
    feed(m, "A-04", 250)
    assert m.stage("A-04") == "shadow"
    assert any("kill_switch" in line for line in m.audit.lines())
