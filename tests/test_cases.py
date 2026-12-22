"""Tests for agent/cases.py: creating, saving and updating case files."""

import pytest

from agent import cases, lookup


def make_case():
    return cases.new_case(lookup.find_customer("CUST-002"), sla_hours=72)


def test_new_case_has_id_owner_and_deadline():
    case = make_case()
    assert case["case_id"] == "CASE-0001"
    assert case["status"] == "open"
    assert case["owner"] == "agent"
    opened = cases.from_text(case["opened_at"])
    deadline = cases.from_text(case["sla_deadline"])
    assert (deadline - opened).total_seconds() == 72 * 3600


def test_case_ids_count_up():
    assert make_case()["case_id"] == "CASE-0001"
    assert make_case()["case_id"] == "CASE-0002"


def test_save_and_reload():
    case = make_case()
    case["transaction_id"] = "TXN-1002"
    cases.save_case(case)
    assert cases.load_case(case["case_id"])["transaction_id"] == "TXN-1002"


def test_load_missing_case_returns_none():
    assert cases.load_case("CASE-9999") is None


def test_list_cases():
    make_case()
    make_case()
    assert [c["case_id"] for c in cases.list_cases()] == ["CASE-0001", "CASE-0002"]


def test_add_message_is_saved():
    case = make_case()
    cases.add_message(case, "customer", "My money is gone!")
    saved = cases.load_case(case["case_id"])
    assert saved["messages"][0]["sender"] == "customer"
    assert saved["messages"][0]["text"] == "My money is gone!"


def test_set_status_records_history():
    case = make_case()
    cases.set_status(case, "collecting_info", "asking for transaction ID")
    saved = cases.load_case(case["case_id"])
    assert saved["status"] == "collecting_info"
    assert saved["history"][-1]["change"] == "status open -> collecting_info"


def test_unknown_status_is_refused():
    with pytest.raises(ValueError):
        cases.set_status(make_case(), "lost")
