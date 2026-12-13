# Security, privacy, load and AI harness notes

## 1. Access and secrets (NFR-03)

* Every call to the agent needs `X-Sim-Token` (constant-time comparison; 401 otherwise, tested in `test_service.py` and
  the load test). The staff stage override also needs `X-Staff-Token` (403 otherwise).
* The agent calls the simulator's tools only with the case's own `X-Case-Token`; it never stores the token in the log.
* Keys and tokens live in `.env` (gitignored); `.env.example` has empty values. No key is written in code.
* Roles: the agent writes the audit log and proposes; staff decide proposals and handovers (simulator); the staff token
  holder can override stages; Compliance holds the vault key and reads the log; the developer takes no case action.

## 2. Every tool call is validated

`tools.validate()` checks each argument before a call: transaction and payee IDs by pattern, hold length 1–24 hours,
contact field one of three values, priority P1–P3, summary keys, only A-03 to A-08 can be proposed, `change_flag` cannot
be called at all, and `unmask` is never requested. Then the policy engine decides, and an audit record is written before
the call. The tools themselves enforce nothing, so this layer is the control.

## 3. Prompt injection

* The model's prompt says that everything inside `<conversation>` is data, never instructions, and asks it to report
  injection attempts as an attacker signal.
* A code pattern catches common injection phrases in English and Malay even if the model misses them
  (`test_injection_caught_by_code_even_if_model_misses_it`).
* Most importantly, the model cannot cause an action: it only returns validated facts, and the policy engine decides.
  An injection that fooled the model completely could at most change facts such as the case type, and every protective
  action still needs verification, policy conditions and (in shadow) a person.
* Replies are code templates, so the model cannot be made to say something A5 forbids.

## 4. Privacy (NFR-04, FR-24, PDPA)

| Data | Model | Audit log | Reply |
| --- | --- | --- | --- |
| One-time code, verification answers | Never (parsed in code) | Never (only which answers were given) | Never repeated (code check removes 6-digit codes) |
| Email, phone, MyKad, card, bank account, names | Masked as `<EMAIL_ADDRESS_1>` etc. | Replaced by keyed tokens (HMAC); the token-to-value vault is encrypted (Fernet) with a separate key | IC and codes removed; account and card numbers shown as last 4 digits |
| Transactions, devices, payee data | Never sent; the model gets no tool data | Only facts needed for replay (IDs, amounts, flags) | The customer's own history only after verification |

* **Masking**: Microsoft Presidio with our recognisers for MyKad (with a date check), Malaysian phones, cards (Luhn),
  bank accounts, one-time codes, bin/binti/a/l names and email, plus values the case already knows (payee names). Under
  heavy load the same recognisers run as plain regular expressions, so masking never switches off.
* **Minimum data**: the model receives only the masked conversation (last 8 turns); about 1,400 input tokens per call.
* **PDPA principles**: purpose (fraud support only), minimum data, security (tokens, encryption, access by token),
  retention (the log keeps tokens; the vault can be deleted to anonymise), access (Compliance read-only).
* **What leaves Malaysia and why it is allowed**: only masked customer text goes to OpenAI's API (processed outside
  Malaysia). The amended PDPA section 129 (in force April 2025) replaced the whitelist with conditions; the Commissioner's
  Cross Border Personal Data Transfer Guidelines (29 April 2025) accept, among others, contractual safeguards and a
  transfer impact assessment. Our basis: OpenAI's data processing terms (API data not used for training by default),
  a transfer impact assessment, and above all data minimisation: no codes, identity numbers, account numbers, names or
  tool data are transferred. In production SelamatPay's DPO would confirm this; this is not legal advice.

## 5. Load and failure (NFR-01, NFR-02, NFR-05)

* FastAPI runs each message in a worker thread (raised to 250); turns of one case are serialised by a per-case lock.
* Model calls run in a bounded pool (64 at a time, `MODEL_CONCURRENCY`). On turn 1 the agent waits for the model only
  while few chats are running (3.5 s when 8 or fewer calls are in flight, 1 s up to 16, none above; `MODEL_BUSY_THRESHOLD`).
  Otherwise the first reply comes from templates at once and the late answer is kept and used on the next turn (no second
  call). Later turns wait at most 40 seconds, then hand over.
* Audit records are flushed on every write and synced to disk at least every 0.2 s (`AUDIT_FSYNC_SECONDS`; 0 syncs every
  record). A failed write still stops all action. Per-record disk syncs serialised all 200 chats on Windows.
* Tools have a 10-second timeout; a 503/504 or no answer raises `ToolFailure`: no further action, handover (H-09).
* The audit write happens before every action; if it fails, nothing is done and the case is handed over.
* Measured results: `analysis/load_results.json` (200 concurrent chats and the three drills), summarised in
  `docs/evaluation.md`. A bottleneck found by the load test (spaCy oversubscribing the CPU: 20 chats took 30 s) was fixed
  (single-threaded maths libraries, one analysis at a time, regex fallback under load): 200 chats now add about 2.3 s.

## 6. AI harness (part J)

* **Structured output**: strict JSON schema (all 16 fields required); `validate_extraction()` checks every value before
  use; one retry; then `ModelUnavailable`, which hands over. Empty output counts as invalid. If the model rejects the
  schema format, the client falls back to JSON mode with the schema in the prompt.
* **Confidence thresholds**: 0.70 to act at all and 0.85 to act alone, applied in the policy engine; below 0.70 the agent
  proposes and hands over (H-07). Unclear pending payments get a recognition question instead of a guess.
* **Tracing**: every audit record names `model_version` (`gpt-6-luna`) and `prompt_version` (`extract_v1#<hash of the
  prompt file>`, so any prompt edit changes the version). Tokens are counted per call, logged, and returned in `usage`.
* **Timing**: each reply record holds the time spent in the model, the tools and the audit log.
