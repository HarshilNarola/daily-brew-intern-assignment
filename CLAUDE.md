# CLAUDE.md: project context for AI coding tools

Take-home for "Daily Brew", a made-up D2C coffee brand. Doing **Part B** (make the Brew Buddy assistant cheaper) and **Part C** (a "Where is my order?" support tool).

## Structure
- `kb/`: one YAML file per knowledge-base entry (`kb-001.yaml` …). Fields: `id`, `topic`, `text`.
- `baseline.py`: the starter code from the assignment. **Do not refactor it.** Only `call_llm` is filled in. It is the baseline we compare against.
- `llm.py`: the shared Groq client (`call_llm`), model names, the price table and `cost_inr`.
- `brewbuddy.py`: the cheaper version (retrieval, routing, skipping the LLM where possible).
- `eval/questions.txt` (15 questions), `eval/expected.md` (what a good answer needs), `eval/` scripts that compare runs.
- `partc/`: the Flask + SQLite support tool for "Where is my order?" (`app.py`, `db.py`, `replies.py`, `generate_data.py`, `bench.py`, `test_partc.py`). It needs no API key. Run the tests with `python -m unittest partc/test_partc.py`.
- `ai-logs/`: exported AI session transcripts.

## How to run
```
pip install -r requirements.txt
cp .env.example .env   # add GROQ_API_KEY
python baseline.py     # -> results_baseline.json
python brewbuddy.py    # -> results_mine.json
```

## Conventions
- Python 3.11+, standard library first; the only dependencies are `httpx`, `python-dotenv` and `flask`.
- Always open files with `encoding="utf-8"`. This is Windows, and the KB contains ₹ and °.
- Token counts must come from the API's `usage` field, never from estimates.
- Every cost number goes through `llm.cost_inr()` so the formula stays in one place.

## Do not
- Do not commit `.env` or any API key.
- Do not change `kb/` or `eval/questions.txt` after a measured run without rerunning **both** versions.
- Do not make up numbers in the README. Every number must come from a results JSON in the repo.
- Do not let Brew Buddy give medical advice or invent order status. Order questions are handed over to support.
