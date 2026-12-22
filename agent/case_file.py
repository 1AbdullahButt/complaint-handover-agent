"""
Builds the CASE FILE: everything a person needs to decide, without re-reading the chat.

build_case_file()  returns it as a dictionary (saved on the case, used by the web page).
render_text()      turns it into plain text (for the CLI inbox, or a chat message).

The recommendation is made by plain Python (recommend()), not the LLM, so it is
always explainable. Only the summary paragraph is written by the LLM.
"""

from agent import llm
from agent.replies import nice_date


def recommend(case, transaction):
    """
    The agent's suggested decision, with its reason and its confidence.
    Returns a dict: action (approve / reject / need_more_info), text, why, confidence, confidence_why.
    """
    t = transaction
    reasons = {r["name"] for r in case.get("handover_reasons", [])}
    current = {r["name"]: r for r in case.get("triggered_rules", [])}

    if t is None:
        return {"action": "need_more_info", "confidence": "low",
                "text": "Ask the customer for the transaction ID, or a screenshot of the transfer in their app.",
                "why": "We could not identify the transfer, so we can't check what happened.",
                "confidence_why": "No transaction record to check."}

    if t["reversed"]:
        return {"action": "reject", "confidence": "high",
                "text": "Reject the refund: tell the customer the money was already returned.",
                "why": f"The money was already returned to the customer's wallet on {nice_date(t['reversed_at'])}. "
                       f"A refund now would pay them twice.",
                "confidence_why": "The reversal is in our records."}

    if "fraud_signal" in reasons:
        flagged = t["receiver_flagged"]
        mentioned = "Customer mentioned" in " ".join(r["reason"] for r in case["handover_reasons"])
        return {"action": "reject", "confidence": "high" if (flagged and mentioned) else "medium",
                "text": "Reject the refund, give the customer scam-safety advice, and report the receiving "
                        "account to the fraud team.",
                "why": "The customer approved the payment themselves (one-time code shared), and the transfer "
                       f"was {'credited' if t['credited_to_receiver'] else 'sent'} to "
                       f"{'a flagged' if flagged else 'the receiving'} account.",
                "confidence_why": "Both the customer's own words and the watchlist point to a scam."
                                  if flagged and mentioned else "Only one scam signal; please check carefully."}

    if "low_confidence" in current:
        claimed = case["facts"].get("amount_claimed")
        if claimed is not None and abs(claimed - t["amount"]) > 0.005:
            text = (f"Ask the customer to check their app and confirm the exact amount they sent "
                    f"(they said ${claimed:.2f}; our record shows ${t['amount']:.2f}).")
        else:
            text = "Ask the customer to confirm the transfer details before deciding."
        return {"action": "need_more_info", "confidence": "low", "text": text,
                "why": current["low_confidence"]["reason"],
                "confidence_why": "The customer's facts don't match our record."}

    if t["status"] == "failed" and t["debited_from_sender"] and not t["credited_to_receiver"]:
        return {"action": "approve", "confidence": "high",
                "text": f"Approve a refund of ${t['amount']:.2f} to the customer's wallet.",
                "why": f"The money left the wallet, the receiver never got it, and it has not been returned. "
                       f"Bank note: {t['system_note']}",
                "confidence_why": "The record, the amount and the sender all match the customer's story."}

    if t["status"] == "pending":
        return {"action": "reject", "confidence": "high",
                "text": "No refund needed: tell the customer the transfer will complete by itself.",
                "why": f"The transfer is pending and completes by {nice_date(t['expected_completion'])}.",
                "confidence_why": "The record shows the expected completion time."}

    return {"action": "reject", "confidence": "medium",
            "text": "No refund: the transfer reached the receiver.",
            "why": f"Our record shows it was credited to {t['receiver_name']}.",
            "confidence_why": "Based on our record only; the customer says otherwise."}


def build_case_file(case, transaction):
    """Collect everything for the human into one dictionary."""
    t = transaction
    amount = f"${t['amount']:.2f}" if t else "the amount"
    return {
        "case_id": case["case_id"],
        "customer": f"{case['customer_name']} ({case['customer_id']})",
        "opened": nice_date(case["opened_at"]),
        "sla_deadline": nice_date(case["sla_deadline"]),
        "owner": case["owner"],
        "remind_at": nice_date(case["remind_at"], seconds=case.get("fast_timers")) if case.get("remind_at") else None,
        "escalate_at": nice_date(case["escalate_at"], seconds=case.get("fast_timers")) if case.get("escalate_at") else None,
        "escalation_owner": case.get("escalation_owner"),
        "at_risk": case.get("at_risk", False),
        "escalated": case.get("escalated", False),
        "previous_owner": case.get("previous_owner"),
        "summary": llm.write_summary(case, t, case.get("handover_reasons", [])),
        "transaction": None if t is None else {
            "ID": t["transaction_id"],
            "Amount": f"${t['amount']:.2f} {t['currency']}",
            "Date": nice_date(t["date"]),
            "Status": t["status"],
            "Sender": f"{case['customer_name']} ({t['sender_account']})",
            "Receiver": f"{t['receiver_name']}, {t['receiver_bank']} ({t['receiver_account']})",
            "Taken from sender": "yes" if t["debited_from_sender"] else "no",
            "Received by receiver": "yes" if t["credited_to_receiver"] else "no",
            "Already reversed": f"yes, on {nice_date(t['reversed_at'])}" if t["reversed"] else "no",
        },
        "evidence": case.get("evidence", []),
        "reasons": case.get("handover_reasons", []),
        "still_true": [r["name"] for r in case.get("triggered_rules", [])],
        "recommendation": recommend(case, t),
        "customer_answers": case.get("customer_answers", []),
        "options": {
            "approve": f"Refund {amount} to the customer's wallet, tell them, and close the case.",
            "reject": "No refund. The customer gets a polite explanation (with scam-safety advice in a scam "
                      "case). Your note goes to the audit log, not to the customer. If you reported the "
                      "receiving account, tick 'reported to fraud' and the customer is told; otherwise not.",
            "need_more_info": "The agent asks the customer your note as a question, then hands the case "
                              "back to you.",
        },
    }


def render_text(cf):
    """The case file as plain text, laid out for a person to scan quickly."""
    title = f"CASE FILE {cf['case_id']}  -  your decision is needed"
    if cf.get("at_risk"):
        title += "  -  AT RISK"
    lines = [title, ""]
    if cf.get("escalated"):
        lines += [f"ESCALATED: {cf['previous_owner']} did not decide in time. This case is now yours.", ""]
    lines += [
        f"Customer:      {cf['customer']}",
        f"Opened:        {cf['opened']}",
        f"SLA deadline:  {cf['sla_deadline']}",
        f"Owner:         {cf['owner']}",
    ]
    if cf["remind_at"] and cf["escalate_at"]:
        lines.append(f"Reminder:      {cf['remind_at']} if no decision; "
                     f"escalated to {cf['escalation_owner']} at {cf['escalate_at']}")
    elif cf["remind_at"]:
        lines.append(f"Reminder:      {cf['remind_at']} if no decision (already escalated)")

    lines += ["", "SUMMARY", cf["summary"], "", "TRANSACTION"]
    if cf["transaction"]:
        lines += [f"  {key + ':':22}{value}" for key, value in cf["transaction"].items()]
    else:
        lines.append("  Not identified.")

    lines += ["", "EVIDENCE CHECKED"]
    lines += [f"  - {e['check']}: {e['result']}" for e in cf["evidence"]]

    lines += ["", "WHY A HUMAN IS NEEDED"]
    for r in cf["reasons"]:
        # A reason from earlier in the case that the latest check no longer finds is kept, but labelled.
        label = "" if r["name"] in cf.get("still_true", [r["name"]]) else "  [no longer true after the latest check]"
        lines.append(f"  - Rule {r['number']} ({r['title']}): {r['reason']}{label}")

    if cf["customer_answers"]:
        lines += ["", "YOUR QUESTION AND THE CUSTOMER'S ANSWER"]
        for qa in cf["customer_answers"]:
            lines += [f"  Q: {qa['question']}", f"  A: {qa['answer']}"]

    rec = cf["recommendation"]
    lines += ["", f"AGENT'S RECOMMENDATION: {rec['action'].upper()}  (confidence: {rec['confidence']})",
              f"  {rec['text']}", f"  Why: {rec['why']}", f"  Confidence: {rec['confidence_why']}",
              "", "YOUR OPTIONS"]
    lines += [f"  {name:15}{text}" for name, text in cf["options"].items()]
    return "\n".join(lines)
