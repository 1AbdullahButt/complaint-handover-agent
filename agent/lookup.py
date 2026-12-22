"""
Looks things up in the mock data (fake customers and fake transactions).

In a real company these would be calls to the core banking system.
Here they just read two JSON files in the mock_data/ folder.
"""

import json

from agent import settings


def _read_json(file_name):
    """Read one JSON file from the mock_data folder and return its contents."""
    path = settings.MOCK_DATA_DIR / file_name
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _clean_id(some_id):
    """Make IDs easy to match: ' txn-1002 ' becomes 'TXN-1002'."""
    return str(some_id).strip().upper()


def find_customer(customer_id):
    """Return the customer with this ID, or None if there is no such customer."""
    wanted = _clean_id(customer_id)
    for customer in _read_json("customers.json"):
        if customer["customer_id"] == wanted:
            return customer
    return None


def find_transaction(transaction_id):
    """Return the transaction with this ID, or None if there is no such transaction."""
    wanted = _clean_id(transaction_id)
    for transaction in _read_json("transactions.json"):
        if transaction["transaction_id"] == wanted:
            return transaction
    return None


def transactions_for_customer(customer_id):
    """Return a list of all transactions sent by this customer (newest first)."""
    wanted = _clean_id(customer_id)
    found = [t for t in _read_json("transactions.json") if t["customer_id"] == wanted]
    found.sort(key=lambda t: t["date"], reverse=True)
    return found
