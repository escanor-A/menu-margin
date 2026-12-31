# menu-margin

True profit per dish for Egyptian restaurants.

A menu price is not what a restaurant keeps. On a delivery app the price has to cover
the app's commission, the packaging, the card fee and the 14% VAT before the food cost is
paid, and after that the order still has to pay for rent and salaries. Most owners price a
dish once, from the cost of the ingredients, and never re-check it per channel.

This tool takes three files a restaurant already has - recipe costs, menu prices, sales -
and answers:

- what each dish actually contributes in each channel (dine-in, takeaway, delivery app);
- which dishes lose money, and in which channel;
- the price that would hit a target margin, per dish and channel;
- what each channel really paid over the period;
- which dishes to push, reprice, or drop (menu engineering);
- whether the delivery app's monthly statement actually paid what the contract says it
  should, order by order, before the five-day objection window closes;
- whether that gap is growing, by auditing several months with the same contract and
  reading them side by side.

Runs on the Python standard library. No install, no account, no API key.

![sample report](docs/report-preview.jpg)

## Who it is for

An owner or manager of an Egyptian restaurant that sells both in the dining room and
through a delivery app, and wants to know where the margin goes before raising prices
or cutting dishes. Also useful for anyone advising restaurants: accountants, POS vendors,
food-cost consultants.

## Quick start

```bash
python3 -m menu_margin demo --out out/demo          # English report
python3 -m menu_margin demo --out out/demo --lang ar # Arabic report (RTL)
```

The demo writes `recipes.csv`, `menu.csv` and `sales.csv` with synthetic data into
`out/demo`, then `report.html` and `dish_margins.csv`. Open the HTML in a browser.

Every number in the demo is invented. The ingredient prices are plausible Egyptian
wholesale prices in EGP for late 2026, not quotations.

## Your own data

`recipes.csv` - one row per ingredient line:

| column | meaning |
| --- | --- |
| recipe | dish name, repeated on each line |
| portions | portions the batch yields |
| ingredient | ingredient name |
| qty, unit | quantity in the recipe (g, kg, ml, l, tsp, tbsp, piece, dozen) |
| pack_price, pack_qty, pack_unit | what you pay for a pack and how much is in it |
| yield_pct | usable share after trim and cooking loss (80 = 20% lost) |

`menu.csv` - one row per dish, one column per channel, price as printed on the menu (VAT included):

```csv
item,recipe,dine_in,takeaway,delivery
Chicken shawarma plate,Chicken shawarma plate,145,145,135
```

`sales.csv` - one row per dish per channel per day:

```csv
date,item,channel,units
2026-11-01,Chicken shawarma plate,delivery,21
```

`channels.json` - optional; without it the built-in defaults are used
(dine-in 0% commission + 2.5% card fee, takeaway 0% + 6 EGP packaging, delivery 20% + 9 EGP packaging):

```json
{
  "delivery": {"label": "Delivery app", "commission_pct": 20, "packaging_cost": 9,
               "payment_fee_pct": 0, "commission_base": "food_ex_vat"}
}
```

Then:

```bash
python3 -m menu_margin report --recipes recipes.csv --menu menu.csv --sales sales.csv \
    --channels channels.json --restaurant "Koshary El Tahrir" --period "November 2026" --lang ar
```

Single dish, with its break-even price per channel:

```bash
python3 -m menu_margin cost --recipes recipes.csv --item "Hawawshi"
```

## Auditing the delivery app's statement

Talabat's restaurant terms for Egypt say the app sends a Summary Report within five
business days of month end, and that the restaurant has five business days from that date
to object before the report and its invoice are deemed approved (clause 5.4). The money
then arrives within ten business days of the tenth of the following month (clause 5.5).
Five days is not long to check a month of orders by hand, which is why most restaurants
sign the report and move on.

`audit` does the check from two files the restaurant already has: the statement export
from the partner portal, and its own order log from the POS.

```bash
python3 -m menu_margin audit --demo --out out/audit              # synthetic statement and log
python3 -m menu_margin audit --demo --out out/audit --lang ar    # Arabic report
```

On your own files:

```bash
python3 -m menu_margin audit \
    --statement statement.csv --orders orders.csv \
    --contract contract.json --meta statement-meta.json \
    --restaurant "Koshary El Tahrir" --period "November 2026" --lang ar
```

It recomputes commission from the contract rate, rebuilds the net payout from the
statement's own line items, matches every statement line against the order log, and
reports what it finds:

| check | what it means |
| --- | --- |
| commission above the contract | the rate charged on an order is higher than the rate in the agreement, including commission taken on cancelled and refunded orders |
| duplicate order | the same order appears twice in the statement, so its deductions were taken twice |
| order not in your log | the statement charges you for an order your own log has never seen: another branch, or a phantom |
| order missing from the statement | you cooked and delivered it and there is no line for it |
| unexplained deduction | the statement's own line items add up to more than the net it pays |
| payment fee above the contract | PSP or bank charges higher than the agreement |
| refund larger than the bill | a refund bigger than what the customer paid |
| negative net | the order costs you money and comes out of the next payout |
| remittance short or late | the bank transfer against the statement total, and against the date the terms set |
| objection window | the last day to dispute, counted in business days, because a closed window means the report is approved as it stands |

Findings are ranked worst first, in `findings.csv` and in the HTML report, with the order
id as it appears in the statement so it can be searched in the app's portal.

`contract.json` - the terms in your agreement, not the app's published rate, because
there is no published rate:

```json
{
  "label": "talabat (my branch)",
  "commission_pct": 20,
  "commission_base": "total_incl_vat",
  "psp_fee_pct": 0,
  "app_retains_delivery_fee": false,
  "tolerance": 1,
  "review_business_days": 5,
  "payment_business_days": 10,
  "payment_anchor_day": 10,
  "holidays": ["2026-12-06"]
}
```

`statement-meta.json` - optional; without it the deadline and the remittance cannot be
checked:

```json
{
  "period": "November 2026",
  "statement_date": "2026-12-03",
  "remitted_total": 12519.0,
  "remitted_on": "2026-12-24"
}
```

`bank.csv` - optional; the credit advice or the account statement, so the payout is checked
against money that actually arrived instead of the app's own total:

```csv
Date,Description,Credit
2026-12-22,talabat transfer,12519.00
```

The matcher looks for the credit, or up to three credits, that add up to the statement's
net inside the sixty days after the statement date (`--credit-window` changes that),
because a negative order or a device charge is sometimes netted off a second transfer. If
the money only arrives in pieces, the pieces are matched and the gap is reported as a
short credit. A transfer after the date the terms set is reported as late.

When the transfer is short, the report says which orders the shortfall belongs to. If a
few orders add up to the gap exactly, their ids are named: those are the ones to quote in
the dispute, because the app's own arithmetic produced them. If no set of up to three
orders adds up to it, the gap is spread over the month in proportion to each order's net,
and the report says plainly that this is an allocation, not evidence.

`--orders-level items` reads a POS export that repeats the order id on every item row and
adds those rows up into one order total. `--print-ready` writes a second, A4 layout of the
report so Print to PDF from the browser gives a clean document without a PDF library.
`--summary` writes a one-page A4 sheet: the four headline numbers, the five worst findings
and the deadline, made for printing and handing to the accountant. `--call-script` writes the phone version: the total, the three biggest items, the one
question to ask, and the deadline line, because most owners call before they write.
`--letter` writes the dispute itself: a subject line, the amount, each problem with its order ids and its
sentence, the clause that gives you the right to object, the deadline, and what you are
asking for, in English or Arabic, as text and as HTML. Pass `--app-address` with the
support address from the partner portal; the letter leaves a line for it rather than
inventing one.

`presets/` holds starting column maps, because the first ten minutes of using this are
spent matching column names:

| file | use |
| --- | --- |
| `presets/orders-one-row.json` | one row per order, English headers |
| `presets/orders-item-lines.json` | one row per item; use with `--orders-level items` |
| `presets/orders-arabic.json` | Arabic headers, as Egyptian POS exports often write them |
| `presets/statement-english.json` | a statement export using the app's own wording |

Copy one, change the right-hand names to match your file, and pass it with `--orders-map`
or `--map`. They are examples of the shape, not claims about a particular vendor's
export.

Column names differ between apps, branches and months, so the reader looks for common
names (`Total`, `Commission`, `Net Payout`, `Order ID`, the Arabic equivalents, and
semicolon-separated exports) and takes `--map columns.json` when yours are unusual:

```json
{"order_id": "Ref", "gross": "Bill", "commission": "Our cut"}
```

A tolerance of 1 EGP per order is the default, so rounding does not produce a finding.
Nothing here talks to the app: it reads the two files you give it.

## Running it every month

Nobody remembers to run an audit on the day a statement arrives. `batch` reads a folder
where the exports land and does the month on its own:

```
statements/
  november-2026.statement.csv
  november-2026.orders.csv
  november-2026.meta.json      optional: statement date and remitted total
  november-2026.bank.csv       optional: the credits from the bank
```

```bash
python3 -m menu_margin batch --dir statements --contract contract.json --lang ar
```

Each month gets its own folder with the report, the findings CSV, the summary sheet and
the letter, and the folder root gets `trend.html` and `trend.csv` across every month it
found. A statement with no order log is listed as unpaired rather than skipped in silence,
because a month that quietly goes missing is the one that costs money.

Point a cron job or a scheduled task at it once a month, a day or two after the statement
usually lands:

```cron
0 9 5 * * cd ~/menu-margin && python3 -m menu_margin batch --dir statements --contract contract.json --lang ar
```

## Several months at once

One statement answers "was this month paid right". Three answer "is the app drifting":
the effective commission rate creeping above the contract rate, the money at stake
growing, the objection window missed again. `trend` runs the same audit on a list of
months and puts them in one table.

```bash
python3 -m menu_margin trend --demo --out out/trend              # three synthetic months
python3 -m menu_margin trend --demo --out out/trend --lang ar
```

On your own months, a manifest points at each month's files:

```json
{
  "months": [
    {"label": "October 2026", "statement": "oct/statement.csv", "orders": "oct/orders.csv",
     "meta": "oct/statement-meta.json"},
    {"label": "November 2026", "statement": "nov/statement.csv", "orders": "nov/orders.csv",
     "meta": "nov/statement-meta.json"}
  ]
}
```

```bash
python3 -m menu_margin trend --manifest months.json --contract contract.json \
    --restaurant "Koshary El Tahrir" --lang ar
```

Each row carries the month's bills, the commission charged against the rate the contract
allows, the money at stake and its share of the bills, the objection deadline and whether
the transfer was matched. The page opens with what the months say together: the rate drift
from the first month to the last, whether the gap is growing, and how many objection
windows have already closed. `trend.csv` has the same rows for a spreadsheet.

## The maths

For a menu price `P` (VAT included), channel commission `c`, card fee `f`, packaging `k`,
VAT rate `v`:

```
food revenue   = P / (1 + v)
commission     = c * food revenue            (or c * P if your contract charges on the bill)
card fee       = f * P
net            = food revenue - commission - card fee - packaging
contribution   = net - food cost
margin %       = contribution / food revenue
```

Break-even price for a target margin `t`:

```
P = (packaging + food cost) / [ (1 - c - t) / (1 + v) - f ]
```

If that denominator is not positive, no price reaches the target in that channel - the
report says `impossible` instead of inventing a number.

Menu engineering uses the classic 70% rule: a dish is popular if it sells at least 70% of
the average dish, profitable if it contributes at least the average contribution. Popular
and profitable = star, popular and thin = plowhorse, rare and profitable = puzzle, rare and
thin = dog.

## Assumptions, and where the numbers come from

- **VAT 14%.** General rate under VAT law 67 of 2016 (PwC, *Egypt - Corporate - Other taxes*,
  reviewed 17 August 2026: https://taxsummaries.pwc.com/Egypt/Corporate/Other-taxes).
  The Egyptian Tax Authority stated on 18 May 2025 that restaurants in malls, compounds,
  tourist sites and airports, outlets of chains or well-known brands, restaurants serving
  through apps or websites, and outlets charging a service fee must charge and remit VAT at
  the 14% general rate (https://portal.eta.gov.eg/ar/news/twdh-khdw-almtam-walkafyhat-almhddt-bqrarat-wzyr-almalyt-ldrybt-alqymt-almdaft).
  Restaurants outside those categories may be exempt under item 16 of the exemption list;
  if you are exempt, set `vat_pct` to 0 for that channel.
- **Commission is not published.** Talabat and the other apps set it per contract. The demo
  uses 20%, inside the 15-25% range reported by restaurant-software vendors (Slant, February
  2024; Menuviel, updated February 2026; an elmenus executive put the average delivery take
  rate at 20-25% in 2021, per https://menuthere.com/en/delivery-app-commission/talabat-egypt).
  These are vendor estimates, not official rates: put your own contract rate in
  `channels.json`.
- **Commission base.** Whether commission is charged on the food value before VAT or on the
  full bill including VAT changes the result by a few percent. The default here is before VAT;
  set `commission_base` to `total_incl_vat` if your contract charges on the bill.
- **Food cost only.** Labour, rent, utilities, gas and delivery costs are not in the model.
  Contribution is what those have to be paid from.
- **Prices go stale.** Egyptian urban annual inflation was 12.7% in October 2026 (Central
  Bank of Egypt); a food cost captured in the spring is not the food cost today. Re-run the
  cost sheet when supplier invoices move.

## Tests

```bash
python3 -m unittest discover -s tests
```

218 tests cover unit conversion, yield loss, recipe costing, per-channel splits, commission
base, break-even pricing (including the impossible case), menu engineering quadrants, the
P&L roll-up, CSV loading, HTML escaping and report rendering, plus statement parsing
(comma and semicolon files, Arabic-Indic digits, brackets for negatives), business-day
counting on Egypt's Friday-Saturday weekend, every audit check, the objection deadline and
the remittance date, bank credit matching (single, split, short, late and unmatched), the
print layout, and both language variants of the audit report.

## What it does not do yet

- No POS integration: it reads a CSV export, either one row per order or one row per item,
  with a column map you write or start from one in `presets/`.
- No price elasticity: it shows the price that hits a margin, not the price customers accept.
- The audit reads a CSV export, not the partner portal itself: no login, no scraping.
- Attributing a shortfall is only proof when a few orders add up to it exactly. The
  proportional split is an allocation: it points at orders, it does not prove anything
  about them.
- One currency (EGP) and one VAT rate per channel.

## Licence

MIT.
