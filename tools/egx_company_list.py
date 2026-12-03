"""Read an EGX WebService ``GetCompanyList`` response you obtained yourself.

    # 1. describe what the response actually contains
    uv run python tools/egx_company_list.py --file response.xml

    # 2. once you can see the structure, map it -- with your evidence
    uv run python tools/egx_company_list.py --file response.xml \
        --delimiter '|' --fields name,ticker \
        --confirmed-by "COMI row matches the known EODHD ticker COMI.EGX"

This tool does not fetch. `www.egx.com.eg` resets non-browser clients, and
`docs/adr/0026` prohibits storing EGX content in an electronic retrieval
system; obtaining the response is the operator's act, in a browser, and
parsing it locally is what this does.

Step 1 makes no claim about what the fields mean. Step 2 needs you to say
what you checked, because binding the wrong column to `ticker` is invisible
once it is done.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from egxdata.webservice import (
    FieldLayout,
    MalformedResponse,
    UnconfirmedLayout,
    analyse,
    parse_company_list,
    to_companies,
)

RULE = "─" * 74


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True, type=Path, help="the saved response")
    parser.add_argument("--delimiter", help="field separator, once you know it")
    parser.add_argument("--fields", help="comma-separated field names in order")
    parser.add_argument("--confirmed-by", help="what observation established the layout")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        entries = parse_company_list(args.file.read_bytes())
    except MalformedResponse as error:
        print(f"Could not parse {args.file}: {error}", file=sys.stderr)
        print(
            "\nIf the file is an HTML error page, the request was refused rather "
            "than served. Open the URL in a browser and save what renders.",
            file=sys.stderr,
        )
        return 2

    report = analyse(entries)

    if not args.delimiter:
        if args.json:
            print(json.dumps(report.summary(), indent=2, ensure_ascii=False))
            return 0
        print(RULE)
        print(f"GetCompanyList — {report.n_entries} entries from {args.file}")
        print(RULE)
        print(f"  unique        : {report.n_unique}"
              + (f"   ({len(report.duplicates)} duplicated)" if report.has_duplicates else ""))
        print(f"  script        : {report.n_latin} Latin, {report.n_arabic} Arabic, "
              f"{report.n_mixed} mixed")
        if report.blank_entries:
            print(f"  blank entries : {report.blank_entries}")
        print(f"\n  delimiters present : {report.delimiter_counts or 'none'}")
        for delimiter, counts in report.field_counts_by_delimiter.items():
            print(f"    {delimiter!r}: fields-per-entry {counts}")
        print(f"  splits every entry evenly : {report.consistent_delimiters or 'none'}")
        print("\n  first entries:")
        for sample in report.samples:
            print(f"    {sample!r}")
        if report.has_duplicates:
            print(f"\n  duplicated: {report.duplicates[:5]}")
        print(
            "\n  No field has been interpreted. Read the structure above, check one\n"
            "  row against a security you already know, then re-run with\n"
            "  --delimiter/--fields/--confirmed-by."
        )
        return 0

    if not args.fields or not args.confirmed_by:
        print("--fields and --confirmed-by are required with --delimiter", file=sys.stderr)
        return 2

    try:
        layout = FieldLayout(
            delimiter=args.delimiter,
            fields=tuple(f.strip() for f in args.fields.split(",")),
            confirmed_by=args.confirmed_by,
            confirmed_on=date.today(),
        )
    except UnconfirmedLayout as error:
        print(f"Layout rejected: {error}", file=sys.stderr)
        return 2

    mapped, rejected = to_companies(entries, layout)
    if args.json:
        print(json.dumps(
            {
                "mapped": [
                    {"ticker": m.ticker, "name": m.name, "name_ar": m.name_ar,
                     "reuters": m.reuters, "isin": m.isin, "egx_id": m.egx_id}
                    for m in mapped
                ],
                "rejected": [r.raw for r in rejected],
            }, indent=2, ensure_ascii=False))
        return 0

    print(f"{RULE}\nMapped {len(mapped)} of {len(entries)} entries\n{RULE}")
    for company in mapped[:20]:
        extra = " ".join(
            f"{k}={v}" for k, v in
            (("reuters", company.reuters), ("isin", company.isin), ("egx_id", company.egx_id))
            if v
        )
        print(f"  {company.ticker:<10} {(company.name or '')[:44]:<46}{extra}")
    if len(mapped) > 20:
        print(f"  … {len(mapped) - 20} more")
    if rejected:
        print(f"\n  {len(rejected)} entries did not fit the layout:")
        for entry in rejected[:10]:
            print(f"    #{entry.index}: {entry.raw!r}")
        print("\n  These are a finding, not noise. A layout that fits 197 of 200 rows\n"
              "  is probably right about 197 and wrong about what the other 3 are.")
    print("\n  Nothing was written to the store. Listing status is NOT established:\n"
          "  an autocomplete source says nothing about what was listed on any date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
