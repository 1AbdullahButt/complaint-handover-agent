"""
Quick check that the agent can talk to Claude. Costs a fraction of a cent.

Run it after putting your key in .env:
    python check_claude.py
"""

from agent import llm, settings

print(f"Model: {settings.ANTHROPIC_MODEL}")
if settings.OFFLINE_MODE:
    print("OFFLINE_MODE is true in .env, so the agent will not call Claude.")
    print("Set OFFLINE_MODE=false in .env and run this again to test the live connection.")
    raise SystemExit(0)

complaint = "Hi, I sent $500 to Harbor Supply Co. on Saturday (TXN-1002). Money left my wallet but they never got it!"
print("\n1. Reading a complaint...")
print("   Customer wrote:", complaint)
answer = llm._ask_claude(llm.FACTS_PROMPT, complaint, schema=llm.FACTS_SCHEMA)
if answer is None:
    print("\nFAILED: Claude did not answer. See the WARNING line above for the reason.")
    raise SystemExit(1)
print("   Claude found:  ", answer)

print("\n2. Polishing a reply...")
draft = "Thank you, Michael. Your case CASE-0002 is now with a member of our team. We'll update you by 23 Dec 2026, 14:00 UTC."
print("   Draft:   ", draft)
print("   Polished:", llm.polish_reply(draft))

print("\nOK: the agent can talk to Claude.")
