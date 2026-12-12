# Daily Brew: Tech Intern take-home

I did Part B (making the Brew Buddy assistant cheaper) and Part C (a "Where is my order?" tool for the support team).

I used Claude Code throughout and it wrote most of the code. `AI_NOTES.md` covers what it got wrong, and the session logs are in `ai-logs/`.

The walkthrough video is [BrewBuddy.mp4](BrewBuddy.mp4) (under 5 minutes).

## How to run it

You need Python 3.11 or newer. Part B also needs a free Groq key from https://console.groq.com/keys.

```bash
pip install -r requirements.txt
cp .env.example .env          # paste your GROQ_API_KEY into .env
```

Part B:

```bash
python eval/compare.py        # prints the results table from the saved runs, no API calls
python baseline.py            # starter version, writes results_baseline.json
python brewbuddy.py           # my version, writes results_mine.json
python eval/judge.py          # optional, an LLM grades the answers
```

You may see lines like `[retry 1/8 in 10s: RateLimited]`. That is Groq's free tier limiting requests. The script waits and continues.

Part C (no API key needed):

```bash
python partc/app.py                       # then open http://127.0.0.1:5000
python -m unittest partc/test_partc.py    # 28 tests
python partc/bench.py                     # search timing at 1 lakh orders
```

---

## Part B: making Brew Buddy cheaper

### Results

| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (out of 15) |
|---|---|---|---|---|---|
| Baseline | 1268 | 88 | 44.45 | 0.77 | 14/15 |
| Mine | 291 | 49 | 8.71 | 0.41 | 14/15 |

My version costs about 80% less and got the same number of good answers. The baseline called the big model for all 15 questions. Mine called the big model 5 times and the small one 7 times, and answered 3 questions without an LLM.

A second full run from a fresh clone gave ₹44.11 and ₹8.76, so the saving held up. If you rerun the scripts, the table will say "regrade needed", because the saved grades only apply to the answers that were actually graded.

### Cost formula

```
cost per question (₹) = (input_tokens × input_price + output_tokens × output_price) / 1,000,000 × 92.40
cost per 1,000 questions = average cost per question × 1,000
```

| Model (on Groq) | Input, $ per 1M tokens | Output, $ per 1M tokens |
|---|---|---|
| `openai/gpt-oss-120b` (big) | 0.33 | 0.71 |
| `openai/gpt-oss-20b` (small) | 0.17 | 0.36 |

I checked the prices on Groq's pricing table and the exchange rate ($1 = ₹92.40) on 12 December 2026. Token counts come from the API response.

For the baseline, that is (1268 × 0.33 + 88 × 0.71) / 1,000,000 × 92.40 × 1000 = ₹44.44. The table says ₹44.45 because the script doesn't round the averages first. Questions answered without an LLM cost ₹0 and are included in the average.

### What I changed and why

Input tokens were 87% of the baseline's cost, because the whole knowledge base goes into every prompt. So retrieval was the obvious place to start. I added the other two because they were simple.

**Retrieval.** Only the 3 most relevant KB entries are sent, not all 20. I used BM25 keyword search, because embeddings seemed unnecessary for 20 short entries. Word endings are trimmed so that "arrived" matches "arrives", and a small word list maps Hinglish to English ("din" to "days"). Medical questions always include the "consult your doctor" entry.

**Skipping the LLM.** Order-status questions get a fixed reply asking for the order number, since the KB says to hand those to support anyway. Off-topic questions get a polite fixed reply. If nothing in the KB matches, the bot says it isn't sure and offers support. Angry customers always go to the LLM, because a canned reply would feel dismissive.

**Model routing.** Simple questions go to the small model. Medical, angry and Hinglish questions go to the big one, because a bad answer there matters more. The routing uses keyword rules, so it costs nothing.

I also changed the prompt. The baseline answered Hinglish questions in Hindi script, so the bot is now told to match the customer's language, and to keep answers short.

### Grading

Each answer was marked good or bad against `eval/expected.md`, which was written before any results existed. Claude Code drafted the marks. They are in `eval/grades.json` with notes on the close calls.

- The baseline missed Q6 (the IPL question). It said it wasn't sure and offered to connect support, when it should have said this is off-topic.
- Mine missed Q8 ("cold brew kitne din chalega fridge mein?"). It said 7 days after opening but didn't mention unopened bottles, so a customer might throw away good ones. The "keep answers short" instruction is probably the reason.

For the bonus, `eval/judge.py` asks the big model to grade the same answers. It gave both versions 13/15 and agreed with the saved marks on 14 of 15 answers for each. The 30 gradings cost about ₹0.40. The two disagreements:

- Baseline Q8: the judge said the 90-day shelf life was made up, but it is in `kb-008`. The judge never sees the KB, so it can't check facts.
- Mine Q2: the judge wanted the exact temperature (2–6°C). That is a fair point, though the question was about how long it lasts.

### Limits of this test

- 15 questions is small, and answers change a little between runs. 14/15 for both means I saw no drop in quality, not that the two are equal.
- Retrieval was tuned while looking at these same questions. I also tried 12 new ones, which exposed a bug with the word "cancelled" (now fixed). "Subscription" still doesn't match "Subscribe".
- Latency counts only the successful API call. Including rate-limit waits, the baseline averaged 4.38 s and mine 0.41 s, but most of that gap comes from the free tier.
- These models use hidden reasoning tokens, which are billed as output. Both versions run with `reasoning_effort="low"`, and the output counts include those tokens.

### Bonus: launching in Dubai

I would keep one codebase and give each country a config file, such as `markets/in.yaml` and `markets/ae.yaml`, with its currency, prices, delivery times, payment options, support hours, offers and languages.

KB entries would be tagged by market. Brewing, storage, caffeine and health entries are shared. Orders, offers and prices belong to one market and take their numbers from the config. Retrieval would filter by market first, so a customer in Dubai never sees a price in rupees. Arabic questions would go to the big model at first, as Hinglish does now, and each market would have its own test questions.

Once that is in place, a third country should mostly need a config file, a few KB entries and some test questions.

### With another week

- A bigger test set, around 60 questions run 3 times each.
- Give the judge the KB entries so it can check facts.
- Use embeddings as a backup when keyword search finds little.
- Cache answers to common questions.
- Log the route and KB entries used for each question, to find mistakes in real use.

---

## Part C: "Where is my order?" tool

This is a small internal website built with Flask and SQLite. The database is created from the CSV files on first run. To undo any tickets you closed while testing, start it with `python partc/app.py --reset`.

### Pages

**Search.** One box takes a phone number, order ID or AWB, and shows all of that customer's orders, newest first. Phone formats like `+91 98765 00011` work too.

**Open tickets.** Each ticket shows the customer's latest order and a suggested reply, which the agent can edit before sending. Yellow notes are for the agent only, for example a reminder to cancel the order in the system before replying.

**Flags.** Orders that shipped more than 7 days ago and still aren't delivered, and customers with more than one open ticket.

### Suggested replies

Replies come from templates, not an LLM. The dates, courier and AWB are copied from the order, so they can't be made up.

| Latest order | What the reply says |
|---|---|
| Packed | It will ship soon. If they asked to cancel, it can be cancelled free. |
| Shipped | Courier, AWB and ship date. If they asked to cancel, they can refuse it at delivery. |
| Shipped more than 7 days ago | Apology, courier follow-up, and a replacement or refund if it can't be traced. |
| Delivered | Delivery date. If they say it never came, steps to find it. |
| Returned | Offer to re-ship or refund. |
| No order found | Asks for the order ID or the phone number used at checkout. |

These follow the Part B knowledge base. The replacement-or-refund offer for lost parcels is my assumption, because the KB doesn't cover it.

Ticket T502 is a good one to look at. Meera says she never got her coffee, but her order is marked returned. The reply explains that the courier sent it back and lets her choose a re-ship or a refund.

### Data

`partc/generate_data.py` keeps the 4 orders and 2 tickets from the assignment and adds 996 orders and 64 tickets. It uses a fixed seed, so it produces the same data every time.

- I added `shipped_at` and `delivered_at` columns. "Shipped more than 7 days ago" can't be worked out from the order date alone. For the 4 given orders these dates are estimates, based on the rule that orders ship in 1–2 business days.
- "Today" is fixed at 27 November 2026, to match the sample data. With the real date, every undelivered order would end up flagged. Set `PARTC_AS_OF` to change it.
- Some cases were added on purpose, including 32 late shipments, 6 customers with several open tickets, and one ticket (T566) from a phone number with no orders.

### Would search still be fast with 1 lakh orders?

Yes, because of the indexes. I timed 300 searches of each type and took the median:

| Orders | Indexes | Phone | Order ID | AWB |
|---|---|---|---|---|
| 1,000 | yes | 0.015 ms | 0.015 ms | 0.016 ms |
| 1,00,000 | yes | 0.020 ms | 0.031 ms | 0.032 ms |
| 1,00,000 | no | 5.2 ms | 5.2 ms | 26 ms |

The exact times change between runs, but the gap stays large.

I used SQLite's B-tree indexes. They find a row in O(log n) steps, so the database doesn't have to read the whole table.

- **Phone:** an index on `(customer_phone, created_at)`. It finds the customer's orders and returns them already sorted by date.
- **Order ID:** the primary key, which is indexed automatically. This search still needs the phone index, because it then loads the customer's other orders. That is why it is slow in the last row.
- **AWB:** a unique index, which also prevents two orders from sharing a tracking number.

A Python dictionary would be fast too, but it would have to be rebuilt on every restart, with a separate one for each search type. With many agents working at once, I would move to Postgres and keep the same indexes.

### What it doesn't do yet

- "Send" saves the reply and closes the ticket. It isn't connected to WhatsApp or email.
- Replies are in English only, even for Hinglish messages.
- There is no login, so it should only run on a private network.
- The 7-day limit is the same for every pin code, though remote areas can take longer.

---

## Files

| Path | What it is |
|---|---|
| `baseline.py` | The starter code. I filled in `call_llm`, added two latency fields to the results, and set UTF-8 on the output file, because Windows can't write ₹ with its default encoding. |
| `brewbuddy.py` | The cheaper version |
| `llm.py` | Groq calls, retries, prices and the cost formula |
| `kb/` | 20 knowledge base entries: the 5 given and 15 added |
| `eval/` | Test questions, expected answers, grades, and the compare and judge scripts |
| `partc/` | The support tool, its data and tests |
| `CLAUDE.md` | The project instructions given to Claude Code |
| `AI_NOTES.md` | AI mistakes, and one decision I made against its advice |
| `ai-logs/` | Session logs |
