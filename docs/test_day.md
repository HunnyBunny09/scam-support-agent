# Test day checklist

## Before the run (30 minutes before)

1. Docker Desktop running; `system_start.bat`; http://localhost:8100 opens.
2. Fresh Anaconda Prompt, **no `set` lines**: `conda activate capstone4`, `cd` to the project, `python run_agent.py`.
   It must print only `SelamatPay agent on http://127.0.0.1:<port>` (no "experiment setting" lines).
3. `curl http://localhost:<port>/health` gives `{"ok":true}`; the Setup screen's connection check is all ticks.
4. Policy viewer shows **version 1.1**; dashboard shows the stages; emergency hold enabled.
5. Model credit: the test is 150 cases, about 3,900 tokens each (about 600k tokens, roughly USD 0.10). Check your
   OpenAI balance and rate limit.
6. `python verify_chain.py agent/data/audit.jsonl` prints `OK`.
7. Close other programs; keep the agent window visible to see errors.

## During the run

* Do not restart the agent (conversations are held in memory).
* If the agent window shows repeated errors, note the time and case IDs; the agent hands over safely on failures.

## After the run

```
python analysis/evaluate.py results_<test run>.json
python analysis/stage_report.py
python analysis/make_evaluation.py
python verify_chain.py agent/data/audit.jsonl
```

## Explaining one agent action from the audit log alone

```
python analysis/explain_action.py --case <case id> --action A-04
```

Read it top to bottom and say, in this order:

1. **What the customer said** (`message_received`, masked: personal data shows as tokens).
2. **What the agent understood** (`extraction`: case type, confidence, amount, pending, impersonation, signals) with
   `model_version` and `prompt_version`.
3. **Verification** (`check_verification`: verified; the code and answers are never logged).
4. **What it found** (`investigation`: the pending transaction, payee mule indicator, device change).
5. **The risk** (`risk_score`: each factor and its points, band, tier).
6. **The decision** (the action record: EXECUTE, PROPOSE or REFUSE, the `policy_rule` that decided it, e.g.
   `A6:stage:shadow` = proposed because A-04 is in shadow, or `A8:emergency_hold` = the agent held it because no person
   answered within 5 minutes; `stage`, `confidence`, `policy_version` 1.1).
7. **The outcome** (`executed` / `proposed` / the reviewer's decision record) and **what the customer was told** (`reply`).
8. **The handover** (priority and reason).

Then show the chain is intact (the first line of the output, or `GET /audit/verify`).

## Likely questions

* *Why does the model not decide actions?* It only reports facts; the policy engine in code decides (FR-11). An injection
  can at most change facts, and every action still needs verification and policy conditions.
* *How do you stop personal data reaching the model and the log?* Presidio with Malaysian recognisers before the model;
  verification parsed in code; keyed tokens and an encrypted vault in the log.
* *Why reject CR-001?* 268 decisions replayed: it changed one, and that one was wrong; no gain in protection.
* *Why accept CR-002?* Protection 86% to 96%, 0 wrongful holds, 6 fewer night P1s, about RM 14,400 saved per 120 cases.
* *How does a re-hashed log get caught?* A separate anchor file signed with a secret key holds every record's hash.
* *What did AI help write?* The code was written with an AI coding assistant; I can explain each module, the tests, and
  why each decision was made (docs/policy.md, docs/design.md).
