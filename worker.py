"""
The agent's always-on loop. Leave it running (for example on your Devoku computer).

Every few seconds it:
  1. picks up decisions people have made, and continues those cases;
  2. checks reminder, escalation and deadline timers.

    python worker.py              check every 5 seconds, until you press Ctrl+C
    python worker.py --every 30   check every 30 seconds
    python worker.py --once       check once and stop (useful with a scheduler such as cron)
"""

import argparse
import time

from agent import agent, reminders
from agent.logs import log_step


def check_once():
    for case_id, decision, _ in agent.check_for_decisions():
        log_step(case_id, f"Worker: continued the case after decision '{decision}'.")
    for case_id, what in reminders.check_timers():
        log_step(case_id, f"Worker: {what}.")


def main():
    parser = argparse.ArgumentParser(description="Run the agent's background checks.")
    parser.add_argument("--every", type=int, default=5, help="seconds between checks (default 5)")
    parser.add_argument("--once", action="store_true", help="check once and stop")
    args = parser.parse_args()

    if args.once:
        check_once()
        return
    log_step(None, f"Worker started: checking every {args.every} seconds. Press Ctrl+C to stop.")
    try:
        while True:
            check_once()
            time.sleep(args.every)
    except KeyboardInterrupt:
        log_step(None, "Worker stopped.")


if __name__ == "__main__":
    main()
