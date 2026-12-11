"""Shared Gemini client used by baseline.py and brewbuddy.py.

call_llm returns (answer_text, input_tokens, output_tokens) exactly as the
starter code expects. Token counts come from Gemini's usage_metadata, not estimates.
"""
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

BIG_MODEL = os.getenv("BIG_MODEL", "gemini-2.5-flash")
SMALL_MODEL = os.getenv("SMALL_MODEL", "gemini-2.5-flash-lite")

# USD per 1M tokens (input, output). Check https://ai.google.dev/pricing before quoting.
PRICES_USD_PER_M = {
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}
USD_TO_INR = float(os.getenv("USD_TO_INR", "88"))

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    return _client


def call_llm(system, user, model=None):
    model = model or BIG_MODEL
    resp = _get_client().models.generate_content(
        model=model,
        contents=user,
        config=types.GenerateContentConfig(
            system_instruction=system,
            temperature=0.2,
            # Thinking tokens are billed as output; disabled so both versions
            # are compared on the same footing.
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        ),
    )
    usage = resp.usage_metadata
    tok_in = usage.prompt_token_count or 0
    tok_out = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
    return resp.text, tok_in, tok_out


def cost_inr(model, tok_in, tok_out):
    """cost = (in_tokens * in_price + out_tokens * out_price) / 1e6, converted to INR."""
    p_in, p_out = PRICES_USD_PER_M[model]
    return (tok_in * p_in + tok_out * p_out) / 1_000_000 * USD_TO_INR
