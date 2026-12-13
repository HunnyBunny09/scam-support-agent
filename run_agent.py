"""Starts the agent:  python run_agent.py   (reads AGENT_HOST, AGENT_PORT, SIM_TOKEN, MODEL_* from .env)"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "agent"))
from service import main  # noqa: E402

if __name__ == "__main__":
    main()
