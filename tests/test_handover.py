"""
Tests for the handover: case file, human inbox, decisions, holding messages,
the double-refund guard, and re-checking rules while a human has the case.
"""

from agent import agent, cases, handover, inbox, logs

RACHEL = "Rachel Carter (Complaints Officer)"


def hand_over_case_2():
    case, reply = agent.start_case("CUST-002", "My $500 payment to Harbor Supply Co. failed, TXN-1002")
    return case, reply


def decide(case_id, decision, note=""):
    assert handover.record_decision(case_id, RACHEL, decision, note) is None
    return agent.check_for_decisions()


# ---------------- The handover itself ----------------

def test_handover_gives_owner_timers_and_holding_message():
    case, reply = hand_over_case_2()
    assert case["status"] == "waiting_for_human"
    assert case["owner"] == RACHEL
    assert case["remind_at"] < case["escalate_at"]
    assert "now with a member of our team" in reply
    assert "Holding message sent" in open(__import__("agent").settings.STEP_LOG_FILE).read()


def test_owner_change_is_audited():
    case, _ = hand_over_case_2()
    owner_change = [e for e in logs.read_audit(case["case_id"]) if e["action"] == "owner_changed"]
    assert "agent -> " + RACHEL in owner_change[0]["note"]


def test_case_file_lands_in_owners_inbox():
    case, _ = hand_over_case_2()
    items = inbox.items_for(RACHEL)
    assert len(items) == 1 and items[0]["kind"] == "handover"
    body = items[0]["body"]
    for heading in ["SUMMARY", "TRANSACTION", "EVIDENCE CHECKED", "WHY A HUMAN IS NEEDED",
                    "AGENT'S RECOMMENDATION: APPROVE", "YOUR OPTIONS", "SLA deadline", "Reminder:"]:
        assert heading in body, heading
    assert "Rule 1 (Amount above limit)" in body


def test_scam_case_recommends_reject_with_high_confidence():
    case, _ = agent.start_case("CUST-003", "Someone called about a prize, I shared the OTP. TXN-1003")
    rec = case["case_file"]["recommendation"]
    assert rec["action"] == "reject" and rec["confidence"] == "high"


# ---------------- Decisions ----------------

def test_approve_refunds_and_closes():
    case, _ = hand_over_case_2()
    [(case_id, choice, reply)] = decide(case["case_id"], "approve", "R03 return confirmed")
    case = cases.load_case(case_id)
    assert case["status"] == "closed"
    assert case["refund"] == {"amount": 500.0, "approved_by": RACHEL, "time": case["refund"]["time"]}
    assert "approved a refund of $500.00" in reply
    audit = logs.read_audit(case_id)
    assert any(e["who"] == RACHEL and e["action"] == "approve" and e["note"] == "R03 return confirmed" for e in audit)
    assert inbox.items_for(RACHEL) == []  # inbox item marked done


def test_reject_scam_gives_safety_advice():
    case, _ = agent.start_case("CUST-003", "I shared the OTP with a caller. TXN-1003")
    [(_, _, reply)] = decide(case["case_id"], "reject", "Authorised with OTP; receiver reported.")
    assert "never call you and ask for your OTP" in reply
    assert "receiver reported" not in reply  # the internal note is not sent to the customer
    assert cases.load_case(case["case_id"])["status"] == "closed"


def test_need_more_info_then_hand_back_then_approve():
    case, _ = agent.start_case("CUST-004", "I sent $57 to my sister, TXN-1004, she never got it")
    assert case["case_file"]["recommendation"]["action"] == "need_more_info"

    [(_, _, reply)] = decide(case["case_id"], "need_more_info", "Please check your app: what exact amount did you send?")
    assert "what exact amount did you send?" in reply
    assert cases.load_case(case["case_id"])["status"] == "waiting_for_customer"

    reply = agent.customer_says(case["case_id"], "I checked, it was $75. Sorry!")
    case = cases.load_case(case["case_id"])
    assert case["status"] == "waiting_for_human" and case["owner"] == RACHEL  # same human
    assert "passed it back to our team" in reply
    handed_back = inbox.items_for(RACHEL)[0]
    assert handed_back["kind"] == "handed_back"
    assert "A: I checked, it was $75. Sorry!" in handed_back["body"]
    assert case["case_file"]["recommendation"]["action"] == "approve"

    decide(case["case_id"], "approve", "Customer confirmed $75.")
    assert cases.load_case(case["case_id"])["refund"]["amount"] == 75.0


def test_bad_decisions_are_refused():
    case, _ = hand_over_case_2()
    assert "must be one of" in handover.record_decision(case["case_id"], RACHEL, "maybe")
    assert "question" in handover.record_decision(case["case_id"], RACHEL, "need_more_info", "")
    assert "reason" in handover.record_decision(case["case_id"], RACHEL, "reject", "")
    assert "no case" in handover.record_decision("CASE-9999", RACHEL, "approve").lower()


def test_decision_on_closed_case_is_refused():
    case, _ = hand_over_case_2()
    decide(case["case_id"], "approve")
    assert "not waiting" in handover.record_decision(case["case_id"], RACHEL, "approve")


# ---------------- Double-refund guard ----------------

def test_agent_does_not_refund_an_already_reversed_transfer():
    case, reply = agent.start_case("CUST-008", "My $45 transfer to Mia failed, TXN-1009")
    assert case["status"] == "closed"
    assert "refund" not in case
    assert "already returned to your wallet on 21 Dec 2026, 08:05 UTC" in reply
    assert any(e["action"] == "refund_blocked_already_reversed" for e in logs.read_audit(case["case_id"]))


def test_human_approval_cannot_refund_twice(monkeypatch):
    # The money is reversed while the case is with the human.
    case, _ = hand_over_case_2()
    from agent import lookup
    real_find = lookup.find_transaction
    monkeypatch.setattr(lookup, "find_transaction", lambda tid: dict(
        real_find(tid), reversed=True, reversed_at="2026-12-22T09:00:00+00:00"))
    [(_, _, reply)] = decide(case["case_id"], "approve")
    case = cases.load_case(case["case_id"])
    assert "refund" not in case
    assert "already returned" in reply
    assert any(i["title"].startswith("Refund NOT made") for i in inbox.items_for(RACHEL))


# ---------------- Re-checking rules while with a human ----------------

def test_new_legal_wording_alerts_the_owner():
    case, _ = hand_over_case_2()
    reply = agent.customer_says(case["case_id"], "If this isn't fixed today I'm going to the central bank.")
    assert "still with our team" in reply
    alert = inbox.items_for(RACHEL)[0]
    assert alert["kind"] == "alert" and "central bank" in alert["body"]
    assert "Rule 3" in alert["body"]
    assert logs.read_audit(case["case_id"])[-1]["action"] == "new_rule_triggered"
    case = cases.load_case(case["case_id"])
    assert {r["number"] for r in case["handover_reasons"]} == {1, 3}


def test_nothing_new_means_no_alert():
    case, _ = hand_over_case_2()
    agent.customer_says(case["case_id"], "Any news on my refund?")
    assert [i["kind"] for i in inbox.items_for(RACHEL)] == ["handover"]


def test_resolved_reason_is_labelled_after_hand_back():
    case, _ = agent.start_case("CUST-004", "I sent $57 to my sister, TXN-1004, she never got it")
    decide(case["case_id"], "need_more_info", "What exact amount did you send?")
    agent.customer_says(case["case_id"], "It was $75.")
    body = inbox.items_for(RACHEL)[0]["body"]
    assert "Rule 4 (Agent confidence is low)" in body
    assert "[no longer true after the latest check]" in body


# ---------------- Fraud report line ----------------

def test_scam_reply_does_not_promise_a_report_unless_reported():
    case, _ = agent.start_case("CUST-003", "I shared the OTP with a caller. TXN-1003")
    [(_, _, reply)] = decide(case["case_id"], "reject", "Authorised with OTP.")
    assert "reported the receiving account" not in reply
    assert "If you notice anything else unusual" in reply


def test_scam_reply_mentions_report_when_human_reported_it():
    case, _ = agent.start_case("CUST-003", "I shared the OTP with a caller. TXN-1003")
    assert handover.record_decision(case["case_id"], RACHEL, "reject", "Authorised with OTP.",
                                    reported_to_fraud=True) is None
    [(_, _, reply)] = agent.check_for_decisions()
    assert "We've reported the receiving account to our fraud team." in reply
    assert "[receiving account reported to fraud team]" in logs.read_audit(case["case_id"])[-1]["note"]


def test_reported_to_fraud_only_with_reject():
    case, _ = hand_over_case_2()
    assert "only be used with reject" in handover.record_decision(case["case_id"], RACHEL, "approve", "",
                                                                    reported_to_fraud=True)
