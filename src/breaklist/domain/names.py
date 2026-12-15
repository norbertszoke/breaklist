"""Parsing of roster name cells.

Examples from the roster::

    "ABANGAN, Mary Roxan ## 1013079"
    "ALEKSIEVA, Zoya 0091749"
    "BANDZALADZE, Ana #@ ** 1007011"
    "ARAPI, Maria * 0091179"

The trailing number is the staff ID (leading zeros are kept). Symbol-only tokens
between the name and the ID (``##``, ``**``, ``#@`` …) are markers; they are stored
in a separate field so they can be given a meaning later.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_STAFF_NO = re.compile(r"(?P<no>\d{5,8})\s*$")


@dataclass(frozen=True, slots=True)
class ParsedName:
    full_name: str
    staff_no: str
    markers: str = ""

    @property
    def display(self) -> str:
        return f"{self.full_name} {self.staff_no}"


def parse_roster_name(raw: object) -> ParsedName | None:
    """Name cell → :class:`ParsedName`; ``None`` if there is no staff ID in it."""
    if raw is None:
        return None
    text = " ".join(str(raw).split())
    match = _STAFF_NO.search(text)
    if match is None:
        return None
    rest = text[: match.start()].strip()
    tokens = rest.split()
    markers: list[str] = []
    while tokens and not any(ch.isalnum() for ch in tokens[-1]):
        markers.insert(0, tokens.pop())
    full_name = " ".join(tokens).rstrip(",").strip()
    if not full_name:
        return None
    return ParsedName(full_name=full_name, staff_no=match["no"], markers=" ".join(markers))


def normalize_name(name: str) -> str:
    """``"ABELLO, Janine P."`` and ``"Abello Janine P"`` → ``"ABELLO JANINE P"``
    (upper case, no punctuation, no accents)."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^\w]+", " ", text.upper()).split())


def name_match_rank(query: str, name: str, staff_no: str = "") -> int | None:
    """How well a typed search matches a person, ``None`` = not at all.

    Every typed fragment must be the beginning of one of the name's words – surname or any
    first name, in any order, upper or lower case: "ab" finds ABELLO, "jan" finds Janine,
    "ab ja" finds ABELLO Janine. Digits also match the beginning of the staff ID.
    Rank 0 = the first fragment starts the surname, 1 = it starts another name, 2 = staff ID.
    """
    fragments = normalize_name(query).split()
    if not fragments:
        return None
    words = normalize_name(name).split()
    free = list(words)
    for fragment in fragments:
        hit = next((w for w in free if w.startswith(fragment)), None)
        if hit is None:
            break
        free.remove(hit)
    else:
        return 0 if words and words[0].startswith(fragments[0]) else 1
    digits = query.strip()
    if digits.isdigit() and staff_no.lstrip("0").startswith(digits.lstrip("0") or digits):
        return 2
    return None


def hours_label(markers: str | None, labels: dict[str, str], default: str = "") -> str:
    """The working-time label shown after a name, from its roster markers.

    ``labels`` maps a marker to its label, e.g. ``{"##": "10hr", "#%": "32hr"}``; the first
    marker found in ``markers`` wins (longer markers are tried first). No match → ``default``
    (e.g. "8hr").
    """
    text = markers or ""
    for marker in sorted(labels, key=len, reverse=True):
        if marker and marker in text:
            return labels[marker]
    return default
