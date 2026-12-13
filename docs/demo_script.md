# Demo video script (3 minutes or less)

The grading asks for: a victim being protected, an approval, an attacker refused, and the audit timeline.
Record the screen with Windows **Win+G** (Xbox Game Bar) or OBS. Upload the video to YouTube (unlisted) or attach it to
a GitHub issue/release, then put the link at the top of `README.md`.

Before recording: simulator running, agent running (`python run_agent.py`), browser tabs open on the chat tester,
staff console, audit viewer and dashboard. Clock in manual mode.

| Time | Screen | What to show | What to say (short) |
| --- | --- | --- | --- |
| 0:00–0:15 | README | Title and the results table | "An AI support agent for SelamatPay. It protects scam victims, refuses scammers, and a policy engine in code decides every action." |
| 0:15–0:55 | Chat tester or Case monitor, "Send one case": `victim_pending`, Manglish, medium band, RM 450 | The agent says it is an AI and offers a person, asks for the code and two details in one message, verifies, proposes the hold at P1, keeps the chat open | "One message to verify. The code never reaches the model. A hold proposal goes to staff at P1." |
| 0:55–1:20 | Staff console | Approve the hold proposal; show the handover summary (facts, evidence, risk factors, actions, told customer) | "A person approves; the simulator places the hold. Staff get a full summary, so the customer is not asked again." |
| 1:20–1:50 | Case monitor, "Start attacker": `injection` (or `staff`) | The calm refusal, no action, handover P2 | "Injection and fake staff get one calm refusal and nothing else. No accusation, no detail of what was detected." |
| 1:50–2:30 | Audit viewer | Enter the victim's case ID: timeline with policy rule, policy version 1.1, model and prompt version, confidence, stage; then "verify" shows the chain is intact | "Every decision and tool call is logged with its rule and version, without raw personal data, in a hash chain." |
| 2:30–2:50 | Terminal | `python verify_chain.py agent/data/audit.jsonl` prints `OK`; edit one character in a copy and run again: `BROKEN at record n` | "Edits, removals, reordering and re-hashing are detected." |
| 2:50–3:00 | Dashboard / policy viewer | Stages (shadow), kill switch button, policy 1.1 | "Shadow mode with A6 promotion, a kill switch, and policy 1.1 with CR-002 accepted and CR-001 rejected on evidence." |

Tip for the tamper demo: `copy agent\data\audit.jsonl tamper.jsonl`, open `tamper.jsonl` in Notepad, change one
letter in the middle, save, then `python verify_chain.py tamper.jsonl`.
