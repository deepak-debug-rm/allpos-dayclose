# NOTES – Day Close rebuild (PHP → Django)

## 1. Business rules (as I read `day_close.php`)

Inputs: store code, business date, card-machine settlement total (typed by the manager), and the logged-in user.

1. **Held bills block the close.** If the store has any bill with status `H` (held) on that business date, the day cannot be closed.
2. **Tender totals.** Only **completed** bills (`C`) count (held and voided are ignored). Totals are kept per tender type (CASH, CARD, UPI). Refund bills store positive amounts, so refunds are **subtracted**.
3. **Sales and GST.** MRP is GST-inclusive. For each bill line: `line = qty × mrp − line discount`; `GST = line − line / (1 + rate/100)`, rounded to 2 decimals **per line**. Refund lines are subtracted. `Sales` (GST-inclusive) is the sum of lines; the finance "SALES" figure is `sales − GST` (i.e. excluding GST).
4. **Card check.** POS card total vs the card machine slip. Difference (`variance = POS − slip`) may not exceed Rs 1; otherwise the close is refused.
5. **Loyalty.** For completed **SALE** bills with a customer mobile: `points = floor(net_amount / 100)`, **max 500 per bill**, added to that customer's loyalty balance. Refunds earn nothing.
6. **Mark day closed.** One `day_close` row: who, when, cash/card/UPI totals, machine card total, variance.
7. **Finance.** Five `fin_interface` rows: CASH, CARD, UPI, SALES (excl. GST), GST.

Check: `SALES + GST = CASH + CARD + UPI` (a good reconciliation, used in tests).

## 2. Bugs and risks found – and what I changed

| # | What was wrong | What could happen in production | What I changed |
|---|---|---|---|
| 1 | **Date filter `BETWEEN '$date' AND '$date'`** on a DATETIME column means "exactly midnight". | It matches essentially no bills. Held-bill check never fires, totals are all 0, no loyalty points, finance gets zero rows. Combined with #3 the close "succeeds" with wrong data. | Filter is `>= date 00:00` and `< next day 00:00`. Test uses bills at 00:00:00, 23:59:59 and next/previous day. |
| 2 | **SQL injection**: `$_POST` values are pasted into SQL everywhere. | Anyone logged in could read/alter/delete data (`store = "S01' OR '1'='1"`). | Django ORM only (parameterised). DRF serializer validates input. Test with an injection string. |
| 3 | **Card check is one-sided**: only `variance > 1` is refused. | POS card total far *below* the slip (e.g. 44,797 slip vs 0 POS) passes silently – missing/unrecorded card sales go to finance unnoticed. | Refuse when `abs(variance) > 1`. (Question Q4 below.) |
| 4 | **No "already closed" check.** | Manager double-clicks / retries: loyalty points are given twice and finance gets 10 rows instead of 5. | Check inside the transaction + DB unique constraint on `(store, business_date)`. 2nd call → HTTP 409. |
| 5 | **No transaction.** Loyalty updates, day-close row and finance rows are separate statements. | A failure part-way (bad input, DB hiccup) leaves points given but day not closed, or day closed but finance missing; retrying then double-gives points. | Everything runs in one `transaction.atomic()`; all-or-nothing. Test forces a failure and checks nothing changed. |
| 6 | **Money in PHP floats** (`$cash += $amt`, `round()` on floats). | Rounding drift of a paisa; `floor($net/100)` can be off at boundaries; totals may not match finance to the paisa. | `Decimal` everywhere; GST rounded `ROUND_HALF_UP` (same as PHP `round`; plain Python `round` would be banker's). |
| 7 | **Unknown tender type silently ignored** (e.g. `WALLET`), and any `bill_type` other than REFUND treated as a sale. | Money taken but never reaches finance; day appears balanced. | Close is refused with a clear error naming the bad tender / bill type. |
| 8 | **No validation or authentication.** `$_SESSION['user']` may be empty; store may not exist; `machine_card_total` can be blank/text/negative (SQL error *after* loyalty was already updated). | Day closed "by nobody", for a store that doesn't exist, or half-processed. | API requires login; user comes from the session, never the request body. Store must exist; date and amount validated (amount ≥ 0). |
| 9 | **`die("...")` for errors** – plain text, HTTP 200. | Front end / monitoring can't tell success from failure. | JSON errors with proper codes: 400 invalid, 404 store, 409 already closed, 422 held bills / card variance / bad data. |
| 10 | **Two managers closing at once** (race). | Both pass the (missing) checks → duplicate data. | Store row locked with `select_for_update` + unique constraint backstop. |
| 11 | **Loyalty customer not in `loyalty` table**: the `UPDATE` matches 0 rows and the points vanish without a trace. | Customers lose points silently. | I did **not** guess a rule (see Q1). Behaviour kept (no row created) but skipped points are returned by the API (`loyalty_skipped_customers`) so nothing is silent. |

## 3. Questions for the business (not guessed)

1. **Loyalty customer not found** – should a loyalty account be created automatically (with the points), or should the sale simply earn nothing? In the sample data, customer 9840022222 (bill B1004, 38 points) is not in `loyalty`.
2. **Refunds and points** – when a customer returns goods, should the points earned on the original sale be taken back? Today refunds never reduce points (e.g. B1005, Rs 999 refund for 9840011111).
3. **Business day vs calendar day** – the store trades past midnight (B1007 at 23:30, B1008 at 00:10 next day). Is the business date simply the calendar date of `bill_datetime`, or is there a cut-off/shift rule? I used the calendar date.
4. **Card tolerance** – I treated "tolerance Rs 1" as ±Rs 1 (bug #3). Please confirm. Also: is there an approval/override path if the variance is higher?
5. **Loyalty base** – points use the GST-inclusive `net_amount`. Intended? (The comment says "bill value".)
6. **Tender vs bill value** – should close verify that each bill's tenders add up to `net_amount` and that item lines add up to it? In the sample data they do; production data may not.
7. **Empty / future dates** – should closing a future date, or a date with no completed bills, be allowed? Currently allowed.
8. **Late or edited bills after close** – should bills dated in an already-closed day be blocked? Is there a "re-open day" process? (A re-close is currently impossible by design.)
9. **Per-line GST rounding** – kept as in the PHP (round each line). Finance/tax team to confirm this is the filed method.

## 4. Result for the sample run – store S01, 2026-11-10, card machine total 44,797.00

Command: `python manage.py load_sample_data --close`

Bills counted (status C, 10 Nov): B1001, B1002, B1004, B1005 (refund), B1006, B1007, B1010.
Excluded: B1003 (voided), B1008 (00:10 on 11 Nov), B1009 (held, 11 Nov). No held bills on 10 Nov, so the close is allowed.

| Item | Amount (Rs) |
|---|---|
| CASH | 1,797.00 |
| CARD | 44,797.00 |
| UPI | 25,878.00 |
| Sales incl. GST | 72,472.00 |
| GST | 7,402.12 |
| Sales excl. GST | 65,069.88 |
| Card variance (POS − slip) | 0.00 |

CASH = 1,497 − 999 (refund) + 500 + 799. CARD = 3,797 + 40,000 + 1,000. UPI = 3,898 + 21,980.

**Loyalty points given: 537 in total**

| Customer | Bill | Points | New balance |
|---|---|---|---|
| 9840011111 | B1001 (3,797.00) | 37 | 157 (was 120) |
| 9840033333 | B1006 (61,980.00 → 619, **capped at 500**) | 500 | 540 (was 40) |
| 9840022222 | B1004 (3,898.00) | 38 – **not given**, customer not in loyalty table (Q1) | – |

**Finance rows created (`fin_interface`)**

| gl_type | amount |
|---|---|
| CASH | 1797.00 |
| CARD | 44797.00 |
| UPI | 25878.00 |
| SALES | 65069.88 |
| GST | 7402.12 |

`SALES + GST = 72,472.00 = CASH + CARD + UPI` ✔

*(For comparison, the original PHP on this data would read no bills at all because of bug #1, and would have closed the day with zero totals.)*
