# Daily Brew: Tech Intern take-home

- **Part B:** make the Brew Buddy assistant cheaper. Done.
- **Part C:** "Where is my order?" support tool. *(in progress)*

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

*(Coming next.)*

## Repo map

| Path | What |
|---|---|
| `baseline.py` | Starter code. Changes: `call_llm` filled in, two extra result fields (`api_latency_s`, `retries`), and `encoding="utf-8"` on the results file (the original crashes on Windows when writing ₹) |
| `brewbuddy.py` | The cheaper version |
| `llm.py` | Groq client, retries, prices, `cost_inr()` |
| `kb/` | 20 KB entries (5 given + 15 mine) |
| `eval/` | Questions, rubric, hand grades, `compare.py`, `judge.py` |
| `CLAUDE.md` | Context and rules given to the AI coding tool |
| `AI_NOTES.md` | Where the AI went wrong and how it was caught *(to come)* |
| `ai-logs/` | AI session transcripts *(to come)* |
