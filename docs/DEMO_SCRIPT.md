# Demo script (2–3 minutes)

A screen recording of the 5 test cases in the web pages. The key moment is **case 2**: a clean handover to a person, then the agent picking the case back up after the decision. Give it the most time.

## Before you record

1. Start the app: `python web/app.py` (normal timers, no `FAST_TIMERS` in `.env`). If `DEMO_PASSWORD` is set, log in before you start recording, so the login box isn't in the video.
2. Open the home page and click **Start fresh**, so cases are numbered from CASE-0001.
3. Open two browser tabs: **Customer chat** and **Human inbox**. Zoom to about 125% so the text is readable in the video.
4. Optional: do one practice run, then **Start fresh** again.

Each new chat: pick the customer, click **Use the demo message**, then **Send**. The demo message fills in the right complaint for each test case.

## The script

Times are a guide. *Italic* text is what you say; the rest is what you do.

### Intro (0:00–0:15)

Show the home page.

*"This is a complaint handover agent for failed money transfers. It handles simple cases on its own, and when a decision needs a person, it hands over a clean case file, waits, and then finishes the case. All the data is fake."*

### Case 1: the agent resolves it alone (0:15–0:30)

Customer chat → **Emily Johnson** → Use the demo message → Send.

*"A $40 transfer that's still pending. Under the limit, no warning signs, so the agent answers on its own: the money arrives by tomorrow. No person needed, and the case is closed."*

### Case 2: the handover (0:30–1:15)

Customer chat → **Michael Brown** → Use the demo message → Send.

*"$500 is above the $100 limit, so this one needs a person. The customer gets a holding message with a time we'll update them by."*

Human inbox tab → click **CASE-0002**. Scroll slowly through the case file.

*"This is what Rachel, the complaints officer, receives. A summary, the transaction, every check the agent made, which rule needs a human and why, and the agent's recommendation with its confidence. She doesn't need to read the chat."*

Choose **Approve**, note: `Bank code R03 confirmed` → **Save decision**.

Customer chat tab (the reply appears by itself).

*"The agent picks the case back up: it makes the refund, tells the customer, and closes the case."*

### Case 3: scam, rejected (1:15–1:40)

Customer chat → **Sarah Miller** → Use the demo message → Send.

*"Sarah shared a one-time code with a caller. That's a scam signal, so it goes to a person."*

Human inbox → **CASE-0003** → **Reject**, note: `Customer approved it with the OTP` → tick **I reported the receiving account to the fraud team** → **Save decision**. Show the chat.

*"No refund, but the agent explains politely and gives safety advice. It only says the account was reported because Rachel ticked that she reported it."*

### Case 4: the person needs more information (1:40–2:10)

Customer chat → **James Wilson** → Use the demo message → Send. Then reply: `Sorry, here it is: TXN-1004.`

*"James says $57, but the record says $75. The agent isn't sure, so it hands over."*

Human inbox → **CASE-0004** → **Need more info**, note: `Please check your app and tell us the exact amount you sent.` → Save. Customer chat: the question appears. Reply: `I checked my app, it was $75, not $57.`

Human inbox → **CASE-0004**: show **Your question and the customer's answer**.

*"The agent asks the customer, then hands the case back to Rachel with the answer. She can approve now."* Approve → Save.

### Case 5: nobody answers (2:10–2:40)

Customer chat → **Jessica Davis** → Use the demo message (this also ticks **Demo: fast timers**) → Send.

*"What if nobody decides? Normally Rachel is reminded after 4 hours and the case escalates 4 hours later. For the demo, this case's timers run in seconds."*

Wait about 10 seconds, then Human inbox.

*"Rachel got a reminder, then the case moved to Mark, the supervisor, and was marked at risk. Rachel is told it moved, and the customer gets a new holding message."* Open **CASE-0005**: show the red ESCALATED banner. Approve as Mark → Save.

### Close: the audit log (2:40–2:55)

Open **Audit log**.

*"Every decision, by the agent or a person, is recorded: who, what, when and why. The handover rules are in one file anyone can edit, and the handover is built so it can plug into Devoku's Chat With Human."*

## If something goes wrong

- **A reply didn't appear:** reload the chat page.
- **Case 5 didn't escalate:** check the **Demo: fast timers** tick was on, and wait a few more seconds; the app checks timers every 2 seconds.
- **Wrong case numbers:** click **Start fresh** on the home page and start again.
- **Prefer the terminal?** `python run_demo.py --all --reset` runs the same 5 cases with a scripted customer and human.
