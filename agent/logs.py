"""
Two logs:

1. The step log (logs/agent.log): one plain-text line for everything the agent does.
   Example:  2026-12-22 10:15:03 UTC | CASE-0001 | Looked up TXN-1002: failed, $500.00

2. The audit log (logs/audit_log.jsonl): one JSON line for every decision and
   every change of owner. It answers "who decided what, when, and why".
"""

import json
from datetime import datetime, timezone

from agent import settings


def now_text():
    """The current time as readable text, always in UTC."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def log_step(case_id, message):
    """Add one line to the step log, and print it so you can follow along."""
    settings.LOG_DIR.mkdir(parents=True, exist_ok=True)
    line = f"{now_text()} | {case_id or '-'} | {message}"
    with open(settings.STEP_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    if settings.PRINT_STEPS:
        print(line)


def audit(case_id, who, action, note=""):
    """
    Add one entry to the audit log.

    who    - the person or "agent" that acted, e.g. "Rachel (Complaints Officer)"
    action - what happened, e.g. "approved", "rejected", "need_more_info", "escalated"
    note   - the reason or comment given
    """
    settings.LOG_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "time": now_text(),
        "case_id": case_id,
        "who": who,
        "action": action,
        "note": note,
    }
    with open(settings.AUDIT_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    # Also note it in the step log, so the step log tells the whole story.
    log_step(case_id, f"AUDIT: {who} -> {action}" + (f" ({note})" if note else ""))
    return entry


def read_audit(case_id=None):
    """Return the audit entries as a list (all cases, or just one case)."""
    if not settings.AUDIT_LOG_FILE.exists():
        return []
    entries = []
    with open(settings.AUDIT_LOG_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    if case_id:
        entries = [e for e in entries if e["case_id"] == case_id]
    return entries
