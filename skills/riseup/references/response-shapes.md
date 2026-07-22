# RiseUp API response shapes

Field-by-field reference for the JSON returned by the two skill scripts. Read
this when you need to analyze the data in detail. All money fields are in
Israeli shekels (ILS).

## Table of contents

- [Budget (`get_budget.py`)](#budget)
- [Transactions (`get_transactions.py`)](#transactions)

## Budget

`GET /api/external/budget/:date` — the object printed by `get_budget.py`:

```
{
  budgetDate: "YYYY-MM",            // the month this response covers
  lastUpdatedAt: ISO datetime,      // when the cashflow was last refreshed
  envelopes: [ ...envelope ],       // one per budget category (see below)
  excluded: [ ...actual ],          // transactions the customer marked as one-offs
                                    //   to exclude from the cashflow; same shape
                                    //   as an envelope actual
  _meta: { source, tokenRef }
}
```

With `--months-back N`, the response bundles the requested month plus the N
preceding months (the top-level shape may be wrapped per-month; inspect it).

### Envelope

```
{
  id: string,
  type: "fixed" | "variable" | "variableIncome" | "trackingCategory" | "riseupGoal",
  balancedAmount: number,           // planned/budgeted amount (negative = expense, positive = income)
  originalAmount: number,           // original budgeted amount before any customer adjustment
  balanceDate: string,              // when this envelope was last balanced
  isCustomPrediction: boolean,      // true if the customer overrode the prediction
  sequenceCustomerComment: string,  // customer's own note about this envelope
  actuals: [ ...actual ]            // the real transactions in this envelope
}
```

Envelope `type` semantics:

- **`fixed`** — recurring known expenses (rent, subscriptions, insurance).
- **`trackingCategory`** — a category the customer tracks against a goal (e.g.
  restaurants, 800 ₪/month). Here `balancedAmount` is the **goal**.
- **`variable`** — "other" day-to-day discretionary spending. When users ask
  about "variable expenses" they mean this bucket.
- **`variableIncome`** — non-fixed income (freelance, one-offs). No
  tracked-category concept exists for incomes.
- **`riseupGoal`** — a savings goal set in the RiseUp product.

Don't assume any ordering; sort/filter by `type` yourself.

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
  accountNumberHash: string | null, // stable 6-char opaque id for the source account; distinguishes
                                    //   accounts under the same `source`. Not the raw number. Null if unavailable.
  isInstallment: boolean,           // true when part of a payment plan
  paymentNumber: number,            // 1..totalNumberOfPayments (installments only)
  totalNumberOfPayments: number,    // total installments (installments only)
  expense: string                   // system-computed fallback category label (Hebrew), e.g. "ביגוד"
  // plus sequenceId, placement, transactionBudgetDate, isPostponed,
  //   sourceType, source, monthsInterval when applicable
}
```

Key rule: on each actual, **exactly one** of `billingAmount` (expense) /
`incomeAmount` (income) is non-null — use `isIncome` to pick which.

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
  accountNumberHash: string | null, // stable 6-char opaque source-account id; see note above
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
exit non-zero. Common cases: `401` (token expired/revoked/malformed), `403`
(token missing the `budget:read` scope), `429` (rate limited — 60 req/min,
1000/day per token; don't retry in a tight loop). Every error includes the
`X-Riseup-Token-Ref` handle when the server provided one — safe to quote to
RiseUp support. Recreate tokens at <https://input.riseup.co.il/developer/tokens>.
