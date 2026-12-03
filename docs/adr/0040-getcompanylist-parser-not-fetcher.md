# 40. `GetCompanyList`: a parser the operator feeds, not a fetcher

Date: 2026-09-20

## Status

Accepted.

## Context

`GetCompanyList(prefixText, count)` was confirmed by the operator as publicly
documented at `www.egx.com.eg/WebService.asmx?op=GetCompanyList`, returning
XML containing company strings. It is EGX's own operation, which makes it
**authoritative for security identity** — the thing no other source in this
project can claim.

It is also unreachable from here. The host resets non-browser clients
host-wide: 8 of 8 attempts across `?op=GetCompanyList`, `?WSDL`,
`/WebService.asmx` and `/en/homepage.aspx`.

The operator's framing was the useful one: *browser-public and
automation-blocked are separate states*, and an endpoint is not useless
merely because automated HTTP fails.

## Decision

**Build a parser with no network code, and make the operator the fetcher.**

This is not a workaround; it is the division the project already uses. The
EGX Daily Report is obtained by hand and parsed locally, and
`path-to-first-signal.md` §2 records why that is permitted where automated
collection is not: viewing is allowed, and what the operator does with a file
on their own machine is their call.

Applied here: the operator opens the documented operation in a browser and
saves what renders; `egxdata.webservice` parses it; `tools/egx_company_list.py`
is the interface.

### No HTTP in the module, asserted by a test

`test_module_contains_no_http_client` greps the source for `requests`,
`urllib`, `httpx`, `urlopen` and `http.client`. A fetch function here would
be one import away from a scheduled job, which is simultaneously what the WAF
refuses and what ADR 0026's terms prohibit. The module's legitimacy depends
on it staying a parser, so that is enforced rather than intended.

### It refuses to say what the fields mean

`prefixText`/`count` is the ASP.NET `AutoCompleteExtender` signature. Its
convention is a flat list of strings; what is *inside* each string is a
per-application choice — a bare name, `Name|Code`, `Name (TICKER)`, or a
`CreateAutoCompleteItem` pair.

The task said: *do not infer; verify from actual responses*. Since no
response could be obtained, inferring would have been the only alternative to
stopping — and a wrong inference here is silent. Binding an internal EGX
identifier to `ticker` produces securities that are well-formed, provenanced,
and wrong.

So parsing is split:

- `parse_company_list` extracts strings and claims nothing about them.
- `analyse` reports what is *present* — which delimiters occur, how many
  fields each produces, Arabic/Latin/mixed counts, duplicates, blanks — and
  names no field.
- `to_companies` maps only under a `FieldLayout`, which cannot be constructed
  without `confirmed_by` describing the observation that established it.

`consistent_delimiters` earns its place: it reports only delimiters that
split *every* entry into the same field count. One appearing in 80% of rows
is punctuation inside a company name, and proposing it as a layout is how the
wrong column becomes the ticker.

### Rejected rows are returned, not dropped or raised on

A layout fitting 197 of 200 rows is probably right about 197 and wrong about
what the other three are. Dropping them hides that; aborting loses the 197.
Both the mapped rows and the rejects come back.

### Unparseable payloads raise rather than returning empty

The WAF serves an HTML error page to some clients. Parsing that to an empty
list would read as "EGX lists no companies" — a false, confident answer.
Eight malformed shapes are tested, HTML among them.

### Discovered securities do not assert listing status

`MappedCompany.to_security` writes a note saying the operation says nothing
about whether a security was listed on any date, and a test asserts the note
survives. **Autocomplete membership is not listing membership.** This is the
single most dangerous thing about the source: a current-securities list
carrying EGX's own authority is more tempting to use as a universe than
borsa's was, and would be survivorship bias with the exchange's name on it.

## Consequences

**Nothing is usable until the operator supplies one response.** That is a
real limitation and it is the honest one. Every question the task asked about
this endpoint — what the fields are, whether `prefixText=""` returns
everything, what `count` caps at, whether delisted securities appear, whether
Arabic and English names both occur — is answered by running the tool on a
saved response, and none can be answered without it.

**Whether delisted securities appear is the question that matters.** If they
do, this becomes a route to the survivorship problem that no vendor sells and
three surveys failed to find. If they do not, it is a convenience that
improves identity mapping and nothing more. The tool reports it either way;
nobody can predict it.

**It does not become the foundational market-data source.** The goal stated
was to determine whether the EGX WebService could be "the free foundational
source for the project's security registry and market data". On the evidence:
plausibly useful for the *registry*, and not for *market data*. Market data
needs repeated collection over time, which is automated collection, which is
both WAF-blocked and prohibited by ADR 0026. A hand-fetched response is a
point-in-time identity snapshot, not a series.

**The six other operation families remain unenumerated.**
`GetIndexChartData` and the quote, historical, index, sector,
corporate-action and trade operations could not be listed, because the WSDL
is unreachable. Their names are not confirmed to exist.

## Alternatives rejected

**Infer the field layout from the signature and ship a working parser.** It
would very likely be right, and the failure mode when wrong is invisible.
"Very likely right" is the standard this project exists to reject.

**Ship a fetcher and let the operator decide whether to run it.** Moves the
WAF and ToS decision into a runtime flag, where it will be flipped. The
absence of the capability is the safeguard.

**Wait for a response before building anything.** Rejected because the
parser is the part that takes work, and building it now means one paste turns
into an answer. It also fixes the analysis method *before* seeing the data,
which is worth something on its own.
