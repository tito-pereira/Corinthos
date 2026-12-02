# SPDX-License-Identifier: MPL-2.0
"""Normalize explicitly scoped usage without inventing missing measurements."""

TOKEN_FIELDS = ("input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens")


def normalize_usage(
    *,
    request_id,
    provider,
    model,
    input_tokens=None,
    output_tokens=None,
    source="reported",
    scope="call",
    session_id=None,
    cached_tokens=None,
    reasoning_tokens=None,
):
    if source not in {"reported", "estimated", "unknown"}:
        raise ValueError("Unsupported usage provenance.")
    if scope not in {"call", "run", "session"}:
        raise ValueError("Unsupported usage scope.")
    for label, value in (("request_id", request_id), ("provider", provider)):
        if not isinstance(value, str) or not value or len(value) > 256:
            raise ValueError(f"Invalid usage {label}.")
    for value in (model, session_id):
        if value is not None and (not isinstance(value, str) or len(value) > 256):
            raise ValueError("Invalid optional usage identity.")
    values = dict(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        reasoning_tokens=reasoning_tokens,
    )
    if any(
        value is not None and (type(value) is not int or value < 0) for value in values.values()
    ):
        raise ValueError("Token counts must be nonnegative integers or unknown.")
    if source == "unknown":
        values = dict.fromkeys(TOKEN_FIELDS)
    return dict(
        request_id=request_id,
        provider=provider,
        model=model,
        source=source,
        scope=scope,
        session_id=session_id,
        **values,
    )


def summarize_usage(observations):
    calls = [row for row in observations if row["scope"] == "call"]
    result = {
        "call_count": len(calls),
        "summaries": [row for row in observations if row["scope"] != "call"],
    }
    for source in ("reported", "estimated"):
        selected = [row for row in calls if row["source"] == source]
        totals = {}
        for field in TOKEN_FIELDS:
            known = [row[field] for row in selected if row[field] is not None]
            totals[field] = sum(known) if known else None
        parts = [
            totals[field]
            for field in ("input_tokens", "output_tokens")
            if totals[field] is not None
        ]
        totals["total_tokens"] = sum(parts) if parts else None
        totals["calls"] = len(selected)
        totals["partial_calls"] = sum(
            row["input_tokens"] is None or row["output_tokens"] is None for row in selected
        )
        result[source] = totals
    result["unknown_calls"] = sum(row["source"] == "unknown" for row in calls)
    result["complete"] = bool(calls) and all(
        row["source"] == "reported"
        and row["input_tokens"] is not None
        and row["output_tokens"] is not None
        for row in calls
    )
    return result
