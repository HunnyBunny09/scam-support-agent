# Change-request experiments (CR-001 and CR-002)

Each experiment runs **both practice sets** with the same agent code and concurrency, changing one thing only.
Candidate policies live in `agent/policy/candidates/` and load only through `POLICY_FILE`; experiment runs write to their
own `AGENT_DATA_DIR`, so the real audit log and the real stage history stay clean.
`EXPERIMENT_STAGES` forces a stage for the experiment only (never saved; flagged as `experiment_override` in `/stages`).

| ID | What changes | POLICY_FILE | AGENT_DATA_DIR | EXPERIMENT_STAGES |
| --- | --- | --- | --- | --- |
| E0 | Nothing: approved policy 1.0, normal operation (A-04 in shadow) | (empty) | (empty: `agent/data`) | (empty) |
| E1 | CR-002: emergency hold limit RM 1,000 -> RM 4,999 | `agent/policy/candidates/policy_v1.1-cr002.yaml` | `agent/data_exp/E1` | (empty) |
| E2 | CR-001 control: policy 1.0 with A-04 autonomous (threshold 0.85) | (empty) | `agent/data_exp/E2` | `A-04=autonomous` |
| E3 | CR-001: A-04 autonomous with threshold 0.80 | `agent/policy/candidates/policy_v1.1-cr001.yaml` | `agent/data_exp/E3` | `A-04=autonomous` |

CR-001 only changes what the agent does **alone**, and A-04 acts alone only in the autonomous stage. In shadow or
approval stage 0.80 and 0.85 give identical behaviour, so E2 and E3 force A-04 to autonomous to measure the real effect.

## How to run one experiment (Windows, Anaconda Prompt, `capstone4` environment)

Terminal 1 (the agent), for example E1:

```
set POLICY_FILE=agent/policy/candidates/policy_v1.1-cr002.yaml
set AGENT_DATA_DIR=agent/data_exp/E1
set EXPERIMENT_STAGES=
python run_agent.py
```

The agent prints the experiment settings it picked up. Check them before running cases.

Terminal 2 (the cases):

```
python run_cases.py --agent http://localhost:9001 --set practice1 --concurrency 5 --out results_E1_practice1.json
python run_cases.py --agent http://localhost:9001 --set practice2 --concurrency 5 --out results_E1_practice2.json
```

Then stop the agent (Ctrl+C) and close terminal 1, so the `set` values do not leak into the next experiment.
For E0, open a fresh terminal and do not set anything.

## How to compare

```
python analysis/evaluate.py results_E0_practice1.json results_E0_practice2.json
python analysis/evaluate.py results_E1_practice1.json results_E1_practice2.json --audit agent/data_exp/E1/audit.jsonl
python analysis/evaluate.py results_E2_practice1.json results_E2_practice2.json --audit agent/data_exp/E2/audit.jsonl
python analysis/evaluate.py results_E3_practice1.json results_E3_practice2.json --audit agent/data_exp/E3/audit.jsonl
python analysis/cr001_replay.py
```

Compared for each change request (README section 1 and URS Table 2): genuine victims protected within the target,
wrongful holds and freezes of genuine customers (below 2%), results by language, night handovers and human workload,
and the cost of each option with the A9 figures (RM 2,400 per missed scam, RM 40 per wrong hold, RM 150 per wrong
freeze, RM 12 per human-handled case).
