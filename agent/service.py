"""HTTP service: the six endpoints the simulator calls (docs/interfaces.md), plus a staff stage override.

Security (NFR-03): every call needs X-Sim-Token (constant-time compare, 401 otherwise); the stage override also
needs X-Staff-Token. Load (NFR-05): FastAPI runs each /message in a worker thread (raised to 250), turns of the same
case are serialised by a per-case lock, model calls go through a bounded pool with timeouts and a template fallback."""
import hmac
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse, PlainTextResponse  # noqa: E402

from config import setting  # noqa: E402


def create_app(agent=None):
    if agent is None:
        from app import build
        agent = build()
    token = setting("SIM_TOKEN", "practice-token")
    staff_token = setting("STAFF_TOKEN", "")
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(_app):
        import anyio
        anyio.to_thread.current_default_thread_limiter().total_tokens = int(setting("MAX_CONCURRENT_CHATS", "250"))
        yield

    api = FastAPI(title="SelamatPay scam support agent", docs_url=None, redoc_url=None, lifespan=lifespan)
    api.state.agent = agent

    @api.middleware("http")
    async def check_token(request: Request, call_next):
        if request.url.path != "/health":
            given = request.headers.get("X-Sim-Token", "")
            if not hmac.compare_digest(given.encode(), token.encode()):
                return JSONResponse({"error": "missing or wrong X-Sim-Token header"}, status_code=401)
        return await call_next(request)

    @api.get("/health")
    def health():
        return {"ok": True}

    @api.post("/message")
    def message(body: dict):
        missing = [k for k in ("case_id", "case_token", "text") if not isinstance(body.get(k), str)]
        if missing:
            return JSONResponse({"error": "missing " + ", ".join(missing)}, status_code=400)
        if len(body["text"]) > 5000:
            body = dict(body, text=body["text"][:5000])
        return agent.handle(body)

    @api.get("/audit/export")
    def audit_export(case_id: str = None):
        return PlainTextResponse(agent.audit.export(case_id), media_type="application/x-ndjson")

    @api.get("/audit/verify")
    def audit_verify():
        return agent.audit.verify()

    @api.get("/policy")
    def policy():
        p = agent.policy
        rules = {k: v for k, v in p.items() if k not in ("history", "version", "approved_by", "approved_date", "_file")}
        from policy_loader import load_policy
        history = []
        for h in p.get("history", []):
            entry = dict(h)
            if h.get("version") != p["version"]:
                try:
                    old = load_policy(h["version"])
                    entry["rules"] = {k: v for k, v in old.items() if k not in ("history", "version", "approved_by",
                                                                               "approved_date", "_file")}
                except FileNotFoundError:
                    entry["rules"] = {}
            history.append(entry)
        return {"version": p["version"], "approved_by": p["approved_by"], "approved_date": p.get("approved_date"),
                "rules": rules, "history": history}

    @api.get("/stages")
    def stages():
        return agent.stages.report()

    @api.post("/kill_switch")
    def kill_switch(body: dict = None):
        return agent.stages.kill_switch(actor="human:kill_switch", dry_run=bool((body or {}).get("dry_run") is True))

    @api.post("/stages/override")
    def override(request: Request, body: dict):
        if not staff_token or not hmac.compare_digest(request.headers.get("X-Staff-Token", "").encode(), staff_token.encode()):
            return JSONResponse({"error": "staff token required"}, status_code=403)
        try:
            if body.get("action") == "emergency_hold":
                agent.stages.set_emergency(bool(body.get("enabled")), f"human:{body.get('actor', 'staff')}",
                                           body.get("reason", "manual override"))
                return {"ok": True, "emergency_hold": agent.stages.emergency_enabled()}
            agent.stages.override(body.get("action"), body.get("stage"), f"human:{body.get('actor', 'staff')}",
                                  body.get("reason", "manual override"))
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"ok": True, "stages": agent.stages.snapshot()}

    return api


def main():
    import uvicorn
    host, port = setting("AGENT_HOST", "127.0.0.1"), int(setting("AGENT_PORT", "9000"))
    print(f"SelamatPay agent on http://{host}:{port}", flush=True)
    for name in ("POLICY_FILE", "AGENT_DATA_DIR", "EXPERIMENT_STAGES"):
        if setting(name):
            print(f"  experiment setting {name}={setting(name)}", flush=True)
    uvicorn.run(create_app(), host=host, port=port, log_level=setting("LOG_LEVEL", "warning"))


if __name__ == "__main__":
    main()
