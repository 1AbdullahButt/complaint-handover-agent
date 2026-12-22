# complaint-handover-agent

An AI ops agent that works customer complaints about failed or stuck money transfers, and hands the case to a human with a clean case file when a decision is needed. Built to show what a good human handover looks like on Devoku.

It works the case like a careful ops person would: reads the complaint, finds the transfer, checks the evidence, and applies the handover rules in `rules.yaml`. Simple cases it resolves alone. When a person must decide, it sends them a case file they can act on without reading the chat, keeps the customer informed, reminds and escalates if nobody answers, and finishes the case after the decision. Every step is logged, and every decision goes in an audit log.

All customers and transactions are fake. No real bank systems or customer data are used.

**Quick start** (after [setup](#setup-fresh-linux-machine)):

```bash
python run_demo.py --all --reset
```

runs all 5 test cases in the terminal, and

```bash
python web/app.py
```

starts the web pages at `http://localhost:8000`. The 2–3 minute demo script is in [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md).

## Setup (fresh Linux machine)

You need Python 3.10 or newer and git.

```bash
git clone https://github.com/1AbdullahButt/complaint-handover-agent.git
```

```bash
cd complaint-handover-agent
```

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
cp .env.example .env
```

Then open `.env` and fill in your values (see the comments in the file). Never commit `.env`.

### On Windows

The project also runs on Windows (Python 3.10 or newer from python.org). In PowerShell, the setup steps differ only here:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use Command Prompt with `.venv\Scripts\activate.bat`. All other commands (`python run_demo.py ...`, `pytest`) are the same.

## The 5 test cases

| # | Customer | Situation | What happens |
|---|---|---|---|
| 1 | Emily Johnson | $40 transfer still pending | The agent answers alone with the expected arrival time and closes the case. No handover. |
| 2 | Michael Brown | $500 failed transfer | Above the $100 limit: handover to Rachel with a case file. She approves; the agent refunds, tells the customer and closes the case. |
| 3 | Sarah Miller | $80 lost after sharing an OTP with a caller | Scam signal: handover. Rachel rejects; the agent explains politely with safety advice (and says the account was reported only if she ticked that she reported it). |
| 4 | James Wilson | Says $57; the record says $75 | Low confidence: handover. Rachel chooses "Need more info"; the agent asks the customer, gets "$75", hands the case back with the answer; Rachel approves. |
| 5 | Jessica Davis | $300 failed transfer, nobody decides | Rachel is reminded, then the case escalates to Mark (supervisor) and is marked AT RISK. Mark approves. |

### In the terminal

```bash
python run_demo.py --case 2 --reset
```

plays one case with a scripted customer and a scripted human, printing every message, case file and decision. `--all` runs all five, `--reset` deletes old cases and logs first (so cases are numbered from CASE-0001), and `--quiet` hides the step-by-step log lines (they are still written to the log file). Case 5's timers run in seconds, so its reminder and escalation happen live in about 10 seconds.

While it runs, every step is written to `logs/agent.log`, decisions go to `logs/audit_log.jsonl`, and each case is saved in `data/cases/`.

### In the web pages

Start `python web/app.py`, open **Customer chat**, pick the customer, click **Use the demo message** and **Send**, then decide in the **Human inbox**. [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) walks through all five, step by step.

## Run the web pages

```bash
python web/app.py
```

Then open `http://localhost:8000` in your browser. On a cloud computer (such as Devoku) use the machine's address instead of `localhost`.

Two settings in `.env` control where it listens:

- `HOST`: the address. `0.0.0.0` (the default) means other machines can reach it; `127.0.0.1` means only this machine.
- `PORT`: the port, default `8000`.

| Page | What it is for |
|---|---|
| **Customer chat** | Pick a fake customer, write a complaint (or click "Use the demo message"), and chat with the agent. New agent messages appear by themselves. |
| **Human inbox** | Cases waiting for a decision, plus reminders, escalations and alerts. Choose whose items to show. Refreshes every 5 seconds. |
| **Case page** | The full case file, the agent's recommendation, and the decision form: Approve, Reject or Need more info, a note, and the "I reported the receiving account to the fraud team" tick. |
| **All cases** | Every case with its status, owner and outcome. |
| **Audit log** | Who decided what, when and why, for all cases or one. |

The web app also runs the worker's checks every 2 seconds, so reminders and escalation happen without starting `worker.py` (running both is safe). To see a reminder and escalation without waiting hours, tick **Demo: fast timers for this case** when starting the chat (it is ticked for you with case 5's demo message): that case's timers run in seconds, and all other cases keep normal hours. "Start fresh" on the home page deletes all cases and logs.

### Password

Set `DEMO_PASSWORD` in `.env` to protect the pages:

```
DEMO_PASSWORD=pick-something-long
```

Then every page asks for it in the browser's login box. Any username works; only the password is checked. Leave it empty for no login, so anyone who can reach the page can use it and decide cases. Restart `python web/app.py` after changing it; the app says at startup whether the login is on.

This is a simple lock for a demo, not real security. The password is sent with every page, and over plain `http://` someone on the same network could read it. Use one you don't use anywhere else, and keep the app off the open internet.

## How the agent works a case

1. Saves the customer's message and pulls out the facts (transaction ID, amount).
2. Finds the transfer by its ID, or by a unique amount match. If it can't, it asks the customer (twice at most).
3. Checks the evidence: the transaction record, the receiver watchlist, the amount, who sent it, the complaint history.
4. Checks the handover rules in `rules.yaml`.
5. No rule triggered: the agent resolves the case itself. A pending transfer gets the expected completion time; a failed transfer under the limit gets a (mock) refund; a completed transfer gets an explanation. The agent's own decision goes in the audit log too.
   A rule triggered: the case is handed to a human (see below).

**Before any refund** (by the agent or after a human approves) the agent checks the transfer hasn't already been reversed. If it has, no second refund is made: the customer is told when the money was returned, and the human is told the refund was blocked.

## The handover

When a rule triggers, the agent:

1. makes the first owner in `rules.yaml` (Rachel, Complaints Officer) responsible for the case, and audits the change of owner,
2. sets the reminder and escalation times,
3. sends the owner a **case file**: summary, transaction, evidence checked, which rules triggered and why, the agent's recommendation with its confidence, and the three options,
4. sends the customer a **holding message** ("your case is with a member of our team; we'll update you by ...").

The person answers with one of:

| Decision | What the agent does |
|---|---|
| `approve` | Refunds the transfer (mock), tells the customer, closes the case |
| `reject` | No refund; tells the customer politely (with scam-safety advice in a scam case). The note goes to the audit log, not the customer |
| `need_more_info` | Asks the customer the note as a question, then hands the case back to the same person with the answer added |

If the customer writes while the case is with a person, the agent re-checks the rules on that message. If a new rule triggers (for example the customer mentions a lawyer), the owner gets an alert with the new reason, and it is audited.

### Reminders and escalation

So a handed-over case never sits with no one:

1. **Reminder:** no decision 4 hours after handover, the owner is reminded (once), with the case file.
2. **Escalation:** still no decision 4 hours after the reminder, the case is marked **AT RISK** and moves to the escalation owner (Mark, Complaints Supervisor). Rachel is told it moved, and the customer gets a holding message. The new owner is reminded too, but there is no second escalation.
3. **Deadline close:** if the SLA deadline is 24 hours away or less while the case waits, it is marked AT RISK and the owner is alerted.

Every reminder, escalation and change of owner goes in the audit log. The times and people are in `rules.yaml` (`people` and `timers`).

These checks are made by the **worker**, the agent's always-on loop. Leave it running:

```bash
python worker.py
```

It checks every 5 seconds for new decisions and for timers that are due. `python worker.py --once` checks once and stops, for use with a scheduler. Demo case 5 sets its timers to count in **seconds** instead of hours, so the reminder and escalation happen live in about 10 seconds. To make every case do that, set `fast_demo_timers: true` in `rules.yaml` or `FAST_TIMERS=true` in `.env`.

The worker, the inbox and the web page can run at the same time. They take turns through a lock (`agent/lock.py`), so a decision is never carried out twice.

### The human inbox (fallback)

Devoku's "Chat With Human" is the goal. Until we know how code can post there, cases go to a simple inbox stored in `data/human_inbox.json`, used from the terminal:

```bash
python inbox_cli.py list
```

```bash
python inbox_cli.py show CASE-0002
```

```bash
python inbox_cli.py decide CASE-0002 approve "Bank return code R03 confirmed"
```

```bash
python inbox_cli.py decide CASE-0003 reject "Customer authorised with OTP" --reported-to-fraud
```

Use `--reported-to-fraud` only if you actually reported the receiving account: only then is the customer told it was reported.

```bash
python inbox_cli.py audit
```

All of this goes through `agent/handover.py` (`send_to_human()`, `alert_owner()`, `record_decision()`, `get_human_decision()`). To switch to Devoku, only that file changes.

## Offline mode or Claude

The agent uses Claude (model `claude-haiku-5-5`, small, fast and cheap) for three language jobs only:

1. reading the customer's message (transaction ID, amount, scam or legal wording),
2. writing the one-paragraph summary in the human's case file,
3. making replies to the customer sound natural.

Claude **never** decides whether a human is needed; `rules.yaml` does that.

- `OFFLINE_MODE=true` (the default): no Claude calls. Facts are found with simple text patterns and replies use the fixed wording in `agent/replies.py`. Free, and the same every run.
- `OFFLINE_MODE=false`: uses Claude. Sign in with `ant auth login`, or set `ANTHROPIC_API_KEY` in `.env` (ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart). Then check the connection:

```bash
python check_claude.py
```

If a Claude call fails (no key, no internet, an odd answer), the agent logs a `WARNING` and uses the offline wording, so a case never gets stuck. A polished reply that drops or changes an amount, ID or time is thrown away and the plain draft is sent instead.

## Changing the handover rules

All handover rules live in **`rules.yaml`**. You can edit it without touching any code:

- change a number (for example `limit_usd: 100`),
- switch a rule off with `enabled: false`,
- add or remove phrases the customer might use (for example a new scam word).

The agent hands a case to a human when **any** enabled rule is true:

| # | Rule | Example |
|---|---|---|
| 1 | Amount above the limit | $500 failed transfer, limit $100 |
| 2 | Fraud or scam signal | Customer says they shared an OTP, or receiver is on the watchlist |
| 3 | Regulator, lawyer, legal action, or repeat complaint | "I will go to the central bank" |
| 4 | Agent's confidence is low | Customer says $57, record says $75 |
| 5 | SLA deadline is close | 24 hours or less left |

These checks are plain Python (`agent/rules.py`), not the AI model, so the same facts always give the same decision.

## Running it on Devoku

1. On your Devoku Linux computer, follow [Setup](#setup-fresh-linux-machine): clone, make the venv, install, copy `.env.example` to `.env`.
2. Check it works: `python run_demo.py --all --reset --quiet` should end with all 5 cases `closed`.
3. Set `DEMO_PASSWORD` in `.env` (see [Password](#password)), then start the web pages: `python web/app.py`, and open `http://<the computer's address>:8000` from your browser. If 8000 is taken or not reachable, change `PORT` in `.env`.
4. To keep it running after you close the terminal, start it inside `tmux` (or with `nohup python web/app.py &`). The web app also does the worker's job, so this one program is enough.

Not done yet, because Devoku's methods are still unknown (nothing here guesses them):

- **Chat With Human:** cases go to the built-in inbox. To use Devoku's Chat With Human, replace the inside of `agent/handover.py` (`send_to_human()`, `alert_owner()`, `get_human_decision()`) with Devoku's way of posting a message and reading the person's reply. Nothing else changes.
- **Schedules and supervisor:** if Devoku can run a command on a schedule, `python worker.py --once` every minute does the reminder and escalation checks; if it can keep a program running and restart it, use `python worker.py` (or the web app).
- **Secrets:** the Claude key is read from the `ANTHROPIC_API_KEY` environment variable (or `.env`), so a Devoku secret that becomes an environment variable works as is.

## Run the tests

```bash
pytest
```

Automatic checks, all offline (no Claude calls, no key needed). They use a temporary folder, so they never touch your cases or logs.

## Project layout

| Path | What it is |
|---|---|
| `mock_data/customers.json` | Fake customers: one per demo case, plus extras (repeat complainant, small refund, already reversed) |
| `mock_data/transactions.json` | Fake transfers: pending, failed, and one to a flagged scam account |
| `agent/settings.py` | Folder paths and settings from `.env` |
| `agent/lookup.py` | Finds customers and transactions in the mock data |
| `agent/cases.py` | Creates, saves and updates case files (`data/cases/CASE-0001.json`, ...) |
| `rules.yaml` | The handover rules (edit this to change when a human is needed) |
| `agent/rules.py` | Checks the rules and explains which ones triggered |
| `agent/llm.py` | The three Claude jobs, with offline fallbacks |
| `agent/replies.py` | The fixed wording of every customer message (edit to change what the agent says) |
| `check_claude.py` | Checks that your key works |
| `agent/agent.py` | The main flow: facts, lookup, evidence, rules, then resolve or hand over |
| `run_demo.py` | Runs the 5 demo cases with a scripted customer |
| `agent/case_file.py` | Builds the case file and the agent's recommendation |
| `agent/handover.py` | The handover interface: the only file to change for Devoku's Chat With Human |
| `agent/inbox.py` | The fallback human inbox (stored in `data/`) |
| `inbox_cli.py` | The human inbox in the terminal: list, show, decide, audit |
| `agent/reminders.py` | Reminders, escalation and deadline alerts |
| `agent/lock.py` | Makes the worker, inbox and web page take turns (Linux, macOS and Windows) |
| `worker.py` | The always-on loop: picks up decisions, checks timers |
| `agent/logs.py` | Step log (`logs/agent.log`) and audit log (`logs/audit_log.jsonl`) |
| `web/app.py` | The web pages: customer chat, human inbox, case page, all cases, audit log |
| `web/templates/`, `web/static/` | The page layouts and styling |
| `docs/DEMO_SCRIPT.md` | The 2–3 minute demo script for the screen recording |
| `tests/` | Automatic checks for each file above |
