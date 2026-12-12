"""Build the baseline-vs-mine comparison table from the results JSON files.

Run from the repo root:  python eval/compare.py
Cost formula (per question):
    cost_inr = (input_tokens * input_price + output_tokens * output_price) / 1,000,000 * USD_TO_INR
with prices from llm.PRICES_USD_PER_M for the model that actually answered.
Skipped questions (no LLM call) cost 0 and count in the averages: that is the real
per-question cost a customer stream would see.
"""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import llm  # noqa: E402

GRADES_FILE = "eval/grades.json"  # hand grades: {"baseline": [1,0,...], "mine": [...]}


def load(path):
    return json.load(open(path, encoding="utf-8"))


def fingerprint(rows):
    """Identifies exactly which answers were graded (see eval/grades.json)."""
    return hashlib.sha256("\n".join(r["answer"] for r in rows).encode("utf-8")).hexdigest()[:16]


def summarise(rows, default_model):
    n = len(rows)
    cost = sum(llm.cost_inr(r.get("model", default_model) or default_model, r["input_tokens"], r["output_tokens"])
               if r.get("route", "llm") == "llm" else 0.0 for r in rows)
    llm_rows = [r for r in rows if r.get("route", "llm") == "llm"]
    return {
        "avg_in": sum(r["input_tokens"] for r in rows) / n,
        "avg_out": sum(r["output_tokens"] for r in rows) / n,
        "cost_per_1000": cost / n * 1000,
        "avg_api_latency": sum(r["api_latency_s"] for r in rows) / n,
        "avg_wall_latency": sum(r["latency_s"] for r in rows) / n,
        "llm_calls": len(llm_rows),
        "big_calls": sum(1 for r in llm_rows if (r.get("model") or default_model) == llm.BIG_MODEL),
    }


def main():
    base, mine = load("results_baseline.json"), load("results_mine.json")
    grades = load(GRADES_FILE) if os.path.exists(GRADES_FILE) else {}
    s_base, s_mine = summarise(base, llm.BIG_MODEL), summarise(mine, llm.BIG_MODEL)

    rows_by_name = {"baseline": base, "mine": mine}

    def good(name):
        g = grades.get(name)
        if not g:
            return "(grade me)"
        # Hand grades only apply to the exact answers that were graded. After a rerun
        # the answers change, and showing old grades would be misleading.
        if grades.get("answers_fingerprint", {}).get(name) != fingerprint(rows_by_name[name]):
            return "regrade needed"
        return f"{sum(g)}/{len(g)}"

    print("| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) "
          "| Avg latency (s) | Good answers (out of 15) |")
    print("|---|---|---|---|---|---|")
    for name, s in [("Baseline", s_base), ("Mine", s_mine)]:
        print(f"| {name} | {s['avg_in']:.0f} | {s['avg_out']:.0f} | {s['cost_per_1000']:.2f} "
              f"| {s['avg_api_latency']:.2f} | {good(name.lower())} |")

    print(f"\nCost reduction: {(1 - s_mine['cost_per_1000'] / s_base['cost_per_1000']) * 100:.1f}%  "
          f"| input tokens: -{(1 - s_mine['avg_in'] / s_base['avg_in']) * 100:.1f}%")
    print(f"LLM calls: baseline {s_base['llm_calls']} (all big) | mine {s_mine['llm_calls']} "
          f"({s_mine['big_calls']} big, {s_mine['llm_calls'] - s_mine['big_calls']} small, "
          f"{len(mine) - s_mine['llm_calls']} skipped)")
    print(f"Latency = API time of the successful call only. Wall-clock incl. rate-limit retries: "
          f"baseline {s_base['avg_wall_latency']:.2f}s, mine {s_mine['avg_wall_latency']:.2f}s")

    prices = ", ".join(f"{m.replace('openai/', '')} ${i}/${o}" for m, (i, o) in llm.PRICES_USD_PER_M.items())
    print(f"Rates used: 1 USD = ₹{llm.USD_TO_INR:.2f} | input/output per 1M tokens: {prices}")

    print("\nPer question (mine):")
    for i, (b, m) in enumerate(zip(base, mine), 1):
        model = (m.get("model") or "-").replace("openai/", "")
        print(f"Q{i:<2} {m['route']:<15} {model:<13} {m['input_tokens']:>5} in (baseline {b['input_tokens']})  "
              f"{m['question'][:45]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
