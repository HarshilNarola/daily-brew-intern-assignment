# AI_NOTES: working with the AI coding tool

The tool was Claude Code. I directed it and it wrote most of the code. The rule I worked by: **don't trust green tests or a nice-looking number; read the actual output.** Most of what went wrong below was caught by reading what the code produced, not by the tests.

## 3 places the AI got it wrong, and how it was caught and fixed

### 1. Part B: the cheaper bot invented facts when retrieval found nothing
- **What happened:** the first version of `brewbuddy.py` always called the LLM, even when BM25 matched **zero** KB entries. For *"Do you have a physical cafe in Bangalore?"* the small model got an empty knowledge base and answered *"We don't have a physical café… Daily Brew is an online subscription service"*. Neither fact is in the KB. The baseline had correctly said "I'm not sure".
- **How it was caught:** by reading all 15 answers against `eval/expected.md` instead of stopping at the cost table. The cost had already dropped 79%, and that number alone looked like success.
- **Fix:** if no KB entry matches, skip the LLM and give a fixed "I'm not sure, shall I connect you to support?" reply. That's safer and also cheaper. In the final run Q15 is correct, and it costs 0 tokens.

### 2. Part C: 27 passing tests, but the page showed `<built-in method items of dict object>`
- **What happened:** the templates used `{{ o.items }}` to show an order's items. In Jinja, `o.items` on a Python dict finds the dict's own `.items()` **method** before the `"items"` key. So the Items column on the Search and Tickets pages printed a Python object instead of "Cold Brew 6-pack x1".
- **How it was caught:** all 27 tests passed, because they only checked order IDs and status codes. The bug was found by starting the real app and **reading the rendered HTML**.
- **Fix:** `{{ o['items'] }}`, plus a regression test (`test_no_python_objects_leak_into_html`) that fails if any page contains `built-in method` or `object at 0x`.

### 3. Stating "facts" without checking them: models, prices and README numbers
- **What happened:** the AI repeatedly wrote things from memory as if they were checked:
  - It picked `gemini-2.5-flash`, which Google no longer offers to new users (a 404).
  - It looked up a price for "Gemini 3.5 Flash", but the quota error showed that name is actually served by `gemini-3.6-flash`, so the price was for the wrong model.
  - In the README it claimed input tokens were **94%** of the baseline's cost. That came from an earlier run with older prices; the real figure for the committed data is **87%**.
- **How it was caught:** the 404 and quota errors exposed the model problems. For the README, every number was re-computed with a script from the committed `results_*.json` before committing. That also caught three more wrong claims in the Part C section: a ticket ID that changed when the data was regenerated, a test time, and benchmark ratios.
- **Fix:** model names come from listing the models the API key can actually use. Prices sit in one table in `llm.py` marked "verify". Every README number is either printed by a script (`eval/compare.py`, `partc/bench.py`) or checked against one.

### Other catches, briefly

| What the AI did | How it was caught | Fix |
|---|---|---|
| Replies counted whole days (`.days > 7`) while the flag used exact hours, so **DB10660** (shipped 7 days 23 min ago) was flagged stuck but told the customer "on its way" | Looking for data in the 7–8 day gap the test should cover | One shared `is_stuck()` and a regression test |
| A "please cancel and refund" on a shipped order got *"good news, your order is on its way!"* | Reading one suggested reply per ticket type as a support agent would | Cancel/refund replies follow the KB rule (cancel before shipping, refuse at delivery after) |
| The Hinglish prompt fix made an **English** question get a Hindi-script answer (Q14) | Reading the full run | Rewrote the language rule and checked it 3 times |
| Retrieval missed the right KB entry for 3 of the 15 questions ("arrived" ≠ "arrives", "pin codes" matched "discount code") | A **dry run of retrieval before spending any API calls** | Small stemmer and synonym table |
| Tuning retrieval on the test questions risked overfitting | Ran the router on 12 **unseen** questions | Found and fixed a "cancelled" stemming bug. "subscription" vs "Subscribe" is still a known miss |
| `compare.py` would show the old "14/15" grades after a rerun, against answers nobody had graded | A fresh-clone audit that reran everything | Grades store a fingerprint of the answers; the table shows "regrade needed" when it doesn't match |
| Retry logic kept retrying a **daily** quota error that said "retry in 20 h" | Reading the retry log | Fail immediately on daily quotas |
| Generated tickets said "it's been a week" about 2-day-old orders, and chaser tickets all had the same timestamp | Reading the generated tickets | Ticket times and messages follow the order's age |
| The AI tried to stop its test server with `taskkill /IM python.exe`, which would kill **every** Python process on the machine | The tool's permission check blocked it | Stop only the process listening on port 5000 |

## 1 decision I made against the AI's suggestion

**I switched to Groq (free) instead of enabling Gemini billing, which the AI recommended.**

Gemini's free tier turned out to allow only 20 requests per day per model. The AI recommended adding a card for the paid tier, arguing that a full run would cost under ₹5 and no code would need to change. I chose to move to Groq's free tier instead:

- **Iteration speed matters more than one clean run.** This project needed many reruns: baseline, my version, fixes, the judge, fresh-clone checks. 20 requests a day would have stopped me again, and spending money to work around a quota felt like the wrong fix.
- **A reviewer can run it for free.** Anyone cloning the repo only needs a free Groq key, not a billing account.
- **The switch was cheap** because all LLM calls go through one function, `llm.call_llm`.

It had consequences. Groq's Llama models turned out to be unavailable on my key, so I used `gpt-oss-120b` / `gpt-oss-20b`, which are reasoning models. That needed `reasoning_effort="low"` to stop hidden reasoning tokens inflating output cost: the default effort spent up to 208 tokens on a "say hello" prompt.
