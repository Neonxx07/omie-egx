"""Financial-statement tables → facts with page references, status and uncertainty.

Consumes what ``pdf_reader.read_pdf`` writes (``document.json``, page text
files, one CSV per table) — files, not objects, so this package stays
independent of the extractor. For each numeric cell under a period header it
produces a :class:`StatementFact` carrying:

* the verbatim row label and cell text, page, table, row and column;
* the number as printed (``value``) and, only when the page *declares* its
  scale, the scaled value;
* the period from the column header, the currency and scale from the page's
  own declaration (Arabic or English);
* a status — ``accepted`` only when number, unit and period are all
  established; ``ambiguous`` with reasons otherwise; ``rejected`` when the
  cell is not a number at all (e.g. OCR garble) — and a confidence per
  dimension, whose minimum is the overall confidence.

**Separator ambiguity is resolved only by evidence.** ``1,000`` alone is
either one thousand or one. A cell elsewhere in the same column (else the
same table) that proves the separator's role — ``1,234,567``, ``1,000.50``,
``12,5`` — resolves it, and the reason names that cell. Conflicting or absent
evidence leaves it ambiguous with no value.

**Validation** checks accounting identities found within one table and one
period column; **benchmark** compares facts with known figures. Neither ever
changes a value.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

from filings.numerals import NumeralResult, normalise_digits, parse_number
from filings.periods import PeriodKind, parse_period
from filings.units import parse_unit

__all__ = [
    "IDENTITIES",
    "BenchmarkReport",
    "ExpectedFigure",
    "Identity",
    "ReaderDocument",
    "StatementFact",
    "TableInput",
    "benchmark",
    "extract_statement_facts",
    "label_key",
    "load_reader_output",
    "to_extracted_facts",
    "validate",
]

EXTRACTOR_VERSION = "filings-statements/1.0.0"
_NOTE_HEADERS = ("note", "notes", "ايضاح", "ايضاحات")
#: Page titles that make a bare-date column header an instant (balance sheet).
_POSITION_TITLES = ("statement of financial position", "balance sheet", "financial position",
                    "قائمه المركز المالي", "الميزانيه")


# ---------------------------------------------------------------- inputs

@dataclass(frozen=True)
class TableInput:
    page: int
    index_on_page: int
    cells: list[list[str]]


@dataclass(frozen=True)
class ReaderDocument:
    sha256: str
    page_text: dict[int, str]
    extraction: dict[int, tuple[str, float]]     # page -> (method, confidence 0-1)
    tables: list[TableInput]


def load_reader_output(output_dir: Path) -> ReaderDocument:
    """Read ``pdf_reader`` artifacts. Pages without a text layer and without
    OCR still appear, with confidence 0, so their absence is visible."""
    doc = json.loads((output_dir / "document.json").read_text(encoding="utf-8"))
    texts: dict[int, str] = {}
    extraction: dict[int, tuple[str, float]] = {}
    tables: list[TableInput] = []
    for page in doc["pages"]:
        n = int(page["page"])
        text_file = page.get("text_file")
        texts[n] = (output_dir / text_file).read_text(encoding="utf-8") if text_file else ""
        if page.get("ocr_used"):
            conf = (page.get("ocr_confidence") or {}).get("mean")
            extraction[n] = ("ocr", float(conf) / 100 if conf is not None else 0.0)
        else:
            extraction[n] = ("text_layer", 1.0 if page.get("has_text_layer") else 0.0)
        for t in page.get("tables") or []:
            path = output_dir / "tables" / t["csv"]
            with path.open(newline="", encoding="utf-8") as handle:
                cells = [list(row) for row in csv.reader(handle)]
            tables.append(TableInput(n, int(t["index_on_page"]), cells))
    return ReaderDocument(str(doc["sha256"]), texts, extraction, tables)


# ---------------------------------------------------------------- facts

@dataclass(frozen=True)
class StatementFact:
    document_sha256: str
    page: int
    table_index: int
    row: int
    column: int
    label: str                      # verbatim
    cell: str                       # verbatim
    value: float | None             # as printed, unscaled
    scaled_value: float | None      # value × declared scale, else None
    currency: str | None
    scale: int | None
    period_raw: str
    period_end: date | None
    period_kind: str
    is_flow: bool | None
    status: str                     # accepted | ambiguous | rejected
    reasons: tuple[str, ...]
    confidence: dict[str, float]    # extraction, numeral, unit, period
    extraction_method: str
    validation: str = "not_checked"  # validated | failed | not_checked
    extractor_version: str = EXTRACTOR_VERSION

    @property
    def overall_confidence(self) -> float:
        return min(self.confidence.values())


_ARABIC_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"})


def label_key(label: str) -> str:
    """A matching key for labels: digits normalised, Arabic letters folded,
    punctuation and note references removed, case folded."""
    text = normalise_digits(label).translate(_ARABIC_FOLD).casefold()
    text = re.sub(r"[ً-ْـ]", "", text)
    text = re.sub(r"\(\s*\d+\s*\)|[^\w\s]", " ", text)
    return " ".join(text.split())


def _numeric(cell: str) -> bool:
    return bool(re.search(r"[0-9٠-٩]", cell))


def _separator_evidence(cells: list[str]) -> dict[str, set[str]]:
    """For ',' and '.', which roles do unambiguous cells prove?"""
    roles: dict[str, set[str]] = {",": set(), ".": set()}
    for cell in cells:
        body = normalise_digits(cell).strip().strip("()").lstrip("-")
        for sep, other in ((",", "."), (".", ",")):
            if sep not in body:
                continue
            if sep in body and other in body:
                roles[sep].add("decimal" if body.rfind(sep) > body.rfind(other) else "thousands")
            elif body.count(sep) > 1:
                roles[sep].add("thousands")
            else:
                tail = body.rpartition(sep)[2]
                if tail.isdigit() and len(tail) != 3:
                    roles[sep].add("decimal")
    return roles


def _resolve(cell: str, parsed: NumeralResult, evidence: dict[str, set[str]],
             scope: str) -> tuple[NumeralResult, str] | None:
    body = normalise_digits(cell)
    seps = [s for s in (",", ".") if s in body]
    if len(seps) != 1 or len(evidence[seps[0]]) != 1:
        return None
    sep, role = seps[0], next(iter(evidence[seps[0]]))
    rewritten = body.replace(sep, "") if role == "thousands" else body.replace(sep, ".")
    again = parse_number(rewritten)
    if again.value is None or again.ambiguous:
        return None
    return (replace(again, raw=cell, confidence=min(parsed.confidence or 0.8, 0.8)),
            f"'{sep}' read as {role} by {scope} consensus")


def _table_facts(doc: ReaderDocument, table: TableInput) -> list[StatementFact]:
    rows = [[c.strip() for c in r] for r in table.cells if any(c.strip() for c in r)]
    if len(rows) < 2:
        return []
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]

    # Label column: the one with most non-numeric text.
    label_col = max(range(width), key=lambda j: sum(1 for r in rows if r[j] and not _numeric(r[j])))
    # Header row: the first row naming at least one period.
    header_index, periods = None, {}
    for i, row in enumerate(rows[:4]):
        found = {j: parse_period(row[j]) for j in range(width) if j != label_col and row[j]}
        found = {j: p for j, p in found.items() if p.kind is not PeriodKind.UNKNOWN or p.year}
        if found:
            header_index, periods = i, found
            break
    if header_index is None:
        return []
    note_cols = {j for j in range(width) if label_key(rows[header_index][j]) in _NOTE_HEADERS}

    page_text = doc.page_text.get(table.page, "")
    page_key = label_key(page_text)
    if any(label_key(t) in page_key for t in _POSITION_TITLES):
        for j, p in list(periods.items()):
            if p.kind is PeriodKind.UNKNOWN and p.period_end is not None and p.is_flow is None:
                periods[j] = replace(p, kind=PeriodKind.INSTANT, is_flow=False, ambiguous=False,
                                     reasons=(*p.reasons, "instant: the page is a statement of "
                                              "financial position"))
    unit = parse_unit(page_text)
    method, extraction_conf = doc.extraction.get(table.page, ("unknown", 0.0))
    body_rows = rows[header_index + 1:]
    table_cells = [r[j] for r in body_rows for j in periods if _numeric(r[j])]
    table_evidence = _separator_evidence(table_cells)

    facts: list[StatementFact] = []
    for j, period in periods.items():
        if j in note_cols:
            continue
        column_cells = [r[j] for r in body_rows if _numeric(r[j])]
        column_evidence = _separator_evidence(column_cells)
        for offset, row in enumerate(body_rows):
            cell = row[j]
            if not cell:
                continue
            reasons: list[str] = []
            parsed = parse_number(cell)
            if parsed.ambiguous and _numeric(cell):
                resolved = (_resolve(cell, parsed, column_evidence, "column")
                            or _resolve(cell, parsed, table_evidence, "table"))
                if resolved:
                    parsed, why = resolved
                    reasons.append(why)
            if parsed.value is None:
                if cell in ("-", "—", "–"):
                    status = "ambiguous"
                    reasons.append("a dash: nil or not applicable; not read as zero")
                else:
                    status = "ambiguous" if parsed.ambiguous and _numeric(cell) else "rejected"
                    reasons.extend(parsed.reasons or ("not a number",))
            else:
                status = "accepted"
            if unit.scale is None or unit.currency is None or unit.conflicting:
                reasons.append("unit not established on this page" if not unit.conflicting
                               else "conflicting unit declarations on this page")
                status = "ambiguous" if status == "accepted" else status
            if period.period_end is None or period.ambiguous:
                reasons.append("period not established: " + "; ".join(period.reasons or ("no end date",)))
                status = "ambiguous" if status == "accepted" else status
            scaled = (parsed.value * unit.scale
                      if parsed.value is not None and unit.scale and not unit.conflicting else None)
            facts.append(StatementFact(
                document_sha256=doc.sha256, page=table.page, table_index=table.index_on_page,
                row=header_index + 1 + offset, column=j, label=row[label_col], cell=cell,
                value=parsed.value, scaled_value=scaled, currency=unit.currency,
                scale=unit.scale if not unit.conflicting else None, period_raw=period.raw,
                period_end=period.period_end, period_kind=period.kind.value, is_flow=period.is_flow,
                status=status, reasons=tuple(reasons),
                confidence={"extraction": extraction_conf,
                            "numeral": parsed.confidence if parsed.value is not None else 0.0,
                            "unit": unit.confidence, "period": period.confidence},
                extraction_method=method))
    return facts


def extract_statement_facts(doc: ReaderDocument) -> list[StatementFact]:
    return [f for table in doc.tables for f in _table_facts(doc, table)]


# ---------------------------------------------------------------- validation

@dataclass(frozen=True)
class Identity:
    """``total = Σ components``, with labels as synonym sets (EN/AR).
    Components are combined by absolute value with their sign, because
    statements print costs either negative or in parentheses or plain."""

    name: str
    total: tuple[str, ...]
    components: tuple[tuple[int, tuple[str, ...]], ...]


IDENTITIES = (
    Identity("gross_profit",
             ("gross profit", "مجمل الربح", "مجمل الربح الخسارة", "مجمل ربح النشاط"),
             ((+1, ("revenue", "revenues", "sales", "net sales", "الايرادات", "ايرادات النشاط", "المبيعات")),
              (-1, ("cost of sales", "cost of revenue", "cost of revenues", "تكلفه المبيعات",
                    "تكلفه الايرادات", "تكاليف النشاط")))),
    Identity("balance_sheet",
             ("total assets", "اجمالي الاصول", "مجموع الاصول"),
             ((+1, ("total liabilities", "اجمالي الالتزامات", "مجموع الالتزامات")),
              (+1, ("total equity", "total shareholders equity", "اجمالي حقوق الملكيه",
                    "مجموع حقوق الملكيه")))),
)


def validate(facts: list[StatementFact], identities: tuple[Identity, ...] = IDENTITIES,
             ) -> tuple[list[StatementFact], list[dict[str, Any]]]:
    """Mark facts ``validated`` or ``failed`` where an identity can be checked
    within one table and one period column. Tolerance: one printed unit per
    term (rounding). Values are never changed."""
    groups: dict[tuple[int, int, int], dict[str, StatementFact]] = {}
    for f in facts:
        if f.value is not None:
            groups.setdefault((f.page, f.table_index, f.column), {})[label_key(f.label)] = f
    marks: dict[int, str] = {}
    results: list[dict[str, Any]] = []
    for (page, tindex, column), by_label in groups.items():
        for identity in identities:
            total = next((by_label[k] for k in map(label_key, identity.total) if k in by_label), None)
            parts = [(sign, next((by_label[k] for k in map(label_key, syn) if k in by_label), None))
                     for sign, syn in identity.components]
            if total is None or any(p is None for _, p in parts):
                continue
            assert total.value is not None
            computed = sum(sign * abs(p.value) for sign, p in parts if p and p.value is not None)
            ok = abs(abs(total.value) - computed) <= len(parts) + 1
            for f in [total, *(p for _, p in parts if p)]:
                marks[id(f)] = "validated" if ok and marks.get(id(f)) != "failed" else "failed"
            results.append({"identity": identity.name, "page": page, "table": tindex,
                            "column": column, "total": total.value, "computed": computed, "ok": ok})
    return [replace(f, validation=marks[id(f)]) if id(f) in marks else f for f in facts], results


# ---------------------------------------------------------------- benchmark

@dataclass(frozen=True)
class ExpectedFigure:
    label: str
    period_end: date
    scaled_value: float


@dataclass
class BenchmarkReport:
    matched: list[tuple[ExpectedFigure, StatementFact]] = field(default_factory=list)
    mismatched: list[tuple[ExpectedFigure, StatementFact]] = field(default_factory=list)
    unresolved: list[tuple[ExpectedFigure, StatementFact]] = field(default_factory=list)
    missing: list[ExpectedFigure] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        return {"expected": len(self.matched) + len(self.mismatched) + len(self.unresolved)
                + len(self.missing), "matched": len(self.matched),
                "mismatched": len(self.mismatched), "unresolved": len(self.unresolved),
                "missing": len(self.missing)}


def benchmark(facts: list[StatementFact], expected: list[ExpectedFigure],
              *, tolerance: float = 0.5) -> BenchmarkReport:
    """Exact comparison on scaled values. A fact found but not established
    (no scaled value) is ``unresolved``, never counted as a match."""
    report = BenchmarkReport()
    for e in expected:
        hits = [f for f in facts if label_key(f.label) == label_key(e.label) and f.period_end == e.period_end]
        if not hits:
            report.missing.append(e)
            continue
        fact = hits[0]
        if fact.scaled_value is None:
            report.unresolved.append((e, fact))
        elif abs(fact.scaled_value - e.scaled_value) <= tolerance:
            report.matched.append((e, fact))
        else:
            report.mismatched.append((e, fact))
    return report


# ---------------------------------------------------------------- to the store

def to_extracted_facts(facts: list[StatementFact], *, source: str, document_url: str,
                       knowledge_date: datetime, retrieval_date: datetime,
                       entity: Any = None) -> list[Any]:
    """Accepted facts only, as ``core.domain.ExtractedFact``.

    ``knowledge_date`` must be when the filing became public — never the
    period end — which is what keeps a study from seeing results early.
    """
    from core.domain import ExtractedFact

    if knowledge_date.tzinfo is None or retrieval_date.tzinfo is None:
        raise ValueError("knowledge and retrieval dates must be timezone-aware")
    out = []
    for f in facts:
        if f.status != "accepted" or f.scaled_value is None or f.period_end is None:
            continue
        out.append(ExtractedFact(
            source=source, document_url=document_url, document_sha256=f.document_sha256,
            page=f.page, label=f.label, value=f.scaled_value, unit=f.currency or "",
            entity=entity, effective_date=f.period_end, knowledge_date=knowledge_date,
            retrieval_date=retrieval_date, extraction_method=f.extraction_method,
            confidence=f.overall_confidence,
            note=(f"cell {f.cell!r} r{f.row}c{f.column} t{f.table_index}; scale {f.scale}; "
                  f"period {f.period_raw!r}; validation {f.validation}; {EXTRACTOR_VERSION}")))
    return out
