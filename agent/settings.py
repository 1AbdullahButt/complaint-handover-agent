"""
Settings and folder paths, all in one place.

Other files read these values as `settings.CASES_DIR` and so on,
so the tests can point them at a temporary folder.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# The project's main folder (the one that holds README.md).
BASE_DIR = Path(__file__).resolve().parent.parent

# Read the .env file, if there is one. Values already set in the shell win.
load_dotenv(BASE_DIR / ".env")

# Where the fake customers and transactions live.
MOCK_DATA_DIR = BASE_DIR / "mock_data"

# Everything the agent saves while it runs goes under data/.
DATA_DIR = BASE_DIR / "data"
CASES_DIR = DATA_DIR / "cases"                # one JSON file per case
INBOX_FILE = DATA_DIR / "human_inbox.json"    # messages for the humans (fallback inbox)
DECISIONS_FILE = DATA_DIR / "decisions.json"  # decisions the humans have made

# Where the two log files are written.
LOG_DIR = BASE_DIR / "logs"
STEP_LOG_FILE = LOG_DIR / "agent.log"         # every step, human-readable
AUDIT_LOG_FILE = LOG_DIR / "audit_log.jsonl"  # every decision, one JSON per line

# Port for the web pages (default 8000).
PORT = int(os.getenv("PORT", "8000"))

# Address the web pages listen on. 0.0.0.0 = reachable from other machines;
# 127.0.0.1 = only from this machine.
HOST = os.getenv("HOST", "").strip() or "0.0.0.0"

# Password for the web pages. Empty = no login. Set = every page asks for it
# (any username works). Spaces at the start or end are ignored.
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "").strip()

# true = no LLM calls; the agent uses fixed wording (free, always the same).
OFFLINE_MODE = os.getenv("OFFLINE_MODE", "true").strip().lower() in ("true", "1", "yes")

# Which Claude model to use when OFFLINE_MODE is false.
# Haiku is the small, fast, cheap model: enough for reading a complaint and writing a short reply.
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")

# true = timers count in seconds instead of hours, whatever rules.yaml says.
# run_demo.py turns this on for demo case 5, so it doesn't change your rules.yaml.
FAST_TIMERS = os.getenv("FAST_TIMERS", "false").strip().lower() in ("true", "1", "yes")

# Print each step-log line on screen as well as writing it to the file.
# run_demo.py --quiet switches this off for a cleaner demo.
PRINT_STEPS = True
