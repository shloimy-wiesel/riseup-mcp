---
name: riseup
description: >-
  Answer questions about the user's own RiseUp (רייזאפ) personal-finance data:
  their monthly budget — envelopes/categories with planned-vs-actual, income,
  overspending — and their individual cashflow transactions — purchases at a
  given merchant, by month or by date. Use this whenever the user asks about
  their RiseUp budget or spending, envelopes/categories, planned vs. actual,
  whether they're overspending, income, a specific month's budget, comparing
  months, or a specific transaction/purchase — even when they don't say
  "RiseUp" but clearly mean their tracked cashflow or bank spending. All amounts
  are in Israeli shekels (ILS).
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
2. Create a token, select the **`budget:read`** scope, and copy it. That one
   scope covers both budget and transactions — it's the only scope today. **It
   is shown only once** and looks like `riseup_pat_…` (~55 chars).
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
  explicit `YYYY-MM` date. This changes the output from a single budget object
  to a **JSON array** of `N+1` budget objects, oldest month first. It's one
  request, not N, but `N>12` is rejected (`400`), and a month before your
  earliest cashflow record returns `404`.

```bash
# current month
python3 scripts/get_budget.py

# a specific month — planned (originalAmount) vs. actual (balancedAmount) per envelope
python3 scripts/get_budget.py 2026-05 | jq '.envelopes[] | {type, originalAmount, balancedAmount}'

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

The field *definitions* follow the RiseUp API docs (`docs/` in this repo). A
couple of the API's real behaviors differ from those docs — the rules below note
where, because your job is to give the user correct numbers about their own
money. Read [`references/response-shapes.md`](references/response-shapes.md) for
the full field-by-field breakdown before detailed analysis:

- **All money is in ILS (₪).**
- **`originalAmount` = the planned budget for the envelope.** This is your
  reliable "planned" figure.
- **For actual spend, sum the envelope's `actuals[]` — don't trust
  `balancedAmount`.** The docs describe `balancedAmount` as the actual amount
  once the month closes, but in practice it is often `0` (even for closed
  months, especially for `trackingCategory` envelopes). The dependable actual is
  the sum of the envelope's transactions: add up `billingAmount` for the expense
  rows (`isIncome == false`). So "am I overspending on X?" = `sum(actuals)`
  vs. `originalAmount`.
- **Determine income vs. expense from `isIncome`, never from a sign.** On a
  transaction, `amount` is always positive — use `isIncome`. On a budget actual,
  exactly one of `billingAmount` (expense) / `incomeAmount` (income) is non-null
  — pick with `isIncome`. Do **not** use the sign of `originalAmount`/
  `balancedAmount`: the docs claim positive = income / negative = expense, but
  the live API is the opposite (salary envelopes carry *negative* amounts), so
  the sign is not a trustworthy direction signal. `isIncome` and the envelope
  `type` are.
- **Envelope `type`**: `variable` = day-to-day discretionary ("variable
  expenses" the user asks about); `fixed` = recurring known items (rent,
  subscriptions — can be income too, e.g. salary); `variableIncome` = non-fixed
  income; `trackingCategory` = a category tracked against a goal; `riseupGoal` =
  a savings goal.
- **Finding a category by name.** Envelopes have only an opaque `id`, and a
  single category is often split into several weekly envelope "chunks" whose
  `actuals` mix multiple categories. The human-readable Hebrew name lives
  elsewhere: on each line item's label (`expense` on budget actuals,
  `categoryLabel` on transactions) and in `trackingCategoryMetadata` (present on
  `--months-back` responses; also carries `historyAverage`, the tracked goal). So to total "eating
  out (אוכל בחוץ)" or "groceries (כלכלה)", roll up line items **by their Hebrew
  label across all envelopes** rather than trusting one envelope to be that
  category. For a single month, `get_transactions.py --month` then grouping by
  `categoryLabel` is often the cleanest path.
- **Installments**: when a line item has `isInstallment: true`, it's one payment
  in a plan — report it as "payment N of M" using `installmentNumber` /
  `totalNumberOfInstallments` (budget actuals use `paymentNumber` /
  `totalNumberOfPayments`) rather than calling it a one-off charge.
- Category labels and many merchant names are in **Hebrew** — preserve them
  verbatim, and feel free to answer in Hebrew if the user wrote in Hebrew.

## Not yet available

RiseUp currently exposes only budget and transactions to token holders. Account
balances and a full cashflow statement are **not available yet**. If the user
asks for those, tell them it isn't exposed yet rather than guessing or
fabricating numbers.
