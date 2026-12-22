"""
THE HANDOVER INTERFACE: how the agent talks to humans.

The rest of the code only calls the functions in this file:

    send_to_human(case, case_file_text, kind)  - give a case to its owner
    alert_owner(case, title, text)             - tell the owner something new about a case
    record_decision(case_id, who, decision, note, reported_to_fraud)  - a human answers
    get_human_decision(case_id)                - the agent picks up a human's answer

Today these use the fallback inbox (agent/inbox.py). To use Devoku's
"Chat With Human" instead, change the bodies of send_to_human() and alert_owner()
to post there, and have the Devoku side call record_decision() when a person answers.
Nothing else in the project needs to change.
"""

from agent import cases, inbox
from agent.logs import audit, log_step
from agent.lock import one_at_a_time

# The three answers a human can give.
DECISIONS = ["approve", "reject", "need_more_info"]


def send_to_human(case, case_file_text, kind="handover"):
    """Put the case file in the owner's inbox. kind is "handover" (first time) or "handed_back"."""
    titles = {"handover": f"New case needs your decision: {case['case_id']}",
              "handed_back": f"Customer answered your question: {case['case_id']}",
              "escalation": f"ESCALATED to you (no answer from first owner): {case['case_id']}"}
    inbox.post(case["owner"], case["case_id"], kind, titles[kind], case_file_text)
    log_step(case["case_id"], f"Case file sent to {case['owner']} ({kind}).")


def alert_owner(case, title, text, kind="alert"):
    """Tell the owner something they should know about a case already with them."""
    inbox.post(case["owner"], case["case_id"], kind, f"{title}: {case['case_id']}", text)
    log_step(case["case_id"], f"Alert sent to {case['owner']}: {title}")


def record_decision(case_id, who, decision, note="", reported_to_fraud=False):
    with one_at_a_time():  # see agent/lock.py
        return _record_decision(case_id, who, decision, note, reported_to_fraud)


def _record_decision(case_id, who, decision, note="", reported_to_fraud=False):
    """
    Save a human's decision and write it to the audit log.
    reported_to_fraud: the person confirms they reported the receiving account (reject only).
    The customer is told it was reported ONLY when this is True.
    Returns an error message (text) if the decision can't be accepted, or None if it was saved.
    """
    case = cases.load_case(case_id)
    if case is None:
        return f"There is no case {case_id}."
    if decision not in DECISIONS:
        return f"Decision must be one of {DECISIONS}."
    if case["status"] != "waiting_for_human":
        return f"{case_id} is not waiting for a decision (its status is '{case['status']}')."
    if decision == "need_more_info" and not note.strip():
        return "For need_more_info, the note must be the question to ask the customer."
    if decision == "reject" and not note.strip():
        return "Please give a short reason for the rejection (it goes in the audit log)."
    if reported_to_fraud and decision != "reject":
        return "reported_to_fraud can only be used with reject."

    inbox.save_decision(case_id, who, decision, note.strip(), reported_to_fraud)
    inbox.mark_case_done(case_id)
    audit_note = note.strip() + (" [receiving account reported to fraud team]" if reported_to_fraud else "")
    audit(case_id, who, decision, audit_note.strip())
    return None


def get_human_decision(case_id):
    """Return the human's decision for this case if there is a new one, else None."""
    return inbox.take_decision(case_id)
