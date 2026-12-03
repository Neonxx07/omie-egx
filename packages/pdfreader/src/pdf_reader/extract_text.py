"""Stage 2: per-page text, and whether the page has a text layer at all.

The distinction that matters is between "this page says nothing" and "this
page is a picture of words". Both yield an empty string from a text extractor,
and conflating them is how a scanned annual report becomes 84 blank pages in a
database with nothing recording that anything went wrong.

A page is treated as having no text layer when it yields no characters. If it
also carries images, it is almost certainly a scan; that is reported
separately rather than assumed, because a page can be genuinely blank.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pdf_reader.languages import ScriptProfile, normalize_rtl, profile_script

#: Below this many characters a page is treated as having no usable text
#: layer. Not zero: PDF pages frequently carry a stray header glyph or a page
#: number in an otherwise scanned page, and one character is not a text layer.
MIN_TEXT_LAYER_CHARS = 8


@dataclass(frozen=True)
class PageText:
    """One page's text and what is known about it."""

    page_number: int
    raw_text: str
    normalized_text: str
    char_count: int
    has_text_layer: bool
    image_count: int
    script: ScriptProfile

    @property
    def looks_scanned(self) -> bool:
        """No text layer but images present -- a picture of words."""
        return not self.has_text_layer and self.image_count > 0


def extract_page_text(page: Any, page_number: int) -> PageText:
    """Extract one page's text. Page numbers are 1-based, as printed."""
    raw = page.extract_text() or ""
    chars = len(page.chars)
    images = len(page.images)
    has_layer = chars >= MIN_TEXT_LAYER_CHARS and bool(raw.strip())

    return PageText(
        page_number=page_number,
        raw_text=raw,
        normalized_text=normalize_rtl(raw),
        char_count=len(raw),
        has_text_layer=has_layer,
        image_count=images,
        script=profile_script(raw),
    )


def text_from_ocr(page_number: int, text: str, image_count: int) -> PageText:
    """A ``PageText`` built from OCR output rather than a text layer.

    ``has_text_layer`` stays ``False``: the page still has none. That the
    characters exist because a machine guessed at pixels is a materially
    different provenance from characters the document actually contained, and
    the record keeps them distinguishable.
    """
    return PageText(
        page_number=page_number,
        raw_text=text,
        normalized_text=normalize_rtl(text),
        char_count=len(text),
        has_text_layer=False,
        image_count=image_count,
        script=profile_script(text),
    )
