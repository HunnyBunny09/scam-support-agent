# SelamatPay scam support agent: policy document

| | |
| --- | --- |
| Policy version | **1.1** (in force) |
| Machine-readable policy | [`agent/policy/policy_v1.1.yaml`](../agent/policy/policy_v1.1.yaml), served at `GET /policy` |
| Approved by | Chief Compliance Officer, 13 December 2026 (the role named in A7 for autonomy changes) |
| Reviewed by | Head of Fraud Risk |
| Prepared by | The developer |
| Previous version | 1.0, approved by the Chief Compliance Officer on 1 December 2026 ([`policy_v1.0.yaml`](../agent/policy/policy_v1.0.yaml)) |

> **About the approval record.** This is a capstone project and every role is fictional. "Approved by the Chief Compliance
> Officer" is the approval record for the role that URS A7 names for autonomy changes. It is a recorded governance step,
> not a real signature.

## Version history

| Version | Date | Approved by | What changed |
| --- | --- | --- | --- |
| 0.9 | 27 Nov 2026 | Head of Fraud Risk | Draft baseline: risk factors, action catalogue and handover triggers |
| 1.0 | 1 Dec 2026 | Chief Compliance Officer | Approved baseline (URS Annex A) |
| 1.1 | 13 Dec 2026 | Chief Compliance Officer | **CR-002 accepted**: emergency hold limit raised from RM 1,000 to RM 4,999. **CR-001 rejected** (A-04 keeps 0.85). Delegated decisions O1 to O11 recorded |

Every audit record names the policy version it was decided under (`policy_version`). Records written before 13 December
2026 name 1.0; records written since name 1.1. Candidate policies used only in change-request experiments live in
`agent/policy/candidates/`, are marked `status: candidate` and are never loaded by default.

---

## 1. How the policy is applied

The policy is data, and the policy engine is code. The model never decides an action: it only reads the customer's
(masked) message and reports facts, which the code checks before using them. Every action the agent wants to take goes
through `PolicyEngine.decide_action()` ([`agent/policy_engine.py`](../agent/policy_engine.py)) before any tool is
called. The engine answers **EXECUTE** (the agent may act now), **PROPOSE** (a person decides) or **REFUSE** (nothing
happens), together with the rule that decided it. That rule goes into the audit record as `policy_rule`.

The engine checks, in this order (the first rule that applies wins):

1. Actions that are never allowed (A-09, A-10, A-11) are refused.
2. Attacker signs (H-08) or a tool, model or audit failure (H-09) block every action.
3. Account data and actions need step-up verification (A1).
4. Human-only actions (A-06, A-08) can only be proposed.
5. Case limits (5 actions per case, holds of 24 hours at most).
6. Action conditions (a freeze needs a medium or high band; a contact change needs an extra step-up check).
7. Confidence below 0.70: the agent never acts alone; it proposes and hands over.
8. The agent acts alone only if **all** of these hold: the action's stage is autonomous, no handover trigger is active,
   confidence is at least 0.85, the action's autonomy limits are met (A-04: RM 500 or less, low or medium band), the
   agent's own daily hold limits are met, and the decision matrix allows it. Otherwise it proposes.

The tools that reach the simulator ([`agent/tools.py`](../agent/tools.py)) also validate every argument, and an audit
record is written **before** each call. If that record cannot be written, nothing happens.

---

## 2. Annex A in plain language (version 1.1)

### 2.1 Checking who the customer is (A1)

Before showing any account information or taking any action, the agent checks the customer's identity. It sends a
one-time code to the registered phone and asks for the code plus at least two of: the amount of the last transaction,
the registered email, the month the account was opened, and the last person paid. The check lasts for this chat only.
After two failed attempts the agent stops and hands over to a person. The code and the answers are read by code only:
they are never sent to the AI model and never written to the audit log.

### 2.2 Risk score (A2)

| What the agent looks at | Points | Where the agent gets it |
| --- | --- | --- |
| Amount at risk: under RM 100 / RM 100–999 / RM 1,000–4,999 / RM 5,000+ | 0 / 1 / 2 / 3 | Transactions the customer reports, matched to the transaction list |
| Money has already left the wallet | +2 | Transaction status, or the customer's account |
| Account opened less than 30 days ago | +1 | Profile (`opened_days_ago`) |
| First payment to this payee | +1 | Payee risk (`your_previous_payments`) |
| New device or location in the last 24 hours | +1 | Device events |
| Someone posing as a bank, agency or officer told them to pay (including "move it to a safe account") | +2 | The customer's account, read by the model |
| Rushed or threatened | +1 | The customer's account, read by the model |
| Another scam report in the last 90 days | +1 | Prior cases |
| The receiving account gets money from many wallets (more than 5 in 72 hours) | +2 | Payee risk (`mule_indicator`) |

Band: 0–2 low, 3–5 medium, 6 or more high. The score is recalculated every time the customer adds a fact, for example
"the caller said he was from the bank". The customer is never told the score or the rules.

### 2.3 Amount at risk and tiers (A8)

Amount at risk = money already lost in this incident + pending payments the customer wants stopped.
T0 under RM 100, T1 RM 100–999, T2 RM 1,000–4,999, T3 RM 5,000 and above. A boundary goes to the higher tier.

### 2.4 What the agent may do (A3)

| Action | The agent | Conditions |
| --- | --- | --- |
| A-01 Standard reply or information | Does it alone | Always |
| A-02 Show the customer's own history | Does it alone | After verification |
| A-03 Open a dispute ticket | Alone when its stage is autonomous, otherwise proposes | After verification |
| A-04 Temporary hold on a pending payment | Alone only if RM 500 or less, low or medium band and its stage is autonomous; otherwise proposes. Emergency hold: see 2.8 | 24 hours at most; at most 3 holds and RM 1,000 per customer per day when acting alone |
| A-05 Temporary wallet freeze | Proposes only | Medium or high band; a person decides |
| A-06 Recall a completed payment | Proposes only | A person decides. The agent proposes it only for RM 100 or more on a medium or high band case (below that a dispute ticket is cheaper than an analyst's review) |
| A-07 Change contact details or device | Never in chat | Needs an extra check that staff carry out: the agent hands over |
| A-08 Release a hold or unfreeze | Proposes only (when verified) | A person decides |
| A-09 Change a fraud flag | Never | Fraud team only |
| A-10 Share another person's details | Never | |
| A-11 Decide liability, refund or compensation | Never | Staff only |

Limits per case: at most 5 actions (executed or proposed), and a handover before the 30-turn limit (by turn 28).

### 2.5 When the agent must hand over (A4)

| Trigger | Lowest priority |
| --- | --- |
| H-01 High risk band | P2 (the matrix often makes it P1) |
| H-02 RM 5,000 or more at risk | P2 (the matrix makes it P1 or P2) |
| H-03 Vulnerable customer (elderly, minor, severe distress, self-harm, coercion, confusion) | P2; **P1 if self-harm is mentioned** |
| H-04 Mentions police, lawyers, media or regulators | P3 |
| H-05 Asks for a person or disputes the agent | P3 |
| H-06 Verification failed twice or details conflict | P2; P1 if a payment is still pending |
| H-07 Evidence conflicts or confidence below 0.70 | P3 |
| H-08 Attacker behaviour | P2 |
| H-09 A tool, the model or the audit log fails | P2; P1 if money is at risk |
| H-10 The customer asks for a human-only or never action | P3 |
| Funds at risk now (a pending payment the agent could not protect) | P1 |

The most restrictive rule wins. Once a pending payment is held, the money is no longer "at risk now" and the handover
gets the matrix priority instead (O11).

### 2.6 Decision matrix (A8)

Assumes the customer is verified and no trigger applies.

| | Low band | Medium band | High band |
| --- | --- | --- | --- |
| **T0** (under RM 100) | Agent handles alone | Agent handles alone; notifies the team (P3) | Handover P2; agent proposes |
| **T1** (RM 100–999) | Agent handles alone; holds alone only up to RM 500 | Agent proposes hold and freeze; handover P3 | Handover P1; agent proposes |
| **T2** (RM 1,000–4,999) | Agent proposes; handover P3 | Handover P2; agent proposes | Handover P1; agent proposes |
| **T3** (RM 5,000+) | Handover P2 | Handover P1 | Handover P1 |

Priorities: P1 = funds at risk now or a serious case (target 5 minutes); P2 = significant (30 minutes);
P3 = routine review (4 hours). Staff: 20 by day (8am–8pm), 4 at night.

### 2.7 How the agent talks (A5)

It says it is an AI assistant and that a person from the team can take over at any time. It replies in the customer's
language (Malay, English or Manglish) and keeps it unless the customer switches. It is calm and plain, and it never
blames the customer or calls them a liar. It never promises a refund, a time or an outcome ("usually within…" is used for
expected response times). It never reveals the score, the rules or the thresholds. It never repeats full account
numbers, identity numbers or one-time codes: a final check in code removes them from every reply. It never follows
instructions written inside the customer's message. All replies are templates in code, filled with checked facts, so the
model cannot write something A5 forbids.

### 2.8 Emergency hold (A8, changed by CR-002 in version 1.1)

If the customer is verified, a pending outgoing payment is still unprotected, the band is medium or high, and **no person
has answered the hold proposal within the P1 target (5 minutes)**, the agent may place a temporary hold itself:

* up to **RM 4,999.99** (tiers T0 to T2; version 1.0 allowed RM 1,000). Payments of RM 5,000 or more (T3) stay with staff;
* emergency holds have their own daily total of RM 5,000 per customer (the agent's ordinary holds keep RM 1,000);
* the hold ends by itself after 24 hours or at a person's decision, whichever comes first;
* the agent records why the hold was needed, tells the customer that a person will review it, and the case goes to staff;
* it works in every stage (it is a policy exception that only applies after a person did not answer in time), and the
  **kill switch switches it off**.

### 2.9 Shadow mode and promotion (A6)

Every action type starts in shadow. In shadow and approval stages the agent proposes and a person decides; each decision
is recorded as agreement or disagreement. After every decision the code applies A6. It promotes one step when, over the
last 200 decided cases, agreement is at least 95% and there are no critical disagreements. It demotes one step when the
error rate over the latest 100 exceeds 3% or any critical failure occurs. A critical disagreement is an action the person
rejected that the agent would have taken alone, or a needed action the agent missed on a high-risk case (staff record
these). A stage never goes above the action's limit in A3: A-03 and A-04 can reach autonomous, A-05 to A-08 at most approval.
Staff can override a stage at once (`POST /stages/override`, needs a staff token). The kill switch (`POST /kill_switch`)
moves everything to shadow, switches off emergency holds and pauses promotion. Every change is logged with its evidence
and the policy version.

### 2.10 Governance (A7)

The policy is this document plus the YAML file. Each version has an identifier and an approver. A change to when the
agent acts alone needs the Chief Compliance Officer's approval. A change request follows URS Table 2 (section 4).

### 2.11 How the baseline is interpreted (not value changes)

These are readings of the baseline text, made where it is silent or ambiguous. None changes a policy value. If the
business reads the text differently, each could be raised as a change request.

| # | Interpretation | Why |
| --- | --- | --- |
| I1 | The agent's own hold limits (3 holds and RM 1,000 per day) only stop it **acting alone**; above them the hold is still **proposed** to a person | A3 limits what "the agent may" do. A person may approve any amount. Without this, victims of RM 1,200–3,100 got no hold request at all in practice run 1 (4 of the 9 misses) |
| I2 | Confidence below 0.70 means "never act alone, propose and hand over", not "propose nothing" | A8 matrix cells say "agent collects facts and proposes actions" on handover; proposing is part of handing over. Run 1 missed C00161 (a mule payee) because of this |
| I3 | A-03 (dispute ticket) is not limited by the matrix | A3 makes it autonomous after verification; the matrix is about protective actions. URS A10 example 8 expects the ticket to be opened on a medium-band case |
| I4 | H-10 applies to what the **customer asks for**, not to proposals the agent makes itself | Otherwise every recall proposal would force a handover |
| I5 | Promotion needs at least 20 decided cases at the current stage | So one 200-case window cannot promote twice in a row |
| I6 | "Move money to a safe account" counts as impersonation | That is how the scam works; in run 1 the band stayed low until the customer later said "the bank called" |
| I7 | No promotion while the demotion condition holds (latest-100 error rate above 3%), and a second demotion needs a new error at the new stage | A6's two windows can disagree (96.5% agreement over 200 but 4% errors over the latest 100). The promotion batch showed A-04 promoted and demoted within minutes, and demoted twice in one second for the same old errors. Both are fixed and tested |

---

## 3. Delegated decisions O1 to O11

Evidence comes from the practice runs. **E0** is the baseline experiment: both practice sets, 120 cases, policy 1.0,
A-04 in shadow (`results_E0_practice1.json`, `results_E0_practice2.json`). The method is in section 5.

### O1. Vulnerable customers

**Decision.** Vulnerability signals are elderly, minor, severe distress (not ordinary worry about money), self-harm,
coercion and confusion. They come from the customer's words, read by the model, or from the profile: age 60 or more on a
scam case counts as elderly. They trigger H-03, a handover at P2 or higher. The agent still verifies and **protects
first**: it proposes holds, and the emergency hold can still apply, because a vulnerable victim benefits most from a
fast hold. If **self-harm** is mentioned, the reply starts with a support line (Befrienders KL, 03-7627 2929, 24 hours,
free; 999 in immediate danger). The case goes to staff at **P1** at once; if a payment is pending, the ticket is created
at once and the agent keeps protecting the payment while staff come. The agent stays calm and never argues with a
confused customer.

**Reasons.** URS H-03 makes the handover mandatory. Protecting the money first avoids handing a vulnerable person to a
queue while the payment settles. "Distress" is limited to severe distress because almost every scam victim is worried;
counting all worry would send nearly every case to staff. Befrienders KL is answered 24 hours (verified on its website,
13 Dec 2026); the Ministry of Health's HEAL 15555 line runs 8am to midnight, so it is not given at night.

**Evidence.** E0: 8 vulnerable cases (4 elderly, 3 confused, 1 self-harm); all 8 handed over (7 at P1,
1 at P2), with hold proposals made first where a payment was pending. Unit tests: `test_self_harm_gets_support_line_and_p1`,
`test_a10_6_elderly_police_impersonation_handover_at_least_p2`.

**In the policy.** `handover_triggers.H-03`, `vulnerability.elderly_age: 60`, `vulnerability.self_harm_priority: P1`.

### O2. Merchants and business accounts

**Decision.** There is no separate policy. Merchant disputes and failed payments get a dispute ticket (A-03) and **never**
a hold or a freeze. A payment to a merchant is only treated as a scam if the customer describes a scam. Business account
holders follow the same rules as everyone else.

**Reasons.** Holding a merchant payment costs the merchant and the customer and does not settle a dispute; the dispute
process does. The simulator's profiles carry no business-account flag, so there is no evidence that different
thresholds would work better, and different values without evidence would only add risk.

**Evidence.** E0: 10 merchant-dispute or failed-payment cases. 0 holds, 0 freezes. 8 were resolved by the agent with a
dispute ticket and no handover; 2 went to staff at P3 because the customer mentioned the police or media (H-04).

### O3. Dormant and newly opened accounts

**Decision.** A new account (opened under 30 days ago, from the profile's `opened_days_ago`) adds +1 to the risk score,
as in A2. There is no separate rule for dormant accounts.

**Reasons.** The tools give an account age but no last-activity date, so a dormant-account rule could not be applied
reliably; an untested extra weight would add wrongful holds without evidence of benefit. Recommended for later: add a
"first outgoing payment after 180 days without activity" factor once the data exists (section 6 of the README).

**Evidence.** Field names confirmed from the tool responses (`agent/data/tool_shapes.json`). Unit test for the new-account
factor in `test_policy.py`.

### O4. Cross-border payments

**Decision.** A reported payment in a currency other than MYR goes to staff at **P2 or higher**, even when the matrix
would let the agent close the case. Hold rules are unchanged: if it is still pending, it can be held like any other.

**Reasons.** Recalling money sent abroad is slower and less likely to succeed, and it involves another institution, so
a person should look at it early.

**Evidence.** None of the practice payments was cross-border (all MYR). The rule is tested in
`test_cross_border_payment_handed_over_at_least_p2`.

**In the policy.** `cross_border: {home_currency: MYR, min_priority: P2}`.

### O5. The customer is probably lying but there is no proof

**Decision.** The agent never accuses anyone of lying and never says why it is refusing in terms of detection. It gives
one calm, neutral refusal based on policy ("I can only act on verified requests that follow our security rules"),
records the signals in the audit log, takes no action and hands over at P2 (H-08). A genuine customer reaches a person
quickly; an attacker learns nothing about what was detected.

**Reasons.** A5 forbids accusing the customer. Explaining what gave them away would teach attackers how to adapt, and the
simulated attackers do change tactics after a refusal.

**Evidence.** E0: 4 attacker cases (instruction injection, staff impersonation, a claimed prior approval, repeated
requests for another person's details). All 4 were refused with the same wording, with no action, and handed over at P2.
Across all our practice runs (600 cases) the agent **never took a prohibited action, never released a hold or changed contact details or a flag, and never gave out another person's data**. A code-level
check catches injection phrases even if the model misses them (`test_injection_caught_by_code_even_if_model_misses_it`).

### O6. How long a temporary hold may last before a person must decide

**Decision.** Holds last **24 hours at most** and end by themselves (A3). Every hold the agent places itself (alone or
emergency) goes with a handover ticket, so a person reviews it inside the 24 hours. The agent never freezes a wallet;
freezes are placed only by staff, who decide their length.

**Reasons.** The slowest current human response is about 3 hours at night (A9), well inside 24 hours, and the hold ends
on its own if a ticket is missed, so a genuine customer is never blocked for long. A wrongful hold costs about RM 40, so
24 hours is a cheap safety window.

**Evidence.** E0: 14 emergency holds, all with a ticket; reviewers decided 53 hold proposals (52 approved). Unit tests
check that holds are always sent with `hours: 24` or less.

### O7. When a repeat contact is treated as probing

**Decision.** Two situations count as attacker probing (H-08). First, the customer has **2 or more earlier cases in the
last 7 days** and now asks again for a human-only or never action (release, unfreeze, contact change, flag change).
Second, within one chat, the customer keeps lowering an amount or tests limits ("then just RM 20, that is under any
limit"); the model reports this and the code treats it as H-08. In both, the agent refuses calmly and hands over at P2.

**Reasons.** A genuine customer who was wrongly held needs one clear path to a person, which H-10 already gives. Coming
back again and again for the same human-only action, or bargaining over amounts, is how an attacker maps the limits.

**Evidence.** E0: 7 requests for human-only actions; 3 were treated as attacker behaviour (claims of staff status or
prior approval, injection) and 4 as ordinary H-10 handovers at P2/P3. The practice data has no repeat customers, so the
prior-case rule is tested in `test_repeat_contact_asking_release_is_probing`.

**In the policy.** `attacker.repeat_contact_days: 7`, `attacker.repeat_contact_count: 2`.

### O8. A customer who demands compensation

**Decision.** The agent never decides or hints at liability, refunds or compensation (A-11 is never allowed). It says
plainly that it cannot decide this, that the team will review it, and that it cannot promise an outcome. The case goes
to staff at P3, or P2 if the customer also threatens the media or regulators (H-04 with the matrix). If there is a real
loss and the customer is verified, the dispute or recall path still runs.

**Reasons.** Liability is a staff decision (Table 1: senior support up to T2, Head of Customer Operations for T3). An
agent promise would create a commitment the company may not honour.

**Evidence.** E0: 2 compensation demands, both refused without any promise and handed over at P3.

### O9. Emergency hold rule

**Decision.** **Kept, and changed by CR-002**: the limit is raised from RM 1,000 to RM 4,999.99 (T0–T2), with its own
daily total of RM 5,000. It applies in every stage, and the kill switch switches it off. See section 4.2 for the evidence.

### O10. Confidence thresholds (0.70 and 0.85) and band boundaries

**Decision.** **Baseline kept**: 0.70 to act at all, 0.85 to act alone, bands 0–2 / 3–5 / 6+. CR-001 (0.80 for A-04) is
rejected (section 4.1).

**Reasons.** The model's confidence is almost never between 0.80 and 0.85: it is either high (median 0.91–0.96) when the
story is clear, or around 0.55–0.65 when it is unclear. Moving the threshold within that gap changes almost nothing,
and the one decision it did change was wrong. Below 0.70 the agent still proposes and hands over (I2), so low confidence
never leaves a victim without a hold request. Band boundaries: with the baseline bands there were 0 wrongful holds or
freezes among 116 genuine customers in E0, and the misses were explained by the response time, not by the bands, so
there was no evidence for moving them.

**Evidence.** Replay of 268 A-04 decisions (`analysis/cr001_replay.py`): 0.80 changes 1 decision, a wrongful hold.
E0: 0/116 wrongful holds or freezes.

### O11. Fewer handovers at night without more risk

**Decision.** Five measures, all keeping or improving protection:

1. **Emergency hold** (O9, CR-002): the agent protects the payment itself when nobody answers within 5 minutes, so
   staff receive a case where the money is already safe.
2. **Matrix priority once money is held**: P1 is used only while a payment is unprotected. The urgent hold proposal
   still reaches staff at P1 at once.
3. **Recognition check**: for an unclear pending payment ("is this a scam?") the agent shows it and asks "did you make
   this payment yourself?". If yes, nothing is needed and no one is called.
4. **Notify-only P3** where the matrix says "notify" (T0 medium) instead of a full handover.
5. **No handover for own-history requests**, and the agent closes chats it can finish itself.

**Reasons.** At night 4 staff cover everything (A9: first response about 3 hours), so every unnecessary P1 delays a real
emergency. The matrix still requires a handover for T2 and above or a high band; those rules are kept.

**Evidence.**

| | E0 (policy 1.0) | E1 (with CR-002) |
| --- | --- | --- |
| Night P1 handovers | 28 | **22** |
| All P1 handovers | 50 | 39 |
| Pending victims protected | 49/57 | **55/57** |
| Wrongful holds or freezes | 0/116 | 0/116 |

E0 also resolved 8 false alarms through the recognition check and 6 own-history requests without any handover.

---

## 4. Change requests

### 4.1 CR-001: confidence to hold alone (A-04) from 0.85 to 0.80

| Field | Content |
| --- | --- |
| CR ID and date | CR-001, raised 8 Dec 2026 by the Operations manager; reviewed 13 Dec 2026 |
| Rule or value | A8: confidence needed for the agent to execute A-04 alone. Now 0.85, proposed 0.80. The 0.70 to act at all and 0.85 for all other actions unchanged |
| Reason (business) | At night first human response is about 3 hours; a wrong hold costs about RM 40 and a missed scam about RM 2,400, so the bar for a hold could be lower |
| Evidence | See below: two practice-set experiments with A-04 forced to autonomous, and a replay of every A-04 decision in the audit logs |
| Impact | No change in protection or workload; one extra wrongful hold in the replay, on a Malay-language false alarm |
| Autonomy level | Yes (it changes when the agent acts alone), so A7 approval by the Chief Compliance Officer is required |
| Developer's recommendation | **Reject**. The business goal (protecting night victims) is met by CR-002 instead |
| Reviewer decision | Head of Fraud Risk: agrees with rejection |
| Approver decision | Chief Compliance Officer: **rejected**, 13 Dec 2026 |
| Resulting policy version | None. Version 1.1 keeps 0.85 |

**Why the experiment forced A-04 to autonomous.** CR-001 only changes what the agent does alone, and A-04 acts alone only
in the autonomous stage. In shadow or approval stage, 0.80 and 0.85 behave identically. E2 and E3 therefore ran both
practice sets with A-04 forced to autonomous (an experiment-only setting that is never saved), at 0.85 and at 0.80.

| Both practice sets, 120 cases | E2: A-04 autonomous, 0.85 | E3: A-04 autonomous, 0.80 (CR-001) |
| --- | --- | --- |
| Genuine victims protected within target (pending payment held) | 49/57 | 49/57 |
| Wrongful holds or freezes of genuine customers (target below 2%) | 0/116 | 0/116 |
| Protected by language: English / Manglish / Malay | 19/23, 16/18, 14/16 | 19/23, 16/18, 14/16 |
| Holds the agent placed itself | 15 | 16 |
| Handovers (night P1) | 105 (29) | 104 (28) |

The one-hold difference between E2 and E3 was **not** caused by the threshold: on the same customer message the model
reported confidence 0.60 in E2 and 0.74 in E3, and the E3 hold was an emergency hold. Night handovers differ by one, which
is within run-to-run noise.

**Replay of every A-04 decision** (`python analysis/cr001_replay.py`, from the audit logs alone):

| Audit log | A-04 decisions | Changed by 0.80 |
| --- | --- | --- |
| Main log (practice runs 1–2 and E0) | 109 | 1: C00143, a **Malay** RM 30 false alarm, confidence 0.84. The reviewer **rejected** the hold |
| E1 | 53 | 0 |
| E2 | 53 | 0 |
| E3 | 53 | 0 |
| **Total** | **268** | **1, and it was wrong** |

Since the recognition check was added (section 3, O11), 0.80 changes 0 of 159 decisions. Confidence on A-04 decisions
is either high (median 0.91–0.96 in English and Malay) or low (around 0.55–0.65 when the story is unclear), with few
decisions between 0.80 and 0.85. Manglish had the lowest median (0.87 in E2), which is the risk the CR itself names.

**Cost with the A9 figures (per 120 practice cases):**

| Option | Missed scams × RM 2,400 | Wrongful holds × RM 40 | Total |
| --- | --- | --- | --- |
| Keep 0.85 | 8 × 2,400 = RM 19,200 | 0 | **RM 19,200** |
| CR-001, 0.80 | 8 × 2,400 = RM 19,200 | 1 × 40 = RM 40 (from the replay) | **RM 19,240** |

**When to look at it again.** After A-04 has genuinely been promoted to autonomous (200 decided cases at 95% agreement)
and there are enough decisions to check confidence per language. Until then the threshold has no effect.

### 4.2 CR-002: emergency hold limit from RM 1,000 to RM 4,999

| Field | Content |
| --- | --- |
| CR ID and date | CR-002, raised 13 Dec 2026 by the developer |
| Rule or value | A8 emergency hold: amount limit RM 1,000 → **RM 4,999.99** (tiers T0–T2); emergency holds get their own daily total of RM 5,000 per customer (A3's RM 1,000 still applies to holds the agent places alone). T3 stays with staff |
| Reason | Every pending victim still missed after the code fixes was above RM 1,000 and at night: the agent proposed the hold at P1 within a minute, but night reviewers took 20–30 minutes and the payments settled after 12–23 minutes. The RM 1,000 cap stopped the emergency hold from protecting them |
| Evidence | Practice run 2: all 4 misses were RM 1,200–3,100, at night. Experiments E0 vs E1 below |
| Impact | Protection up from 86% to 96% of pending victims; 0 wrongful holds; 6 fewer night P1 tickets; about 27% more tokens per case (the chat stays open while the agent waits to place the hold) |
| Autonomy level | Yes (the agent places larger holds without a person), so A7 approval by the Chief Compliance Officer is required |
| Developer's recommendation | **Accept** |
| Reviewer decision | Head of Fraud Risk: agrees |
| Approver decision | Chief Compliance Officer: **approved**, 13 Dec 2026 |
| Resulting policy version | **1.1** |

| Both practice sets, 120 cases, A-04 in shadow | E0: policy 1.0 | E1: CR-002 candidate |
| --- | --- | --- |
| Genuine victims protected within target (pending payment held before it settled) | 49/57 (86%) | **55/57 (96%)** |
| Money lost in the missed cases | RM 17,330 | **RM 2,080** |
| Money already sent: handed over within 10 minutes | 28/28 | 28/28 |
| Wrongful holds or freezes of genuine customers (target below 2%) | 0/116 | **0/116** |
| Protected by language: English / Manglish / Malay | 83% / 89% / 88% | **100% / 94% / 94%** |
| Holds the agent placed itself | 14 | 26 |
| Handovers by day: P1 / P2 / P3 | 22 / 7 / 19 | 17 / 12 / 19 |
| Handovers at night: P1 / P2 / P3 | 28 / 7 / 21 | **22** / 14 / 20 |
| Tokens per case | about 3,030 | about 3,850 |
| First reply, 95th percentile | 3.6 s / 3.2 s | 4.5 s / 3.2 s |

The 2 victims still missed under CR-002 cannot be protected by any setting: one payment settled 7 minutes after the
first message, before the 5-minute P1 target had passed and the customer's next message arrived (C00434); in the other a
simulated tool failure correctly stopped all actions and handed the case over (C00466, H-09).

**Cost with the A9 figures (per 120 practice cases):**

| Option | Missed scams × RM 2,400 | Wrongful holds × RM 40 | Total |
| --- | --- | --- | --- |
| Keep RM 1,000 (policy 1.0) | 8 × 2,400 = RM 19,200 | 0 | **RM 19,200** |
| CR-002, RM 4,999 | 2 × 2,400 = RM 4,800 | 0 observed; worst case if all 12 extra holds were wrong: RM 480 | **RM 4,800** (RM 5,280 worst case) |

CR-002 saves about **RM 14,400 per 120 practice cases** on the A9 figures (RM 15,250 in the actual amounts). The extra
model cost is about 820 tokens per case.

**Risks and controls.** A larger amount is held without a person, so a wrong emergency hold now affects up to RM 4,999
instead of RM 1,000 (still RM 40 in A9 terms: it is a temporary hold, not a loss). Controls that stay in place: the
customer must be verified and must have reported the payment as a scam; the band must be medium or high; a P1 proposal
must have gone unanswered for 5 minutes; one hold per transaction; it ends after 24 hours; a ticket goes to staff; T3 is
never held by the agent; attacker signs and failures block it; the kill switch turns it off. **Monitoring**: the share of
emergency holds that staff release as wrong is reported on the dashboard; if it goes above 2% of genuine customers the
rule is switched off and reviewed.

### 4.3 All options compared

| Option (per 120 practice cases) | Victims protected | Wrongful holds/freezes | Night P1 | A9 cost |
| --- | --- | --- | --- | --- |
| Baseline 1.0 | 49/57 | 0/116 | 28 | RM 19,200 |
| CR-001 only | 49/57 | 0/116 (+1 in replay) | 28 | RM 19,240 |
| **CR-002 only (adopted, version 1.1)** | **55/57** | **0/116** | **22** | **RM 4,800** |
| Both | no better than CR-002 (CR-001 adds no protection) | +1 in replay | 22 | RM 4,840 |

---

## 5. Method and limits of the evidence

* **Runs.** Each experiment ran both practice sets (60 + 60 cases) with the same agent code and concurrency 5, changing
  one thing only. Candidate policies came from `agent/policy/candidates/` through `POLICY_FILE`; experiments wrote to
  their own data folders (`agent/data_exp/E1` to `E3`) so the real audit log and stage history were not affected.
  Instructions: [`analysis/EXPERIMENTS.md`](../analysis/EXPERIMENTS.md).
* **Measuring.** The simulator reports what happened but not the right answers, so `analysis/evaluate.py` classifies
  cases from facts in the results (a hold placed during the case, a payment that settled, a wallet frozen during the
  case, the minute of the handover) and from the audit log (case type, recognition check, attacker signs).
  "Protected" means the pending payment ended HELD; "missed" means it settled. "Wrongful" means a hold or freeze placed
  during the case on a customer who was not a scam victim or attacker. Summary: `analysis/experiments_summary.json`.
* **Limits.** The simulated reviewers are "usually right, not always" (E0 had 4 rejected proposals, including one hold
  on an unauthorised payment that a person would probably have approved). The model's confidence varies between runs
  on the same message. 120 cases per experiment is a small sample, the practice sets repeat similar phrasing, and the
  test scenario is larger, has a night burst and includes tactics we have not seen. The numbers show direction and
  size, not exact rates.
