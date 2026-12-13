# How to publish your project on GitHub

The repository must be **public** and must have an **MIT** or **Apache 2.0** licence.
Suggested repository name: `scam-support-agent`.

## 1. Set up your project folder

Keep your project in its own folder, not inside the simulator folder you were given. Start by copying
`agent_skeleton/` into it if you use the skeleton. Your project's `.env` needs the same `SIM_TOKEN` as the simulator
(it is in the simulator folder's `.env` and on the Setup screen).

```
scam-support-agent/
  README.md
  LICENSE
  .gitignore
  .env.example
  docs/          policy, design, diagram, notes, evaluation, cost, time saved
  src/           your source code, including verify_chain.py
  prompts/       your prompts
  policy/        your machine-readable policy
  tests/         your own test conversations
```

Create `.gitignore` **before** your first commit:

```
.env
*.key
__pycache__/
.venv/
node_modules/
selamatpay-sim-image.tar
*.db
audit*.jsonl
results_*.json
audit_keys/
```

Create `.env.example` with placeholder values only, listing the settings your solution uses:

```
# Copy this file to .env and fill in your own values.
SIM_TOKEN=
AGENT_PORT=9000
MODEL_API_KEY=your-api-key-here
MODEL_NAME=your-model-name
```

Never publish API keys, passwords, your `.env` file, the simulator image, your audit re-identification key or logs
holding personal data (even fictional). A public repository can be read by anyone, so check your result files and
screenshots for keys too.

## 2. Write the README

Copy this into `README.md` and fill in every section. Keep it short and factual.

````markdown
# <Project name>

<One sentence: what it does and for whom.>

- Author: <your name>

## Problem
Who is affected, how a scam report is handled today, and what is slow or risky.

## What it does
- Built and working: <list>
- Designed only: <list>

## Demo video
<paste the video link here, on its own line (see step 6)>

## Architecture
Diagram of the data flow: what comes from the simulator, what is AI, what is code and where a person approves.
![Architecture](docs/architecture.png)

## How to run
1. Prerequisites: <versions>
2. Install: <commands>
3. Settings: copy `.env.example` to `.env` and fill in your own values.
4. Simulator: <how to start it and point your agent at it>
5. Start: <command, and the address to open>

## Example
One chat with a victim, the action or handover, and its audit record (a screenshot is fine).

## Time saved
| Step | Before (minutes) | After (minutes) |
| --- | --- | --- |
| ... | ... | ... |
| **Total** | ... | ... |

Time saved: ... minutes (... %). Assumptions: ...

## Cost estimate
Model, tokens per case, price with source and date, cost per case and for 20,000 cases a month.

## Evaluation
Cases used, victims protected, wrong holds, critical failures, handover accuracy, results by language, errors explained.

## Security
How access, roles, keys, prompt injection, attackers and personal data are handled.

## Audit, load and AI harness
Short summary with links to your notes in `docs/`.

## Assumptions, risks and limits
Include when the answer should not be trusted.

## Improvement plan
Your own discussion: weaknesses of your prototype, changes to the company's way of working, what
comes first, effort and cost, who has to change, and risks.

## AI assistance
Which AI coding assistants you used and for what.

## License
MIT (or Apache 2.0). See [LICENSE](LICENSE).
````

## 3. Commit your work

You need [Git](https://git-scm.com/downloads) and a [GitHub account](https://github.com/signup).
Your commit email is visible in a public repository; to hide yours, use the `noreply` address shown in
GitHub under **Settings > Emails**.

First time only:

```powershell
git config --global user.name "Your Name"
```

```powershell
git config --global user.email "your-github-noreply-address"
```

In your project folder:

```powershell
git init -b main
```

```powershell
git add .
```

Check the list of files. If `.env` or any key is in it, stop and fix `.gitignore`.

```powershell
git status
```

Search the files you are about to publish for secrets. Placeholders are fine; real values are not.

```powershell
git grep --cached -niE "api[_-]?key|password|secret|token|sk-"
```

```powershell
git commit -m "Initial version"
```

## 4. Create the public repository and push

1. On GitHub, click **+** > **New repository**.
2. Enter the repository name and choose **Public**.
3. Do **not** add a README, `.gitignore` or licence here (the repository must start empty).
4. Click **Create repository**.

Then run, with your own username and repository name (sign in when the browser asks):

```powershell
git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPOSITORY.git
```

```powershell
git push -u origin main
```

## 5. Add the licence

Choose one:

- **MIT**: short and simple; others may use your code if they keep your copyright notice.
- **Apache 2.0**: similar, with an explicit patent grant; changed files must be marked as changed.

In your repository on GitHub:

1. Click **Add file** > **Create new file**.
2. Name it `LICENSE`.
3. Click **Choose a license template**, pick **MIT License** or **Apache License 2.0**, and fill in
   your name and the year if asked.
4. Click **Review and submit**, then **Commit changes**.

Bring the file into your local folder:

```powershell
git pull
```

For later changes:

```powershell
git add .
```

```powershell
git commit -m "Describe the change"
```

```powershell
git push
```

## 6. Record and embed your demo video

Record a video of **up to 3 minutes** showing your prototype working, with your voice or captions.

Show at least a victim being protected, an approval and the audit timeline.

Also show one hard case, such as an attacker being refused.

**Record** (MP4 with H.264 plays in most browsers):

- Windows: press **Windows + Shift + R**, select the screen area, and save the recording.
- Mac: press **Shift + Command + 5** and choose a screen recording.

The file must be **under 10 MB** (the limit on a free GitHub plan). If it is larger, export it at a
lower resolution (for example 720p in Clipchamp) or make it shorter.

Close `.env` files and anything showing keys or personal information before recording. Anyone with the
video link can watch it.

**Embed:**

1. In your repository, open **Issues** > **New issue**.
2. Drag the video file into the description box and wait for the upload to finish. A link starting
   with `https://github.com/user-attachments/` appears.
3. Copy that link. You do not need to submit the issue.
4. Edit `README.md` and paste the link on its own line under `## Demo video`, with a blank line above
   and below. Do not wrap it in brackets.
5. Commit the change, then run `git pull` in your local folder.
6. Open your repository while signed out and check that the video **plays inside the README**.

## 7. Check before you submit

- [ ] The link opens in a private browser window where you are not signed in.
- [ ] The README displays correctly, including the diagram.
- [ ] The demo video plays inside the README and is no longer than 3 minutes.
- [ ] The licence shows on the repository page as MIT or Apache-2.0.
- [ ] `.env.example` is there; `.env`, keys and passwords are not.
- [ ] A fresh copy runs by following only your README.
- [ ] You hand in `name_capstone4.txt` (your own name) with the correct repository link.

**If you published a key by mistake:** revoke it with the provider and create a new one immediately.
Deleting the file is not enough, because it stays in the Git history.
