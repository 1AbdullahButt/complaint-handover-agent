"""
Runs the 5 demo cases from the project brief, from start to finish, in the terminal.

    python run_demo.py --case 1        run one case
    python run_demo.py --all           run all five
    python run_demo.py --all --reset   delete old cases and logs first, then run all five
    add --quiet to hide the step-by-step log lines (they are still written to logs/agent.log)

Each case plays a scripted customer. Everything the agent does is printed
and written to logs/agent.log and logs/audit_log.jsonl.
"""

import argparse
import shutil
import time

from agent import agent, cases, handover, inbox, reminders, settings

RACHEL = "Rachel Carter (Complaints Officer)"

# The script for each demo case. Each step is either:
#   ("customer", "message")              the customer writes to the agent
#   ("human", "decision", "note")        Rachel decides in her inbox
#   ("human", "reject", "note", True)     ...and confirms she reported the receiving account
#   ("wait", "reminder")                 nobody decides; wait until the reminder (or "escalation") fires
# The human who decides is always the case's current owner (Mark, once a case is escalated).
DEMO_CASES = {
    1: {
        "title": "Simple pending transfer under the limit: agent resolves it alone",
        "customer_id": "CUST-001",
        "steps": [
            ("customer", "Hi, I sent $40 to my brother Ryan yesterday morning. The money left my wallet "
                         "but he still hasn't received it."),
        ],
    },
    2: {
        "title": "Large amount ($500): handover, human approves, agent closes the case",
        "customer_id": "CUST-002",
        "steps": [
            ("customer", "Hello, I paid $500 to Harbor Supply Co. on Saturday, transaction TXN-1002. The money was "
                         "taken from my wallet but they say they never got it. I need this sorted urgently."),
            ("human", "approve", "Bank return code R03 confirms the funds were never delivered."),
        ],
    },
    3: {
        "title": "Scam signal (shared OTP): handover, human rejects, agent explains and gives safety advice",
        "customer_id": "CUST-003",
        "steps": [
            ("customer", "Someone called me saying I won a prize and had to pay a release fee. I shared the OTP "
                         "they asked for and now $80 is gone from my wallet. Please help, TXN-1003."),
            ("human", "reject", "Customer authorised the payment with their OTP. Receiver account reported "
                                "to the fraud team.", True),
        ],
    },
    4: {
        "title": "Missing info: human asks for more, agent collects it, human approves",
        "customer_id": "CUST-004",
        "steps": [
            ("customer", "I sent $57 to my sister Linda a few days ago and she never got it."),
            ("customer", "Sorry, here it is: TXN-1004."),
            ("human", "need_more_info", "Please check your app and tell us the exact amount you sent to Linda."),
            ("customer", "I checked my app, it was $75, not $57. Sorry about that!"),
            ("human", "approve", "Customer confirmed $75. Switch timeout, no reversal on record."),
        ],
    },
    5: {
        "title": "Human doesn't answer: reminder fires, then escalation",
        "customer_id": "CUST-005",
        "fast_timers": True,  # timers count in seconds, so this plays out live in about 10 seconds
        "steps": [
            ("customer", "My rent payment of $300 failed but the money was taken from my wallet. "
                         "Reference TXN-1005."),
            ("wait", "reminder"),
            ("wait", "escalation"),
            ("human", "approve", "Escalated case. Bank return code R01 confirms funds not delivered."),
        ],
    },
}


def show(speaker, text):
    """Print one chat message, indented so it's easy to read."""
    print(f"\n  {speaker}:")
    for line in text.splitlines():
        print(f"    {line}")
    print()


def show_box(title, text):
    """Print a block (like the case file) inside a frame."""
    print("\n  +" + "-" * 76)
    print(f"  | {title}")
    print("  +" + "-" * 76)
    for line in text.splitlines():
        print(f"  | {line}")
    print("  +" + "-" * 76 + "\n")


def run_case(number):
    demo = DEMO_CASES[number]
    print("\n" + "=" * 78)
    print(f"DEMO CASE {number}: {demo['title']}")
    print("=" * 78)

    settings.FAST_TIMERS = demo.get("fast_timers", False)
    case_id = None
    inbox_seen = 0
    for step in demo["steps"]:
        if step[0] == "customer":
            show("CUSTOMER", step[1])
            if case_id is None:
                case, reply = agent.start_case(demo["customer_id"], step[1], fast_timers=demo.get("fast_timers", False))
                case_id = case["case_id"]
            else:
                reply = agent.customer_says(case_id, step[1])
            show("AGENT", reply)
        elif step[0] == "wait":
            messages_before = len(cases.load_case(case_id)["messages"])
            wait_for(case_id, step[1])
        else:
            decision, note = step[1], step[2]
            reported = len(step) > 3 and step[3]
            who = cases.load_case(case_id)["owner"]
            show(f"HUMAN ({who}) decides", f"{decision}: {note}" + (" [reported to fraud]" if reported else ""))
            error = handover.record_decision(case_id, who, decision, note, reported_to_fraud=reported)
            if error:
                raise RuntimeError(error)
            for done_id, _, reply in agent.check_for_decisions():
                if done_id == case_id and reply:
                    show("AGENT (to customer)", reply)

        # Show anything new that landed in the human inbox for this case (case files, alerts).
        items = [i for i in inbox.items_for(include_done=True) if i["case_id"] == case_id]
        for item in reversed(items[: len(items) - inbox_seen]):
            body = item["body"]
            if item["kind"] == "reminder":
                body = body.split("\n\n")[0] + "\n(the full case file is attached again)"
            show_box(f"HUMAN INBOX -> {item['owner']}: {item['title']}", body)
        inbox_seen = len(items)

        # Messages the agent sent the customer because of a timer (e.g. the escalation holding message).
        if step[0] == "wait":
            for message in cases.load_case(case_id)["messages"][messages_before:]:
                show("AGENT (to customer)", message["text"])

    case = cases.load_case(case_id)
    print(f"Result: {case_id} is '{case['status']}', owner: {case['owner']}")
    if case.get("outcome"):
        print(f"Outcome: {case['outcome']}")
    if case.get("at_risk"):
        print("This case was marked AT RISK (escalated).")
    return case


def wait_for(case_id, event, timeout=60):
    """Nobody answers. Run the timer check every second until `event` happens for this case."""
    owner = cases.load_case(case_id)["owner"]
    print(f"\n  ... no decision from {owner}. Waiting for the {event} timer ", end="", flush=True)
    for _ in range(timeout):
        time.sleep(1)
        print(".", end="", flush=True)
        if (case_id, event) in reminders.check_timers():
            print(f" {event.upper()}!\n")
            return
    raise RuntimeError(f"The {event} did not happen within {timeout} seconds.")


def reset():
    """Delete saved cases and logs, so the demo starts from CASE-0001."""
    shutil.rmtree(settings.DATA_DIR, ignore_errors=True)
    shutil.rmtree(settings.LOG_DIR, ignore_errors=True)
    print("Old cases and logs deleted.")


def main():
    parser = argparse.ArgumentParser(description="Run the demo cases.")
    parser.add_argument("--case", type=int, choices=sorted(DEMO_CASES), help="run one case (1-5)")
    parser.add_argument("--all", action="store_true", help="run all five cases")
    parser.add_argument("--reset", action="store_true", help="delete old cases and logs first")
    parser.add_argument("--quiet", action="store_true", help="don't print the step log (it is still written to logs/)")
    args = parser.parse_args()

    if not args.case and not args.all:
        parser.error("say which case to run: --case 1 (or 2-5), or --all")
    if args.quiet:
        settings.PRINT_STEPS = False
    if args.reset:
        reset()
    for number in sorted(DEMO_CASES) if args.all else [args.case]:
        run_case(number)


if __name__ == "__main__":
    main()
