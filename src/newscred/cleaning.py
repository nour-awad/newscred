"""Data cleaning and validation helpers used by the CSV/JSON → RDF pipeline.

Every rejected or modified record is logged in a CleaningLog so the build report shows exactly what happened.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlparse

# Free-text fact-checker ratings → NewsCred VerdictCategory local names.
VERDICT_MAP = {
    "true": "True", "correct": "True", "accurate": "True",
    "mostly true": "MostlyTrue", "mostly accurate": "MostlyTrue", "mostly correct": "MostlyTrue",
    "half true": "Mixture", "mixture": "Mixture", "mixed": "Mixture",
    "mostly false": "MostlyFalse", "exaggerated": "MostlyFalse", "misleading": "MostlyFalse",
    "false": "False", "fabricated": "False", "pants on fire": "False", "no evidence; false": "False",
    "unproven": "Unproven", "unsupported": "Unproven", "unverified": "Unproven",
}
VERDICTS = {"True", "MostlyTrue", "Mixture", "MostlyFalse", "False", "Unproven"}
BIAS = {"Left", "LeanLeft", "Center", "LeanRight", "Right"}
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@dataclass
class CleaningLog:
    accepted: dict[str, int] = field(default_factory=dict)
    fixes: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)

    def accept(self, table: str) -> None:
        self.accepted[table] = self.accepted.get(table, 0) + 1

    def fix(self, table: str, rid: str, message: str) -> None:
        self.fixes.append(f"{table}/{rid}: {message}")

    def reject(self, table: str, rid: str, message: str) -> None:
        self.rejected.append(f"{table}/{rid}: {message}")

    def as_dict(self) -> dict:
        return {"accepted": self.accepted, "fixes": self.fixes, "rejected": self.rejected}


def clean_text(value) -> str:
    """Trim, collapse internal whitespace and apply Unicode NFC normalisation (important for Arabic labels)."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    return re.sub(r"\s+", " ", text).strip()


def split_list(value) -> list[str]:
    return [item for item in (clean_text(v) for v in clean_text(value).split(";")) if item]


def is_slug(value: str) -> bool:
    return bool(SLUG_RE.match(value))


def parse_datetime(value) -> datetime | None:
    """Accept ISO 8601 dates or date-times; return an aware UTC datetime or None if invalid."""
    text = clean_text(value)
    if not text:
        return None
    try:
        if len(text) == 10:
            return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def is_http_url(value) -> bool:
    parsed = urlparse(clean_text(value))
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def normalize_verdict(reported: str, normalized: str | None = None) -> str | None:
    """Prefer an explicit normalised value; otherwise map the fact-checker's own wording."""
    explicit = clean_text(normalized)
    if explicit:
        return explicit if explicit in VERDICTS else None
    return VERDICT_MAP.get(clean_text(reported).lower())


def to_bool(value) -> bool:
    return clean_text(value).lower() in {"true", "1", "yes"}
