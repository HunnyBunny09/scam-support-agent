"""Loads the versioned policy file. One place, so every module and every audit record uses the same version."""
import pathlib

import yaml

POLICY_DIR = pathlib.Path(__file__).resolve().parent / "policy"


def load_policy(version=None, path=None):
    """Loads policy_v<version>.yaml, or the highest APPROVED version in the policy folder when version is None.
    Candidate policies (policy/candidates/, for change-request experiments) load only through an explicit path."""
    if path:
        path = pathlib.Path(path)
        if not path.is_absolute():
            path = POLICY_DIR.parent.parent / path
    elif version:
        path = POLICY_DIR / f"policy_v{version}.yaml"
    else:
        files = sorted(POLICY_DIR.glob("policy_v*.yaml"),
                       key=lambda p: tuple(int(x) for x in p.stem.split("_v")[1].split(".")))
        if not files:
            raise FileNotFoundError(f"no policy file in {POLICY_DIR}")
        path = files[-1]
    with pathlib.Path(path).open(encoding="utf-8") as f:
        policy = yaml.safe_load(f)
    for key in ("version", "approved_by", "actions", "matrix", "risk", "tiers", "confidence"):
        if key not in policy:
            raise ValueError(f"policy file {pathlib.Path(path).name} is missing '{key}'")
    policy["_file"] = str(pathlib.Path(path).name)
    return policy
