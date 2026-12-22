"""
The FALLBACK human inbox: a simple store for messages to humans and their decisions.

Two JSON files in data/:
  human_inbox.json  - items for the humans: new handovers, reminders, alerts, escalations
  decisions.json    - decisions the humans have made, waiting for the agent to pick up

Humans read and answer it with inbox_cli.py (and, from step 7, a web page).
If Devoku offers a way for code to post to "Chat With Human", handover.py can
use that instead, and this file stays as the backup.
"""

import json

from agent import settings
from agent.cases import now, to_text


def _read(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)


# ------------------------- Items for humans -------------------------

def post(owner, case_id, kind, title, body):
    """
    Put one item in a human's inbox and return it.
    kind is one of: "handover", "handed_back", "reminder", "alert", "escalation", "info".
    """
    items = _read(settings.INBOX_FILE)
    item = {"id": len(items) + 1, "time": to_text(now()), "owner": owner, "case_id": case_id,
            "kind": kind, "title": title, "body": body, "done": False}
    items.append(item)
    _write(settings.INBOX_FILE, items)
    return item


def items_for(owner=None, include_done=False):
    """Inbox items, newest first. Optionally only for one owner, and only open ones."""
    items = _read(settings.INBOX_FILE)
    if owner:
        items = [i for i in items if i["owner"] == owner]
    if not include_done:
        items = [i for i in items if not i["done"]]
    return list(reversed(items))


def mark_case_done(case_id):
    """Mark every inbox item about this case as done (called once a decision is made)."""
    items = _read(settings.INBOX_FILE)
    for item in items:
        if item["case_id"] == case_id:
            item["done"] = True
    _write(settings.INBOX_FILE, items)


# ------------------------- Decisions -------------------------

def save_decision(case_id, who, decision, note, reported_to_fraud=False):
    decisions = _read(settings.DECISIONS_FILE)
    entry = {"case_id": case_id, "who": who, "decision": decision, "note": note,
             "reported_to_fraud": reported_to_fraud,
             "time": to_text(now()), "picked_up": False}
    decisions.append(entry)
    _write(settings.DECISIONS_FILE, decisions)
    return entry


def take_decision(case_id):
    """Return the oldest decision for this case the agent hasn't picked up yet (or None), and mark it picked up."""
    decisions = _read(settings.DECISIONS_FILE)
    for entry in decisions:
        if entry["case_id"] == case_id and not entry["picked_up"]:
            entry["picked_up"] = True
            _write(settings.DECISIONS_FILE, decisions)
            return entry
    return None
