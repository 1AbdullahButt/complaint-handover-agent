"""Tests for agent/replies.py: the fixed reply wording."""

import pytest

from agent import replies


def test_draft_fills_in_details():
    text = replies.draft("holding_handover", name="Michael", case_id="CASE-0002", update_by="23 Dec 2026, 14:00 UTC")
    assert "Michael" in text and "CASE-0002" in text and "23 Dec 2026, 14:00 UTC" in text


def test_unknown_situation_is_refused():
    with pytest.raises(ValueError):
        replies.draft("say_something_random")


def test_scam_rejection_includes_safety_advice():
    text = replies.draft("rejected_scam", name="Sarah", case_id="CASE-0003", amount="80.00", fraud_report_line="")
    assert "never call you and ask for your OTP" in text
    assert "reported" not in text


def test_scam_rejection_report_line_only_when_given():
    text = replies.draft("rejected_scam", name="Sarah", case_id="CASE-0003", amount="80.00",
                         fraud_report_line=replies.FRAUD_REPORT_LINE)
    assert "We've reported the receiving account to our fraud team." in text


def test_nice_date():
    assert replies.nice_date("2026-12-23T09:12:00+00:00") == "23 Dec 2026, 09:12 UTC"
