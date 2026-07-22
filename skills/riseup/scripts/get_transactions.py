#!/usr/bin/env python3
"""Fetch individual RiseUp cashflow transactions, filtered.

Prints the raw transactions JSON to stdout so you can read it directly or pipe
it to `jq`. See references/response-shapes.md for the field meanings.

Filters combine with AND. At least one of --month or --date is required —
the API rejects unfiltered queries to avoid unbounded results. (businessName
alone is not enough.)

Usage:
    python get_transactions.py --month YYYY-MM [--business NAME]
    python get_transactions.py --date YYYY-MM-DD [--business NAME]

Options:
    --month YYYY-MM     Cashflow month, e.g. 2026-06. The API does NOT accept
                        "current"/"previous" here — compute the month from
                        today's date if the user said "this month".
    --date YYYY-MM-DD   Exact transaction date, e.g. 2026-06-15.
    --business NAME     Case-insensitive substring of the merchant name
                        (e.g. "wolt" matches "Wolt Israel"). Max 100 chars.

Examples:
    RISEUP_PAT=riseup_pat_... python get_transactions.py --month 2026-06
    RISEUP_PAT=riseup_pat_... python get_transactions.py --month 2026-06 --business wolt
    RISEUP_PAT=riseup_pat_... python get_transactions.py --date 2026-06-15 | jq '.transactions | length'
"""

import argparse
import re
import sys

from riseup_client import build_query, riseup_get, run

MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Reject HTML/code chars in the merchant filter, matching the API's own validator.
BUSINESS_FORBIDDEN_RE = re.compile(r"""[<>{}\[\]\\/"']""")


def main():
    parser = argparse.ArgumentParser(
        description="Fetch individual RiseUp cashflow transactions.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--month", metavar="YYYY-MM", help="Cashflow month, e.g. 2026-06.")
    parser.add_argument("--date", metavar="YYYY-MM-DD", help="Exact transaction date.")
    parser.add_argument(
        "--business",
        metavar="NAME",
        help="Case-insensitive substring of the merchant name. Max 100 chars.",
    )
    args = parser.parse_args()

    if not args.month and not args.date:
        sys.stderr.write(
            'Error: provide --month ("YYYY-MM") or --date ("YYYY-MM-DD") — '
            "--business alone is not enough. Compute the month from today's "
            'date if the user asked about "this month".\n'
        )
        sys.exit(2)
    if args.month and not MONTH_RE.match(args.month):
        sys.stderr.write('Error: --month must be "YYYY-MM" (e.g. 2026-06).\n')
        sys.exit(2)
    if args.date and not DAY_RE.match(args.date):
        sys.stderr.write('Error: --date must be "YYYY-MM-DD" (e.g. 2026-06-15).\n')
        sys.exit(2)
    if args.business is not None:
        if len(args.business) > 100:
            sys.stderr.write("Error: --business must be at most 100 characters.\n")
            sys.exit(2)
        if BUSINESS_FORBIDDEN_RE.search(args.business):
            sys.stderr.write("Error: --business must not contain <>{}[]\\/\"' characters.\n")
            sys.exit(2)

    def fetch(config):
        qs = build_query(
            {
                "cashflowMonth": args.month,
                "transactionDate": args.date,
                "businessName": args.business,
            }
        )
        path = f"/api/external/transactions{f'?{qs}' if qs else ''}"
        return riseup_get(config, path)

    run(fetch)


if __name__ == "__main__":
    main()
