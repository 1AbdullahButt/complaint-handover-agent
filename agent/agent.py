"""
The agent's main flow. Two functions are used from outside:

    start_case(customer_id, first_message)  -> (case, reply)
    customer_says(case_id, message)         -> reply

Each customer message goes through the same steps:

    1. Save the message and pull the facts out of it (llm.extract_facts).
    2. Find the transfer: by the ID the customer gave, or by matching the amount.
       If it can't be found, ask the customer (up to the limit in rules.yaml).
    3. Check the evidence (the record, the watchlist, the customer's history).
    4. Check the handover rules (rules.check_rules).
    5. No rule triggered: the agent resolves the case itself.
       A rule triggered: the case is handed to a human (with a case file),
       and the customer gets a holding message.

After a handover:
    - A customer message re-checks the rules; a NEW reason alerts the owner.
    - check_for_decisions() picks up the human's decision and continues the case.
    - "Need more info": the customer's answer is added and the case goes back to the same human.
"""

from agent import case_file, cases, handover, llm, lookup, rules
from agent.logs import audit, log_step
from agent.replies import FRAUD_REPORT_LINE, draft, nice_date
from agent.lock import one_at_a_time


# ------------------------------------------------------------------
# Entry points
# ------------------------------------------------------------------

def start_case(customer_id, first_message, fast_timers=False):
    with one_at_a_time():  # see agent/lock.py
        return _start_case(customer_id, first_message, fast_timers)


def _start_case(customer_id, first_message, fast_timers=False):
    """Open a new case for a customer and handle their first message.
    fast_timers=True: this case's reminder and escalation count in seconds (for demos)."""
    customer = lookup.find_customer(customer_id)
    if customer is None:
        raise ValueError(f"No customer with ID {customer_id}")
    config = rules.load_rules()
    case = cases.new_case(customer, sla_hours=config["case_settings"]["sla_hours"])
    if fast_timers:
        case["fast_timers"] = True
        cases.save_case(case)
    reply = customer_says(case["case_id"], first_message)
    return cases.load_case(case["case_id"]), reply


def customer_says(case_id, message):
    with one_at_a_time():  # see agent/lock.py
        return _customer_says(case_id, message)


def _customer_says(case_id, message):
    """Handle one message from the customer and return the agent's reply."""
    case = cases.load_case(case_id)
    customer = lookup.find_customer(case["customer_id"])
    cases.add_message(case, "customer", message)
    log_step(case_id, f"Customer wrote: {message!r}")

    if case["status"] == "closed":
        return send_to_customer(case, draft("case_closed", name=_first_name(case), case_id=case_id))

    # Step 1: facts
    new_facts = llm.extract_facts(message, case_id)
    if new_facts:
        case["facts"].update(new_facts)
        cases.save_case(case)
        log_step(case_id, f"Facts found: {new_facts}")

    if case["status"] == "waiting_for_human":
        return _recheck_while_with_human(case, customer)
    if case["status"] == "waiting_for_customer":
        return _hand_back(case, customer, message)
    return _work_the_case(case, customer)


# ------------------------------------------------------------------
# The steps
# ------------------------------------------------------------------

def _work_the_case(case, customer):
    config = rules.load_rules()

    # Step 2: find the transfer
    transaction = _find_transaction(case, customer)
    if transaction is None:
        times_asked = case.get("times_asked_for_info", 0)
        if times_asked < config["low_confidence"]["max_times_to_ask"]:
            return _ask_for_details(case, times_asked)
        log_step(case["case_id"], f"Transfer still not identified after asking {times_asked} times.")

    # Step 3: evidence
    case["evidence"] = _check_evidence(case, customer, transaction)
    cases.save_case(case)

    # Step 4: rules
    triggered = rules.check_rules(case, customer, transaction, config)
    case["triggered_rules"] = triggered
    cases.save_case(case)
    if triggered:
        log_step(case["case_id"], "Handover rules triggered: " + "; ".join(
            f"rule {r['number']} ({r['title']})" for r in triggered))
        return _hand_over(case, transaction, triggered)

    # Step 5: resolve alone
    log_step(case["case_id"], "No handover rule triggered. The agent can resolve this itself.")
    return _resolve_alone(case, transaction)


def _find_transaction(case, customer):
    """Find the transfer by its ID, or by a unique amount match. Returns None if not found."""
    facts = case["facts"]
    case_id = case["case_id"]

    if facts.get("transaction_id"):
        transaction = lookup.find_transaction(facts["transaction_id"])
        if transaction:
            log_step(case_id, f"Looked up {transaction['transaction_id']}: {transaction['status']}, "
                              f"${transaction['amount']:.2f} to {transaction['receiver_name']}.")
        else:
            log_step(case_id, f"No transfer found with ID {facts['transaction_id']}.")
            # Forget the wrong ID, so the next message can give the right one.
            facts.pop("transaction_id")
    else:
        transaction = None

    # No ID given (or a wrong one): try the amount the customer mentioned.
    if transaction is None and facts.get("amount_claimed"):
        matches = [t for t in lookup.transactions_for_customer(customer["customer_id"])
                   if abs(t["amount"] - facts["amount_claimed"]) < 0.005]
        if len(matches) == 1:
            transaction = matches[0]
            log_step(case_id, f"Matched {transaction['transaction_id']} by amount "
                              f"(${transaction['amount']:.2f}, {transaction['status']}).")
        elif len(matches) > 1:
            log_step(case_id, f"{len(matches)} transfers match ${facts['amount_claimed']:.2f}; need the ID.")

    case["transaction_id"] = transaction["transaction_id"] if transaction else None
    cases.save_case(case)
    return transaction


def _ask_for_details(case, times_asked):
    """Ask the customer for the transaction ID. The first ask and the second ask use different wording."""
    situation = "ask_for_details" if times_asked == 0 else "ask_again"
    case["times_asked_for_info"] = times_asked + 1
    cases.save_case(case)
    if case["status"] != "collecting_info":
        cases.set_status(case, "collecting_info", "transfer not identified yet")
    log_step(case["case_id"], f"Asking the customer for details (ask #{times_asked + 1}).")
    return send_to_customer(case, draft(situation, name=_first_name(case)))


def _check_evidence(case, customer, transaction):
    """
    The checks the agent made and what each showed. This list goes into the
    case file, so the human can see what was already checked.
    """
    evidence = []
    if transaction is None:
        evidence.append({"check": "Transaction record", "result": "Not found: the customer did not give a "
                                                                  "transaction ID we could match."})
    else:
        t = transaction
        evidence.append({"check": "Transaction record", "result":
                         f"{t['transaction_id']}: {t['status']}, ${t['amount']:.2f}, "
                         f"taken from sender: {'yes' if t['debited_from_sender'] else 'no'}, "
                         f"received by {t['receiver_name']}: {'yes' if t['credited_to_receiver'] else 'no'}. "
                         f"System note: {t['system_note']}"})
        evidence.append({"check": "Receiver watchlist", "result":
                         f"{t['receiver_account']} is FLAGGED." if t["receiver_flagged"]
                         else f"{t['receiver_account']} is not flagged."})
        claimed = case["facts"].get("amount_claimed")
        if claimed is None:
            amount_result = "The customer did not state an amount."
        elif abs(claimed - t["amount"]) < 0.005:
            amount_result = f"Customer's amount (${claimed:.2f}) matches the record."
        else:
            amount_result = f"MISMATCH: customer says ${claimed:.2f}, record shows ${t['amount']:.2f}."
        evidence.append({"check": "Amount", "result": amount_result})
        evidence.append({"check": "Reversal", "result":
                         f"ALREADY REVERSED: money returned to the sender on {nice_date(t['reversed_at'])}."
                         if t["reversed"] else "Not reversed: the money has not been returned."})
        evidence.append({"check": "Owner of the transfer", "result":
                         "Sent from this customer's wallet." if t["customer_id"] == customer["customer_id"]
                         else f"MISMATCH: sent from another customer's wallet ({t['sender_account']})."})

    previous = customer.get("previous_complaints", [])
    evidence.append({"check": "Complaint history", "result":
                     f"{len(previous)} earlier complaint(s): " + ", ".join(
                         f"{p['date']} {p['topic']} ({p['outcome']})" for p in previous)
                     if previous else "No earlier complaints."})
    return evidence


def _resolve_alone(case, transaction):
    """Close the case without a human. Only reached when no handover rule triggered."""
    t = transaction
    details = {"name": _first_name(case), "case_id": case["case_id"], "transaction_id": t["transaction_id"],
               "amount": f"{t['amount']:.2f}", "receiver_name": t["receiver_name"],
               "receiver_bank": t["receiver_bank"]}

    if t["status"] == "pending":
        details["expected_completion"] = nice_date(t["expected_completion"])
        text = draft("pending_will_complete", **details)
        outcome = f"Transfer is pending and completes automatically by {details['expected_completion']}."
    elif t["status"] == "failed" and t["debited_from_sender"] and not t["credited_to_receiver"]:
        if _refund(case, t, "agent"):
            text = draft("auto_refund", **details)
            outcome = f"Mock refund of ${t['amount']:.2f} returned to the customer's wallet (under the limit)."
        else:
            details["reversed_at"] = nice_date(t["reversed_at"])
            text = draft("already_reversed", **details)
            outcome = f"No refund: the money was already returned on {details['reversed_at']}."
    else:
        details["date"] = nice_date(t["date"])
        text = draft("completed_ok", **details)
        outcome = "Records show the transfer completed and was credited to the receiver."

    case["outcome"] = outcome
    cases.save_case(case)
    # The agent's own decision is audited too, so every outcome can be traced.
    audit(case["case_id"], "agent", "resolved_by_agent", f"{outcome} No handover rule triggered.")
    reply = send_to_customer(case, text)
    cases.set_status(case, "resolved", outcome)
    cases.set_status(case, "closed", "customer informed")
    return reply


def _hand_over(case, transaction, triggered):
    """Give the case to the first owner, with a case file, and send the customer a holding message."""
    config = rules.load_rules()
    case["handover_reasons"] = _merge_reasons(case.get("handover_reasons", []), triggered)
    case["escalation_owner"] = config["people"]["escalation_owner"]
    cases.set_owner(case, config["people"]["first_owner"],
                    "handover: " + "; ".join(r["title"] for r in triggered))
    start_timers(case, config)
    cases.set_status(case, "waiting_for_human", "handover rules triggered")

    send_case_file(case, transaction, "handover")
    text = draft("holding_handover", name=_first_name(case), case_id=case["case_id"],
                 update_by=nice_date(case["sla_deadline"]))
    log_step(case["case_id"], "Holding message sent to the customer (case is with a human).")
    return send_to_customer(case, text)


def send_case_file(case, transaction, kind):
    """Build the case file, save it on the case, and send it to the owner."""
    built = case_file.build_case_file(case, transaction)
    case["case_file"] = built
    cases.save_case(case)
    handover.send_to_human(case, case_file.render_text(built), kind)


def start_timers(case, config):
    """Set when the owner will be reminded and when the case escalates if nobody decides."""
    handed_over = cases.now()
    remind_at = handed_over + rules.timer(config, "remind_after_hours", fast=case.get("fast_timers"))
    case["handed_over_at"] = cases.to_text(handed_over)
    case["remind_at"] = cases.to_text(remind_at)
    case["reminded"] = False
    if case.get("escalated"):
        # Already escalated once: the new owner gets a reminder, but there is no one higher to escalate to.
        case["escalate_at"] = None
    else:
        case["escalate_at"] = cases.to_text(remind_at + rules.timer(config, "escalate_after_hours", fast=case.get("fast_timers")))
    cases.save_case(case)
    log_step(case["case_id"], f"Timers set: remind {case['owner']} at {nice_date(case['remind_at'], seconds=case.get("fast_timers"))}"
                              + (f", escalate at {nice_date(case['escalate_at'], seconds=case.get("fast_timers"))}." if case["escalate_at"] else "."))


def _merge_reasons(old, new):
    """Combine two lists of triggered rules. A newer reason for the same rule replaces the older one."""
    by_name = {r["name"]: r for r in old}
    for r in new:
        by_name[r["name"]] = r
    return sorted(by_name.values(), key=lambda r: r["number"])


def _new_reasons(old, now_triggered):
    """
    The rules that are NEW since the handover: a rule that wasn't triggered before, or the same
    rule with a different reason (e.g. rule 3 was "repeat complaint", now also "regulator").
    Rule 5's reason changes every hour (the hours left), so for rule 5 only a first trigger counts.
    """
    old_by_name = {r["name"]: r["reason"] for r in old}
    new = []
    for r in now_triggered:
        if r["name"] not in old_by_name:
            new.append(r)
        elif r["name"] != "deadline_close" and r["reason"] != old_by_name[r["name"]]:
            new.append(r)
    return new


def _current_transaction(case):
    return lookup.find_transaction(case["transaction_id"]) if case.get("transaction_id") else None


# ------------------------------------------------------------------
# While the case is with a human
# ------------------------------------------------------------------

def _recheck_while_with_human(case, customer):
    """The customer wrote while a human has the case. Re-check the rules; alert the owner if something is new."""
    transaction = _current_transaction(case)
    triggered = rules.check_rules(case, customer, transaction)
    new = _new_reasons(case.get("handover_reasons", []), triggered)
    if new:
        case["handover_reasons"] = _merge_reasons(case["handover_reasons"], new)
        case["triggered_rules"] = triggered
        case["case_file"] = case_file.build_case_file(case, transaction)
        cases.save_case(case)
        reasons_text = "\n".join(f"  - Rule {r['number']} ({r['title']}): {r['reason']}" for r in new)
        latest = case["messages"][-1]["text"]
        handover.alert_owner(case, "New handover reason",
                             f"The customer wrote: \"{latest}\"\n\nNew reason(s):\n{reasons_text}\n\n"
                             f"The case file has been updated. Your decision is still needed.")
        audit(case["case_id"], "agent", "new_rule_triggered", "; ".join(r["reason"] for r in new))
    else:
        log_step(case["case_id"], "Re-checked the rules on the new message: nothing new for the owner.")
    return send_to_customer(case, draft("still_with_team", name=_first_name(case), case_id=case["case_id"],
                              update_by=nice_date(case["sla_deadline"])))


def _hand_back(case, customer, message):
    """The customer answered the human's question. Add it to the case and give it back to the same human."""
    case.setdefault("customer_answers", []).append(
        {"question": case.get("question_for_customer", ""), "answer": message, "time": cases.to_text(cases.now())})
    cases.save_case(case)

    transaction = _find_transaction(case, customer)
    case["evidence"] = _check_evidence(case, customer, transaction)
    case["triggered_rules"] = rules.check_rules(case, customer, transaction)
    case["handover_reasons"] = _merge_reasons(case["handover_reasons"], case["triggered_rules"])
    cases.save_case(case)

    start_timers(case, rules.load_rules())
    cases.set_status(case, "waiting_for_human", "customer answered; handed back to the same owner")
    send_case_file(case, transaction, "handed_back")
    return send_to_customer(case, draft("info_received", name=_first_name(case), case_id=case["case_id"],
                              update_by=nice_date(case["sla_deadline"])))


# ------------------------------------------------------------------
# After the human decides
# ------------------------------------------------------------------

def check_for_decisions():
    with one_at_a_time():  # see agent/lock.py
        return _check_for_decisions()


def _check_for_decisions():
    """
    Look for new human decisions on every case that is waiting for one, and continue those cases.
    Returns a list of (case_id, decision, reply to customer). Run it often (the worker does, from step 6).
    """
    done = []
    for case in cases.list_cases():
        if case["status"] != "waiting_for_human":
            continue
        decision = handover.get_human_decision(case["case_id"])
        if decision:
            done.append((case["case_id"], decision["decision"], continue_after_decision(case["case_id"], decision)))
    return done


def continue_after_decision(case_id, decision):
    """Carry out a human's decision. Returns the message sent to the customer (or None)."""
    case = cases.load_case(case_id)
    transaction = _current_transaction(case)
    who, choice, note = decision["who"], decision["decision"], decision["note"]
    log_step(case_id, f"Picked up decision from {who}: {choice}" + (f" ({note})" if note else ""))
    name = _first_name(case)

    if choice == "need_more_info":
        case["question_for_customer"] = note
        cases.save_case(case)
        cases.set_status(case, "waiting_for_customer", f"{who} asked for more information")
        return send_to_customer(case, draft("need_more_info", name=name, case_id=case_id, question=note))

    if choice == "approve":
        if transaction is None:
            handover.alert_owner(case, "Refund not possible",
                                 "You approved a refund, but no transfer was identified, so there is nothing "
                                 "to refund. Please choose reject or need_more_info.")
            audit(case_id, "agent", "refund_not_possible", "approved, but no transfer identified")
            return None
        details = {"name": name, "case_id": case_id, "transaction_id": transaction["transaction_id"],
                   "amount": f"{transaction['amount']:.2f}"}
        if _refund(case, transaction, who):
            config = rules.load_rules()
            text = draft("approved_refund", refund_days=config["case_settings"]["refund_working_days"], **details)
            outcome = f"Refund of ${transaction['amount']:.2f} approved by {who}."
        else:
            # The double-refund guard stopped it. Tell the human, and tell the customer the truth.
            details["reversed_at"] = nice_date(transaction["reversed_at"])
            handover.alert_owner(case, "Refund NOT made",
                                 f"You approved a refund, but {transaction['transaction_id']} was already reversed "
                                 f"on {details['reversed_at']}. No second refund was made. The customer has "
                                 f"been told the money was already returned.", kind="info")
            text = draft("already_reversed", receiver_bank=transaction["receiver_bank"], **details)
            outcome = f"No refund: approved by {who}, but the money was already returned on {details['reversed_at']}."
    else:  # reject
        is_scam = "fraud_signal" in {r["name"] for r in case.get("handover_reasons", [])}
        amount = f"{transaction['amount']:.2f}" if transaction else "0.00"
        reported = decision.get("reported_to_fraud", False)
        text = draft("rejected_scam" if is_scam else "rejected_general", name=name, case_id=case_id,
                     amount=amount, transaction_id=case.get("transaction_id") or "",
                     fraud_report_line=FRAUD_REPORT_LINE if reported else "")
        outcome = (f"No refund: rejected by {who}." + (" Scam-safety advice given." if is_scam else "")
                   + (" Receiving account reported to fraud team." if reported else ""))

    case["outcome"] = outcome
    cases.save_case(case)
    reply = send_to_customer(case, text)
    cases.set_status(case, "resolved", outcome)
    cases.set_status(case, "closed", "customer informed")
    return reply


def _refund(case, transaction, approved_by):
    """
    Make a (mock) refund, but NEVER twice: if the money was already reversed, refuse.
    Returns True if the refund was made, False if it was blocked.
    """
    if transaction["reversed"]:
        log_step(case["case_id"], f"Refund BLOCKED: {transaction['transaction_id']} was already reversed "
                                  f"on {nice_date(transaction['reversed_at'])}.")
        audit(case["case_id"], "agent", "refund_blocked_already_reversed",
              f"{transaction['transaction_id']} reversed on {nice_date(transaction['reversed_at'])}")
        return False
    if case.get("refund"):
        log_step(case["case_id"], "Refund BLOCKED: this case already has a refund.")
        audit(case["case_id"], "agent", "refund_blocked_already_refunded", "case already has a refund")
        return False
    case["refund"] = {"amount": transaction["amount"], "approved_by": approved_by,
                      "time": cases.to_text(cases.now())}
    cases.save_case(case)
    log_step(case["case_id"], f"Mock refund of ${transaction['amount']:.2f} made (approved by {approved_by}).")
    return True


# ------------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------------

def _first_name(case):
    return case["customer_name"].split()[0]


def send_to_customer(case, text):
    """Polish the reply (when the LLM is on), save it to the case, and return it."""
    text = llm.polish_reply(text, case["case_id"])
    cases.add_message(case, "agent", text)
    log_step(case["case_id"], "Agent replied to the customer.")
    return text
