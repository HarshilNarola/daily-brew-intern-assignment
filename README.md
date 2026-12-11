# Daily Brew: Tech Intern take-home

- **Part B:** make the Brew Buddy assistant cheaper. Done.
- **Part C:** "Where is my order?" support tool. Done.

## Run it in under 5 minutes

You need Python 3.11+ and a free Groq key from https://console.groq.com/keys.

```bash
pip install -r requirements.txt
cp .env.example .env          # then paste your GROQ_API_KEY into .env

python baseline.py            # starter code, whole KB, big model  -> results_baseline.json
python brewbuddy.py           # my version                         -> results_mine.json
python eval/compare.py        # prints the results table below
python eval/judge.py          # optional: LLM-as-judge second opinion -> eval/judge_results.json
```

Groq's free tier rate-limits requests per minute. Lines like `[retry 1/8 in 10s: RateLimited]` are expected, and the script waits and carries on.

Part C needs no API key:

```bash
python partc/app.py                       # open http://127.0.0.1:5000
python -m unittest partc/test_partc.py    # 28 tests
python partc/bench.py                     # 1 lakh orders timing
```

---

## Part B: Brew Buddy, cheaper with the same quality

### Results (15 questions, `eval/questions.txt`)

| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (out of 15) |
|---|---|---|---|---|---|
| Baseline | 1268 | 88 | 42.33 | 0.77 | 14/15 |
| Mine | 291 | 49 | **8.29** | 0.41 | 14/15 |

- **Cost is down 80.4%, and input tokens are down 77.1%.** Quality is the same at 14/15.
- **LLM calls:** the baseline makes 15, all to the big model. Mine makes 12 (5 big, 7 small) and answers 3 questions with no LLM call.
- The table comes from `python eval/compare.py`, which reads the committed `results_*.json` files. No number in it was typed by hand.
- **Reproducible:** a second full run from a fresh clone of this repo gave ₹42.01 vs ₹8.34 (**80.1%** cheaper) with the same token averages, so the saving is stable from run to run.
- **If you rerun,** the answers change, so `compare.py` shows **"regrade needed"** instead of reusing my grades. `eval/grades.json` stores a fingerprint of the exact answers it graded.

### Cost formula

```
cost per question (₹) = (input_tokens × input_price + output_tokens × output_price) / 1,000,000 × 88
cost per 1,000 questions = average cost per question × 1,000
```

| Model (Groq) | Input $/1M tokens | Output $/1M tokens | Used for |
|---|---|---|---|
| `openai/gpt-oss-120b` | 0.33 | 0.71 | baseline (all questions), mine (risky questions) |
| `openai/gpt-oss-20b` | 0.17 | 0.36 | mine (simple questions) |

- Exchange rate: 1 USD = ₹88.
- The prices are Groq's on-demand rates after its 1 Dec 2026 price change, as reported by pricingsaas.com. Check them at groq.com/pricing.
- In my version each question is priced with the model that actually answered it. Skipped questions cost ₹0 and still count in the averages, because that is what a real stream of customer questions costs.
- Worked example (baseline): (1268 × 0.33 + 88 × 0.71) / 1e6 × 88 × 1000 = **₹42.32 per 1,000**. The table shows ₹42.33 because `compare.py` prices each question separately instead of using the rounded averages.

### What I built and why (`brewbuddy.py`)

I measured before choosing. In the baseline, **input tokens were 87% of the cost**, almost all of it the full KB pasted into every prompt. So retrieval was the main lever, and the other two cuts are cheap additions on top.

1. **Skip the LLM when it adds nothing (0 tokens).**
   - **Order-status questions** get a fixed reply: share your order number and I'll hand you to support. The KB itself says order status must go to support, so the LLM can't do better.
   - **Off-topic questions** (IPL, weather…) get a polite fixed redirect.
   - **Questions where no KB entry matches a single word** get "I'm not sure, shall I connect you to support?". I added this after the small model **invented** "we're an online subscription service, no café" for the Bangalore question.
   - Angry customers are **never** given a canned reply, even when it's an order question. A template reply to "worst service, money back NOW" reads as dismissive.
2. **Retrieval: send the top 3 KB entries, not all 20.**
   - BM25 written in plain Python. With 20 entries, embeddings would be a dependency and an API call for no real gain.
   - A tiny stemmer (arrived/arrives → `arriv`).
   - A small table mapping Hinglish and synonyms to KB words (`din` → days, `chalega` → last, `money` → refund).
   - **Medical questions always include `kb-003`** ("consult your doctor"), whatever BM25 ranks.
3. **Model routing.**
   - `gpt-oss-20b` handles simple factual questions.
   - `gpt-oss-120b` handles medical, angry and Hinglish questions, where a mistake costs the most.
   - The router is regex rules, not an LLM classifier. Paying for an LLM call to decide which LLM to call defeats the point, and the rules are easy to read and test.
4. **Two prompt additions.** A language rule makes Hinglish questions get Roman-script Hinglish replies; the baseline answered them in Hindi Devanagari script. A "keep answers short" line was also added. Average output tokens fell 44.5%, though I didn't isolate how much of that came from this line and how much from the smaller model.

### How answers were graded

- **Hand grades** are in `eval/grades.json`, with a note on every borderline call. They are checked against `eval/expected.md`, which was written before any results existed. The grades were drafted by the AI assistant at my request and reviewed by me.
  - **Baseline misses Q6 (IPL).** It says "I'm not sure" and offers support for a cricket question instead of saying it's off-topic.
  - **Mine misses Q8** (Hinglish, "how long does cold brew last in the fridge"). It gives only the opened-bottle answer (7 days). A customer with unopened bottles could throw them away early. The baseline got this one right. This is a cost of the "keep it short" instruction.
  - Hinglish language match (Q8, Q9): baseline 0/2, mine 2/2. This is tracked separately because `expected.md` says replying in Hinglish is "ideal", not required.
- **LLM-as-judge (bonus)**, in `eval/judge.py` with results in `eval/judge_results.json`. `gpt-oss-120b` grades every answer against the same rubric line and gives **13/15 for both** versions. It agrees with the hand grades on 14/15 answers per version, and the 30 gradings cost ₹0.38. Its two disagreements:
  - Baseline Q8: the judge called the "90-day shelf life" made up. **It isn't**: it's in `kb-008`. The judge prompt doesn't include the KB, so it can't verify facts. That's a known limit of my judge.
  - Mine Q2: the judge wanted the exact "2–6 °C". That's fair by the letter of the rubric; I judged it secondary for an "after opening" question.

### Honest caveats

- **One run, 15 questions.** Each question is about 7% of the score, and output varies between runs. In an earlier run of the same code, Q10 left out the "lowest caffeine is instant coffee" part. "14/15 vs 14/15" means *no measurable quality loss*, not *proven equal*.
- **I tuned retrieval while looking at the test questions.** To check for overfitting, I ran the router and retriever on 12 unseen questions. That found a stemming bug with "cancelled", which I fixed. A known miss remains: "subscription" doesn't match "Subscribe" in the KB.
- **Latency is the API time of the successful call only.** Groq's free tier rate-limited the baseline's larger prompts, so wall-clock time including retry waits was 4.38 s for the baseline against 0.41 s for mine. That gap reflects free-tier limits, not model speed, so it isn't in the table.
- **Reasoning effort:** the `gpt-oss` models are reasoning models, and their hidden reasoning tokens are billed as output. Both versions use `reasoning_effort="low"`. With the default setting, a "say hello" prompt used 87 reasoning tokens on 120b and 208 on 20b. Output token counts include reasoning tokens.
- **Provider history.** I started on Gemini and switched to Groq because Gemini's free tier allows only 20 requests per day per model. The details are in `AI_NOTES.md`.

### Bonus: launching in Dubai without copy-pasting everything

Split *what is true everywhere* from *what is true per market*:

- **Per-market config files.** Each market gets a file such as `markets/in.yaml` and `markets/ae.yaml`. It holds currency (₹ / AED), product prices, delivery and shipping times, COD rules, support hours and phone number, active offers, and supported languages (`en`, `hi-Latn` / `en`, `ar`).
- **Tag each KB entry with a scope.** Entries get a field like `markets: [all]` or `markets: [in]`. Brewing, storage, caffeine and health-safety entries are shared. Orders, offers, prices and payments are per market, and their text uses placeholders such as `{currency}{price_6pack}` or `{delivery_days}`, filled in from the market config. Retrieval filters on the customer's market before BM25 runs, so an Indian price can never reach a Dubai customer.
- **One prompt template** with `{brand_market}`, `{currency}` and `{languages}` slots.
- **Language routing per market.** Arabic script is detected with a Unicode-range check and routed to the big model, like Hinglish is today.
- **A separate eval file per market**, for example `eval/questions_ae.txt` with Arabic and AED questions. `compare.py` then reports per market, so a change for Dubai can't silently break India.

Adding a third country then means one config file, a few market-specific KB entries and an eval file, with no code changes.

### What I'd do next with another week

- **A bigger eval set** (about 60 questions, each run 3 times) so a 1-question difference means something, with the judge given the retrieved KB so it can verify facts.
- **Embedding retrieval as a fallback** when BM25 is unsure, for paraphrases like "subscription"/"Subscribe".
- **A semantic cache** for repeated questions; order and brewing questions repeat a lot in real support traffic.
- **A small labelled set for the router**, to measure its precision and recall instead of trusting hand-written rules.
- **Logging** of route, model and retrieved KB IDs per question in production, to spot drift.

---

## Part C: "Where is my order?" tool

An internal web page for the support team. It's Flask + SQLite and needs no API key.

### Run it

```bash
python partc/app.py              # then open http://127.0.0.1:5000
python partc/app.py --reset      # start fresh (undo tickets you closed while testing)
```

On first run it builds `partc/wismo.db` from `partc/data/*.csv`. The CSVs are committed. Run `python partc/generate_data.py` to regenerate them; it's seeded, so you get the same data every time.

### What it does

| Page | What support sees |
|---|---|
| **Search** | One box for **phone, order ID or AWB**. It works out which one you typed, accepts `+91 98765 00011`, `098765-00011` and lower-case `db10231`, and shows **all of that customer's orders, newest first**. The order you searched for is highlighted, and stuck orders get a red badge. |
| **Open tickets** | Each open ticket, longest-waiting first, with the customer's **latest order** and a **suggested reply in an editable box**. Buttons: *Copy*, *Reset* (back to the suggestion) and *Send & close*. Sending saves **exactly what was sent** and whether the agent edited it (`sent_replies` table), then closes the ticket. For customers with several open tickets, a checkbox closes all of them with the one reply. |
| **Flags** | ① Orders **shipped more than 7 days ago and still not delivered**, oldest first, with days since shipping. ② **Customers with more than 1 open ticket**, linked to their tickets. |

**Suggested replies** come from **templates, not an LLM**. Every fact in a reply (dates, courier, AWB, amount) is copied from the order row, so it can't invent a delivery date, and it costs nothing. The template depends on the order's status and what the customer asked:

| Latest order | Customer says | Reply does |
|---|---|---|
| packed | where is it? | "Packed, ships within 1–2 business days, tracking to follow" |
| packed | cancel / refund | "Not shipped yet, so free cancellation, refund in 5–7 days". Agent note: cancel it in the system first |
| shipped (≤ 7 days) | where is it? | Courier, AWB and ship date; "3–7 business days" |
| shipped (≤ 7 days) | cancel / refund | "Already shipped, can't cancel; refuse at delivery for a refund" (kb-015) |
| shipped (> 7 days, **stuck**) | anything | Apologises, says it has been escalated to the courier, offers replacement or refund. Agent note: escalate first |
| delivered | says not received | Gives the delivery date, asks them to check with neighbours, offers a courier investigation |
| delivered | anything else | Gives the delivery date; damaged items must be reported with a photo within 48 h |
| returned | anything | "The courier couldn't deliver and returned it", then offers re-ship or full refund |
| *no order for this phone* | anything | Asks for the order ID or the phone number used at checkout |

Each suggestion also shows **private agent notes** in yellow, never sent to the customer. Examples: "check refund eligibility", "customer has 3 open tickets", "escalate with BlueDart first".

The rules follow the Part B knowledge base: ships in 1–2 days, delivery 3–7 days, cancel only before shipping, refunds in 5–7 days. The "replacement or refund for a lost parcel" promise is **my assumption**, because the KB doesn't cover lost parcels.

### The data

- **Given rows kept as given.** `generate_data.py` keeps the 4 given orders and 2 given tickets and adds **996 orders** (1,000 in total, 440 customers) and **64 tickets** (66 in total: 56 open, 10 closed).
- **Two columns added: `shipped_at` and `delivered_at`.** The "shipped more than 7 days ago" flag can't be computed from `created_at`, because order date isn't ship date. For the 4 given rows I **derived** these values from the KB rule (ships within 1–2 business days). For generated rows the status always follows from the dates, so a "delivered" order always has `created_at < shipped_at < delivered_at ≤ today`.
- **A fixed "today" (`AS_OF` = 27 Nov 2026, 10:00).** The sample data is from late November. With the real clock, every in-transit order would slowly turn "stuck". Change it with `PARTC_AS_OF=2026-12-01T09:00:00`; it's shown in the page header.
- **Edge cases planted on purpose**, so every feature has something to show:
  - 32 stuck shipments.
  - 6 customers chasing with 2–3 open tickets, a day apart and getting angrier.
  - "Delivered but not received" disputes about recent deliveries.
  - Hinglish messages and cancel/refund requests.
  - A ticket from a phone with no orders (T566).
  - Messages match the data: "it's been a week" only appears when the order is a week old.
- **Realistic values.** Prices match the KB (₹540 6-pack…), with ₹49 delivery below ₹499. Pin codes and couriers are real, AWB prefixes match the courier, and every order ID and AWB is unique.

**The tricky given ticket, T502.** Meera says *"I never got my coffee, refund please"*. Her order DB10234 is `returned`: the courier brought it back. The reply doesn't argue or blame her: *"the courier couldn't complete the delivery and returned it to us; we can re-ship at no cost or refund in full"*. Meanwhile **T501** (Asha) correctly uses her **latest** order DB10233 (packed), not her older shipped one.

### Tests

`python -m unittest partc/test_partc.py` runs 28 tests in about 1 second. They cover:
- Search: all three types, phone formats, newest-first ordering for every customer, not-found.
- Both flags, in both directions (everything flagged matches the rule, and everything matching the rule is flagged), plus moving the as-of date.
- Every reply template, including the cancel rules.
- Send: edited vs unedited, double-send, empty reply, closing a customer's other tickets.
- Every page rendering, and the send form.

Two of the tests are **regression tests for bugs found while building this**:
- `test_reply_and_flag_agree_on_stuck`: replies counted whole days while the flag used exact hours, so **DB10660** (shipped 7 days 23 min ago) was flagged stuck but got an "on its way" reply. Both now use a single `is_stuck()`.
- `test_no_python_objects_leak_into_html`: the template `{{ o.items }}` resolved to Python's `dict.items` method, so the Items column showed `<built-in method items…>`. All the other tests passed, and I only found it by reading the rendered page.

### If we had 1 lakh orders, would search still be fast?

**Yes, because of indexes, not because 1 lakh is small.** `python partc/bench.py` builds throw-away databases and times 300 random searches of each kind (median, full `db.search()` call):

| Orders | Indexes | Phone | Order ID | AWB |
|---|---|---|---|---|
| 1,000 | yes | 0.015 ms | 0.015 ms | 0.016 ms |
| **1,00,000** | **yes** | **0.020 ms** | **0.031 ms** | **0.032 ms** |
| 1,00,000 | no | 5.2 ms | 5.2 ms | 26 ms |

*Exact timings change from run to run (a second run gave 0.011–0.018 ms indexed and 5–10 ms unindexed), but the scale doesn't: hundredths of a millisecond with indexes, milliseconds without.*

- **Which index:** a B-tree index (SQLite's default) on each searchable column, so a lookup is O(log n) instead of scanning all n rows. With 100× more data, indexed search got only 1.3–2.1× slower. At 1 lakh orders, the unindexed searches are 170–810× slower than the indexed ones. `EXPLAIN QUERY PLAN` confirms `SEARCH … USING INDEX` instead of `SCAN orders`.
- **Phone:** `(customer_phone, created_at DESC)`, a **composite** index. One index both finds the customer's orders and returns them newest-first, so there's no sort step. Without it, SQLite scans everything and then builds a temporary B-tree to sort.
- **Order ID:** it's the `PRIMARY KEY`, which is already a unique index. The unindexed row still shows 5.2 ms because order-ID search then loads **all of that customer's orders by phone**, which is a full scan without the phone index.
- **AWB:** a `UNIQUE` index. It also stops two orders sharing a tracking number.
- **Flags:** `(status, shipped_at)` for the stuck flag, and `(status, customer_phone)` on tickets for the repeat-ticket flag.
- **Why not a Python dict:** a dict keyed by phone would also be O(1), but it lives in one process's memory, has to be rebuilt from CSV on every restart, needs one dict per search key, and doesn't handle the agent's writes (closing tickets) safely. A database index gives the same speed and persists.
- **At 1 crore+ orders,** or with many agents writing at once, I'd move to Postgres with the same indexes. The schema doesn't change.

### Limitations / next steps

- "Send" records the reply and closes the ticket; it doesn't deliver to WhatsApp or email. That would be the next integration.
- Replies are English only. A Hinglish ticket ("Order kab aayega?") gets an English reply that the agent can edit. Next would be a Hinglish template set, chosen with the same detector as Part B.
- No login or roles. It's meant for a trusted internal network. `app.secret_key` is a placeholder used only for flash messages.
- The stuck threshold is the same 7 days for every pin code. Remote pin codes legitimately take longer, so it should come from per-pin-code delivery estimates.

## Repo map

| Path | What |
|---|---|
| `baseline.py` | Starter code. Changes: `call_llm` filled in, two extra result fields (`api_latency_s`, `retries`), and `encoding="utf-8"` on the results file (the original crashes on Windows when writing ₹) |
| `brewbuddy.py` | The cheaper version |
| `llm.py` | Groq client, retries, prices, `cost_inr()` |
| `kb/` | 20 KB entries (5 given + 15 mine) |
| `eval/` | Questions, rubric, hand grades, `compare.py`, `judge.py` |
| `CLAUDE.md` | Context and rules given to the AI coding tool |
| `partc/` | Support tool: `app.py` (Flask), `db.py` (SQLite + queries), `replies.py` (templates), `generate_data.py`, `bench.py`, `test_partc.py`, `data/` |
| `AI_NOTES.md` | Where the AI went wrong and how it was caught, plus 1 decision made against the AI |
| `ai-logs/` | Raw AI session transcripts (Claude Code `/export`) |
