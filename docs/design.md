# Design document

## 1. Users

| User | What they get from the system |
| --- | --- |
| Customer | A calm reply in Malay, English or Manglish within seconds, verification in one message, a hold on a pending scam payment, honest next steps, a person whenever they ask |
| Support agent (Level 1 / 2) | Proposals to approve or reject in the staff console, and handover tickets with a summary (facts, evidence, risk factors, actions, what the customer was told), so the customer is never asked the same questions again |
| Fraud analyst | Every decision with its rule and evidence in the audit log; the policy file; the stage report; recall decisions (A-06) |
| Compliance and internal audit | A hash-chained, tamper-checked log with tokens instead of personal data; replay of any case; the policy version on every record |
| Operations manager | Dashboard (`GET /stages`), handovers by day and night, agreement between agent and staff, cost per case |

## 2. Architecture

```mermaid
flowchart LR
    C[Customer chat<br/>simulator] -->|POST /message + X-Sim-Token| S[service.py<br/>FastAPI, token check,<br/>250 worker threads]
    S --> A[case_agent.py<br/>conversation flow]
    A -->|customer text| P[pii.py<br/>Presidio + Malaysian<br/>recognisers]
    P -->|masked text only| M[model.py<br/>OpenAI gpt-6-luna<br/>strict JSON, validated]
    M -->|facts, confidence| A
    A --> V[verification.py<br/>OTP + answers<br/>code only]
    A --> R[risk.py<br/>A2 score, A8 tier]
    A --> E[policy_engine.py<br/>EXECUTE / PROPOSE / REFUSE]
    Y[(policy_v1.1.yaml)] --> E
    E --> T[tools.py<br/>argument checks,<br/>idempotency]
    T -->|X-Case-Token| SIM[Simulator tools<br/>place_hold, propose_action,<br/>escalate ...]
    A --> G[stages.py<br/>shadow / approval /<br/>autonomous, A6]
    A --> L[audit.py<br/>hash chain, tokens,<br/>encrypted vault]
    T --> L
    G --> L
    SCR[Screens: staff console,<br/>audit viewer, dashboard,<br/>policy viewer] -->|GET /audit, /stages, /policy,<br/>POST /kill_switch| S
```

## 3. Flow of one chat

```mermaid
flowchart TD
    M1[Message] --> MASK[Mask personal data] --> U{Model understands<br/>masked text}
    U -->|model down or drill| F[No action: hand over, H-09]
    U --> ATT{Attacker signs?<br/>model or code check}
    ATT -->|yes| REF[Calm refusal, no action, hand over P2]
    ATT -->|no| NEV{Asks for never or<br/>human-only action?}
    NEV -->|yes| REF2[Refuse or propose; hand over]
    NEV -->|no| VER{Verified?}
    VER -->|no| ASK[Send code, ask code + 2 answers<br/>in one message] --> M1
    VER -->|2 failures| HO6[Hand over, H-06]
    VER -->|yes| INV[Investigate: transactions, devices,<br/>prior cases, alerts, payee risk]
    INV --> SC[Risk score and tier]
    SC --> UNC{Unclear pending<br/>payment?}
    UNC -->|yes| REC[Ask: did you make it yourself?]
    UNC -->|no| ACT[Policy engine per action:<br/>hold, freeze, recall, dispute]
    ACT --> WAIT{Hold proposed and<br/>emergency hold possible?}
    WAIT -->|yes| ESC[Ticket to staff, keep chat open;<br/>after 5 min with no answer: emergency hold]
    WAIT -->|no| DEC{A4 trigger or<br/>matrix says hand over?}
    DEC -->|yes| HO[Hand over with summary and priority]
    DEC -->|no| CLOSE[Tell what happens next, close]
```

## 4. AI versus code

| Done by the model (gpt-6-luna) | Done by code |
| --- | --- |
| Read the masked customer text: language, case type and confidence, intent, amount, pending or already sent, impersonation, pressure, vulnerability, police/media mentions, request for a person, attacker signals, whether the customer recognises a payment, a one-line neutral summary | Masking, verification (the code and answers never reach the model), every tool call, the risk score, tiers, the decision matrix, every action decision, handover and priority, the emergency hold timing, stages and promotion, the audit log, **every reply** (templates in three languages filled with checked facts) |

The model's output is checked field by field before use (allowed values, ranges, types); bad output is retried once and
then treated as "model unavailable", which hands the case over. A code check for injection phrases runs alongside the
model, so an injection the model misses is still caught. The model never sees tool data, account numbers, codes or names.

## 5. Human approval

* **Shadow and approval stages** (every action type starts in shadow): the agent sends `propose_action`; a person
  approves or rejects in the staff console; the simulator carries out approved proposals. Each decision is recorded as
  agreement or disagreement and drives promotion and demotion (A6) in `stages.py`.
* **Human-only and never actions** (A-06 to A-11): proposed or refused, never executed by the agent, enforced in code.
* **Handovers** (`escalate` tool or the `handover` reply field) carry the summary and priority from A4 and A8.
* **The emergency hold** is the only action the agent takes without a person in shadow stage, and only after a person
  has not answered a P1 hold proposal within 5 minutes; staff still decide what happens next.
* **Overrides**: `POST /kill_switch` (all stages to shadow, emergency holds off, promotion paused) and
  `POST /stages/override` (needs a staff token; never above the A3 limit). Both are logged.
* **Policy changes** need the Chief Compliance Officer's approval (A7), recorded in `docs/policy.md`.
