"""Tests for agent/logs.py: the step log and the audit log."""

from agent import cases, logs, lookup, settings


def test_log_step_writes_a_readable_line():
    logs.log_step("CASE-0001", "Looked up TXN-1002")
    text = settings.STEP_LOG_FILE.read_text()
    assert "| CASE-0001 | Looked up TXN-1002" in text


def test_audit_entry_has_who_what_when_note():
    logs.audit("CASE-0001", "Rachel (Complaints Officer)", "approved", "Bank confirmed R03 return")
    entry = logs.read_audit()[0]
    assert entry["who"] == "Rachel (Complaints Officer)"
    assert entry["action"] == "approved"
    assert entry["note"] == "Bank confirmed R03 return"
    assert entry["time"].endswith("UTC")


def test_read_audit_filters_by_case():
    logs.audit("CASE-0001", "agent", "handed_over")
    logs.audit("CASE-0002", "agent", "handed_over")
    assert len(logs.read_audit("CASE-0002")) == 1


def test_owner_change_goes_to_audit_log():
    case = cases.new_case(lookup.find_customer("CUST-005"))
    cases.set_owner(case, "Rachel (Complaints Officer)", "handover: amount above limit")
    entry = logs.read_audit(case["case_id"])[-1]
    assert entry["action"] == "owner_changed"
    assert "agent -> Rachel (Complaints Officer)" in entry["note"]
    assert cases.load_case(case["case_id"])["owner"] == "Rachel (Complaints Officer)"
