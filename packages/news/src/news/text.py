"""Arabic/English text normalisation used for matching — never for storage.

Stored text is always verbatim. These functions produce a *matching key*:
Arabic diacritics and tatweel removed, alef/ya/ta-marbuta variants folded,
Arabic-Indic digits mapped to Western ones (via ``filings.numerals``), case
folded and whitespace collapsed. Two headlines that differ only in those ways
compare equal; nothing else is changed.
"""

from __future__ import annotations

import re
import unicodedata

from filings.numerals import normalise_digits

__all__ = ["canonical_url", "matching_key", "shingles", "jaccard"]

_DIACRITICS = re.compile(r"[ً-ْٰـ]")   # harakat, dagger alef, tatweel
_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})
_SPACE = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def matching_key(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text)
    folded = _DIACRITICS.sub("", folded).translate(_FOLD)
    folded = normalise_digits(folded).casefold()
    folded = _PUNCT.sub(" ", folded)
    return _SPACE.sub(" ", folded).strip()


def shingles(text: str, size: int = 4) -> frozenset[str]:
    key = matching_key(text).replace(" ", "")
    if len(key) <= size:
        return frozenset({key}) if key else frozenset()
    return frozenset(key[i:i + size] for i in range(len(key) - size + 1))


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


_TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|ref$|ocid$)")


def canonical_url(url: str) -> str:
    """Scheme and host lower-cased, fragment and tracking parameters dropped,
    trailing slash removed. Two links to one article compare equal."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not _TRACKING.match(k)]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path,
                       urlencode(sorted(query)), ""))
