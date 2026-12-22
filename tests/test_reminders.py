"""Tests for agent/reminders.py and worker.py: reminders, escalation, deadline alerts."""

from datetime import timedelta

import worker
from agent import agent, cases, handover, inbox, logs, reminders, rules, settings

RACHEL = "Rachel Carter (Complaints Officer)"
MARK = "Mark Thompson (Complaints Supervisor)"
SECOND = timedelta(seconds=1)


def hand_over():
    case, _ = agent.start_case("CUST-005", "My $300 rent payment failed, TXN-1005")
    return case


def at(case, field, plus=SECOND):
    """A moment just after one of the case's timer times."""
    return cases.from_text(cases.load_case(case["case_id"])[field]) + plus


def test_timers_are_4_hours_apart_by_default():
    case = hand_over()
    handed = cases.from_text(case["handed_over_at"])
    assert cases.from_text(case["remind_at"]) - handed == timedelta(hours=4)
    assert cases.from_text(case["escalate_at"]) - cases.from_text(case["remind_at"]) == timedelta(hours=4)


def test_fast_timers_count_in_seconds(monkeypatch):
    monkeypatch.setattr(settings, "FAST_TIMERS", True)
    assert rules.timer(rules.load_rules(), "remind_after_hours") == timedelta(seconds=4)


def test_nothing_happens_before_the_reminder_time():
    case = hand_over()
    assert reminders.check_timers(at(case, "remind_at", -SECOND)) == []


def test_reminder_is_sent_once():
    case = hand_over()
    assert reminders.check_timers(at(case, "remind_at")) == [(case["case_id"], "reminder")]
    assert reminders.check_timers(at(case, "remind_at", 2 * SECOND)) == []  # not again
    reminder = inbox.items_for(RACHEL)[0]
    assert reminder["kind"] == "reminder" and "CASE FILE" in reminder["body"]
    assert logs.read_audit(case["case_id"])[-1]["action"] == "reminder_sent"


def test_escalation_moves_case_marks_at_risk_and_tells_everyone():
    case = hand_over()
    reminders.check_timers(at(case, "remind_at"))
    assert reminders.check_timers(at(case, "escalate_at")) == [(case["case_id"], "escalation")]

    case = cases.load_case(case["case_id"])
    assert case["owner"] == MARK
    assert case["at_risk"] and case["escalated"]
    assert case["status"] == "waiting_for_human"

    mark_item = inbox.items_for(MARK)[0]
    assert mark_item["kind"] == "escalation" and "AT RISK" in mark_item["body"]
    assert [i["kind"] for i in inbox.items_for(RACHEL)] == ["info"]  # her reminder is closed; she is told it moved
    assert "passed to a senior member of our team" in case["messages"][-1]["text"]

    actions = [e["action"] for e in logs.read_audit(case["case_id"])]
    assert "escalated" in actions
    assert actions[-1] == "owner_changed"


def test_no_escalation_without_reminder_first():
    case = hand_over()
    # Even if the clock jumps past both times, the reminder comes first.
    assert reminders.check_timers(at(case, "escalate_at")) == [(case["case_id"], "reminder")]


def test_escalated_owner_is_reminded_but_not_escalated_again():
    case = hand_over()
    reminders.check_timers(at(case, "remind_at"))
    reminders.check_timers(at(case, "escalate_at"))
    case = cases.load_case(case["case_id"])
    assert case["escalate_at"] is None
    assert reminders.check_timers(at(case, "remind_at")) == [(case["case_id"], "reminder")]
    later = at(case, "remind_at", timedelta(days=1))
    assert (case["case_id"], "escalation") not in reminders.check_timers(later)


def test_escalated_owner_can_decide():
    case = hand_over()
    reminders.check_timers(at(case, "remind_at"))
    reminders.check_timers(at(case, "escalate_at"))
    assert handover.record_decision(case["case_id"], MARK, "approve", "R01 confirmed") is None
    agent.check_for_decisions()
    case = cases.load_case(case["case_id"])
    assert case["status"] == "closed" and case["refund"]["approved_by"] == MARK


def test_decided_cases_get_no_reminder():
    case = hand_over()
    handover.record_decision(case["case_id"], RACHEL, "approve")
    agent.check_for_decisions()
    assert reminders.check_timers(at(case, "remind_at")) == []


def test_close_deadline_marks_at_risk_and_alerts_once():
    case = hand_over()
    near_deadline = cases.from_text(case["sla_deadline"]) - timedelta(hours=10)
    happened = reminders.check_timers(near_deadline)
    assert (case["case_id"], "deadline_alert") in happened
    assert cases.load_case(case["case_id"])["at_risk"] is True
    assert any(i["title"].startswith("DEADLINE CLOSE") for i in inbox.items_for(RACHEL))
    assert (case["case_id"], "deadline_alert") not in reminders.check_timers(near_deadline + SECOND)


def test_worker_picks_up_decisions():
    case = hand_over()
    handover.record_decision(case["case_id"], RACHEL, "approve")
    worker.check_once()
    assert cases.load_case(case["case_id"])["status"] == "closed"


def test_lock_lets_locked_functions_call_each_other():
    # start_case (locked) calls customer_says (locked) without waiting for itself.
    case, reply = agent.start_case("CUST-001", "I sent $40 and it didn't arrive")
    assert case["status"] == "closed"


def test_two_programs_take_turns():
    # Another program holding the lock (using the project's own lock, so this runs on
    # Windows too) makes this one wait until it lets go.
    import subprocess, sys, time
    holder = subprocess.Popen([sys.executable, "-c", f"""
import time
from pathlib import Path
from agent import settings
settings.DATA_DIR = Path(r'{settings.DATA_DIR}')
from agent.lock import one_at_a_time
with one_at_a_time():
    print('locked', flush=True)
    time.sleep(1.5)
"""], stdout=subprocess.PIPE, text=True, cwd=settings.BASE_DIR)
    assert holder.stdout.readline().strip() == "locked"
    started = time.time()
    reminders.check_timers()
    assert time.time() - started >= 1.0  # it waited for the other program
    holder.wait()


def test_windows_lock_path(monkeypatch):
    """The Windows branch, tested on any computer with a stand-in for Windows' msvcrt module."""
    from agent import lock

    class FakeMsvcrt:
        LK_LOCK, LK_UNLCK = 1, 0
        calls = []
        def locking(self, fd, mode, nbytes):
            self.calls.append(mode)
            if mode == self.LK_LOCK and self.calls.count(self.LK_LOCK) == 1:
                raise OSError("busy: another program holds the lock")  # first try fails

    fake = FakeMsvcrt()
    monkeypatch.setattr(lock, "fcntl", None)
    monkeypatch.setattr(lock, "msvcrt", fake)
    with lock.one_at_a_time():
        with lock.one_at_a_time():  # nested: no second lock
            pass
    assert fake.calls == [fake.LK_LOCK, fake.LK_LOCK, fake.LK_UNLCK]  # retried once, then unlocked


def test_one_case_with_fast_timers(monkeypatch):
    """A case started with fast_timers counts in seconds; other cases keep hours."""
    monkeypatch.setattr(settings, "FAST_TIMERS", False)
    fast, _ = agent.start_case("CUST-005", "My $300 rent payment failed, TXN-1005", fast_timers=True)
    slow, _ = agent.start_case("CUST-002", "My $500 payment failed, TXN-1002")
    def gap(case):
        return cases.from_text(case["remind_at"]) - cases.from_text(case["handed_over_at"])
    assert gap(fast) == timedelta(seconds=4)
    assert gap(slow) == timedelta(hours=4)
