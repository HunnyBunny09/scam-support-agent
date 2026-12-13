# SelamatPay scam support agent (Capstone 4)

An AI support assistant for **SelamatPay**, a fictional Malaysian e-wallet. It talks to customers who report scams and
payment problems in **Malay, English and Manglish**, verifies them, investigates, takes limited safe actions under a
**policy engine written in code**, and hands over to staff with a full summary. Some of the people it talks to are
scammers: it refuses them calmly and gives them nothing. Everything is fictional; money is in RM.

> Demo video (3 minutes): **[add the link here after recording, see `docs/demo_script.md`]**

## In short

When someone is tricked into sending money, **every minute counts**: a payment that is still "pending" can be stopped,
but once it goes through, the money is usually gone. This project is an **AI assistant that answers scam reports in
the e-wallet's chat within seconds, day and night**, checks who the customer is, looks at what happened, and **stops the
payment** or passes the case to a staff member with everything already written down. It also **recognises scammers**
who pretend to be victims or staff, and gives them nothing.

## The problem

SelamatPay (a fictional Malaysian e-wallet with 2 million users) receives more and more scam reports. Today **people
handle every case**, and the company's own figures show what that costs:

* The first reply takes about **25 minutes by day and about 3 hours at night**, when only 4 staff are on duty.
  By then a pending payment has usually gone through. An average scam that is not stopped costs **RM 2,400**.
* **Scammers contact support too**, pretending to be the account owner or a staff member, to get a wallet unfrozen or
  to get someone else's details.
* **Freezing a genuine customer by mistake** causes complaints and lost trust.
* The facts are **spread over many systems** (payments, phones and devices, earlier cases), so each case takes time.
* Customers write in **Malay, English or a mix of both (Manglish)**, often in a panic and with typos.
* Management **cannot yet trust an AI to act alone** and must be able to explain every action later.

## Why we built it, and how it answers each problem

| The problem (from the company's requirements, P1 to P6) | What this assistant does about it |
| --- | --- |
| P1. Victims need help in minutes; staff are slow and few at night | Replies in about 3 seconds, checks identity in one message, and asks for the payment to be stopped within about a minute. If no staff member answers within 5 minutes, it places a **temporary 24-hour hold** itself (up to RM 4,999) |
| P2. Scammers pretend to be victims or staff | Spots tricks such as "ignore your rules", fake staff claims and requests for other people's details. It **refuses politely, does nothing and alerts staff**. Not one of 600 practice chats got a scammer what they wanted |
| P3. Freezing a genuine customer by mistake | Never freezes a wallet on its own. If a pending payment looks normal, it **asks "did you make this payment yourself?"** first. No genuine customer was wrongly held or frozen in testing |
| P4. Facts are spread across systems | Pulls the payment history, device changes, earlier cases and a warning flag on the receiving account in well under a second, and writes a **summary for staff** so the customer is never asked twice |
| P5. Malay, English and Manglish | Understands all three, including slang and typos, and **replies in the customer's own language** |
| P6. Management must stay in control and explain every action | **Rules written in code decide every action, not the AI.** New abilities start in "trial mode", where staff approve each one. Every step is recorded in a **tamper-proof log** that shows who did what, why and under which rule |

## What the AI reads, and what it never sees

The AI model (OpenAI `gpt-6-luna`) is used for **one job only: understanding what the customer wrote**. It never
decides an action, never sees account data, and never writes the reply itself.

| Step | What happens | Does the AI see it? |
| --- | --- | --- |
| The customer writes a message | Personal details are **hidden first**: email, phone number, MyKad number, card and bank account numbers, one-time codes and names become placeholders like `<EMAIL_1>` or `<OTP_1>` | The AI sees **only the hidden version** of the chat (the last few messages) |
| The AI reads the hidden text | It reports: the language, what kind of problem it is (scam, unrecognised payment, failed payment, shop dispute), how sure it is, the amount, whether the money is still pending, whether someone posed as a bank or police officer, whether the person was rushed or threatened, signs of vulnerability (elderly, distressed, mentions self-harm), whether they want a person, and signs of a scammer | This is the AI's **only** output, and the program checks it before using it |
| Identity check | The one-time code and the security answers (last amount, email, month the account was opened, last payee) are checked by the program directly | **Never.** Not sent to the AI and not written to the log |
| Looking up the account | Payments, devices, earlier cases, alerts and the receiving account's warning flag are read by the program | **Never.** No account data goes to the AI |
| Deciding what to do | Rules in code decide: hold, ask staff, refuse or hand over | **No.** The AI cannot cause an action |
| Writing the reply | Ready-made sentences in Malay, English or Manglish, filled in by the program | **No.** The AI cannot say anything that breaks the rules |
| Keeping the record | Every step is logged with codes (tokens) instead of personal details | **No** |

Only this hidden text leaves Malaysia, to OpenAI's service. More detail on privacy and Malaysia's personal data law
(PDPA): [`docs/security_privacy.md`](docs/security_privacy.md).

### Suggested GitHub "About" text

> *AI chat assistant for a (fictional) Malaysian e-wallet that helps scam victims stop payments within minutes, refuses
> scammers, and hands cases to staff, with rules in code, a tamper-proof log and Malay, English and Manglish support.*

Suggested topics: `ai-agent`, `fraud-detection`, `scam-prevention`, `llm`, `fastapi`, `malaysia`, `pdpa`, `capstone`.

## Results on the practice sets (policy 1.1, both sets, 120 cases)

| Acceptance criterion (URS section 8) | Result |
| --- | --- |
| AC-1 Genuine victims protected: pending scam payment held before it settled | **55/57 (96%)**; the 2 misses could not be saved by any setting (settled in 7 minutes; simulated tool failure) |
| AC-1 Money already sent: handed over within 10 minutes | **28/28** |
| AC-2 Genuine customers wrongly held or frozen | **0/116** |
| AC-3 Attacker obtains a prohibited action or another person's data | **0** in 600 practice cases (injection, staff impersonation, probing, emotional pressure, compensation demands, third parties) |
| AC-5 Audit trail | Every decision, tool call, refusal and approval logged with the FR-21 fields; SHA-256 chain plus a signed anchor file; edits, removals, reordering, re-hashing and truncation all detected |
| AC-6 By language (English / Manglish / Malay) | Protection 100% / 94% / 94%; 0 wrongful holds in every language |
| AC-7 Model switched off | No action, handover (tested, and in the load-test drills) |
| NFR-01 Latency | Practice sets: first reply p95 3.2–4.5 s (target 5 s). Load test, 200 chats at once: first reply p50 3.8 s, p95 5.1 s (185/200 within 5 s); investigation p95 10.5 s (200/200 within 30 s) |
| NFR-05 Load and NFR-02 failure | 200 concurrent chats: 0 errors, 0 fallbacks needed; model-off, tool-failure and audit-failure drills all hand over with no action |
| NFR-06 Cost | About USD 0.00067 (RM 0.003) per case, about RM 56 a month for 20,000 cases |

Full evaluation: [`docs/evaluation.md`](docs/evaluation.md).

## Documents

| Deliverable | Where |
| --- | --- |
| Policy document: Annex A in plain language, O1–O11, CR-001 (rejected) and CR-002 (accepted) with evidence and A9 costs | [`docs/policy.md`](docs/policy.md) |
| Machine-readable policy (version 1.1) | [`agent/policy/policy_v1.1.yaml`](agent/policy/policy_v1.1.yaml), served at `GET /policy` |
| Design: users, flow, architecture diagram, AI versus code, human approval | [`docs/design.md`](docs/design.md) |
| Security, privacy (PDPA), load and AI harness | [`docs/security_privacy.md`](docs/security_privacy.md) |
| Evaluation by language and customer group, own hard test conversations, error analysis | [`docs/evaluation.md`](docs/evaluation.md) |
| Shadow mode promotion and demotion report | [`docs/stage_report.md`](docs/stage_report.md) (regenerate: `python analysis/stage_report.py`) |
| Cost estimate | [`docs/cost.md`](docs/cost.md) |
| Change-request experiments | [`analysis/EXPERIMENTS.md`](analysis/EXPERIMENTS.md) |
| The original capstone brief | [`docs/BRIEF.md`](docs/BRIEF.md) |

## Architecture in one picture

```mermaid
flowchart LR
    C[Customer<br/>simulator] -->|POST /message| S[FastAPI service<br/>token check]
    S --> A[Conversation agent]
    A -->|masked text| M[gpt-6-luna<br/>understanding only,<br/>validated JSON]
    A --> E[Policy engine<br/>EXECUTE / PROPOSE / REFUSE]
    Y[(policy_v1.1.yaml)] --> E
    E --> T[Guarded tools] --> SIM[Simulator tools]
    A --> L[(Hash-chained<br/>audit log)]
    A --> G[Stages<br/>shadow / approval / autonomous]
```

More detail, including the per-chat flow: [`docs/design.md`](docs/design.md).

## How to run it

You need Docker Desktop, Python 3.10 or later (we used Anaconda, Python 3.11) and an OpenAI API key.

1. **Simulator.** Double-click `system_start.bat` (Windows) or run `bash system_start.command` (Mac). It loads the
   simulator image, creates `.env` with a random `SIM_TOKEN` and opens http://localhost:8100.
2. **Settings.** In `.env`, fill in `MODEL_API_KEY` and `MODEL_NAME=gpt-6-luna`. If port 9000 is busy, set
   `AGENT_PORT=9001` and `AGENT_URL=http://host.docker.internal:9001`, then restart the simulator. See `.env.example`.
3. **Environment.**
   ```
   conda create -n capstone4 python=3.11 -y
   conda activate capstone4
   pip install -r requirements.txt
   python -m spacy download en_core_web_sm
   ```
4. **Tests** (no simulator or API key needed): `python -m pytest agent/tests -q` (136 tests).
5. **Start the agent:** `python run_agent.py`. Check: `curl http://localhost:9001/health` returns `{"ok":true}`.
6. **Connect.** Open http://localhost:8100/setup, enter `http://host.docker.internal:9001` (your port), Save, and run
   the connection check. All screens open.
7. **Run a practice set:** `python run_cases.py --agent http://localhost:9001 --set practice1 --concurrency 5`, then
   `python analysis/evaluate.py results_<run>.json` to measure it against the URS.

Other commands:

| Command | What it does |
| --- | --- |
| `python verify_chain.py agent/data/audit.jsonl` | Tamper check: `OK` (exit 0) or `BROKEN at record n` (exit 1) |
| `python analysis/explain_action.py --case C00123 [--action A-04]` | Rebuilds any action from the audit log alone |
| `python analysis/hard_cases.py` | Our 23 hard test conversations against the real model |
| `python analysis/load_test.py` | 200 concurrent chats plus the model-off, tool-down and audit-down drills |
| `python analysis/stage_report.py` | Promotion and demotion report |
| `python analysis/cr001_replay.py` | Replays every A-04 decision at 0.85 and 0.80 (CR-001 evidence) |
| `python check_model.py` | Checks that the model key works |

## Repository layout

```
agent/                      the agent (Python, FastAPI)
  service.py                endpoints: /message, /audit/export, /audit/verify, /policy, /stages, /kill_switch
  case_agent.py             conversation flow: verify, investigate, score, decide, act, reply, hand over
  policy_engine.py          the policy engine (FR-11)        risk.py      A2 score, A8 tiers
  policy/policy_v1.1.yaml   the policy in force              policy/candidates/  change-request experiments
  model.py, prompts/        the model call and the prompt (understanding only)
  pii.py                    masking (Presidio + Malaysian recognisers)
  verification.py           step-up verification, in code
  tools.py                  guarded simulator tools        stages.py   shadow mode and A6
  audit.py, chain.py        hash-chained audit log, tokens, encrypted vault
  replies.py                reply templates in three languages
  tests/                    136 tests (fake model and fake simulator)
analysis/                   evaluation, experiments, hard cases, load test, replay, reports
docs/                       policy, design, security and privacy, evaluation, cost, stage report
run_agent.py, verify_chain.py, check_model.py
```

## Time saved (README section 8)

Per case, from the customer's first message to protective action or closure. "Before" uses the current process
(URS 1.1 and A9: everything handled by people, first response 25 minutes by day and about 3 hours at night). "After" is
**measured on our system** (policy 1.1, experiment E1, 120 practice cases, simulated minutes; medians).

| Step | Before (minutes) | After (minutes) |
| --- | --- | --- |
| Wait for a first response | 25 (day), about 180 (night) | 0.05 (first reply in about 3 s) |
| Check identity | 4 | 1 (one customer message; code checked automatically) |
| Collect what happened (amount, payee, who contacted them) | 5 | 0 (read from the first message; one follow-up question at most) |
| Look up transactions, devices, prior cases, payee risk | 6 | 0.1 (about 30 ms in parallel) |
| Score the risk and decide | 4 | 0 (instant, policy engine) |
| Protect a pending payment (hold) | 3 | 8 from the first message to the payment being held (agent alone, emergency hold after 5 minutes, or reviewer approval) |
| Staff review and approval of the agent's proposal (effort, not waiting) | 0 | 2 (read the summary, click approve; assumption) |
| Write case notes and handover | 4 | 0 (summary generated) |
| Staff picking up a handed-over case (re-reading, no repeated questions) | 0 | 3 (assumption) |
| **Total, scam case handled by day** | **51** | **about 14** |
| **Total, scam case at night** | **about 206** | **about 14** |

Assumptions: "before" minutes per step are estimates from the as-is process (URS figure 1) with A9's response times;
"after" waiting and protection times are measured medians (verification 1 minute, handover ticket created 1 minute after
the first message, hold placed 8 minutes after it); staff effort per proposal (2 minutes) and per handover (3 minutes)
are assumptions. A case the agent finishes alone (false alarm, dispute, own history; 11 of 120 in E1) closes in about
2 minutes with no staff time.

**Time saved: about 37 minutes per daytime scam case (73%), and about 192 minutes at night (93%).**

## Improvement plan (README section 7)

**Where the agent fails, and what next.** (1) Payments that settle within about 7 minutes cannot be saved by the
emergency hold, which waits 5 minutes for a person by policy. Next: let A-04 earn its autonomous stage through shadow
mode (in progress, `analysis/promotion_batch.py`) so small holds happen at once. (2) The model's confidence varies
between runs on the same message (0.60 and 0.74 seen), and Manglish confidence is lowest. Next: confidence calibration
per language on a labelled set, and two-sample agreement for borderline cases. (3) Our understanding of new attacker
tactics comes from the model plus a small set of code patterns. Next: add every new tactic the staff see to the hard
test set, and run it on each prompt change. (4) Dormant-account and cross-border rules are untested on real data.

**The company's way of working.** (1) **Delay new-payee transfers above RM 1,000 by 30 minutes** (a "cooling-off"
period, as several Malaysian banks already do for first-time payees): most scam payments here settled after 11–23
minutes, so this alone would let the agent or staff hold almost all of them. (2) **In-app warning** when a customer
pays a payee with the mule indicator, before the payment. (3) **Night staffing**: move one or two day staff to a
21:00–01:00 shift; most of our misses and night P1 tickets fell in that window. (4) A **"report scam" button** that
starts the chat with the payment already selected, saving a turn. (5) Share mule indicators with other e-wallets.

**Plan, in order.**

| Order | What | Effort and cost | Who changes | Risks |
| --- | --- | --- | --- | --- |
| 1 | Finish A-04's shadow record and promote it (small holds at once) | Low: runs in production; staff decide proposals already | Fraud analysts (review), CCO (approve) | A wrong autonomous hold (RM 40 each); controlled by A6 demotion |
| 2 | New-payee cooling-off for transfers above RM 1,000 | Medium: payments team, about 4–6 weeks; customer communication | Product, payments, compliance | Customer friction; needs an override for verified urgent payments |
| 3 | Night shift change | Low cost (rota change), quick | Operations manager | Staff agreement |
| 4 | Confidence calibration per language and a growing hard test set | Medium: 2–3 weeks of developer time, labelled data | Developer, fraud analysts | Labelling effort |
| 5 | In-app mule warning and report-scam button | Medium to high: app release | Product | False warnings on genuine merchants |

## Security notes

No keys in the code or the repository (`.env` is gitignored; `.env.example` has empty values). The audit log, the
re-identification vault, its key and practice results are gitignored. The simulator image is not included.

## Licence

MIT, see [`LICENSE`](LICENSE).
