"""
The FALLBACK HUMAN INBOX, in the terminal. This is where a person reads case files and decides.

    python inbox_cli.py list                         open items for everyone
    python inbox_cli.py show CASE-0002               the case file and any alerts
    python inbox_cli.py decide CASE-0002 approve "R03 return confirmed by bank"
    python inbox_cli.py decide CASE-0003 reject "Customer authorised with OTP" --reported-to-fraud
    python inbox_cli.py decide CASE-0004 need_more_info "What exact amount did you send?"
    python inbox_cli.py audit [CASE-0002]            the audit log (who decided what, when)

Add --reported-to-fraud to a reject ONLY if you reported the receiving account; the customer is then told.
By default you decide as the case's current owner. Use --as "Name (Role)" to decide as someone else.
"""

import argparse

from agent import agent, case_file, cases, handover, inbox
from agent.logs import read_audit


def cmd_list(args):
    items = inbox.items_for(args.owner)
    if not items:
        print("Inbox is empty: nothing waiting for a person.")
        return
    for item in items:
        print(f"[{item['time'][:16].replace('T', ' ')}] {item['owner']}")
        print(f"    {item['kind'].upper():12} {item['title']}")


def cmd_show(args):
    case = cases.load_case(args.case_id.upper())
    if case is None:
        print(f"No case {args.case_id}.")
        return
    alerts = [i for i in inbox.items_for(include_done=False)
              if i["case_id"] == case["case_id"] and i["kind"] in ("alert", "reminder", "escalation", "info")]
    for alert in alerts:
        print(f"*** {alert['title']} ***\n{alert['body']}\n")
    if case.get("case_file"):
        print(case_file.render_text(case["case_file"]))
    else:
        print(f"{case['case_id']} was never handed to a person (status: {case['status']}).")
    print(f"\nCurrent status: {case['status']}, owner: {case['owner']}")


def cmd_decide(args):
    case_id = args.case_id.upper()
    case = cases.load_case(case_id)
    if case is None:
        print(f"No case {case_id}.")
        return
    who = getattr(args, "as") or case["owner"]
    error = handover.record_decision(case_id, who, args.decision, args.note, args.reported_to_fraud)
    if error:
        print(f"Not saved: {error}")
        return
    print(f"Saved: {who} -> {args.decision}. The agent is continuing the case...\n")
    for done_id, _, reply in agent.check_for_decisions():
        if done_id == case_id and reply:
            print("Message sent to the customer:\n")
            print("    " + reply.replace("\n", "\n    "))
    case = cases.load_case(case_id)
    print(f"\n{case_id} is now '{case['status']}'.")


def cmd_audit(args):
    entries = read_audit(args.case_id.upper() if args.case_id else None)
    if not entries:
        print("The audit log is empty.")
    for e in entries:
        print(f"{e['time']} | {e['case_id']} | {e['who']} | {e['action']}" + (f" | {e['note']}" if e["note"] else ""))


def main():
    parser = argparse.ArgumentParser(description="The human inbox (fallback).")
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("list", help="open inbox items")
    p.add_argument("--owner", help="only this owner's items")
    p.set_defaults(run=cmd_list)

    p = commands.add_parser("show", help="show a case file")
    p.add_argument("case_id")
    p.set_defaults(run=cmd_show)

    p = commands.add_parser("decide", help="approve / reject / need_more_info")
    p.add_argument("case_id")
    p.add_argument("decision", choices=handover.DECISIONS)
    p.add_argument("note", nargs="?", default="", help="reason, or the question for need_more_info")
    p.add_argument("--reported-to-fraud", action="store_true",
                   help="(reject only) you reported the receiving account; the customer will be told")
    p.add_argument("--as", help='decide as this person, e.g. "Mark Thompson (Complaints Supervisor)"')
    p.set_defaults(run=cmd_decide)

    p = commands.add_parser("audit", help="show the audit log")
    p.add_argument("case_id", nargs="?")
    p.set_defaults(run=cmd_audit)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
