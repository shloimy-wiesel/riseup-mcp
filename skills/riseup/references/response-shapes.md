# RiseUp API response shapes

Field-by-field reference for the JSON returned by the two skill scripts. Read
this when you need to analyze the data in detail. All money fields are in
Israeli shekels (ILS).

The **budget** shapes below follow the RiseUp API docs (`docs/reference/budget.md`
in this repo), which are the source of truth for field meanings. RiseUp notes
the exact JSON shape may evolve as they tighten the public surface — rely on the
keys documented here and tolerate extra keys you don't recognize rather than
depending on them. The transactions endpoint isn't in the published docs yet, so
its shape below is what the API returns today; treat it the same way.

## Table of contents

- [Budget (`get_budget.py`)](#budget)
- [Transactions (`get_transactions.py`)](#transactions)

## Budget

`GET /api/external/budget/:date` — the object printed by `get_budget.py`. The
top-level keys you can rely on:

```
{
  customerId: number,               // your RiseUp account id
  budgetDate: "YYYY-MM",            // the month this budget covers
  lastUpdatedAt: ISO datetime,      // when this budget last changed
  envelopes: [ ...envelope ],       // one per budget category (see below)
}
```

The scripts may also surface an `excluded` array (transactions the customer
marked as one-offs to exclude from the cashflow, same shape as an envelope
actual) and a small `_meta` object — both are fine to ignore for most answers.

The single-month response above does **not** include `trackingCategoryMetadata`
or `cashflowHash`; for a single month, get category names from the per-item
labels (`expense` on actuals).

With `--months-back N`, the response is a **JSON array of `N+1` budget objects**,
oldest month first. These array elements are the raw stored documents, so they
carry more keys than the single-month shape — notably `trackingCategoryMetadata`
(category names + goals, see below) and `cashflowHash` (a stable content hash;
equal hashes mean identical contents), plus internal fields like `_id`, `__v`,
`commitHash`. Iterate the array; don't expect a single object.

### Envelope

```
{
  id: string,                       // opaque envelope id, e.g. "2026-07#fixed#<uuid>". A single
                                    //   category is often split into several weekly "chunks", so
                                    //   there can be many envelopes for the same category.
  type: "fixed" | "trackingCategory" | "variable" | "variableIncome" | "riseupGoal",
  originalAmount: number,           // PLANNED amount for the month (this is the reliable "planned" figure)
  balancedAmount: number,           // meant to be the ACTUAL amount as the month closes, but in practice
                                    //   often 0 / unreliable — prefer summing `actuals` (see below)
  balanceDate: ISO datetime,        // when this envelope's balance was last reconciled
  actuals: [ ...actual ]            // the real transactions in this envelope (see below).
                                    //   The ground truth for actual spend — sum these.
  // isCustomPrediction (bool) and sequenceCustomerComment (string) may also appear
}
```

**Planned vs. actual** — the distinction that matters for most budget questions:

- `originalAmount` = what was **planned** for the envelope this month. Reliable.
- **Actual spend = sum of `actuals`**, not `balancedAmount`. The docs describe
  `balancedAmount` as the actual amount once the month closes, but live it is
  frequently `0` — including for closed months, and for essentially every
  `trackingCategory` envelope. Don't trust it; add up the `actuals` instead
  (`billingAmount` where `isIncome == false` for expenses).
- "Am I overspending on X?" → compare `sum(actuals)` (actual) to
  `originalAmount` (planned) for that category.

**Direction (income vs. expense): use `isIncome`, not the sign.** The docs say
envelope amounts are positive = income / negative = expense, but the live API is
the **opposite** — income envelopes (e.g. salary) carry negative
`originalAmount`. So the sign is not a reliable direction signal. Use the
envelope `type` and, definitively, the per-item `isIncome` flag.

Envelope `type` semantics:

- **`fixed`** — recurring known items (rent, subscriptions, insurance, salary).
  Can be an expense or an income.
- **`trackingCategory`** — a category the customer tracks against a goal (e.g.
  restaurants). The goal/expected amount is the `historyAverage` in
  `trackingCategoryMetadata`, not `balancedAmount`.
- **`variable`** — "other" day-to-day discretionary spending. When users ask
  about "variable expenses" they mean this bucket.
- **`variableIncome`** — non-fixed income (freelance, one-offs).
- **`riseupGoal`** — a savings goal set in the RiseUp product.

Don't assume any ordering; sort/filter by `type` yourself.

### trackingCategoryMetadata

On a `--months-back` response, each budget element carries
`trackingCategoryMetadata` — the map from a category to its human-readable name
and goal (the single-month response omits it). Each entry:

```
{
  trackingCategoryId: string,   // e.g. "v2-default-il-expense-category-2"
  budgetDate: "YYYY-MM",
  name: string,                 // human-readable Hebrew name, e.g. "כלכלה" (groceries)
  historyAverage: number,       // the tracked goal / historical average for this category (ILS)
  trackingCategoryType: "custom" | "default",
  hasEnvelope: boolean,
  activated: boolean
  // (display, basedOnHistoryAverage, and similar flags may also appear)
}
```

This is the place to get a category's **name** and **goal**. To total a named
category's spend, roll up line items by their Hebrew label — `expense` on budget
actuals, `categoryLabel` on transactions — across all envelopes, since one
category is spread over multiple envelope chunks.

### Actual (a transaction inside an envelope, and inside `excluded`)

```
{
  transactionId: string,
  transactionDate: "YYYY-MM-DD",    // when the transaction happened
  billingDate: "YYYY-MM-DD",        // when it was billed
  businessName: string,             // merchant name (may be Hebrew)
  isIncome: boolean,                // true = income, false = expense
  billingAmount: number | null,     // ILS for EXPENSES; null when isIncome is true
  incomeAmount: number | null,      // ILS for INCOMES; null when isIncome is false
                                    //   exactly one of the two is non-null per transaction
  originalAmount: number,           // amount in original currency / before conversions
  accountNickname: string | null,   // customer-defined label for the source account; null if unset
  accountNumberHash: string | null, // opaque per-account id (distinguishes accounts under the
                                    //   same source); length varies by source. NOT the raw
                                    //   account number. Null if unavailable.
  isInstallment: boolean,           // true when part of a payment plan
  paymentNumber: number,            // 1..totalNumberOfPayments (installments only)
  totalNumberOfPayments: number,    // total installments (installments only)
  expense: string                   // system-computed fallback category label (Hebrew), e.g. "ביגוד"
  // plus sequenceId, placement, transactionBudgetDate, isPostponed,
  //   sourceType, source, monthsInterval when applicable
}
```

Key rule: on each actual, **exactly one** of `billingAmount` (expense) /
`incomeAmount` (income) is non-null — use `isIncome` to pick which. Don't rely
on the sign of a single amount for direction; `isIncome` is authoritative.

## Transactions

`GET /api/external/transactions?...` — the object printed by
`get_transactions.py`:

```
{
  transactions: [ ...transaction ],
  _meta: { source, tokenRef }
}
```

### Transaction

```
{
  transactionId: string,
  transactionDate: ISO datetime,    // e.g. "2026-06-15T00:00:00.000Z" — UTC midnight; date part = the day
  billingDate: ISO datetime,        // when billed (differs for credit cards); may be absent
  cashflowDate: "YYYY-MM",          // the cashflow month this transaction is allocated to
  businessName: string,             // merchant name (may be Hebrew)
  isIncome: boolean,                // true = income, false = expense
  amount: number,                   // ILS, always POSITIVE — use isIncome for direction, don't infer from sign
  accountNickname: string | null,   // customer-defined account label; null if unset
  accountNumberHash: string | null, // opaque per-account id (see note above); NOT the raw number
  isInstallment: boolean,
  installmentNumber: number,         // current installment index (only meaningful when isInstallment)
  totalNumberOfInstallments: number, // total planned installments (only when isInstallment)
  totalNumberOfPayments: number,     // legacy alias for the above; may also appear
  isPostponed: boolean,             // true if pushed to next month's cashflow (credit-card postponement)
  sourceType: string,              // account type enum, e.g. "creditCard", "checkingAccount"
  source: string,                  // specific source name/identifier (bank / card provider)
  commitmentId: string | null,      // set when part of a recurring/fixed commitment; null for variable/one-off
  actualType: "fixed" | "variable", // recurring fixed vs. variable/one-off; may be absent on older transactions
  categoryLabel: string,            // customer-facing category (Hebrew), e.g. "מסעדות"; can be "אחר" (other)
  categoryType: "default" | "custom" | "other" // built-in / customer-created / unclassified; may be absent on old rows
}
```

Key rules: `amount` is always a positive number — use `isIncome` for direction.
Installment fields are only meaningful when `isInstallment` is true. Fields that
aren't populated for a given transaction may simply be absent.

## Errors

The scripts translate HTTP failures into a single-line `Error: …` on stderr and
exit non-zero. Common cases (see `docs/errors.md` for the full catalog):

- **`400`** — bad path/params (e.g. a malformed date, or `--months-back` above 12).
- **`401`** — token missing, malformed, expired (30-day lifetime), or revoked.
- **`403`** — token lacks the `budget:read` scope. Scopes can't be added to an
  existing token by design; mint a new one.
- **`404`** — a budget month before your earliest cashflow record.
- **`429`** — rate limited. The API allows **60 requests/minute** and **1000/day**
  per token; failed calls still count. Don't retry in a tight loop — honor the
  `Retry-After` header.

Every error includes the `X-Riseup-Token-Ref` handle when the server provided
one — a short, non-reversible reference safe to quote to RiseUp support (never
share the token itself). Recreate tokens at
<https://input.riseup.co.il/developer/tokens>.
