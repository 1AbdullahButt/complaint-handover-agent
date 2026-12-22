"""
The web pages: customer chat, human inbox, all cases and the audit log.

Run it from the project folder:
    python web/app.py

Then open  http://<this machine's address>:<PORT>  (PORT is in .env; default 8000).
The app listens on HOST from .env (default 0.0.0.0), so it can be opened from other machines, for example
from your Devoku cloud computer's browser.

It also runs the worker's checks every few seconds in the background (picking up
decisions, reminders, escalation), so you don't need a second terminal. Running
worker.py as well is safe: they take turns (agent/lock.py).

If DEMO_PASSWORD is set in .env, every page asks for it (any username). Otherwise there is no login.
"""

import hmac
import os
import shutil
import sys
import threading
import time
from pathlib import Path

# Let this file import the agent/ folder when run as "python web/app.py".
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from flask import Flask, Response, flash, jsonify, redirect, render_template, request, url_for  # noqa: E402

import worker  # noqa: E402
from agent import agent, cases, handover, inbox, lookup, rules, settings  # noqa: E402
from agent.logs import log_step, read_audit  # noqa: E402
from agent.replies import nice_date  # noqa: E402
from run_demo import DEMO_CASES  # noqa: E402

app = Flask(__name__)
app.secret_key = os.urandom(16)  # needed for the short "flash" messages; a new one each start is fine


@app.before_request
def ask_for_password():
    """If DEMO_PASSWORD is set, every page (and every file the pages load) needs it.
    The browser shows its own login box; any username works."""
    if not settings.DEMO_PASSWORD:
        return None  # no password set: no login
    given = request.authorization.password if request.authorization else None
    # compare_digest takes the same time whether the password is close or not, so it can't be guessed bit by bit.
    if given and hmac.compare_digest(given.encode(), settings.DEMO_PASSWORD.encode()):
        return None  # right password: carry on to the page
    return Response("Password needed.", 401, {"WWW-Authenticate": 'Basic realm="Complaint Handover Agent"'})


@app.template_filter("when")
def when(iso_text):
    """Use {{ some_time | when }} in a template to show a time nicely."""
    return nice_date(iso_text) if iso_text else ""


def demo_customers():
    """The fake customers, each with an example first message for the demo."""
    examples = {d["customer_id"]: d["steps"][0][1] for d in DEMO_CASES.values()}
    fast = {d["customer_id"] for d in DEMO_CASES.values() if d.get("fast_timers")}
    customers = []
    for number in range(1, 20):
        customer = lookup.find_customer(f"CUST-{number:03d}")
        if customer:
            customers.append(dict(customer, example=examples.get(customer["customer_id"], ""),
                                  fast=customer["customer_id"] in fast))
    return customers


def people():
    config = rules.load_rules()
    return [config["people"]["first_owner"], config["people"]["escalation_owner"]]


# ------------------------------------------------------------------
# Home
# ------------------------------------------------------------------

@app.route("/")
def home():
    all_cases = cases.list_cases()
    waiting = [c for c in all_cases if c["status"] == "waiting_for_human"]
    return render_template("home.html", cases=all_cases, waiting=waiting,
                           offline=settings.OFFLINE_MODE, fast=settings.FAST_TIMERS)


@app.post("/reset")
def reset():
    """Delete all cases, inbox items and logs, to start a fresh demo."""
    shutil.rmtree(settings.DATA_DIR, ignore_errors=True)
    shutil.rmtree(settings.LOG_DIR, ignore_errors=True)
    flash("All cases, inbox items and logs were deleted. Fresh start.")
    return redirect(url_for("home"))


# ------------------------------------------------------------------
# Customer chat
# ------------------------------------------------------------------

@app.route("/chat", methods=["GET", "POST"])
def new_chat():
    if request.method == "POST":
        message = request.form.get("message", "").strip()
        if not message:
            flash("Please write a message.", "error")
            return redirect(url_for("new_chat"))
        case, _ = agent.start_case(request.form["customer_id"], message,
                                   fast_timers=bool(request.form.get("fast_timers")))
        return redirect(url_for("chat", case_id=case["case_id"]))
    return render_template("new_chat.html", customers=demo_customers())


@app.route("/chat/<case_id>", methods=["GET", "POST"])
def chat(case_id):
    case = cases.load_case(case_id)
    if case is None:
        return "No such case", 404
    if request.method == "POST":
        message = request.form.get("message", "").strip()
        if message:
            agent.customer_says(case_id, message)
        return redirect(url_for("chat", case_id=case_id))
    return render_template("chat.html", case=case)


@app.route("/chat/<case_id>/messages.json")
def chat_messages(case_id):
    """The chat page asks for this every few seconds, to show new agent messages."""
    case = cases.load_case(case_id)
    if case is None:
        return jsonify({"messages": []}), 404
    return jsonify({"messages": case["messages"]})


# ------------------------------------------------------------------
# Human inbox
# ------------------------------------------------------------------

@app.route("/inbox")
def inbox_page():
    person = request.args.get("person") or None
    items = inbox.items_for(person)
    waiting = [c for c in cases.list_cases() if c["status"] == "waiting_for_human"
               and (person is None or c["owner"] == person)]
    return render_template("inbox.html", items=items, waiting=waiting, people=people(), person=person)


@app.route("/inbox/<case_id>", methods=["GET", "POST"])
def case_page(case_id):
    case = cases.load_case(case_id)
    if case is None:
        return "No such case", 404

    if request.method == "POST":
        who = request.form.get("who") or case["owner"]
        error = handover.record_decision(case_id, who, request.form.get("decision", ""),
                                         request.form.get("note", ""),
                                         reported_to_fraud=bool(request.form.get("reported_to_fraud")))
        if error:
            flash(f"Not saved: {error}", "error")
        else:
            agent.check_for_decisions()  # continue the case right away
            flash(f"Decision saved. The agent has continued {case_id}.")
        return redirect(url_for("case_page", case_id=case_id))

    alerts = [i for i in inbox.items_for(include_done=False)
              if i["case_id"] == case_id and i["kind"] in ("alert", "reminder", "info")]
    return render_template("case.html", case=case, cf=case.get("case_file"), alerts=alerts,
                           audit=read_audit(case_id), people=people())


# ------------------------------------------------------------------
# All cases and the audit log
# ------------------------------------------------------------------

@app.route("/cases")
def all_cases():
    return render_template("cases.html", cases=list(reversed(cases.list_cases())))


@app.route("/audit")
def audit_page():
    case_id = request.args.get("case") or None
    return render_template("audit.html", entries=list(reversed(read_audit(case_id))), case_id=case_id)


# ------------------------------------------------------------------
# Background checks (same as worker.py)
# ------------------------------------------------------------------

def background_checks(every_seconds=2):
    while True:
        try:
            worker.check_once()
        except Exception as error:  # keep the loop alive; the error is logged
            log_step(None, f"WARNING: background check failed: {error!r}")
        time.sleep(every_seconds)


if __name__ == "__main__":
    threading.Thread(target=background_checks, daemon=True).start()
    print(f"Open http://localhost:{settings.PORT} (or this machine's address) in your browser.")
    print("Login: password from DEMO_PASSWORD in .env (any username)." if settings.DEMO_PASSWORD
          else "No login: DEMO_PASSWORD is empty, so anyone who can reach this page can use it.")
    # HOST 0.0.0.0 = reachable from other machines; 127.0.0.1 = only this one.
    app.run(host=settings.HOST, port=settings.PORT, debug=False)
