"""Extract a single JSON object from a model completion."""
from __future__ import annotations

import json
import re


def parse_json_object(text: str) -> dict:
    raw = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if fenced:
        raw = fenced.group(1)
    # Ignore prose like "{example}" but never rescue a nested object from
    # a truncated outer response. Arrays are not valid role responses.
    start = re.search(r'\{\s*["}]|\[\s*[\[{"\]]', raw)
    if start:
        value, end = json.JSONDecoder().raw_decode(raw, start.start())
        if isinstance(value, dict) and not re.search(r'\{\s*["}]|^\s*[}\]]', raw[end:]):
            return value
    raise ValueError("Model output did not contain one complete JSON object.")
