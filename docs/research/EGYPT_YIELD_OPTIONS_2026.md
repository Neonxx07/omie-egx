# What EGP money can earn, and what trading it costs (read 2026-10-27)

Public facts gathered for the owner's yardstick. Each is dated and sourced;
check the source before acting, since rates move. Not advice.

## The yardstick: what money earns without the stock market

| option | return | notes | source |
|---|---|---|---|
| CBE overnight deposit (policy rate) | 19.00% a year | in force since 2026-02-15 | CBE, via ESTHMR `rates_and_macro` |
| EGP T-bills, 364 days | 25.67–25.71% gross (13–15 Oct 2026 auctions) | 20% withholding tax on the return (older bank page — confirm) → about 20.5% net; EGP 25,000 minimum through a bank | CBE auction results; Emirates NBD and Crédit Agricole Egypt pages |
| EGP T-bills, 91 days | 23.83% gross (13 Oct 2026) | same tax and minimum | Afronomics (CBE data) |
| Money-market funds | median +20.07% over 1 year (56 funds, 26 Oct 2026); best +21.79% | after fund fees (median 0.95%); daily in and out; individual tax treatment not confirmed | startamarkets.com fund categories |
| Bank certificates, 3 years | 17.75–17.85% fixed; variable 19.25–19.50% (overnight + 0.25–0.50) | June 2026 rates; locked for 3 years | Daily News Egypt, 2026-06-27 |

## Fund categories, 1-year return to 26 Oct 2026 (past, not expected)

Money market +20.1% · fixed income +18.7% · equity +32.5% · balanced +28.3% ·
gold +8.3% · index +36.9% (best: an EGX 30 index fund, +38.1%) · sector +28.0%
· Sharia +33.3%. Source: startamarkets.com. An index fund makes the trend rule
(`docs/research/RESULTS_TREND_RULE.md`) followable: the index when the rule is
in the market, a money-market fund when it is in cash.

## The cost of a share trade (`trader.costs`)

* broker: EGP 2 an order + 0.1%; EGX and MCDR 0.01% each; FRA 0.005% (min EGP 1).
  the broker subscription: EGP 245 a month for 50 trades at EGP 2 each, no 0.1%.
* Stamp duty: 0.05% of the value, split between buyer and seller; 0.025% split
  for a same-day round trip. It replaced the 10% capital gains tax on listed
  shares in 2026; gains on listed shares carry no income tax (Ahram Online;
  Daily News Egypt, 2026-07-26).
* Round trip: about 1.4% on EGP 500, 0.41% on EGP 5,000, about 0.3% on EGP 20,000.

## The pound

USD/EGP 55.68 (26 Oct 2026): +6.6% this month, +10.1% this quarter (ESTHMR
`rates_and_macro`). An EGP return of 20% is far less in dollars when the pound
falls; gold and dollar-earning assets are the usual hedges.

Sources: [CBE EGP T-bills](https://www.cbe.org.eg/en/auctions/egp-t-bills),
[Afronomics](https://www.afronomicsfeed.com/markets/tbills/egypt),
[Emirates NBD T-bills](https://www.emiratesnbd.com.eg/en/personal-banking/accounts-and-savings/treasury-bills),
[Crédit Agricole Egypt T-bills](https://www.ca-egypt.com/en/bank-product/flourish-your-wealth/investment/egyptian-government-treasury-bills-2/?bank_segment=personal-banking),
[Fund categories](https://startamarkets.com/Funds/categories),
[Daily News Egypt CDs](https://www.dailynewsegypt.com/2026/06/27/nbe-banque-misr-raise-interest-rates-on-savings-certificates-launch-new-variable-yield-products/),
[broker order fees](https://support.thndr.app/en/articles/638558-thndr-order-fees),
[the broker subscription](https://support.thndr.app/en/articles/657048-thndr-trader-subscription),
[Ahram Online stamp duty](https://english.ahram.org.eg/NewsContentP/3/571437/Business/Egypt-replaces-capital-gains-tax-on-listed-shares-.aspx),
[Daily News Egypt tax](https://www.dailynewsegypt.com/2026/07/26/capital-gains-on-egx-listed-securities-exempt-from-income-tax-subject-only-to-proportional-stamp-duty-eta-chief/).
