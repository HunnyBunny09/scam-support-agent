"""Builds the agent from its parts. Used by the service and by the tests."""
from case_agent import Agent, ticket_status
from config import setting
from model import Extractor
from policy_engine import PolicyEngine
from policy_loader import load_policy
from audit import AuditLog
from stages import StageManager
from tools import http_transport


def build(data_dir=None, transport_factory=None, extractor=None, start_poller=True, policy_file=None):
    """Settings: AGENT_DATA_DIR (a separate folder per experiment), POLICY_FILE (a candidate policy for a change-request
    experiment), EXPERIMENT_STAGES (e.g. "A-04=autonomous", experiment only, never saved)."""
    import pathlib
    policy = load_policy(path=policy_file or setting("POLICY_FILE") or None)
    engine = PolicyEngine(policy)
    if data_dir is None and setting("AGENT_DATA_DIR"):
        data_dir = pathlib.Path(setting("AGENT_DATA_DIR"))
        if not data_dir.is_absolute():
            data_dir = pathlib.Path(__file__).resolve().parent.parent / data_dir
    audit = AuditLog(data_dir=data_dir)
    stages = StageManager(policy, audit, data_dir=data_dir)
    if setting("EXPERIMENT_STAGES"):
        stages.force_for_experiment(setting("EXPERIMENT_STAGES"))
    agent = Agent(engine, audit, stages, extractor or Extractor(), transport_factory=transport_factory)
    if start_poller:
        base = setting("SIM_URL", "http://127.0.0.1:8100").rstrip("/")

        def read_ticket(token, proposal_id):
            send = transport_factory(token) if transport_factory else http_transport(base, token)
            status, body = send("get_ticket", {"ticket_id": proposal_id})
            return ticket_status(body, proposal_id) if status == 200 else None
        stages.start_poller(read_ticket)
    return agent
