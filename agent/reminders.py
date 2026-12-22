"""
Reminders and escalation, so a handed-over case never sits with no one.

check_timers() looks at every case waiting for a human decision:

1. REMINDER:   the reminder time has passed and there is still no decision
               -> remind the owner (once), with the case file.
2. ESCALATION: the escalation time has passed after the reminder
               -> mark the case AT RISK, give it to the escalation owner (Mark),
                  tell the first owner it moved, and send the customer a holding message.
3. DEADLINE:   the SLA deadline is close (see deadline_close in rules.yaml)
               -> mark the case AT RISK and alert the owner (once).

Everything is written to the step log and the audit log.
worker.py runs check_timers() every few seconds.
"""

from datetime import datetime, timezone

from agent import agent, case_file, cases, handover, inbox, lookup, rules
from agent.logs import audit, log_step
from agent.replies import draft, nice_date
from agent.lock import one_at_a_time


def check_timers(now=None):
    with one_at_a_time():  # see agent/lock.py
        return _check_timers(now)


def _check_timers(now=None):
    """Check every waiting case. Returns a list of (case_id, what happened). Tests can pass a fake `now`."""
    now = now or datetime.now(timezone.utc)
    config = rules.load_rules()
    happened = []
    for case in cases.list_cases():
        if case["status"] != "waiting_for_human":
            continue
        if _deadline_close(case, config, now):
            happened.append((case["case_id"], "deadline_alert"))
        if not case.get("reminded") and now >= cases.from_text(case["remind_at"]):
            _remind(case)
            happened.append((case["case_id"], "reminder"))
        elif case.get("reminded") and case.get("escalate_at") and now >= cases.from_text(case["escalate_at"]):
            _escalate(case, config)
            happened.append((case["case_id"], "escalation"))
    return happened


def _remind(case):
    case["reminded"] = True
    cases.save_case(case)
    when = f"It escalates to {case['escalation_owner']} at {nice_date(case['escalate_at'], seconds=case.get("fast_timers"))}." \
        if case.get("escalate_at") else "It has already been escalated once."
    handover.alert_owner(case, "REMINDER: decision still needed",
                         f"You received this case at {nice_date(case['handed_over_at'], seconds=case.get("fast_timers"))} and there is no decision "
                         f"yet. {when}\n\n" + case_file.render_text(case["case_file"]), kind="reminder")
    audit(case["case_id"], "agent", "reminder_sent", f"to {case['owner']}: no decision since handover")


def _escalate(case, config):
    first_owner = case["owner"]
    new_owner = config["people"]["escalation_owner"]

    case["at_risk"] = True
    case["escalated"] = True
    case["previous_owner"] = first_owner
    cases.save_case(case)
    audit(case["case_id"], "agent", "escalated",
          f"No decision from {first_owner} after the reminder. Case marked AT RISK.")

    # The first owner's open items are no longer theirs to act on.
    inbox.mark_case_done(case["case_id"])
    inbox.post(first_owner, case["case_id"], "info", f"Case moved to {new_owner}: {case['case_id']}",
               f"You didn't decide in time, so {case['case_id']} has been escalated to {new_owner}. "
               f"No action needed from you.")

    cases.set_owner(case, new_owner, f"escalated: no decision from {first_owner}")
    agent.start_timers(case, config)  # the new owner gets a reminder too (no second escalation)
    transaction = lookup.find_transaction(case["transaction_id"]) if case.get("transaction_id") else None
    agent.send_case_file(case, transaction, "escalation")

    text = draft("holding_escalated", name=case["customer_name"].split()[0], case_id=case["case_id"],
                 update_by=nice_date(case["sla_deadline"]))
    log_step(case["case_id"], "Holding message sent to the customer (case escalated).")
    agent.send_to_customer(case, text)


def _deadline_close(case, config, now):
    """Mark the case at risk and alert the owner once, when the SLA deadline gets close."""
    if case.get("deadline_alert_sent"):
        return False
    hours_left = (cases.from_text(case["sla_deadline"]) - now).total_seconds() / 3600
    if hours_left > config["deadline_close"]["hand_over_when_hours_left"]:
        return False
    case["at_risk"] = True
    case["deadline_alert_sent"] = True
    cases.save_case(case)
    text = (f"The SLA deadline passed {abs(hours_left):.1f} hours ago." if hours_left < 0
            else f"Only {hours_left:.1f} hours left before the SLA deadline ({nice_date(case['sla_deadline'])}).")
    handover.alert_owner(case, "DEADLINE CLOSE: case at risk", text + " Please decide as soon as possible.")
    audit(case["case_id"], "agent", "marked_at_risk", text)
    return True
