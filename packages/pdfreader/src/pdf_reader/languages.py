"""Script detection and RTL normalisation, using only the standard library.

Two things are deliberately *not* done here, because both would fabricate.

**No bidi reordering.** Text extracted from an Arabic PDF is often in visual
order rather than logical order. Reversing it looks like a fix and is a guess:
a line mixing Arabic and Latin or containing digits reverses correctly only
under a full Unicode bidi implementation, which is a dependency this component
does not take. Raw text is preserved verbatim, and callers are told the
ordering is unverified rather than handed something that reads plausibly and
is wrong.

**No transliteration or translation.** Out of scope for a reader.

What *is* done is a real, lossless normalisation: Arabic presentation forms
(U+FB50-U+FEFF), which PDF extraction produces constantly because that is how
the glyphs are encoded in the font, are folded back to their canonical letters
by NFKC. ``ﺍﻟﺒﻮﺭﺻﺔ`` and ``البورصة`` are the same word; leaving them distinct
would break every downstream string comparison.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

#: Unicode ranges that are Arabic script, inclusive.
ARABIC_RANGES: tuple[tuple[int, int], ...] = (
    (0x0600, 0x06FF),  # Arabic
    (0x0750, 0x077F),  # Arabic Supplement
    (0x0870, 0x089F),  # Arabic Extended-B
    (0x08A0, 0x08FF),  # Arabic Extended-A
    (0xFB50, 0xFDFF),  # Arabic Presentation Forms-A
    (0xFE70, 0xFEFF),  # Arabic Presentation Forms-B
)

#: The two presentation-form blocks, which NFKC folds away.
PRESENTATION_FORM_RANGES: tuple[tuple[int, int], ...] = (
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)

#: A script must reach this many characters to be reported. One or two is a
#: stray glyph; three is a word.
MIN_SCRIPT_CHARS = 3

LATIN_RANGES: tuple[tuple[int, int], ...] = (
    (0x0041, 0x005A),
    (0x0061, 0x007A),
    (0x00C0, 0x024F),
)


def _in_ranges(code: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    return any(low <= code <= high for low, high in ranges)


def is_arabic_char(char: str) -> bool:
    return _in_ranges(ord(char), ARABIC_RANGES)


def is_latin_char(char: str) -> bool:
    return _in_ranges(ord(char), LATIN_RANGES)


def has_presentation_forms(text: str) -> bool:
    """Whether any character is an Arabic presentation form.

    Worth surfacing per page: its presence is the signature of text extracted
    from glyph codes rather than from a proper text layer, and it predicts
    that naive string matching against the same words typed normally will
    fail.
    """
    return any(_in_ranges(ord(c), PRESENTATION_FORM_RANGES) for c in text)


@dataclass(frozen=True)
class ScriptProfile:
    """How much of a piece of text is in each script."""

    arabic_chars: int
    latin_chars: int
    total_letters: int
    has_presentation_forms: bool

    @property
    def languages(self) -> list[str]:
        """ISO-639-1 codes present, most frequent first.

        A script counts once it reaches ``MIN_SCRIPT_CHARS`` characters. An
        absolute floor rather than a proportional one, deliberately: a
        proportional floor would drop the Latin ticker codes from a page of
        Arabic prose, and those are exactly what a reader of Egyptian filings
        needs. One or two characters is a stray glyph; three is a word.

        These are scripts reported as languages: this distinguishes Arabic
        from Latin, not Arabic from Persian or English from French.
        """
        if self.total_letters == 0:
            return []
        found: list[tuple[str, int]] = []
        if self.arabic_chars >= MIN_SCRIPT_CHARS:
            found.append(("ar", self.arabic_chars))
        if self.latin_chars >= MIN_SCRIPT_CHARS:
            found.append(("en", self.latin_chars))
        return [code for code, _ in sorted(found, key=lambda pair: -pair[1])]


def profile_script(text: str) -> ScriptProfile:
    arabic = sum(1 for c in text if is_arabic_char(c))
    latin = sum(1 for c in text if is_latin_char(c))
    return ScriptProfile(
        arabic_chars=arabic,
        latin_chars=latin,
        total_letters=arabic + latin,
        has_presentation_forms=has_presentation_forms(text),
    )


def normalize_rtl(text: str) -> str:
    """Fold Arabic presentation forms to canonical letters. Order untouched.

    NFKC is the whole implementation, and that is the point: it is a
    standardised, lossless-for-this-purpose mapping, not a heuristic. The
    character *order* is left exactly as extracted -- see the module docstring
    for why reversing it would be a guess.
    """
    return unicodedata.normalize("NFKC", text)
