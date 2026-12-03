"""Reading EGX WebService `GetCompanyList` responses — parser, never fetcher.

`www.egx.com.eg` is behind an F5 appliance that resets any request from a
non-browser client, host-wide: the TLS handshake completes against a valid
EGX certificate, the HTTP request is delivered in full, and the connection is
then reset. Confirmed across `/WebService.asmx`, `?WSDL`,
`?op=GetCompanyList` and `/en/homepage.aspx` (`docs/data-sources/egx-webservice.md`).

**Browser-public and automation-blocked are different states**, and this
module exists because of the difference. `GetCompanyList(prefixText, count)`
is publicly documented and renders for a person. So the operator obtains a
response, and this parses it locally — the same division already used for the
EGX Daily Report, where `docs/design/path-to-first-signal.md` §2 records that
hand-downloading is permitted viewing and local parsing is the operator's
call.

**There is deliberately no HTTP code in this module, and none should be
added.** Not an oversight and not a stub. A fetch function here would be one
import away from a scheduled job, which is both the WAF's answer and ADR
0026's — EGX's terms prohibit storing its content in an electronic retrieval
system. Keeping the network out means the module cannot quietly become the
thing both of those forbid.

## It refuses to guess what the fields mean

`prefixText`/`count` is the ASP.NET `AutoCompleteExtender` signature, whose
convention is a flat list of strings. What is *inside* each string is a
per-application choice: a bare company name, `Name|Code`, `Name (TICKER)`, or
a `CreateAutoCompleteItem` pair. Guessing wrongly would bind a ticker column
to a Reuters code or an internal identifier, silently.

So parsing is split in two. `parse_company_list` extracts the strings and
makes no claim about them. `analyse` reports what structure is actually
present — delimiters, field counts, scripts, duplicates — so a person can
read the answer off real data. Only once a `FieldLayout` is supplied *with
its evidence* will `to_securities` map anything, and an unconfirmed layout
raises.

This is the same posture as `egxdata.symbols`: a verified mapping or nothing.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from xml.etree import ElementTree

from egxdata.symbols import Security, VendorTicker

#: The vendor name these mappings are recorded under.
EGX_WEBSERVICE = "egx_webservice"

#: Operation this module reads. Recorded so the provenance string names the
#: exact source, not just the host.
OPERATION = "GetCompanyList"

#: Delimiters worth counting when describing an unknown payload. Presence is
#: reported; none of them is assumed to be *the* delimiter.
_CANDIDATE_DELIMITERS: tuple[str, ...] = ("|", ";", "\t", " - ", " – ", ",", "*", "^")

# Arabic block plus supplement, extended-A, and presentation forms. Duplicated
# rather than imported from ``pdf_reader.languages``: that package pulls in
# pdfplumber, which is a heavy dependency for one predicate, and ``egx`` does
# not otherwise depend on it.
_ARABIC = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_LATIN = re.compile(r"[A-Za-z]")


class UnconfirmedLayout(ValueError):
    """A mapping was requested before the field layout was established."""


class MalformedResponse(ValueError):
    """The payload is not a shape this parser recognises."""


@dataclass(frozen=True)
class CompanyListEntry:
    """One string as it appeared, with its position. No interpretation."""

    index: int
    raw: str

    @property
    def has_arabic(self) -> bool:
        return bool(_ARABIC.search(self.raw))

    @property
    def has_latin(self) -> bool:
        return bool(_LATIN.search(self.raw))

    def split_on(self, delimiter: str) -> tuple[str, ...]:
        return tuple(part.strip() for part in self.raw.split(delimiter))


def parse_company_list(payload: str | bytes) -> tuple[CompanyListEntry, ...]:
    """Extract the strings from a `GetCompanyList` response.

    Handles the two shapes an ASMX `ScriptService` returns: SOAP/GET XML
    (`<ArrayOfString><string>…</string></ArrayOfString>`, namespaced or not)
    and the JSON envelope `{"d": [...]}`. Anything else raises rather than
    returning an empty list, because an empty list and an unparsed payload
    would otherwise be indistinguishable at the call site.
    """
    text = payload.decode("utf-8-sig") if isinstance(payload, bytes) else payload
    stripped = text.strip()
    if not stripped:
        raise MalformedResponse("empty payload")

    if stripped.startswith("{"):
        import json

        try:
            document = json.loads(stripped)
        except json.JSONDecodeError as error:
            raise MalformedResponse(f"payload starts with '{{' but is not JSON: {error}") from None
        if not isinstance(document, dict) or "d" not in document:
            raise MalformedResponse("JSON payload has no 'd' member; not an ASMX ScriptService envelope")
        items = document["d"]
        if not isinstance(items, list):
            raise MalformedResponse(f"'d' is {type(items).__name__}, expected a list")
        return tuple(
            CompanyListEntry(index=i, raw=str(item)) for i, item in enumerate(items)
        )

    try:
        root = ElementTree.fromstring(stripped)
    except ElementTree.ParseError as error:
        raise MalformedResponse(f"not XML and not JSON: {error}") from None

    # Namespace-agnostic: ASMX emits http://tempuri.org/ by default, but a
    # deployment may set its own, and matching on the local name is the part
    # that is stable.
    values = [
        (element.text or "")
        for element in root.iter()
        if element.tag.rsplit("}", 1)[-1] == "string"
    ]
    if not values:
        raise MalformedResponse(
            "XML contains no <string> elements; expected ArrayOfString. "
            f"Root element is {root.tag!r}"
        )
    return tuple(
        CompanyListEntry(index=i, raw=value.strip()) for i, value in enumerate(values)
    )


@dataclass(frozen=True)
class StructureReport:
    """What a response actually contains, so nobody has to guess.

    Every field is a count or a sample taken from the payload. Nothing here
    interprets a field as a ticker, a name or an identifier — that is the
    judgement this report exists to inform rather than pre-empt.
    """

    n_entries: int
    n_unique: int
    duplicates: tuple[str, ...]
    delimiter_counts: dict[str, int]
    field_counts_by_delimiter: dict[str, dict[int, int]]
    n_arabic: int
    n_latin: int
    n_mixed: int
    blank_entries: int
    samples: tuple[str, ...]

    @property
    def has_duplicates(self) -> bool:
        return bool(self.duplicates)

    @property
    def consistent_delimiters(self) -> tuple[str, ...]:
        """Delimiters that appear in **every** entry the same number of times.

        A delimiter that splits every row into the same field count is the
        only kind worth proposing as a layout. One that appears in 80% of rows
        is punctuation inside a name.
        """
        consistent = []
        for delimiter, counts in self.field_counts_by_delimiter.items():
            if len(counts) == 1 and next(iter(counts)) > 1:
                consistent.append(delimiter)
        return tuple(sorted(consistent))

    def summary(self) -> dict[str, object]:
        return {
            "n_entries": self.n_entries,
            "n_unique": self.n_unique,
            "duplicates": list(self.duplicates[:10]),
            "delimiter_counts": self.delimiter_counts,
            "consistent_delimiters": list(self.consistent_delimiters),
            "n_arabic": self.n_arabic,
            "n_latin": self.n_latin,
            "n_mixed": self.n_mixed,
            "blank_entries": self.blank_entries,
            "samples": list(self.samples),
        }


def analyse(entries: tuple[CompanyListEntry, ...]) -> StructureReport:
    """Describe a response without interpreting it."""
    raws = [e.raw for e in entries]
    counts = Counter(raws)
    delimiter_counts = {
        d: sum(1 for r in raws if d in r) for d in _CANDIDATE_DELIMITERS
    }
    field_counts: dict[str, dict[int, int]] = {}
    for delimiter, present in delimiter_counts.items():
        if present == 0:
            continue
        per_entry = Counter(len(r.split(delimiter)) for r in raws)
        field_counts[delimiter] = dict(sorted(per_entry.items()))

    return StructureReport(
        n_entries=len(entries),
        n_unique=len(counts),
        duplicates=tuple(sorted(v for v, c in counts.items() if c > 1)),
        delimiter_counts={d: c for d, c in delimiter_counts.items() if c},
        field_counts_by_delimiter=field_counts,
        n_arabic=sum(1 for e in entries if e.has_arabic and not e.has_latin),
        n_latin=sum(1 for e in entries if e.has_latin and not e.has_arabic),
        n_mixed=sum(1 for e in entries if e.has_arabic and e.has_latin),
        blank_entries=sum(1 for e in entries if not e.raw),
        samples=tuple(raws[:5]),
    )


#: Field names a layout may declare. Restricted on purpose: these are the
#: identifier kinds the registry knows how to hold, and a name outside this
#: set is almost always a guess about a column nobody has identified.
KNOWN_FIELDS: frozenset[str] = frozenset(
    {"name", "name_ar", "ticker", "reuters", "isin", "egx_id", "ignore"}
)


@dataclass(frozen=True)
class FieldLayout:
    """What each field in an entry means, and who established it.

    ``confirmed_by`` is mandatory and must describe an observation — a
    response inspected, a page of the EGX site read, a value cross-checked
    against a known security. "Looks like a ticker" is not a confirmation,
    and the whole module exists because that guess is easy to make and
    invisible when wrong.
    """

    delimiter: str
    fields: tuple[str, ...]
    confirmed_by: str
    confirmed_on: date

    def __post_init__(self) -> None:
        if not self.confirmed_by.strip():
            raise UnconfirmedLayout(
                "a FieldLayout needs confirmed_by naming the observation that "
                "established it. Run analyse() and read the structure off real "
                "data; do not assert a layout from the operation signature."
            )
        unknown = set(self.fields) - KNOWN_FIELDS
        if unknown:
            raise UnconfirmedLayout(
                f"unknown field name(s) {sorted(unknown)}; known: {sorted(KNOWN_FIELDS)}"
            )
        if "ticker" not in self.fields:
            raise UnconfirmedLayout(
                "a layout with no 'ticker' field cannot produce securities. Use "
                "'ignore' for columns whose meaning is not yet established."
            )
        if len(self.fields) != len(set(f for f in self.fields if f != "ignore")) + \
                sum(1 for f in self.fields if f == "ignore"):
            raise UnconfirmedLayout("each field name may appear once, apart from 'ignore'")


@dataclass(frozen=True)
class MappedCompany:
    """One entry resolved under a confirmed layout."""

    ticker: str
    name: str | None
    name_ar: str | None
    reuters: str | None
    isin: str | None
    egx_id: str | None
    source_entry: CompanyListEntry

    def to_security(self, verified_on: date, confirmed_by: str) -> Security:
        """A registry ``Security`` carrying this operation as its evidence.

        Venue is ``EGX`` and currency ``EGP`` because `GetCompanyList` is the
        Egyptian Exchange's own company list; both are properties of the
        source, not inferences about the row.
        """
        return Security(
            canonical=self.ticker,
            name=self.name or self.ticker,
            venue="EGX",
            currency="EGP",
            isin=self.isin,
            note=(
                f"Discovered via EGX WebService {OPERATION}. Listing status is "
                "not asserted: the operation is an autocomplete source and says "
                "nothing about whether this security was listed on any date."
            ),
            tickers=(
                VendorTicker(
                    vendor=EGX_WEBSERVICE,
                    ticker=self.ticker,
                    verified_on=verified_on,
                    method=f"{OPERATION}(prefixText, count) response parsed locally",
                    evidence=(
                        f"entry #{self.source_entry.index}: {self.source_entry.raw!r}; "
                        f"layout confirmed by: {confirmed_by}"
                    ),
                ),
            ),
        )


def to_companies(
    entries: tuple[CompanyListEntry, ...], layout: FieldLayout
) -> tuple[tuple[MappedCompany, ...], tuple[CompanyListEntry, ...]]:
    """Apply a confirmed layout. Returns the mapped rows and the rejects.

    Rejects are returned rather than dropped or raised on: a response where
    three rows in two hundred do not fit the layout is informative, and both
    silently discarding them and aborting the whole parse would hide it.
    """
    mapped: list[MappedCompany] = []
    rejected: list[CompanyListEntry] = []
    for entry in entries:
        parts = entry.split_on(layout.delimiter)
        if len(parts) != len(layout.fields):
            rejected.append(entry)
            continue
        values = dict(zip(layout.fields, parts))
        ticker = values.get("ticker", "").strip()
        if not ticker:
            rejected.append(entry)
            continue
        mapped.append(
            MappedCompany(
                ticker=ticker,
                name=values.get("name") or None,
                name_ar=values.get("name_ar") or None,
                reuters=values.get("reuters") or None,
                isin=values.get("isin") or None,
                egx_id=values.get("egx_id") or None,
                source_entry=entry,
            )
        )
    return tuple(mapped), tuple(rejected)
