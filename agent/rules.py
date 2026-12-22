"""
Checks the handover rules written in rules.yaml.

The main function is check_rules(). It returns a list of the rules that are
true for this case. An empty list means the agent may resolve the case itself.

Important: these decisions are made by plain Python, not by the LLM, so the
same facts always give the same answer and every decision can be explained.
"""

import re
from datetime import datetime, timedelta, timezone

import yaml

from agent import settings

RULES_FILE = settings.BASE_DIR / "rules.yaml"

# The sections rules.yaml must have. Used to give a clear error if one is missing.
REQUIRED_SECTIONS = ["case_settings", "amount_over_limit", "fraud_signal",
                     "legal_or_repeat", "low_confidence", "deadline_close", "people", "timers"]


def load_rules(path=None):
    """Read rules.yaml and return it as a dictionary."""
    path = path or RULES_FILE
    with open(path, encoding="utf-8") as f:
        rules = yaml.safe_load(f)
    missing = [name for name in REQUIRED_SECTIONS if name not in rules]
    if missing:
        raise ValueError(f"rules.yaml is missing these sections: {missing}")
    return rules


def timer(config, name, fast=False):
    """
    How long a timer from rules.yaml lasts, e.g. timer(config, "remind_after_hours").
    Normally hours; seconds when fast_demo_timers is on, FAST_TIMERS is set in .env,
    or fast=True (one case started with fast timers, e.g. demo case 5 in the web page).
    """
    value = config["timers"][name]
    if fast or config["timers"].get("fast_demo_timers") or settings.FAST_TIMERS:
        return timedelta(seconds=value)
    return timedelta(hours=value)


# ------------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------------

def customer_text(case):
    """Everything the customer has written in this case, joined into one string."""
    return " ".join(m["text"] for m in case["messages"] if m["sender"] == "customer")


def find_phrases(text, phrases):
    """
    Return the phrases that appear in the text as whole words.
    Example: "pin" matches "my PIN" but not "shopping".
    """
    found = []
    for phrase in phrases:
        pattern = r"\b" + re.escape(phrase.lower()) + r"\b"
        if re.search(pattern, text.lower()):
            found.append(phrase)
    return found


def _triggered(number, name, title, reason):
    """The shape of one triggered rule, as stored on the case and shown in the case file."""
    return {"number": number, "name": name, "title": title, "reason": reason}


# ------------------------------------------------------------------
# The five rules. Each returns a triggered-rule dict, or None.
# ------------------------------------------------------------------

def rule_1_amount(transaction, settings_1):
    limit = settings_1["limit_usd"]
    if transaction and transaction["amount"] > limit:
        return _triggered(1, "amount_over_limit", "Amount above limit",
                          f"Amount ${transaction['amount']:.2f} is above the ${limit:.2f} limit.")
    return None


def rule_2_fraud(case, transaction, settings_2):
    reasons = []
    if settings_2.get("hand_over_if_receiver_flagged") and transaction and transaction["receiver_flagged"]:
        reasons.append(f"Receiver account {transaction['receiver_account']} is flagged on the watchlist.")
    phrases = find_phrases(customer_text(case), settings_2["customer_phrases"])
    if phrases:
        reasons.append("Customer mentioned: " + ", ".join(f'"{p}"' for p in phrases) + ".")
    # The LLM (step 3) may also spot this when no listed phrase was used.
    if case["facts"].get("fraud_signal") and not phrases:
        reasons.append("Customer's message describes a possible scam.")
    if reasons:
        return _triggered(2, "fraud_signal", "Fraud or scam signal", " ".join(reasons))
    return None


def rule_3_legal_or_repeat(case, customer, settings_3, now):
    reasons = []
    phrases = find_phrases(customer_text(case), settings_3["customer_phrases"])
    if phrases:
        reasons.append("Customer mentioned: " + ", ".join(f'"{p}"' for p in phrases) + ".")
    if case["facts"].get("mentions_regulator_or_legal") and not phrases:
        reasons.append("Customer's message mentions a regulator or legal action.")

    oldest_allowed = (now - timedelta(days=settings_3["repeat_within_days"])).date()
    for old in customer.get("previous_complaints", []):
        old_date = datetime.fromisoformat(old["date"]).date()
        if old["topic"] == "failed_transfer" and old_date >= oldest_allowed:
            reasons.append(f"Repeat complainant: earlier failed-transfer complaint on {old['date']} "
                           f"({old['transaction_id']}, {old['outcome']}).")
    if reasons:
        return _triggered(3, "legal_or_repeat", "Regulator / legal / repeat complaint", " ".join(reasons))
    return None


def confidence_problems(case, customer, transaction, settings_4):
    """
    Return a list of reasons the agent can't trust the facts. Empty list = facts look fine.
    Also used by the case file to explain the agent's confidence.
    """
    problems = []
    facts = case["facts"]
    times_asked = case.get("times_asked_for_info", 0)

    if transaction is None:
        if times_asked >= settings_4["max_times_to_ask"]:
            problems.append(f"Transfer still not identified after asking the customer {times_asked} times.")
        return problems

    if transaction["customer_id"] != customer["customer_id"]:
        problems.append(f"{transaction['transaction_id']} belongs to a different customer.")

    claimed = facts.get("amount_claimed")
    if claimed is not None and abs(float(claimed) - transaction["amount"]) > 0.005:
        problems.append(f"Customer says the amount was ${float(claimed):.2f}, "
                        f"but our record shows ${transaction['amount']:.2f}.")
    return problems


def rule_4_low_confidence(case, customer, transaction, settings_4):
    problems = confidence_problems(case, customer, transaction, settings_4)
    if problems:
        return _triggered(4, "low_confidence", "Agent confidence is low", " ".join(problems))
    return None


def rule_5_deadline(case, settings_5, now):
    deadline = datetime.fromisoformat(case["sla_deadline"])
    hours_left = (deadline - now).total_seconds() / 3600
    if hours_left <= settings_5["hand_over_when_hours_left"]:
        if hours_left < 0:
            text = f"SLA deadline passed {abs(hours_left):.1f} hours ago."
        else:
            text = f"Only {hours_left:.1f} hours left before the SLA deadline."
        return _triggered(5, "deadline_close", "Deadline is close", text)
    return None


# ------------------------------------------------------------------
# The main function
# ------------------------------------------------------------------

def check_rules(case, customer, transaction, rules=None, now=None):
    """
    Check every enabled rule and return a list of the ones that are true.

    case        - the case dict (its messages and facts are used)
    customer    - the customer dict from mock data
    transaction - the transaction dict from mock data, or None if not found yet
    rules       - the loaded rules.yaml (read from disk if not given)
    now         - the current time (tests pass a fixed time; normally leave it out)
    """
    rules = rules or load_rules()
    now = now or datetime.now(timezone.utc)

    results = []
    if rules["amount_over_limit"]["enabled"]:
        results.append(rule_1_amount(transaction, rules["amount_over_limit"]))
    if rules["fraud_signal"]["enabled"]:
        results.append(rule_2_fraud(case, transaction, rules["fraud_signal"]))
    if rules["legal_or_repeat"]["enabled"]:
        results.append(rule_3_legal_or_repeat(case, customer, rules["legal_or_repeat"], now))
    if rules["low_confidence"]["enabled"]:
        results.append(rule_4_low_confidence(case, customer, transaction, rules["low_confidence"]))
    if rules["deadline_close"]["enabled"]:
        results.append(rule_5_deadline(case, rules["deadline_close"], now))

    # Keep only the rules that were triggered (drop the Nones).
    return [r for r in results if r is not None]
