# Publishing to GitHub (from the project folder)

1. Create an empty **public** repository named `scam-support-agent` on github.com (no README, no licence: we have them).
2. In the Anaconda Prompt, in the project folder:
   ```
   git init
   git add .
   git status
   ```
   Check that `git status` does **not** list: `.env`, `agent/data/`, `agent/data_exp/`, `results_*.json`,
   `selamatpay-sim-image.tar`, `Capstone4_student.zip`, any `*.jsonl`. They are in `.gitignore`.
3. Search for keys before committing: `findstr /s /i "sk-" *.py *.md *.yaml *.txt` must find nothing.
4. Commit and push:
   ```
   git commit -m "SelamatPay scam support agent: policy 1.1, audit trail, shadow mode, evaluation"
   git branch -M main
   git remote add origin https://github.com/<your-username>/scam-support-agent.git
   git push -u origin main
   ```
5. Open the repository page and check the README renders (diagrams, tables) and the video link plays.
6. Fill in `name_capstone4.txt` (rename it to `<yourname>_capstone4.txt`) and hand it in.
