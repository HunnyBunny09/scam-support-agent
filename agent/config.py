"""Settings from the environment or the project's .env file. Secrets are never written in code (NFR-03)."""
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
_cache = None


def _env_file():
    global _cache
    if _cache is None:
        _cache = {}
        env = ROOT / ".env"
        if env.is_file():
            for line in env.read_text(encoding="utf-8-sig").splitlines():
                if line.strip().startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                if value.strip():
                    _cache[key.strip()] = value.strip().strip('"')
    return _cache


def setting(name, default=""):
    return os.environ.get(name) or _env_file().get(name, default)
