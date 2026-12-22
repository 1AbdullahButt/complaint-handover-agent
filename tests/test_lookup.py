"""Tests for agent/lookup.py: finding customers and transactions in the mock data."""

from agent import lookup


def test_find_customer():
    customer = lookup.find_customer("CUST-002")
    assert customer["name"] == "Michael Brown"


def test_find_customer_ignores_case_and_spaces():
    assert lookup.find_customer("  cust-002 ")["name"] == "Michael Brown"


def test_unknown_customer_returns_none():
    assert lookup.find_customer("CUST-999") is None


def test_find_transaction():
    txn = lookup.find_transaction("TXN-1002")
    assert txn["amount"] == 500.00
    assert txn["status"] == "failed"
    assert txn["debited_from_sender"] is True
    assert txn["credited_to_receiver"] is False


def test_unknown_transaction_returns_none():
    assert lookup.find_transaction("TXN-0000") is None


def test_transactions_for_customer_newest_first():
    txns = lookup.transactions_for_customer("CUST-001")
    assert [t["transaction_id"] for t in txns] == ["TXN-1001", "TXN-1007"]


def test_every_demo_customer_has_a_transaction():
    # Test cases 1-5 each need one customer with one problem transfer.
    for number in range(1, 6):
        assert lookup.transactions_for_customer(f"CUST-00{number}"), f"CUST-00{number} has no transaction"


def test_scam_receiver_is_flagged():
    assert lookup.find_transaction("TXN-1003")["receiver_flagged"] is True
