"""Shared LLM client (Groq, OpenAI-compatible API) used by baseline.py and brewbuddy.py.

call_llm returns (answer_text, input_tokens, output_tokens) exactly as the
starter code expects. Token counts come from the API's `usage` field, not estimates.

History: started on Gemini, switched to Groq because Gemini's free tier allows only
20 requests/day per model (see AI_NOTES.md).
"""
import os
import sys
import time

import httpx
from dotenv import load_dotenv

# override=True: .env wins over old values a terminal may still remember (e.g. a previous USD_TO_INR).
load_dotenv(override=True)

API_URL = "https://api.groq.com/openai/v1/chat/completions"
BIG_MODEL = os.getenv("BIG_MODEL", "openai/gpt-oss-120b")
SMALL_MODEL = os.getenv("SMALL_MODEL", "openai/gpt-oss-20b")

# USD per 1M tokens (input, output), Groq on-demand pricing.
# Checked against Groq's own model pricing table on 12 Dec 2026.
# (Llama 3.x models were not available on our key: enterprise-only since Aug 2026.)
PRICES_USD_PER_M = {
    "openai/gpt-oss-120b": (0.33, 0.71),
    "openai/gpt-oss-20b": (0.17, 0.36),
}
USD_TO_INR = float(os.getenv("USD_TO_INR", "92.40"))

# Stats for the most recent call_llm(), so runners can report honest latency:
# wall-clock latency includes retry waits caused by our flaky network / 5xx,
# api_latency_s is only the attempt that succeeded.
last_call = {"retries": 0, "api_latency_s": 0.0}

_client = None


def _get_client():
    global _client
    if _client is None:
        key = os.getenv("GROQ_API_KEY", "")
        if not key or key == "your-key-here":
            sys.exit("GROQ_API_KEY is missing: copy .env.example to .env and paste your key "
                     "(free at https://console.groq.com/keys).")
        _client = httpx.Client(timeout=60, headers={"Authorization": f"Bearer {key}"})
    return _client


class RateLimited(Exception):
    pass


def call_llm(system, user, model=None, retries=8):
    """Retries dropped connections, 5xx and per-minute 429s. Fails fast on other errors."""
    model = model or BIG_MODEL
    for attempt in range(retries):
        try:
            t0 = time.time()
            result = _call_once(system, user, model)
            last_call.update(retries=attempt, api_latency_s=round(time.time() - t0, 2))
            return result
        except httpx.TransportError as e:
            err, wait = e, min(2 ** attempt, 30)
        except RateLimited as e:
            err, wait = e, e.args[1]
            if wait > 60:  # daily quota: retrying is pointless, fail fast
                raise
        except httpx.HTTPStatusError as e:
            if e.response.status_code < 500:
                raise
            err, wait = e, min(2 ** attempt, 30)
        print(f"  [retry {attempt + 1}/{retries} in {wait:.0f}s: {type(err).__name__}]", file=sys.stderr)
        time.sleep(wait)
    raise err


def _call_once(system, user, model):
    resp = _get_client().post(API_URL, json={
        "model": model,
        "temperature": 0.2,
        # gpt-oss are reasoning models; reasoning tokens are billed as output.
        # Default effort spent 87 (120b) / 208 (20b) reasoning tokens on "say hello";
        # "low" spends ~8. Same setting for both versions so the comparison is fair.
        "reasoning_effort": "low",
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    })
    if resp.status_code == 429:
        raise RateLimited(resp.text[:300], float(resp.headers.get("retry-after", 5)))
    resp.raise_for_status()
    data = resp.json()
    usage = data["usage"]
    # completion_tokens already INCLUDES reasoning tokens, so cost is correct.
    last_call["reasoning_tokens"] = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
    return data["choices"][0]["message"]["content"], usage["prompt_tokens"], usage["completion_tokens"]


def cost_inr(model, tok_in, tok_out):
    """cost = (in_tokens * in_price + out_tokens * out_price) / 1e6, converted to INR."""
    p_in, p_out = PRICES_USD_PER_M[model]
    return (tok_in * p_in + tok_out * p_out) / 1_000_000 * USD_TO_INR
