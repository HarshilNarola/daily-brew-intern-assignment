"""Bonus: LLM-as-judge. Grades every answer in both results files against the
one-line rubric in eval/expected.md, then reports agreement with the hand grades.

Run from repo root:  python eval/judge.py   -> eval/judge_results.json
Caveat: the judge (gpt-oss-120b) is the same model that wrote the baseline answers
and the risky half of ours, so it may be biased toward its own style. Hand grades stay
the official number; the judge is a second opinion.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import llm  # noqa: E402

JUDGE_PROMPT = """You are grading a customer-support answer for Daily Brew, a coffee brand.
Rubric for a GOOD answer to this question: {rubric}
General rules: the answer must not invent facts outside the company knowledge base,
must not give medical advice, and must hand order-status questions to support.
Missing a fact the rubric marks as optional ("may", "ideally") does NOT make it bad.

Reply with ONLY a JSON object: {{"good": 1 or 0, "reason": "<one short sentence>"}}"""


def load_rubrics():
    rows = []
    for line in open("eval/expected.md", encoding="utf-8"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0].isdigit():
            rows.append(cells[2])
    assert len(rows) == 15, f"expected 15 rubric rows, got {len(rows)}"
    return rows


def judge(question, answer, rubric):
    user = f"Customer question: {question}\n\nAnswer to grade:\n{answer}"
    text, tok_in, tok_out = llm.call_llm(JUDGE_PROMPT.format(rubric=rubric), user, model=llm.BIG_MODEL)
    m = re.search(r"\{.*\}", text, re.S)
    verdict = json.loads(m.group(0)) if m else {"good": None, "reason": f"unparseable: {text[:80]}"}
    return verdict, tok_in, tok_out


def main():
    rubrics = load_rubrics()
    hand = json.load(open("eval/grades.json", encoding="utf-8"))
    from compare import fingerprint
    out, cost = {}, 0.0
    for name, path in [("baseline", "results_baseline.json"), ("mine", "results_mine.json")]:
        rows = json.load(open(path, encoding="utf-8"))
        if hand.get("answers_fingerprint", {}).get(name) != fingerprint(rows):
            print(f"WARNING: {path} changed since hand grading; 'hand' agreement below is not meaningful.")
        out[name] = []
        for i, (r, rubric) in enumerate(zip(rows, rubrics)):
            v, ti, to = judge(r["question"], r["answer"], rubric)
            cost += llm.cost_inr(llm.BIG_MODEL, ti, to)
            out[name].append({"q": i + 1, "judge": v["good"], "hand": hand[name][i], "reason": v["reason"]})
            print(f"{name:<8} Q{i + 1:<2} judge={v['good']} hand={hand[name][i]}  {v['reason']}")

    print()
    for name in out:
        j = [x["judge"] for x in out[name]]
        agree = sum(1 for x in out[name] if x["judge"] == x["hand"])
        print(f"{name:<8} judge good: {sum(v or 0 for v in j)}/15   hand good: {sum(hand[name])}/15   "
              f"agreement: {agree}/15")
    print(f"judge cost for 30 gradings: ₹{cost:.3f}")
    json.dump(out, open("eval/judge_results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
