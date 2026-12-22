"""Tests for agent/rules.py: the five handover rules from rules.yaml."""

from datetime import datetime, timedelta, timezone

import pytest

from agent import cases, lookup, rules

# A fixed "now" so the tests give the same answer on any day.
NOW = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)


def make_case(customer_id, message, amount_claimed=None, transaction_id=None):
    """Build a case the way the agent will: customer message + facts."""
    customer = lookup.find_customer(customer_id)
    case = cases.new_case(customer)
    cases.add_message(case, "customer", message)
    case["facts"]["amount_claimed"] = amount_claimed
    case["transaction_id"] = transaction_id
    return case, customer


def check(customer_id, message, transaction_id, amount_claimed=None):
    """Return the numbers of the rules that trigger, e.g. [1, 2]."""
    case, customer = make_case(customer_id, message, amount_claimed, transaction_id)
    transaction = lookup.find_transaction(transaction_id) if transaction_id else None
    triggered = rules.check_rules(case, customer, transaction, now=NOW)
    return [r["number"] for r in triggered]


# ---------------- The 5 demo cases ----------------

def test_demo_1_simple_pending_needs_no_human():
    assert check("CUST-001", "I sent $40 to my brother yesterday. It left my account but he didn't get it.",
                 "TXN-1001", 40) == []


def test_demo_2_large_amount():
    assert check("CUST-002", "My $500 payment to Harbor Supply Co. failed but the money was taken.",
                 "TXN-1002", 500) == [1]


def test_demo_3_scam_signal():
    assert check("CUST-003", "Someone called saying I won a prize. I shared the OTP and $80 is gone.",
                 "TXN-1003", 80) == [2]


def test_demo_4_facts_dont_match():
    # The customer remembers $57; the record says $75.
    assert check("CUST-004", "I sent $57 to my sister and she never got it.", "TXN-1004", 57) == [4]


def test_demo_5_large_amount_for_no_answer_case():
    assert check("CUST-005", "My $300 rent payment failed but the money is gone.", "TXN-1005", 300) == [1]


# ---------------- Each rule on its own ----------------

def test_rule_1_limit_itself_is_fine():
    case, customer = make_case("CUST-001", "help")
    txn = dict(lookup.find_transaction("TXN-1001"), amount=100.00)
    assert rules.check_rules(case, customer, txn, now=NOW) == []


def test_rule_1_reason_text():
    case, customer = make_case("CUST-002", "help")
    result = rules.check_rules(case, customer, lookup.find_transaction("TXN-1002"), now=NOW)
    assert result[0]["reason"] == "Amount $500.00 is above the $100.00 limit."


def test_rule_2_flagged_receiver_alone_triggers():
    assert check("CUST-003", "My money went missing.", "TXN-1003") == [2]


def test_rule_2_phrase_alone_triggers():
    assert check("CUST-001", "I gave my PIN to a caller", "TXN-1001") == [2]


def test_rule_2_matches_whole_words_only():
    # "shopping" contains "pin" but must not count.
    assert check("CUST-001", "I was shopping when I sent it", "TXN-1001") == []


def test_rule_2_llm_fact_triggers():
    case, customer = make_case("CUST-001", "a man on the phone told me to move my savings")
    case["facts"]["fraud_signal"] = True
    result = rules.check_rules(case, customer, lookup.find_transaction("TXN-1001"), now=NOW)
    assert [r["number"] for r in result] == [2]


def test_rule_3_regulator_mention():
    assert check("CUST-001", "If this isn't fixed I will go to the central bank.", "TXN-1001") == [3]


def test_rule_3_repeat_complainant():
    result = check("CUST-006", "My transfer failed again.", "TXN-1006", 60)
    assert result == [3]


def test_rule_3_old_complaint_is_not_repeat():
    case, customer = make_case("CUST-006", "My transfer failed.", 60, "TXN-1006")
    much_later = NOW + timedelta(days=200)
    case["sla_deadline"] = cases.to_text(much_later + timedelta(days=3))
    result = rules.check_rules(case, customer, lookup.find_transaction("TXN-1006"), now=much_later)
    assert result == []


def test_rule_4_not_found_yet_keeps_asking():
    case, customer = make_case("CUST-001", "my money is gone")
    case["times_asked_for_info"] = 1
    assert rules.check_rules(case, customer, None, now=NOW) == []


def test_rule_4_not_found_after_asking_twice():
    case, customer = make_case("CUST-001", "my money is gone")
    case["times_asked_for_info"] = 2
    assert [r["number"] for r in rules.check_rules(case, customer, None, now=NOW)] == [4]


def test_rule_4_transaction_of_another_customer():
    assert check("CUST-001", "Here is my transfer", "TXN-1003") == [2, 4]


def test_rule_5_deadline_close():
    case, customer = make_case("CUST-001", "still waiting", 40, "TXN-1001")
    case["sla_deadline"] = cases.to_text(NOW + timedelta(hours=10))
    result = rules.check_rules(case, customer, lookup.find_transaction("TXN-1001"), now=NOW)
    assert [r["number"] for r in result] == [5]
    assert "10.0 hours left" in result[0]["reason"]


# ---------------- The config file ----------------

def test_disabled_rule_is_skipped():
    config = rules.load_rules()
    config["amount_over_limit"]["enabled"] = False
    case, customer = make_case("CUST-002", "help", 500, "TXN-1002")
    assert rules.check_rules(case, customer, lookup.find_transaction("TXN-1002"), config, NOW) == []


def test_changing_the_limit_changes_the_result():
    config = rules.load_rules()
    config["amount_over_limit"]["limit_usd"] = 1000
    case, customer = make_case("CUST-002", "help", 500, "TXN-1002")
    assert rules.check_rules(case, customer, lookup.find_transaction("TXN-1002"), config, NOW) == []


def test_missing_section_gives_clear_error(tmp_path):
    bad = tmp_path / "rules.yaml"
    bad.write_text("case_settings:\n  sla_hours: 72\n")
    with pytest.raises(ValueError, match="missing these sections"):
        rules.load_rules(bad)
