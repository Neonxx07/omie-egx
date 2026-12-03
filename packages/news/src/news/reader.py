"""The News Reader: claims with evidence, from Arabic and English text.

Deterministic and rule-based, so every claim is reproducible from its
``extractor_version`` and the stored text. Each claim keeps the verbatim
supporting text and its offsets.

* **ISIN** — format and ISO 6166 check digit. An ISIN the *source* published
  in a structured field is a ``reported_fact``; one found in prose is an
  ``extracted_claim``. A bad check digit is ``rejected``.
* **Ticker** — from a gazetteer. A ticker that is also a common word, or that
  maps to more than one ISIN, is ``ambiguous`` with its candidates.
* **Organisation** — issuer names (EN/AR) and authorities.
* **Event type** — a bilingual keyword taxonomy. Specific types outrank
  generic ones; two specific types is ``ambiguous``. An EGX section that maps
  to a type is a ``reported_fact``.
* **Date** — ``dd/mm/yyyy``, ISO, and day-month-year with English or Arabic
  month names, in Western or Arabic-Indic digits. A date preceded by an
  effective-date or meeting cue gets that ``role``; otherwise none.
* **Figure** — a number next to a currency word or ``%``, parsed by
  ``filings.numerals``; an ambiguous separator is ``ambiguous``, never guessed.
* **Sector** — only via the gazetteer's issuer → sector map.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from filings.numerals import normalise_digits, parse_number

from news.model import Claim, ClaimKind, ClaimStatus, NewsItem
from news.text import matching_key

__all__ = ["EXTRACTOR_VERSION", "Gazetteer", "Issuer", "isin_is_valid", "read_item"]

EXTRACTOR_VERSION = "news-reader/1.1.0"


# ---------------------------------------------------------------- ISIN

_ISIN = re.compile(r"\b([A-Z]{2}[A-Z0-9]{9}[0-9])\b")


def isin_is_valid(isin: str) -> bool:
    """ISO 6166: letters → numbers (A=10), then Luhn over the digit string."""
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin):
        return False
    digits = "".join(str(int(c, 36)) for c in isin[:-1])
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            n = n - 9 if n > 9 else n
        total += n
    return (10 - total % 10) % 10 == int(isin[-1])


# ---------------------------------------------------------------- gazetteer

@dataclass(frozen=True)
class Issuer:
    isin: str
    ticker: str
    name_en: str
    name_ar: str
    sector: str | None = None


COMMON_WORDS = frozenset({"ONE", "CAN", "ALL", "NEW", "FOR", "THE", "AND", "ARE", "BIG", "CAR",
                          "OIL", "GAS", "BANK", "FUND", "CASH", "GOLD", "EGX", "EGP", "CEO", "CFO",
                          "AGM", "EGM", "IPO", "USD", "GDP", "CPI", "MPC", "FRA", "CBE"})

AUTHORITIES = {
    "Central Bank of Egypt": ("central bank of egypt", "البنك المركزي المصري"),
    "Financial Regulatory Authority": ("financial regulatory authority", "الهيئة العامة للرقابة المالية"),
    "Egyptian Exchange": ("egyptian exchange", "البورصة المصرية"),
    "CAPMAS": ("capmas", "الجهاز المركزي للتعبئة العامة والإحصاء"),
    "Ministry of Finance": ("ministry of finance", "وزارة المالية"),
    "Ministry of Petroleum": ("ministry of petroleum", "وزارة البترول"),
}


@dataclass
class Gazetteer:
    issuers: list[Issuer]
    by_ticker: dict[str, list[Issuer]] = field(init=False)
    by_isin: dict[str, Issuer] = field(init=False)

    def __post_init__(self) -> None:
        self.by_ticker = {}
        for issuer in self.issuers:
            self.by_ticker.setdefault(issuer.ticker.upper(), []).append(issuer)
        self.by_isin = {i.isin: i for i in self.issuers}


# ---------------------------------------------------------------- event types

EVENT_TYPES: dict[str, tuple[str, ...]] = {
    "bond_coupon": ("bond dividends", "bond dividend", "bond coupon", "coupon payment",
                    "كوبون السندات", "عائد السندات", "عائد سندات"),
    "rights_issue": ("rights issue", "right issue", "subscription price", "حق الاكتتاب", "حقوق الاكتتاب"),
    "stock_split": ("stock split", "split of the par value", "تجزئة"),
    "cash_dividend": ("cash dividend", "dividend", "coupon", "توزيع أرباح", "توزيعات نقدية", "كوبون"),
    "bonus_shares": ("bonus share", "free shares", "أسهم مجانية"),
    "financial_results": ("financial results", "reports its results", "net profit", "net loss",
                          "القوائم المالية", "نتائج الأعمال", "صافي الربح", "صافي الخسارة"),
    "insider_trade": ("insider trading", "treasury stock", "تعاملات أعضاء", "أسهم الخزينة"),
    "rate_decision": ("monetary policy committee", "overnight deposit rate", "interest rate",
                      "لجنة السياسة النقدية", "سعر الفائدة", "أسعار العائد"),
    "cpi_release": ("inflation rate", "consumer price index", "annual inflation", "معدل التضخم",
                    "الرقم القياسي لأسعار المستهلكين"),
    "fuel_price_change": ("fuel prices", "fuel pricing committee", "أسعار الوقود",
                          "لجنة تسعير المنتجات البترولية", "أسعار البنزين"),
    "capital_change": ("capital increase", "capital decrease", "زيادة رأس المال", "تخفيض رأس المال"),
    "board_decision": ("board of directors", "board decisions", "مجلس الإدارة"),
    "general_assembly": ("general assembly", "agm", "egm", "الجمعية العامة"),
}
GENERIC = frozenset({"capital_change", "board_decision", "general_assembly"})
#: A more specific type whose wording contains another's cue replaces it
#: ("bond dividends" is not an equity cash dividend; measured on 2026-10-18,
#: 15 of 15 "dividend" titles in a genuine EGX sample were bond coupons).
SUBSUMES = {"bond_coupon": frozenset({"cash_dividend"})}

#: EGX ``section`` values that state the type themselves (stripped, lower-case).
SECTION_TYPES = {
    "insider trading executions/treasury stocks": "insider_trade",
    "shareholding structure": "shareholding_disclosure",
    "general assemblies": "general_assembly",
    "financial results": "financial_results",
}


# ---------------------------------------------------------------- dates

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "يناير": 1, "فبراير": 2, "مارس": 3, "ابريل": 4, "أبريل": 4, "مايو": 5, "يونيو": 6,
    "يوليو": 7, "اغسطس": 8, "أغسطس": 8, "سبتمبر": 9, "اكتوبر": 10, "أكتوبر": 10,
    "نوفمبر": 11, "ديسمبر": 12,
}
_MONTH_ALT = "|".join(sorted(map(re.escape, MONTHS), key=len, reverse=True))
_DMY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DAY_MONTH_YEAR = re.compile(rf"\b(\d{{1,2}})\s+({_MONTH_ALT})\s*,?\s+(\d{{4}})\b", re.IGNORECASE)

ROLE_CUES = {
    "effective": ("ex-date", "ex date", "effective", "distribution date", "split date", "till",
                  "until", "اعتبارا من", "اعتبارًا من", "تاريخ التوزيع", "حتى"),
    "event": ("held on", "meeting on", "meeting held", "المنعقد", "المنعقدة"),
}


# ---------------------------------------------------------------- figures

_NUMBER = r"[\(\-]?[0-9٠-٩][0-9٠-٩,.٫٬]*\)?"   # Western or Arabic-Indic digits
_CURRENCY = r"(?:EGP|L\.E\.?|USD|US\$|جنيه(?:ا)?(?:\s+مصري)?|ج\.م\.?|دولار)"
_FIGURE = re.compile(rf"(?:(?P<cur1>{_CURRENCY})\s*(?P<n1>{_NUMBER})|(?P<n2>{_NUMBER})\s*(?P<cur2>{_CURRENCY}|%))")


def _unit(token: str) -> str:
    t = token.strip()
    if t == "%":
        return "percent"
    if t.upper().startswith(("USD", "US$")) or "دولار" in t:
        return "USD"
    return "EGP"


# ---------------------------------------------------------------- reader

def _claim(item: NewsItem, kind: ClaimKind, fld: str, value: str | float | None,
           status: ClaimStatus, evidence: str, span: tuple[int, int], text_field: str,
           confidence: float, **extra: object) -> Claim:
    return Claim(item.key, item.version, kind, fld, value if status is ClaimStatus.ACCEPTED else None,
                 status, evidence, span, text_field, confidence, EXTRACTOR_VERSION, **extra)  # type: ignore[arg-type]


def _texts(item: NewsItem) -> list[tuple[str, str]]:
    return [(name, text) for name, text in (("title", item.title), ("summary", item.summary),
                                            ("body", item.body or ""), ("title_alt", item.title_alt or ""),
                                            ("summary_alt", item.summary_alt or "")) if text]


def _window(text: str, start: int, end: int, before: int = 40) -> str:
    return text[max(0, start - before):end]


def read_item(item: NewsItem, gazetteer: Gazetteer) -> list[Claim]:
    claims: list[Claim] = []
    texts = _texts(item)

    # ISIN as published by the source.
    if item.isin:
        ok = isin_is_valid(item.isin)
        claims.append(_claim(item, ClaimKind.REPORTED_FACT, "isin", item.isin,
                             ClaimStatus.ACCEPTED if ok else ClaimStatus.REJECTED, item.isin, (0, 0),
                             "metadata", 1.0 if ok else 0.0,
                             reason="" if ok else "check digit fails"))
    seen_isins = {item.isin} if item.isin else set()
    for name, text in texts:
        for m in _ISIN.finditer(text):
            code = m.group(1)
            if code in seen_isins:
                continue
            seen_isins.add(code)
            ok = isin_is_valid(code)
            claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "isin", code,
                                 ClaimStatus.ACCEPTED if ok else ClaimStatus.REJECTED, code, m.span(1),
                                 name, 0.95 if ok else 0.0, reason="" if ok else "check digit fails"))

    # Tickers.
    for name, text in texts:
        for m in re.finditer(r"\b([A-Z]{3,5})(?:\.CA)?\b", text):
            ticker = m.group(1)
            matches = gazetteer.by_ticker.get(ticker)
            if not matches:
                continue
            if ticker in COMMON_WORDS or len(matches) > 1:
                reason = "also a common word" if ticker in COMMON_WORDS else "maps to several ISINs"
                claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "ticker", None,
                                     ClaimStatus.AMBIGUOUS, m.group(0), m.span(), name, 0.3,
                                     reason=reason, candidates=tuple(i.isin for i in matches)))
            else:
                claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "ticker", ticker,
                                     ClaimStatus.ACCEPTED, m.group(0), m.span(), name, 0.8))

    # Organisations: issuers by name, then authorities.
    found_orgs: set[str] = set()
    for name, text in texts:
        key = matching_key(text)
        for issuer in gazetteer.issuers:
            for label in (issuer.name_en, issuer.name_ar):
                k = matching_key(label)
                if k and k in key and issuer.isin not in found_orgs:
                    found_orgs.add(issuer.isin)
                    claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "organisation", issuer.isin,
                                         ClaimStatus.ACCEPTED, label, (0, 0), name, 0.85))
        for org, labels in AUTHORITIES.items():
            if org not in found_orgs and any(matching_key(l) in key for l in labels):
                found_orgs.add(org)
                claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "organisation", org,
                                     ClaimStatus.ACCEPTED, org, (0, 0), name, 0.85))

    # Sector, only through an issuer the source or text identified.
    for code in sorted(seen_isins | {c.value for c in claims if c.field == "organisation"
                                     and isinstance(c.value, str)}):
        known = gazetteer.by_isin.get(code) if code else None
        if known and known.sector:
            claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "sector", known.sector,
                                 ClaimStatus.ACCEPTED, known.isin, (0, 0), "metadata", 0.9))

    # Event type.
    section = (item.section or "").strip().lower()
    if section in SECTION_TYPES:
        claims.append(_claim(item, ClaimKind.REPORTED_FACT, "event_type", SECTION_TYPES[section],
                             ClaimStatus.ACCEPTED, item.section or "", (0, 0), "metadata", 1.0))
    else:
        hits: dict[str, tuple[str, tuple[int, int], str]] = {}
        for name, text in texts:
            lowered = text.lower()
            for etype, cues in EVENT_TYPES.items():
                for cue in cues:
                    pos = lowered.find(cue.lower())
                    if pos >= 0 and etype not in hits:
                        hits[etype] = (text[pos:pos + len(cue)], (pos, pos + len(cue)), name)
        for broad_type in [t for t in hits if t in SUBSUMES]:
            for narrow in SUBSUMES[broad_type]:
                hits.pop(narrow, None)
        specific = sorted(t for t in hits if t not in GENERIC)
        chosen = specific if specific else sorted(hits)
        if len(chosen) == 1:
            ev, span, name = hits[chosen[0]]
            claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "event_type", chosen[0],
                                 ClaimStatus.ACCEPTED, ev, span, name, 0.75))
        elif len(chosen) > 1:
            ev, span, name = hits[chosen[0]]
            claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "event_type", None,
                                 ClaimStatus.AMBIGUOUS, ev, span, name, 0.3,
                                 reason="several specific event types", candidates=tuple(chosen)))

    # Dates (on digit-normalised text; offsets are preserved because digits map 1:1).
    for name, text in texts:
        flat = normalise_digits(text)
        found: list[tuple[int, int, date | None, str]] = []
        for m in _DMY.finditer(flat):
            d, mo, y = map(int, m.groups())
            found.append((*m.span(), _safe_date(y, mo, d), text[m.start():m.end()]))
        for m in _ISO_DATE.finditer(flat):
            y, mo, d = map(int, m.groups())
            found.append((*m.span(), _safe_date(y, mo, d), text[m.start():m.end()]))
        for m in _DAY_MONTH_YEAR.finditer(flat):
            month = MONTHS.get(m.group(2).lower(), MONTHS.get(m.group(2)))
            found.append((*m.span(), _safe_date(int(m.group(3)), month or 0, int(m.group(1))),
                          text[m.start():m.end()]))
        for start, end, value, evidence in found:
            before = flat[max(0, start - 40):start].lower()
            role = next((r for r, cues in ROLE_CUES.items() if any(c in before for c in cues)), None)
            status = ClaimStatus.ACCEPTED if value else ClaimStatus.REJECTED
            claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "date",
                                 value.isoformat() if value else None, status,
                                 _window(text, start, end), (start, end), name,
                                 0.8 if value else 0.0, role=role,
                                 reason="" if value else "not a calendar date"))

    # Figures with units.
    for name, text in texts:
        for m in _FIGURE.finditer(text):
            raw = m.group("n1") or m.group("n2")
            unit = _unit(m.group("cur1") or m.group("cur2"))
            parsed = parse_number(raw.rstrip(".,"))
            if parsed.value is not None and not parsed.ambiguous:
                claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "figure", parsed.value,
                                     ClaimStatus.ACCEPTED, m.group(0), m.span(), name,
                                     min(0.8, parsed.confidence), unit=unit))
            else:
                claims.append(_claim(item, ClaimKind.EXTRACTED_CLAIM, "figure", None,
                                     ClaimStatus.AMBIGUOUS, m.group(0), m.span(), name, 0.2,
                                     unit=unit, reason="; ".join(parsed.reasons) or "unparsed"))
    return claims


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None
