"""
Tests for agent/llm.py.

Offline mode is tested directly. Live mode is tested with a FAKE Claude client,
so no API key or internet is needed and no money is spent.
"""

import json
from types import SimpleNamespace

import anthropic
import httpx2

from agent import cases, llm, lookup, rules, settings


# ---------------- A fake Claude client ----------------

class FakeClaude:
    """Pretends to be anthropic.Anthropic(). Returns `answer` and remembers each request."""

    def __init__(self, answer="", stop_reason="end_turn", error=None):
        self.requests = []
        self.messages = self  # so fake.messages.create(...) works
        self.answer, self.stop_reason, self.error = answer, stop_reason, error

    def create(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        return SimpleNamespace(stop_reason=self.stop_reason,
                               content=[SimpleNamespace(type="text", text=self.answer)])


def go_live(monkeypatch, fake):
    monkeypatch.setattr(settings, "OFFLINE_MODE", False)
    monkeypatch.setattr(llm, "_get_client", lambda: fake)


# ---------------- Offline mode ----------------

def test_offline_finds_transaction_id_and_amount():
    facts = llm.extract_facts("I sent $500 last night, ref txn-1002, and it never arrived")
    assert facts == {"transaction_id": "TXN-1002", "amount_claimed": 500.0}


def test_offline_finds_amount_written_in_words():
    assert llm.extract_facts("I sent 57 dollars to my sister")["amount_claimed"] == 57.0


def test_offline_returns_only_found_facts():
    assert llm.extract_facts("my money is gone!!") == {}


def test_offline_reply_is_the_draft():
    assert llm.polish_reply("Hello Emily") == "Hello Emily"


def test_offline_summary_mentions_key_facts():
    case = cases.new_case(lookup.find_customer("CUST-004"))
    cases.add_message(case, "customer", "I sent $57 and she never got it. TXN-1004")
    case["facts"] = {"transaction_id": "TXN-1004", "amount_claimed": 57.0}
    txn = lookup.find_transaction("TXN-1004")
    triggered = rules.check_rules(case, lookup.find_customer("CUST-004"), txn)
    summary = llm.write_summary(case, txn, triggered)
    assert "James Wilson" in summary
    assert "$75.00" in summary and "$57.00" in summary
    assert "agent confidence is low" in summary


# ---------------- Live mode (fake client) ----------------

def test_live_extract_uses_schema_and_merges(monkeypatch):
    fake = FakeClaude(json.dumps({"transaction_id": "", "amount_claimed": 80,
                                  "fraud_signal": True, "mentions_regulator_or_legal": False}))
    go_live(monkeypatch, fake)
    facts = llm.extract_facts("A man said I won something and asked for the code I got. TXN-1003")
    assert facts == {"transaction_id": "TXN-1003", "amount_claimed": 80.0, "fraud_signal": True}
    request = fake.requests[0]
    assert request["model"] == settings.ANTHROPIC_MODEL
    assert request["output_config"]["format"]["type"] == "json_schema"


def test_live_polish_keeps_facts(monkeypatch):
    go_live(monkeypatch, FakeClaude("Hi Michael! Your $500.00 refund for TXN-1002 is approved (CASE-0002)."))
    draft = "Michael, we approved a refund of $500.00 for TXN-1002. Case CASE-0002 is closed."
    assert llm.polish_reply(draft).startswith("Hi Michael!")


def test_live_polish_that_changes_amount_falls_back(monkeypatch):
    go_live(monkeypatch, FakeClaude("Hi Michael! Your $50 refund for TXN-1002 is approved (CASE-0002)."))
    draft = "Michael, we approved a refund of $500.00 for TXN-1002. Case CASE-0002 is closed."
    assert llm.polish_reply(draft) == draft


def test_live_bad_key_falls_back_and_logs(monkeypatch):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    error = anthropic.AuthenticationError("bad key", response=httpx2.Response(401, request=request), body=None)
    go_live(monkeypatch, FakeClaude(error=error))
    assert llm.polish_reply("Hello Emily") == "Hello Emily"
    assert "rejected the API key" in settings.STEP_LOG_FILE.read_text()


def test_live_early_stop_falls_back(monkeypatch):
    go_live(monkeypatch, FakeClaude("half a sent", stop_reason="max_tokens"))
    assert llm.polish_reply("Hello Emily") == "Hello Emily"


def test_live_bad_json_falls_back_to_patterns(monkeypatch):
    go_live(monkeypatch, FakeClaude("not json"))
    assert llm.extract_facts("ref TXN-1002, $500") == {"transaction_id": "TXN-1002", "amount_claimed": 500.0}


def test_live_with_no_credentials_falls_back_and_logs(monkeypatch):
    go_live(monkeypatch, FakeClaude(error=TypeError("Could not resolve authentication method")))
    assert llm.polish_reply("Hello Emily") == "Hello Emily"
    assert "no Claude credentials found" in settings.STEP_LOG_FILE.read_text()
