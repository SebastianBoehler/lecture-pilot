"""Usage and cost of Realtime responses (`response.done`), recorded in `model-usage.jsonl`.

Prices per 1M tokens from the OpenAI pricing page (checked 2026-12-13, docs/voice.md); the
installed genai-prices snapshot does not know the realtime models, so rows carry their own
estimate. Input transcription is billed per minute (its own usage on each completed
transcription event, `record_transcription`).
"""

from __future__ import annotations

PRICES = {  # USD per 1M tokens
    "gpt-realtime-2.1": {
        "audio_in": 32.0, "audio_cached": 0.40, "audio_out": 64.0,
        "text_in": 4.0, "text_cached": 0.40, "text_out": 24.0,
        "image_in": 5.0, "image_cached": 0.50,
    },
    "gpt-realtime-2.1-mini": {
        "audio_in": 10.0, "audio_cached": 0.30, "audio_out": 20.0,
        "text_in": 0.60, "text_cached": 0.06, "text_out": 2.40,
        "image_in": 0.80, "image_cached": 0.08,
    },
}  # fmt: skip


def _int(value) -> int:
    return value if isinstance(value, int) and value >= 0 else 0


def usage_fields(usage: dict | None) -> dict | None:
    """Flat token counts of one `response.done` usage object, or None without usage."""
    if not isinstance(usage, dict) or not isinstance(usage.get("input_tokens"), int):
        return None
    given = usage.get("input_token_details") or {}
    cached = given.get("cached_tokens_details") or {}
    out = usage.get("output_token_details") or {}
    return {
        "input_tokens": _int(usage.get("input_tokens")),
        "output_tokens": _int(usage.get("output_tokens")),
        "total_tokens": _int(usage.get("total_tokens")),
        "cached_input_tokens": _int(given.get("cached_tokens")),
        "input_text_tokens": _int(given.get("text_tokens")),
        "input_audio_tokens": _int(given.get("audio_tokens")),
        "input_image_tokens": _int(given.get("image_tokens")),
        "cached_text_tokens": _int(cached.get("text_tokens")),
        "cached_audio_tokens": _int(cached.get("audio_tokens")),
        "cached_image_tokens": _int(cached.get("image_tokens")),
        "output_text_tokens": _int(out.get("text_tokens")),
        "output_audio_tokens": _int(out.get("audio_tokens")),
    }


def estimate_usd(model: str, fields: dict) -> float | None:
    """Tokens the breakdown does not account for are priced as fresh audio, the dearest
    rate: an incomplete usage object never prices below what it may have cost."""
    price = PRICES.get(model)
    if price is None:
        return None
    given_in = sum(fields[f"input_{k}_tokens"] for k in ("text", "audio", "image"))
    given_out = fields["output_text_tokens"] + fields["output_audio_tokens"]
    total = max(0, fields["input_tokens"] - given_in) * price["audio_in"]
    total += max(0, fields["output_tokens"] - given_out) * price["audio_out"]
    for kind in ("text", "audio", "image"):
        cached = fields[f"cached_{kind}_tokens"]
        fresh = max(0, fields[f"input_{kind}_tokens"] - cached)
        total += fresh * price[f"{kind}_in"] + cached * price[f"{kind}_cached"]
    total += fields["output_text_tokens"] * price["text_out"]
    total += fields["output_audio_tokens"] * price["audio_out"]
    return round(total / 1_000_000, 8)


def record_response(recorder, model: str, call_id: str, response: dict) -> dict | None:
    """Record one finished response (sync; call from a worker thread). Returns the fields."""
    fields = usage_fields(response.get("usage"))
    if recorder is None:
        return fields
    row = {
        "model": f"openai/{model}",
        "stage": "study.voice",
        "request_id": str(response.get("id") or call_id),
        "call_id": call_id,
        "attempt": 1,
        "status": str(response.get("status") or "unknown"),
    }
    if fields is None:
        recorder.record(**row, total_tokens=None, estimated_cost_usd=None)
        return None
    recorder.record(**row, **fields, estimated_cost_usd=estimate_usd(model, fields))
    return fields


TRANSCRIBE_USD_PER_MINUTE = {"gpt-live-transcribe": 0.017}


def transcription_usd(model: str, usage: dict | None) -> float | None:
    """Cost of one input transcription, or None when its usage cannot be priced."""
    rate = TRANSCRIBE_USD_PER_MINUTE.get(model)
    if rate is None or not isinstance(usage, dict) or usage.get("type") != "duration":
        return None
    seconds = usage.get("seconds")
    if not isinstance(seconds, int | float) or seconds < 0:
        return None
    return round(seconds / 60 * rate, 8)


def record_transcription(recorder, call_id: str, item_id: str, usage: dict | None):
    """Record one learner-turn transcription (sync). Returns its cost, or None if unknown."""
    from lecturepilot.llm.realtime import TRANSCRIBE_MODEL

    cost = transcription_usd(TRANSCRIBE_MODEL, usage)
    if recorder is not None:
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        recorder.record(
            model=f"openai/{TRANSCRIBE_MODEL}",
            stage="study.voice",
            request_id=item_id,
            call_id=call_id,
            attempt=1,
            status="completed",
            total_tokens=tokens if isinstance(tokens, int) else None,
            audio_seconds=usage.get("seconds") if isinstance(usage, dict) else None,
            estimated_cost_usd=cost,
        )
    return cost
