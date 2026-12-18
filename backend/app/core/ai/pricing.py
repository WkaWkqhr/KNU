from __future__ import annotations

# Official GPT-6.3 Astra standard pricing (USD per 1M tokens)
# Source: https://developers.openai.com/api/docs/models/gpt-6.3-astra
SHORT_CONTEXT_THRESHOLD_TOKENS = 272_000

PRICING_SHORT_USD_PER_1M = {
    "input": 8.0,
    "cached_input": 0.40,
    "cache_write_30m": 10.0,   # 1.25x uncached input
    "cache_write_12h": 20.0,   # 2.50x uncached input
    "output": 40.0,
}

PRICING_LONG_USD_PER_1M = {
    "input": 16.0,
    "cached_input": 0.80,
    "cache_write_30m": 20.0,   # 1.25x uncached input
    "cache_write_12h": 40.0,   # 2.50x uncached input
    "output": 60.0,
}


def estimate_astra_cost_usd(
    input_tokens: int,
    output_tokens: int,
    cached_input_tokens: int = 0,
    cache_write_30m_tokens: int = 0,
    cache_write_12h_tokens: int = 0,
) -> float:
    """Compute estimated USD cost from Responses API token usage (including prompt cache reads & writes)."""
    total_input = max(0, int(input_tokens))
    cached = max(0, min(int(cached_input_tokens), total_input))
    remaining = total_input - cached
    write_30m = max(0, min(int(cache_write_30m_tokens), remaining))
    remaining -= write_30m
    write_12h = max(0, min(int(cache_write_12h_tokens), remaining))
    uncached = max(0, remaining - write_12h)
    output = max(0, int(output_tokens))

    rates = (
        PRICING_LONG_USD_PER_1M
        if total_input > SHORT_CONTEXT_THRESHOLD_TOKENS
        else PRICING_SHORT_USD_PER_1M
    )
    cost = (
        (uncached / 1_000_000.0) * rates["input"]
        + (cached / 1_000_000.0) * rates["cached_input"]
        + (write_30m / 1_000_000.0) * rates["cache_write_30m"]
        + (write_12h / 1_000_000.0) * rates["cache_write_12h"]
        + (output / 1_000_000.0) * rates["output"]
    )
    return round(cost, 6)
