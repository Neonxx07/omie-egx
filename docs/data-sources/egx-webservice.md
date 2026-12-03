# EGX WebService (`www.egx.com.eg/WebService.asmx`)

**Used for:** nothing. Investigated 2026-09-20; **not reachable within this
project's rules.** See ADR 0039.

**Access verdict: BLOCKED BY WAF — not testable without bypassing an access
control.** Every request from a non-browser client is reset by the edge
appliance after the HTTP request is received. The WSDL could not be
retrieved, so no operation could be enumerated or tested.

## What was observed

| step | result |
|---|---|
| DNS | resolves to 4 addresses (`102.223.144-147.2`) |
| TCP :443 | connects |
| TLS handshake | **completes and verifies** — cert `C=EG, O=THE EGYPTIAN EXCHANGE, CN=*.egx.com.eg`, issued by Thawte TLS RSA CA G1 |
| HTTP request sent | `Request completely sent off` |
| response | **`Connection reset by peer` (errno 54)** |
| `http://` on :80 | `HTTP/1.0 302` → `https://www.egx.com.eg/`, `Server: BigIP` |

The reset happens **after** the request is delivered, not during the
handshake. The server is an F5 BigIP appliance. A well-formed
`GET / HTTP/1.1` with `User-Agent: curl/8.7.1` is received and answered with
a reset rather than a status code.

That is an application-layer filter making a decision about the client, not a
network fault. Confirmed consistent: **6 of 6 attempts** across
`/WebService.asmx` and `/WebService.asmx?WSDL`, spaced four seconds apart,
all reset.

## Why the investigation stopped there

The only ways past an appliance that resets on client characteristics are to
impersonate a browser — spoof the `User-Agent`, match a browser's TLS
fingerprint, or route through a different network. All three are bypassing a
WAF.

This was ruled out three times over:

1. The task specified it: *"No bypassing authentication, WAF, CAPTCHA, rate
   limits, or access controls."*
2. ADR 0026 **disqualified the `egx` PyPI package for exactly this** — it
   spoofed a browser User-Agent and forged a `google.com` Referer to get past
   a block. Doing the same thing ourselves would make that judgement
   worthless.
3. `docs/BRIEF.md`: *"If a source's legal/technical access is unclear, STOP
   and report it."*

A server that resets non-browser clients is telling automated clients not to
call it. That the message arrives as a TCP reset rather than a `403` does not
change what it means.

## What this means for the operator

**A person opening `https://www.egx.com.eg/WebService.asmx` in a browser will
very likely see the operation list.** The block is against automated clients,
not against the public.

So the questions in the task — which operations exist, whether
`getIndexChartData` and `GetGoldCompaniesData` are anonymous, what the
response schemas are — remain **answerable by a person**, and unanswerable by
this project's tooling. If you open that URL and the operation list renders,
paste it and the analysis can proceed on the documentation. That is reading
what the site serves to a browser, which is what its terms permit.

It would still not make an automated adapter permissible: ADR 0026 records
that EGX's terms prohibit storing its content in an electronic retrieval
system. The WAF and the terms are separate obstacles pointing the same way.

## `GetCompanyList(prefixText, count)`

Confirmed by the operator on 2026-09-20 as publicly documented at
`?op=GetCompanyList`, returning XML containing company strings. It has **not**
been retrieved by this project's tooling — the host resets us — so everything
below distinguishes what is known from what a response would settle.

| | |
|---|---|
| **ACCESS** | **Browser-public, automation-blocked.** Operator-confirmed as rendering; 8/8 resets from automated clients including `?op=GetCompanyList` itself |
| **FIELDS** | **Unestablished.** `prefixText`/`count` is the ASP.NET `AutoCompleteExtender` signature, whose convention is a flat list of strings. What is *inside* each string is a per-application choice |
| **IDENTIFIERS** | **Unestablished — deliberately not inferred.** Could be name only, `Name\|Code`, `Name (TICKER)`, or a `CreateAutoCompleteItem` pair. `egxdata.webservice.analyse` reports the structure of a real response so this can be read rather than guessed |
| **HISTORICAL_DEPTH** | **None.** A discovery operation with no time dimension. It returns what matches a prefix now |
| **INTRADAY** | Not applicable |
| **AUTH** | None apparent for browser access; not reachable to test |
| **RATE_LIMIT** | **Unestablished.** `count` bounds the response; no request-rate behaviour observed, and probing for one would be abuse |
| **PROVENANCE** | **EGX's own site** — authoritative for security *identity*, which is what makes it worth this trouble |
| **LICENSING** | ADR 0026: viewing and printing one copy is permitted; storing in an electronic retrieval system, derivative works and distribution are prohibited |
| **SURVIVORSHIP_IMPLICATION** | **Does not solve survivorship, and could quietly worsen it.** An autocomplete source almost certainly returns currently-tradeable securities. Treated as a universe it is a survivor-only list with EGX's authority attached — worse than borsa's, because it would look authoritative. Whether delisted securities appear is **question 4 below, unanswered** |

### What was built for it

`egxdata.webservice` — a parser, with no HTTP code and a test asserting none
appears. `tools/egx_company_list.py` describes a response the operator
supplies, then maps it only once a `FieldLayout` is given **with the
observation that confirmed it**. See ADR 0040.

### Questions a single real response would settle

1. What each field is — resolved by reading `analyse` output against a known
   security such as COMI.
2. Whether `prefixText=""` returns everything or nothing, and what `count`
   caps at.
3. **Whether delisted securities appear.** The one that matters most: if they
   do, this is a route to the survivorship problem; if not, it is a
   convenience.
4. Whether Arabic and English names both appear, and whether entries
   duplicate — both are counted by `analyse`.

## Other operations

The task prioritised `GetIndexChartData`, quote/market-watch, historical,
index, sector, corporate-action, trade and company operations. **None could
be enumerated**, because the WSDL is unreachable. Their names are not even
confirmed to exist. If the operation list renders in a browser, paste it and
each can be recorded to the same schedule as `GetCompanyList` above.

## Not tested, and why

`getIndexChartData` and `GetGoldCompaniesData` were explicitly requested.
Neither could be tested: without the WSDL there is no parameter list, and
without a response from the host there is nothing to call. Guessing SOAP
envelopes against a host that resets automated clients would be probing an
access control.

Everything else in the task's checklist — anonymous vs authenticated, exact
parameters, response schema, historical depth, update frequency, symbol
coverage, timestamps and delay, pagination and rate limits — is downstream of
retrieving the WSDL, and is therefore **unestablished**.
