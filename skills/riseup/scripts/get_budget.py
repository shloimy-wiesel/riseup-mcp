#!/usr/bin/env python3
"""Fetch a RiseUp monthly budget (envelopes: planned vs. actual).

Prints the raw budget JSON to stdout so you can read it directly or pipe it to
`jq`. See references/response-shapes.md for the field meanings.

Usage:
    python get_budget.py [DATE] [--months-back N]

DATE (optional, default "current"):
    YYYY-MM      a specific month, e.g. 2026-05
    current      the current cashflow month
    previous     the previous cashflow month

--months-back N (optional, 0..12):
    Also return the N months preceding DATE in one response. Requires DATE to
    be an explicit YYYY-MM (not "current"/"previous"). Watch the rate limits.

Examples:
    RISEUP_PAT=riseup_pat_... python get_budget.py current
    RISEUP_PAT=riseup_pat_... python get_budget.py 2026-05
    RISEUP_PAT=riseup_pat_... python get_budget.py 2026-05 --months-back 3 | jq '.'
"""

import argparse
import re
import sys

from riseup_client import quote_segment, riseup_get, run

DATE_RE = re.compile(r"^(\d{4}-\d{2}|current|previous)$")
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")


def main():
    parser = argparse.ArgumentParser(
        description="Fetch a RiseUp monthly budget.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "date",
        nargs="?",
        default="current",
        help='Month to fetch: "YYYY-MM", "current", or "previous". Default: current.',
    )
    parser.add_argument(
        "--months-back",
        type=int,
        default=None,
        metavar="N",
        help="Also include the N (0..12) months preceding DATE. Requires an explicit YYYY-MM date.",
    )
    args = parser.parse_args()

    if not DATE_RE.match(args.date):
        sys.stderr.write(
            f'Error: invalid date "{args.date}". Use "YYYY-MM" (e.g. 2026-05), '
            '"current", or "previous".\n'
        )
        sys.exit(2)

    months_back = args.months_back
    if months_back is not None:
        if not MONTH_RE.match(args.date):
            sys.stderr.write(
                "Error: --months-back requires an explicit YYYY-MM date "
                '(not "current"/"previous").\n'
            )
            sys.exit(2)
        if not 0 <= months_back <= 12:
            sys.stderr.write("Error: --months-back must be between 0 and 12.\n")
            sys.exit(2)

    def fetch(config):
        path = f"/api/external/budget/{quote_segment(args.date)}"
        if months_back is not None:
            path += f"/{months_back}"
        return riseup_get(config, path)

    run(fetch)


if __name__ == "__main__":
    main()
