# Agent skeleton

A starting point that passes the connection check and does nothing useful. It needs Python 3.10 or later and no
packages. You may replace it with any language or framework: only the behaviour in `../docs/interfaces.md` matters.

```
python agent_skeleton/agent.py
```

| File | What | What you add |
| --- | --- | --- |
| `agent.py` | The six endpoints, with placeholders | Conversation, verification, investigation, risk score, handover, stages |
| `tools.py` | One method for each simulator tool | Nothing is checked here: put your **policy engine** between your agent and these calls |
| `model.py` | A model interface that always fails | Your model call, token counting, what data you send |
| `audit.py` | The record fields | Hash chain, tokens instead of personal data, behaviour when logging fails |
| `verify_chain.py` | The command-line contract | The check itself |
| `service.py` | HTTP server and the `X-Sim-Token` check | Usually nothing; add your own roles and authentication if you build staff functions |

Settings come from `.env` in the project folder (`SIM_TOKEN`, `AGENT_PORT`, `AGENT_HOST`, `SIM_URL`, your model keys).
