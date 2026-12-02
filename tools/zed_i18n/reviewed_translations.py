"""Human-confirmed translations that AI runs must not change.

`translations/reviewed/<language>.json` maps a catalog source key to
`{"reviewed_in": <where it was confirmed>, "value": <final translation>}`.
`validate` fails when the final translation differs from `value`.
`prepare-translation` leaves these keys out of agent batches. `merge-translation`
ignores agent results for them and writes `value` for every accepted ledger key,
so it also restores a value that is missing or was edited in the final
translation alone. A person changes a confirmed translation by updating this
ledger and the final translation together.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path


REVIEWED_FIELDS = frozenset({"reviewed_in", "value"})


@dataclass(frozen=True)
class ReviewedTranslation:
    value: str
    reviewed_in: str


def reviewed_translations_path(root: Path, language: str) -> Path:
    return root / "translations" / "reviewed" / f"{language}.json"


def load_reviewed_translations(root: Path, language: str) -> dict[str, ReviewedTranslation]:
    path = reviewed_translations_path(root, language)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected an object keyed by source string")

    entries: dict[str, ReviewedTranslation] = {}
    for source, entry in data.items():
        if not isinstance(entry, dict) or set(entry) != REVIEWED_FIELDS:
            raise ValueError(f"{path}: {source!r} must have exactly 'reviewed_in' and 'value'")
        value = entry["value"]
        reviewed_in = entry["reviewed_in"]
        if not isinstance(value, str) or not value:
            raise ValueError(f"{path}: {source!r} needs a non-empty string 'value'")
        if not isinstance(reviewed_in, str) or not reviewed_in.strip():
            raise ValueError(f"{path}: {source!r} needs a non-empty string 'reviewed_in'")
        entries[source] = ReviewedTranslation(value=value, reviewed_in=reviewed_in)
    return entries
