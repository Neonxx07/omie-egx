"""Stage 3: optional OCR for pages with no text layer.

Everything here is written so that a machine without tesseract produces a
*recorded absence* rather than a crash or, worse, an empty string that looks
like a page with nothing on it. ``OcrOutcome.text is None`` and a populated
``reason`` are the two states a caller must distinguish.

Rendering is done by pdfplumber (pypdfium2 underneath), not PyMuPDF -- see the
package README for why.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

#: Both languages, always, in this order. An Egyptian disclosure is routinely
#: bilingual within a single line; running `ara` alone drops the ticker codes
#: and `eng` alone drops the substance.
OCR_LANGUAGES = "ara+eng"

#: Rendering resolution. 300 dpi is the floor tesseract is tuned for; below it
#: accuracy falls off sharply on Arabic diacritics.
OCR_DPI = 300

#: Per-word confidences at or below this are counted as low. Tesseract's scale
#: is 0-100, and it emits -1 for layout boxes carrying no text -- those are
#: excluded rather than treated as zero-confidence words.
LOW_CONFIDENCE_AT_OR_BELOW = 60.0

#: A page whose mean confidence falls below this is flagged. Not an error and
#: not a status: whether 55%-confident Arabic is usable depends on what a
#: consumer does with it, and this component's job is to report the number,
#: not to decide.
SUSPECT_MEAN_CONFIDENCE = 70.0

OcrMode = Literal["auto", "on", "off"]


@dataclass(frozen=True)
class OcrOutcome:
    """What OCR produced, or why it produced nothing -- and how sure it is.

    Confidence is recorded because without it a page read at 40% and a page
    read at 99% are the same object: a string. In an evidence-first system
    that is the difference between a number somebody can cite and one they
    cannot, and the reader is the only stage that still knows.
    """

    text: str | None
    used: bool
    reason: str | None
    engine_version: str | None = None

    mean_confidence: float | None = None
    """Mean per-word confidence, 0-100. ``None`` when the engine did not
    report any -- which is itself worth distinguishing from low confidence."""

    min_confidence: float | None = None
    word_count: int = 0
    low_confidence_words: int = 0

    @property
    def succeeded(self) -> bool:
        return self.text is not None

    @property
    def is_suspect(self) -> bool:
        """Whether the mean confidence is low enough to warrant a look."""
        return (
            self.mean_confidence is not None
            and self.mean_confidence < SUSPECT_MEAN_CONFIDENCE
        )

    def confidence_summary(self) -> dict[str, Any]:
        return {
            "mean_confidence": self.mean_confidence,
            "min_confidence": self.min_confidence,
            "word_count": self.word_count,
            "low_confidence_words": self.low_confidence_words,
            "suspect": self.is_suspect,
            "engine_version": self.engine_version,
        }


def summarise_confidences(raw: list[Any]) -> tuple[float | None, float | None, int, int]:
    """``(mean, min, words, low_words)`` from tesseract's per-word confidences.

    Tesseract emits ``-1`` for layout boxes that carry no recognised text.
    Those are dropped rather than counted as zero-confidence words: averaging
    them in would drag every page's score down by an amount that depends on
    the page's layout rather than on how well it was read.
    """
    values: list[float] = []
    for entry in raw:
        try:
            value = float(entry)
        except (TypeError, ValueError):
            continue
        if value >= 0:
            values.append(value)

    if not values:
        return None, None, 0, 0
    low = sum(1 for v in values if v <= LOW_CONFIDENCE_AT_OR_BELOW)
    return sum(values) / len(values), min(values), len(values), low


def probe() -> tuple[bool, str | None, str | None]:
    """Is OCR available? Returns ``(available, version, reason_if_not)``.

    Checked in two stages because the two failures need different fixes: the
    Python binding missing is a pip install, the tesseract binary or the `ara`
    language pack missing is a system package. Telling a user "OCR
    unavailable" without saying which wastes their afternoon.
    """
    try:
        import pytesseract
    except ImportError:
        return False, None, (
            "pytesseract is not installed. Install the OCR extra: "
            "`uv pip install 'omie-pdf-reader[ocr]'`"
        )

    try:
        version = str(pytesseract.get_tesseract_version())
    except Exception as exc:  # noqa: BLE001 - any failure here means unusable
        return False, None, (
            f"the tesseract binary is not available ({type(exc).__name__}). Install it "
            "and the Arabic language pack -- see the README install section."
        )

    try:
        languages = set(pytesseract.get_languages(config=""))
    except Exception:  # noqa: BLE001 - older bindings lack get_languages
        return True, version, None

    missing = {"ara", "eng"} - languages
    if missing:
        return False, version, (
            f"tesseract {version} is installed but the language pack(s) "
            f"{sorted(missing)} are missing. OCR of Arabic pages needs `ara`."
        )
    return True, version, None


def ocr_page(page: Any, dpi: int = OCR_DPI) -> OcrOutcome:
    """OCR one pdfplumber page. Never raises."""
    available, version, reason = probe()
    if not available:
        return OcrOutcome(text=None, used=False, reason=reason, engine_version=version)

    try:
        import pytesseract

        image = page.to_image(resolution=dpi).original
        # image_to_data rather than image_to_string: same recognition pass, but
        # it also returns per-word confidences. Asking for the text alone
        # throws that away and there is no second chance to get it.
        data = pytesseract.image_to_data(
            image, lang=OCR_LANGUAGES, output_type=pytesseract.Output.DICT
        )
    except Exception as exc:  # noqa: BLE001 - a bad page must not end the run
        return OcrOutcome(
            text=None,
            used=True,
            reason=f"OCR failed on this page: {type(exc).__name__}: {exc}",
            engine_version=version,
        )

    text = reassemble(data)
    mean, lowest, words, low_words = summarise_confidences(list(data.get("conf", [])))

    if not text.strip():
        return OcrOutcome(
            text=None,
            used=True,
            reason="OCR ran and returned no characters; the page may be blank",
            engine_version=version,
            mean_confidence=mean,
            min_confidence=lowest,
            word_count=words,
            low_confidence_words=low_words,
        )
    return OcrOutcome(
        text=text,
        used=True,
        reason=None,
        engine_version=version,
        mean_confidence=mean,
        min_confidence=lowest,
        word_count=words,
        low_confidence_words=low_words,
    )


def reassemble(data: dict[str, Any]) -> str:
    """Rebuild page text from tesseract's word table, one line per line.

    Words are grouped by tesseract's own ``block_num``/``par_num``/``line_num``
    rather than by position, so the line breaks are the engine's reading of the
    layout rather than this module's guess at it.
    """
    words = data.get("text", [])
    if not words:
        return ""

    keys = ("block_num", "par_num", "line_num")
    if not all(k in data for k in keys):
        return " ".join(w for w in words if str(w).strip())

    lines: dict[tuple[Any, ...], list[str]] = {}
    order: list[tuple[Any, ...]] = []
    for index, word in enumerate(words):
        if not str(word).strip():
            continue
        key = tuple(data[k][index] for k in keys)
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append(str(word))
    return "\n".join(" ".join(lines[key]) for key in order)
