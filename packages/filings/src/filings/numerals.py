"""Read a number out of Egyptian filing text, or admit that you cannot.

This component exists because of a measured failure. On the Atlas filing
(``344385_1.pdf``), tesseract recovered the Arabic labels almost perfectly and
**zero of twelve figures**. A figure such as ``٤,٨١٢,٤٥٠`` came back as
``E,A)Y,Eoe`` in one column and ``E,AN V,E0 o`` in another (a SYNTHETIC
illustration of the observed pattern, not the filing's digits), inconsistently,
so no substitution table could undo it. Numerals are the blocking defect in this pipeline, not a
detail — see ``docs/EGX_FINANCIAL_PDF_TEST.md``.

**The separator problem is the interesting one.** ``1,234`` is one thousand
two hundred and thirty-four in an English statement and could be one point
two three four elsewhere. ``١٢٣٬٤٥٦`` uses U+066C, the Arabic thousands
separator, which is unambiguous; ``١٢٣٫٤٥`` uses U+066B, the Arabic decimal
separator, likewise. A bare ASCII comma is not.

So this module resolves what the characters themselves settle, applies the
grouping rules that settle the rest, and where neither does, returns
``ambiguous`` with a reason and a lowered confidence. It never picks the more
plausible reading. A financial figure misread by a factor of a thousand is
the failure mode this whole subsystem is built to prevent.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

__all__ = [
    "ARABIC_INDIC",
    "EXTENDED_ARABIC_INDIC",
    "NumeralResult",
    "digit_systems",
    "normalise_digits",
    "parse_number",
]

#: U+0660–U+0669. Standard Arabic-Indic, used across Egyptian filings.
ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"

#: U+06F0–U+06F9. Extended Arabic-Indic (Persian/Urdu). Rare in Egyptian
#: documents but appears in material typeset abroad, and it is a *different*
#: code range that looks nearly identical.
EXTENDED_ARABIC_INDIC = "۰۱۲۳۴۵۶۷۸۹"

WESTERN = "0123456789"

#: U+066B ARABIC DECIMAL SEPARATOR. Unambiguously a decimal point.
ARABIC_DECIMAL = "٫"
#: U+066C ARABIC THOUSANDS SEPARATOR. Unambiguously a group separator.
ARABIC_THOUSANDS = "٬"

_DIGIT_MAP = {
    **{ord(a): w for a, w in zip(ARABIC_INDIC, WESTERN)},
    **{ord(e): w for e, w in zip(EXTENDED_ARABIC_INDIC, WESTERN)},
}

#: Marks that carry no numeric meaning and are safe to drop.
_ZERO_WIDTH = dict.fromkeys(
    [0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x2066, 0x2067,
     0x2068, 0x2069, 0xFEFF],
    None,
)

#: Spaces used as group separators in some typesetting.
_SPACES = (" ", " ", " ", " ")

_NEGATIVE_PREFIXES = ("-", "−", "–", "—")


def normalise_digits(text: str) -> str:
    """Arabic-Indic and Extended Arabic-Indic digits as Western digits.

    Only digits are mapped. Separators, signs and letters are left exactly as
    they were, because deciding what a comma means is a different decision
    with different evidence, made in :func:`parse_number`.
    """
    return text.translate(_DIGIT_MAP)


def digit_systems(text: str) -> set[str]:
    """Which digit systems appear. A mixed result is worth knowing about."""
    found: set[str] = set()
    for char in text:
        if char in WESTERN:
            found.add("western")
        elif char in ARABIC_INDIC:
            found.add("arabic_indic")
        elif char in EXTENDED_ARABIC_INDIC:
            found.add("extended_arabic_indic")
    return found


@dataclass(frozen=True)
class NumeralResult:
    """A parsed number, or a recorded refusal to parse one."""

    raw: str
    value: float | None
    confidence: float
    """0.0–1.0. 1.0 only when every character settled its own meaning."""

    ambiguous: bool = False
    reasons: tuple[str, ...] = ()
    digit_systems: frozenset[str] = field(default_factory=frozenset)
    negative_form: str = ""
    """``sign``, ``parentheses``, or empty."""

    @property
    def ok(self) -> bool:
        """A value was established. Says nothing about its unit or period."""
        return self.value is not None and not self.ambiguous

    def summary(self) -> dict[str, object]:
        return {
            "raw": self.raw,
            "value": self.value,
            "confidence": self.confidence,
            "ambiguous": self.ambiguous,
            "reasons": list(self.reasons),
            "digit_systems": sorted(self.digit_systems),
            "negative_form": self.negative_form,
        }


def _fail(raw: str, reason: str, systems: set[str]) -> NumeralResult:
    return NumeralResult(
        raw=raw, value=None, confidence=0.0, ambiguous=True,
        reasons=(reason,), digit_systems=frozenset(systems),
    )


def parse_number(raw: str) -> NumeralResult:
    """Interpret one numeric cell from a filing.

    Handles Arabic-Indic and Western digits, mixed forms, the Arabic decimal
    and thousands separators, ASCII ``.`` and ``,``, spaces used for grouping,
    leading and trailing signs, and parenthesised negatives.

    Returns ``ambiguous`` rather than a value when a separator's role cannot
    be established — most importantly for a single ASCII comma or period with
    exactly three following digits and nothing else to disambiguate it.
    """
    if raw is None:
        return _fail("", "no input", set())

    text = unicodedata.normalize("NFKC", raw).translate(_ZERO_WIDTH).strip()
    systems = digit_systems(text)
    if not text:
        return _fail(raw, "empty", systems)

    reasons: list[str] = []
    confidence = 1.0

    if len(systems) > 1:
        reasons.append(f"mixed digit systems: {', '.join(sorted(systems))}")
        confidence -= 0.1

    # -- sign ---------------------------------------------------------------
    negative = False
    negative_form = ""
    body = text
    if body.startswith("(") and body.endswith(")"):
        negative, negative_form = True, "parentheses"
        body = body[1:-1].strip()
    for prefix in _NEGATIVE_PREFIXES:
        if body.startswith(prefix):
            if negative:
                return _fail(raw, "negative marked twice", systems)
            negative, negative_form = True, "sign"
            body = body[len(prefix):].strip()
            break
    if body.endswith("-"):  # trailing minus, seen in some accounting output
        if negative:
            return _fail(raw, "negative marked twice", systems)
        negative, negative_form = True, "sign"
        body = body[:-1].strip()
    if body.startswith("+"):
        body = body[1:].strip()

    body = normalise_digits(body)
    for space in _SPACES:
        body = body.replace(space, "")

    if not body:
        return _fail(raw, "no digits", systems)

    # -- separators ---------------------------------------------------------
    has_arabic_decimal = ARABIC_DECIMAL in body
    has_arabic_thousands = ARABIC_THOUSANDS in body

    if has_arabic_decimal and body.count(ARABIC_DECIMAL) > 1:
        return _fail(raw, "more than one Arabic decimal separator", systems)

    # The Arabic separators state their own role, so use them and stop -- but
    # a stated role is not a checked one: '12٬3' and '١٥٨٩٬٢٤' (an OCR'd
    # figure with a dropped digit) must not pass as 123 and 158924.
    if has_arabic_decimal or has_arabic_thousands:
        cleaned = body.replace(ARABIC_THOUSANDS, "").replace(ARABIC_DECIMAL, ".")
        if "," in cleaned or "." in cleaned.replace(".", "", 1):
            # An ASCII separator alongside an explicit Arabic one: the document
            # is using two conventions at once and neither can be trusted.
            if re.search(r"[.,]", cleaned.replace(".", "", 1) if has_arabic_decimal else cleaned):
                return _fail(
                    raw,
                    "both Arabic and ASCII separators present; the convention "
                    "cannot be established",
                    systems,
                )
        if not _well_grouped(body.split(ARABIC_DECIMAL, 1)[0], ARABIC_THOUSANDS):
            return _fail(raw, "Arabic thousands separator is not in groups of three", systems)
        if not re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
            return _fail(raw, f"unexpected characters after normalisation: {cleaned!r}", systems)
        value = float(cleaned)
        return NumeralResult(
            raw=raw, value=-value if negative else value,
            confidence=round(max(confidence, 0.0), 3),
            reasons=tuple(reasons), digit_systems=frozenset(systems),
            negative_form=negative_form,
        )

    if not re.fullmatch(r"[\d.,]+", body):
        return _fail(raw, f"non-numeric characters: {body!r}", systems)

    commas = body.count(",")
    periods = body.count(".")

    # Both present: the last one is the decimal point, the other groups.
    if commas and periods:
        decimal_char = "," if body.rfind(",") > body.rfind(".") else "."
        group_char = "." if decimal_char == "," else ","
        if body.count(decimal_char) > 1:
            return _fail(raw, "more than one decimal separator", systems)
        integer, _, fraction = body.rpartition(decimal_char)
        if not _well_grouped(integer, group_char):
            return _fail(raw, f"group separator {group_char!r} is not in thousands", systems)
        cleaned = integer.replace(group_char, "") + "." + fraction
        return _finish(raw, cleaned, negative, negative_form, confidence, reasons, systems)

    # One kind of separator, possibly repeated.
    for char, other in ((",", "."), (".", ",")):
        count = body.count(char)
        if not count or body.count(other):
            continue
        parts = body.split(char)
        tail_all_three = all(len(p) == 3 for p in parts[1:])

        if count > 1:
            if tail_all_three and parts[0] and len(parts[0]) <= 3:
                return _finish(raw, body.replace(char, ""), negative, negative_form,
                               confidence, reasons, systems)
            return _fail(raw, f"repeated {char!r} is not thousands grouping", systems)

        left, right = parts
        if not left or not right:
            return _fail(raw, f"{char!r} with nothing on one side", systems)

        if len(right) != 3:
            # Cannot be a thousands group, so the only coherent reading is a
            # decimal point. That is an inference from what the separator
            # *cannot* be rather than from what the text states, so it does
            # not carry full confidence -- the alternative explanation is a
            # malformed or mis-OCR'd figure.
            reasons.append(
                f"{char!r} is followed by {len(right)} digits, so it cannot be "
                "thousands grouping; read as a decimal point by elimination"
            )
            return _finish(raw, f"{left}.{right}", negative, negative_form,
                           confidence - 0.2, reasons, systems)

        if len(left) > 3:
            # 1234,567 cannot be grouping -- a group left of the first
            # separator is at most three digits. Same inference, same discount.
            reasons.append(
                f"{len(left)} digits precede {char!r}, so it cannot be thousands "
                "grouping; read as a decimal point by elimination"
            )
            return _finish(raw, f"{left}.{right}", negative, negative_form,
                           confidence - 0.2, reasons, systems)

        # Exactly three digits after a single separator, at most three before:
        # 1,234 and 1.234 are genuinely both readings. Say so.
        reading = float(f"{left}{right}")
        alternative = float(f"{left}.{right}")
        return NumeralResult(
            raw=raw, value=None, confidence=0.0, ambiguous=True,
            reasons=(
                f"{char!r} followed by exactly three digits is either a thousands "
                f"separator ({reading:g}) or a decimal point ({alternative:g}); the "
                "text does not settle which",
            ),
            digit_systems=frozenset(systems), negative_form=negative_form,
        )

    if commas or periods:
        return _fail(raw, "separators could not be classified", systems)

    if not body.isdigit():
        return _fail(raw, f"not a plain integer: {body!r}", systems)
    return _finish(raw, body, negative, negative_form, confidence, reasons, systems)


def _well_grouped(integer_part: str, group_char: str) -> bool:
    """Whether the integer side looks like thousands grouping."""
    if group_char not in integer_part:
        return True
    groups = integer_part.split(group_char)
    if not groups[0] or len(groups[0]) > 3:
        return False
    return all(len(g) == 3 for g in groups[1:])


def _finish(
    raw: str,
    cleaned: str,
    negative: bool,
    negative_form: str,
    confidence: float,
    reasons: list[str],
    systems: set[str],
) -> NumeralResult:
    try:
        value = float(cleaned)
    except ValueError:
        return _fail(raw, f"could not read {cleaned!r} as a number", systems)
    return NumeralResult(
        raw=raw,
        value=-value if negative else value,
        confidence=round(max(confidence, 0.0), 3),
        reasons=tuple(reasons),
        digit_systems=frozenset(systems),
        negative_form=negative_form,
    )
