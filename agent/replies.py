"""
The fixed wording for every message the agent sends to a customer.

Each reply starts here as a "draft". In offline mode the draft is sent as it is.
With the LLM switched on, Claude rewrites the draft to sound more natural, but it
is told to keep every fact (amounts, dates, case IDs) exactly as written here.

To change what the agent says, edit the text below. Words in {curly brackets}
are filled in automatically.
"""

from datetime import datetime

from agent import settings

TEMPLATES = {
    # The agent needs the transfer details from the customer.
    "ask_for_details": (
        "Hello {name}, I'm sorry your transfer hasn't arrived. I'll look into it right away. "
        "Could you send me the transaction ID (it starts with TXN-, for example TXN-1234) "
        "and the amount you sent?"
    ),
    "ask_again": (
        "Thank you, {name}. I still couldn't find the transfer. Could you check your app's "
        "transaction history and send me the exact transaction ID (it starts with TXN-)?"
    ),

    # The agent resolves the case itself.
    "pending_will_complete": (
        "Thank you, {name}. I've checked transfer {transaction_id} for ${amount}. "
        "It is still being processed by {receiver_bank} and will complete automatically "
        "by {expected_completion}. You don't need to do anything. Your case number is {case_id}."
    ),
    "auto_refund": (
        "Thank you, {name}. I've checked transfer {transaction_id} for ${amount}: the receiving bank "
        "rejected it, so the money never reached {receiver_name}. I've returned ${amount} to your wallet; "
        "it will show within 24 hours. Your case number is {case_id}."
    ),
    "already_reversed": (
        "Thank you, {name}. I've checked transfer {transaction_id} for ${amount}. The receiving bank "
        "rejected it, and the full ${amount} was already returned to your wallet on {reversed_at}. "
        "Please look for that credit in your wallet history. If you can't see it, just reply here "
        "and we'll check again. Your case number is {case_id}."
    ),
    "completed_ok": (
        "Thank you, {name}. I've checked transfer {transaction_id} for ${amount}. Our records show it was "
        "completed and credited to {receiver_name} at {receiver_bank} on {date}. Please ask them to check "
        "their account again. If they still can't see it, just reply here. Your case number is {case_id}."
    ),
    "case_closed": (
        "Hello {name}, case {case_id} is already closed. If you have a new problem, please start a new chat "
        "so we can look into it properly."
    ),
    "still_with_team": (
        "Thank you, {name}. I've added your message to case {case_id}. It is still with our team, "
        "and we'll update you by {update_by}."
    ),

    # Holding messages, sent when a person takes over the case.
    "holding_handover": (
        "Thank you, {name}. Your case {case_id} is now with a member of our team, who will "
        "review it personally. We'll update you by {update_by}."
    ),
    "holding_escalated": (
        "{name}, your case {case_id} has been passed to a senior member of our team so it gets "
        "a decision quickly. We'll update you by {update_by}. We're sorry for the wait."
    ),

    # Outcomes after a person has decided.
    "approved_refund": (
        "Good news, {name}. We've approved a refund of ${amount} for transfer {transaction_id}. "
        "It will be back in your wallet within {refund_days} working days. "
        "Case {case_id} is now closed. Thank you for your patience."
    ),
    "rejected_scam": (
        "{name}, thank you for telling us what happened, and I'm sorry you've been through this. "
        "We've carefully reviewed case {case_id}. Because the payment of ${amount} was approved "
        "with your one-time code, we're unable to refund it.\n\n"
        "To stay safe:\n"
        "- We will never call you and ask for your OTP, PIN or password.\n"
        "- Never share a code sent to your phone, even with someone who says they are from us.\n"
        "- Prize, lottery or 'urgent fee' calls are almost always scams.\n"
        "{fraud_report_line}If you notice anything else unusual, contact us right away."
    ),
    "rejected_general": (
        "{name}, we've carefully reviewed case {case_id} and we're unable to refund "
        "transfer {transaction_id}. This decision was made after a careful review of our records. "
        "If you have new information, just reply here."
    ),
    "need_more_info": (
        "{name}, to finish reviewing case {case_id}, our team needs one more detail: {question}"
    ),
    "info_received": (
        "Thank you, {name}. I've added that to case {case_id} and passed it back to our team. "
        "We'll update you by {update_by}."
    ),
}


# Added to the scam reply ONLY when the person who decided says the account was reported.
# Without that, we never promise it.
FRAUD_REPORT_LINE = "We've reported the receiving account to our fraud team. "


def nice_date(iso_text, seconds=False):
    """Turn '2026-12-23T09:12:00+00:00' into '23 Dec 2026, 09:12 UTC'.
    With fast demo timers (seconds apart), the seconds are shown too: '09:12:05 UTC'."""
    time_format = "%H:%M:%S" if seconds or settings.FAST_TIMERS else "%H:%M"
    return datetime.fromisoformat(iso_text).strftime(f"%d %b %Y, {time_format} UTC")


def draft(situation, **details):
    """
    Return the fixed text for a situation, with the details filled in.
    Example: draft("ask_for_details", name="Emily")
    """
    if situation not in TEMPLATES:
        raise ValueError(f"No reply template called '{situation}'. Known: {sorted(TEMPLATES)}")
    return TEMPLATES[situation].format(**details)
