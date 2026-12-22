"""
Case files: create, save, load, and update them.

Each case is a plain Python dictionary, saved as one JSON file in data/cases/,
for example data/cases/CASE-0001.json. You can open these files and read them.
"""

import json
from datetime import datetime, timedelta, timezone

from agent import settings
from agent.logs import audit, log_step

# Every status a case can have, in the order a case usually moves through them.
STATUSES = [
    "open",                  # just created
    "collecting_info",       # agent is asking the customer for details
    "waiting_for_human",     # handed over; a person must decide
    "waiting_for_customer",  # a person asked for more info; agent is asking the customer
    "resolved",              # outcome decided and told to the customer
    "closed",                # nothing more to do
]


def now():
    """The current time in UTC."""
    return datetime.now(timezone.utc)


def to_text(moment):
    """Turn a datetime into text for saving, e.g. '2026-12-22T10:15:03+00:00'."""
    return moment.isoformat(timespec="seconds")


def from_text(text):
    """Turn saved text back into a datetime."""
    return datetime.fromisoformat(text)


def _case_path(case_id):
    return settings.CASES_DIR / f"{case_id}.json"


def _next_case_id():
    """Pick the next free ID: CASE-0001, CASE-0002, ..."""
    settings.CASES_DIR.mkdir(parents=True, exist_ok=True)
    number = 1
    while _case_path(f"CASE-{number:04d}").exists():
        number += 1
    return f"CASE-{number:04d}"


def new_case(customer, sla_hours=72):
    """
    Create and save a new case for this customer (a dict from lookup.find_customer).
    The SLA deadline is `sla_hours` from now.
    """
    opened = now()
    case = {
        "case_id": _next_case_id(),
        "customer_id": customer["customer_id"],
        "customer_name": customer["name"],
        "transaction_id": None,        # filled in once we know which transfer it is
        "opened_at": to_text(opened),
        "sla_deadline": to_text(opened + timedelta(hours=sla_hours)),
        "status": "open",
        "owner": "agent",              # who is responsible for the case right now
        "at_risk": False,              # set to True if a deadline is being missed
        "facts": {},                   # what we learned from the customer
        "messages": [],                # the conversation with the customer
        "history": [],                 # every status / owner change, with time
    }
    save_case(case)
    log_step(case["case_id"], f"Case opened for {customer['name']} ({customer['customer_id']}), "
                              f"SLA deadline {case['sla_deadline']}")
    return case


def save_case(case):
    """Write the case to its JSON file (overwrites the old version)."""
    settings.CASES_DIR.mkdir(parents=True, exist_ok=True)
    with open(_case_path(case["case_id"]), "w", encoding="utf-8") as f:
        json.dump(case, f, indent=2)


def load_case(case_id):
    """Read a case from its JSON file. Returns None if it does not exist."""
    path = _case_path(case_id)
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def list_cases():
    """Return all saved cases, oldest first."""
    if not settings.CASES_DIR.exists():
        return []
    return [load_case(p.stem) for p in sorted(settings.CASES_DIR.glob("CASE-*.json"))]


def add_message(case, sender, text):
    """Record one chat message. sender is 'customer' or 'agent'."""
    case["messages"].append({"time": to_text(now()), "sender": sender, "text": text})
    save_case(case)


def set_status(case, new_status, reason=""):
    """Move the case to a new status, and record the change."""
    if new_status not in STATUSES:
        raise ValueError(f"Unknown status '{new_status}'. Allowed: {STATUSES}")
    old_status = case["status"]
    case["status"] = new_status
    case["history"].append({"time": to_text(now()), "change": f"status {old_status} -> {new_status}",
                            "reason": reason})
    save_case(case)
    log_step(case["case_id"], f"Status {old_status} -> {new_status}" + (f" ({reason})" if reason else ""))


def set_owner(case, new_owner, reason=""):
    """
    Give the case to a new owner. Ownership changes go in the audit log,
    because "who had this case, and when?" is a common audit question.
    """
    old_owner = case["owner"]
    case["owner"] = new_owner
    case["history"].append({"time": to_text(now()), "change": f"owner {old_owner} -> {new_owner}",
                            "reason": reason})
    save_case(case)
    audit(case["case_id"], "agent", "owner_changed", f"{old_owner} -> {new_owner}. {reason}".strip())
