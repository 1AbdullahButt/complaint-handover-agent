"""Tests for agent/agent.py: the main flow, up to the point of handover."""

import pytest

from agent import agent, cases, logs


def test_demo_case_1_is_resolved_alone():
    case, reply = agent.start_case("CUST-001", "I sent $40 to my brother yesterday and he didn't get it.")
    assert case["status"] == "closed"
    assert case["owner"] == "agent"
    assert case["transaction_id"] == "TXN-1001"
    assert "23 Dec 2026, 09:12 UTC" in reply
    assert logs.read_audit(case["case_id"])[-1]["action"] == "resolved_by_agent"
    assert [m["sender"] for m in case["messages"]] == ["customer", "agent"]


def test_small_failed_transfer_is_refunded_by_agent():
    case, reply = agent.start_case("CUST-007", "My $30 transfer to Joy failed, TXN-1008")
    assert case["status"] == "closed"
    assert case["refund"]["amount"] == 30.0
    assert case["refund"]["approved_by"] == "agent"
    assert "returned $30.00 to your wallet" in reply


def test_completed_transfer_is_explained():
    case, reply = agent.start_case("CUST-001", "Ryan says he never got TXN-1007")
    assert case["status"] == "closed"
    assert "completed and credited to Ryan Johnson" in reply


def test_agent_asks_twice_then_hands_over():
    case, reply = agent.start_case("CUST-001", "my money is gone!")
    assert case["status"] == "collecting_info"
    assert "transaction ID" in reply

    reply = agent.customer_says(case["case_id"], "I don't know, I just sent it")
    assert "still couldn't find" in reply

    agent.customer_says(case["case_id"], "please just fix it")
    case = cases.load_case(case["case_id"])
    assert case["status"] == "waiting_for_human"
    assert [r["number"] for r in case["triggered_rules"]] == [4]


def test_wrong_transaction_id_is_forgotten_and_agent_asks():
    case, reply = agent.start_case("CUST-001", "It was TXN-0000")
    assert case["status"] == "collecting_info"
    assert "transaction_id" not in case["facts"]


def test_demo_case_4_asks_then_finds_mismatch():
    case, reply = agent.start_case("CUST-004", "I sent $57 to my sister and she never got it.")
    assert case["status"] == "collecting_info"
    agent.customer_says(case["case_id"], "Sorry, here it is: TXN-1004.")
    case = cases.load_case(case["case_id"])
    assert case["status"] == "waiting_for_human"
    amount_check = next(e for e in case["evidence"] if e["check"] == "Amount")
    assert amount_check["result"] == "MISMATCH: customer says $57.00, record shows $75.00."


@pytest.mark.parametrize("customer_id, message, expected_rule", [
    ("CUST-002", "My $500 payment failed, TXN-1002", 1),
    ("CUST-003", "I shared the OTP and $80 is gone, TXN-1003", 2),
    ("CUST-005", "My $300 rent payment failed, TXN-1005", 1),
])
def test_demo_cases_2_3_5_reach_a_human(customer_id, message, expected_rule):
    case, _ = agent.start_case(customer_id, message)
    assert case["status"] == "waiting_for_human"
    assert [r["number"] for r in case["triggered_rules"]] == [expected_rule]


def test_evidence_lists_every_check():
    case, _ = agent.start_case("CUST-003", "I shared the OTP, TXN-1003")
    checks = {e["check"]: e["result"] for e in case["evidence"]}
    assert set(checks) == {"Transaction record", "Receiver watchlist", "Amount", "Reversal", "Owner of the transfer",
                           "Complaint history"}
    assert "FLAGGED" in checks["Receiver watchlist"]


def test_message_to_closed_case():
    case, _ = agent.start_case("CUST-001", "I sent $40 and it didn't arrive")
    reply = agent.customer_says(case["case_id"], "thanks!")
    assert "already closed" in reply


def test_message_while_waiting_for_human():
    case, _ = agent.start_case("CUST-002", "My $500 payment failed, TXN-1002")
    reply = agent.customer_says(case["case_id"], "any news?")
    assert "still with our team" in reply


def test_unknown_customer():
    with pytest.raises(ValueError):
        agent.start_case("CUST-999", "hello")
