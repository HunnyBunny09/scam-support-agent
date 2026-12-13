"""Project-root entry point for the tamper check: python verify_chain.py <audit.jsonl>  (see agent/verify_chain.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "agent"))
from verify_chain import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv))
