---
name: riseup
description: >-
  Read the user's own RiseUp (רייזאפ) personal-finance data — monthly budget
  and individual cashflow transactions — by calling the RiseUp API directly
  with a Personal Access Token, no MCP server or npm install required. Use this
  whenever the user asks about their RiseUp budget, envelopes/categories,
  planned vs. actual spending, overspending, income, a specific month's budget,
  comparing months, or individual transactions/purchases at a given merchant —
  even if they don't say "RiseUp" but clearly mean their tracked cashflow. All
  amounts are in Israeli shekels (ILS).
---

# RiseUp personal-finance data

Fetch the user's own RiseUp cashflow data directly from the RiseUp API. This
skill is fully self-contained: two Python scripts (standard library only, no
dependencies, no server process) call the API and print JSON.

## When to use this

Reach for this skill whenever the user asks about their RiseUp finances:

- **Budget questions** → `scripts/get_budget.py`: "What's my budget this month?",
  "Am I overspending on restaurants?", "Compare my budget to last month",
  "How much did I plan for groceries?", "Show my May 2026 budget."
- **Transaction questions** → `scripts/get_transactions.py`: "What did I spend at
  Wolt?", "List my transactions in June", "How much was that purchase on the
  15th?", "Show my income transactions this month."

Rule of thumb: **budget** = categories/envelopes with planned-vs-actual;
**transactions** = individual line items filterable by month, date, or merchant.

## Setup: the Personal Access Token (one-time)

Both scripts read a RiseUp **Personal Access Token (PAT)** from the
`RISEUP_PAT` environment variable. There is nothing else to install or configure.

If `RISEUP_PAT` is not already set, ask the user to create one:

1. Go to <https://input.riseup.co.il/developer/tokens> (requires a logged-in
   RiseUp web session — minting a token uses the same 2FA as login).
2. Create a token, select the **`budget:read`** scope, and copy it. **It is
   shown only once** and looks like `riseup_pat_…` (~55 chars).
3. Provide it to the session, e.g. `export RISEUP_PAT=riseup_pat_...`

Security notes worth relaying to the user:
- The token is **read-only** — it cannot change their account.
- Treat it like a password: never commit it, never paste it into a chat, never
  log it. The scripts never print the token; on errors they surface the
  `X-Riseup-Token-Ref` correlation handle instead, which is safe to share with
  RiseUp support.
- Tokens expire after **30 days**; revoke any time at the tokens page above.

## Running the scripts

Run them with `python3` from the `scripts/` directory (or give a full path —
`get_budget.py` imports its `riseup_client.py` sibling, so keep them together).
Each prints JSON to stdout; errors go to stderr with a non-zero exit code.

### Budget — `get_budget.py`

```bash
python3 scripts/get_budget.py [DATE] [--months-back N]
```

- `DATE` (optional, default `current`): `YYYY-MM` (e.g. `2026-05`), `current`,
  or `previous`.
- `--months-back N` (optional, `0`–`12`): also return the N months before
  `DATE` in one response — handy for "compare the last few months". Requires an
  explicit `YYYY-MM` date. Each extra month is more data, not more requests, but
  mind the rate limits if you loop.

```bash
# current month
python3 scripts/get_budget.py

# a specific month, piped to jq
python3 scripts/get_budget.py 2026-05 | jq '.envelopes[] | {type, balancedAmount}'

# May 2026 plus the 3 prior months
python3 scripts/get_budget.py 2026-05 --months-back 3
```

### Transactions — `get_transactions.py`

```bash
python3 scripts/get_transactions.py (--month YYYY-MM | --date YYYY-MM-DD) [--business NAME]
```

At least one of `--month` or `--date` is **required** (the API rejects
unfiltered queries). `--business` alone is not enough. Filters combine with AND.

- `--month YYYY-MM` — cashflow month. The API does **not** accept
  `current`/`previous` here; compute the actual month from today's date if the
  user says "this month".
- `--date YYYY-MM-DD` — an exact transaction date.
- `--business NAME` — case-insensitive **substring** of the merchant name
  (`wolt` matches `Wolt Israel`). Max 100 chars.

```bash
# everything in June 2026
python3 scripts/get_transactions.py --month 2026-06

# just Wolt spending in June
python3 scripts/get_transactions.py --month 2026-06 --business wolt

# one specific day
python3 scripts/get_transactions.py --date 2026-06-15
```

## Interpreting the output

A few things that matter for answering the user correctly — read
[`references/response-shapes.md`](references/response-shapes.md) for the full
field-by-field breakdown before doing detailed analysis:

- **All money is in ILS (₪).**
- **Budget envelopes** carry a `type` (`fixed`, `variable`, `variableIncome`,
  `trackingCategory`, `riseupGoal`) and a signed `balancedAmount` (negative =
  expense category, positive = income). "Variable expenses" the user asks about
  = the `variable` bucket. A `trackingCategory`'s `balancedAmount` is the goal.
- **Budget actuals**: exactly one of `billingAmount` (expenses) / `incomeAmount`
  (incomes) is non-null per transaction — use `isIncome` to pick which.
- **Transactions**: `amount` is always a positive number — use `isIncome` to
  determine direction, never infer from sign. `categoryLabel` is a Hebrew string.
- Category labels and some merchant names are in **Hebrew** — preserve them.

## Not yet available

The RiseUp API currently exposes only budget and transactions. `get_balances`
and `get_cashflow` are **not available yet** (the MCP server doesn't implement
them either). If the user asks for account balances or a full cashflow
statement, tell them it's not exposed yet rather than guessing.

## Relationship to the MCP server

This skill is a lighter-weight alternative to the `@riseup-oss/mcp` server in
this repo — same RiseUp API, same PAT, same data — for agent runtimes that
support skills. It doesn't replace the MCP server; use whichever fits your
client. See the repo README for the MCP-server route.
