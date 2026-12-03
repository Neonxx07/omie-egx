# Atlas survey: which stock-return predictors hold up worldwide

**2026-10-30.** Part of the Global Research Atlas (ADR 0050). Web research;
figures marked † are from memory or secondary summaries and were **not
verified** against the original papers.

## The evidence on the evidence

* **Chen & Zimmermann (2022):** 158 of the 161 predictors that were clearly
  significant in the original papers replicate.
* **Jensen, Kelly & Pedersen (2023):** about 82% replicate, across 93
  countries.
  * **Egypt (EGY) is in their country list.** Whether a non-empty Egypt
    series exists for each factor is unverified: they need ≥ 5 non-micro
    stocks per side and 60 months of data.
* **Hou, Xue & Zhang (2020):** 65% of 452 anomalies fail with
  value-weighting and NYSE size breakpoints. 96% of the "trading frictions"
  group fails: liquidity, volatility, MAX.
* **McLean & Pontiff (2016):** returns are 26% lower out of sample and 58%
  lower after publication.
* **Harvey, Liu & Zhu (2016):** demand t > 3, not t > 2.

**What survives everywhere:** momentum, value, profitability, investment,
issuance, low risk. **What is fragile:** liquidity and volatility signals,
calendar effects. They live mostly in microcaps and are eaten by costs.

**Caution for OMIE:** all 40 stocks studied so far would count as **micro**
by these studies' size standards.

## The 22 most credible predictors

P/V = needs only prices and volume.

| # | predictor | definition | typical effect | replication | emerging and frontier markets | data |
|---|---|---|---|---|---|---|
| 1 | cross-sectional momentum | return from month −12 to −2, hold 1–6 months | ~1% a month, top vs bottom tenth (US)† | holds; crashes after market rebounds | Rouwenhorst 1999; Cakici et al. 2013; de Groot et al. 2012 (24 frontier markets); Egypt: Bassiouny & Ragab 2014, 1–4 week underreaction, large caps, gone after costs | P/V |
| 2 | value (book-to-market, earnings yield) | yearly ranking, hold 12 months | ~0.3–0.6% a month† | holds; weak in the US since 2007 | strong in every emerging region | financials |
| 3 | gross profitability (Novy-Marx 2013) | (revenue − cost of goods sold) / assets | ~0.3% a month† | holds | present in emerging markets (Hanauer & Lauterbach 2019) | financials |
| 4 | low volatility / betting against beta | trailing 1–3 year volatility or beta | emerging markets: +8.8% a year long-short (Blitz et al. 2013)† | holds; cost-sensitive | strong in emerging markets | P/V |
| 5 | share issuance, secondary offerings, rights issues | 12-month change in shares outstanding; issuers underperform | ~0.5–1% a month† | holds | "pervasive" in emerging markets | share-count history |
| 6 | asset growth | year-on-year growth in assets; high growth underperforms | ~1% a month equal-weighted† | holds | international† | financials |
| 7 | 52-week high (George & Hwang 2004) | price ÷ 52-week high; long the nearest | ~0.5% a month† | holds; overlaps momentum | international (Liu, Liu & Ma 2011) | P/V |
| 8 | short-term reversal | 1-month or 1-week return, buy losers | small since 2000 | weakened; a liquidity premium that costs consume | Egypt: reversal 1–3 days after limit hits (Farag 2015) | P/V |
| 9 | Amihud illiquidity | 12-month average of \|return\| / value traded | emerging markets ~1.29% a month gross† | strong in microcaps; fails with value-weighting | 45 countries (Amihud et al. 2015) | P/V |
| 10 | MAX / lottery (Bali, Cakici & Whitelaw 2011) | highest daily return in the past month; high-MAX underperforms | > 1% a month (US) | mixed; varies by country | 42 countries (Cheon & Lee 2018) | P/V |
| 11 | high-volume return premium (Gervais et al. 2001) | extreme volume vs prior ~49 days; hold ~20 days | 0.3–1% the next month† | holds | 41 countries, incl. emerging (Kaniel et al. 2012) | P/V |
| 12 | idiosyncratic volatility (Ang et al. 2006) | factor-model residual volatility; high underperforms | −1.06% a month† | fragile; holds only among high-MAX stocks | mixed | P/V |
| 13 | volatility forecasting (GARCH(1,1), HAR) | next-period variance from past returns | strong forecast fit | holds everywhere | universal | P/V |
| 14 | crash-risk forecast (Chen, Hong & Stein 2001) | detrended 6-month turnover + 36-month past return → negative skewness | significant | holds | many emerging-market follow-ups† | P/V |
| 15 | post-earnings drift | earnings surprise, hold 60 sessions | 2–4% a quarter historically† | weakened in the US | stronger where arbitrage is limited (30 countries, Hung et al. 2015) | earnings dates and figures |
| 16 | insider purchases | opportunistic buys, hold 1–6 months | ~0.8% a month† | holds | thin emerging-market evidence | insider filings |
| 17 | buybacks / treasury stock | announcement, long drift | ~12% over 4 years (US)† | holds; weaker recently | 31 countries† | events |
| 18 | same-month seasonality (Heston & Sadka 2010) | same calendar month, lags of 12, 24, … months | ~0.5–1% a month† | developed markets; weak replication in JKP | weak | P/V |
| 19 | turn-of-month; Ramadan | last session + first 3; the Islamic month | Ramadan returns higher and calmer in 14 Muslim-majority countries | calendar effects decay | (Egypt's inclusion unverified) | dates |
| 20 | accruals (Sloan 1996) | operating accruals / assets | decayed | weakened | mixed | financials |
| 21 | Piotroski F-score | 9 accounting signals within value stocks | ~7.5% a year originally† | moderate | some† | financials |
| 22 | price-limit effects | magnet toward the limit; what happens after a limit hit | Tokyo: continuation; EGX: reversal (Farag), magnet (Tooma) | conflicting; market-specific | direct EGX evidence | P/V + limit schedule |

**Excluded or weak:** time-series momentum on single stocks (Huang et al.
2020); net-net (old, small samples).

## Machine learning

* **Gu, Kelly & Xiu (2020):** machine learning's predictive power comes
  mostly from price trends, liquidity and volatility.
* **Avramov, Cheng & Metzker (2023):** most of the profit disappears without
  microcaps, unrated and distressed firms.
* **Hanauer & Kalsbach (2023):** across 32 emerging markets, machine
  learning beats linear models after costs.

For 40–225 EGX stocks, pre-registered rankings and IC tests are the honest
first choice. Machine learning would mostly fit microcap noise.

## How OMIE's first results fit

1. **Continuation kept its sign, reversal flipped:** the global consensus.
2. **Breakout won on average while the median trade lost:** the MAX/lottery
   signature. Test MAX as a filter and demand t > 3.
3. **Strength preceding company-specific crashes (×1.7):** exactly Chen, Hong
   & Stein's crash-risk prediction.
4. **About two thirds of variance is idiosyncratic:** use market-adjusted
   tests. Statistical power is low with ~13 stocks per third, so pool and
   pre-register.

## The surveyor's first five tests (prices and volume only)

1. 52-week-high proximity, with 12-1 momentum, monthly ranks.
2. High-volume return premium, alone and as a breakout filter.
3. MAX and idiosyncratic volatility as negative predictors and breakout
   filters.
4. Low volatility and Amihud illiquidity, mainly as **controls** on the
   breakout result.
5. Crash-skew forecast plus GARCH/HAR ranges.
6. (Optional) EGX price-limit event study: continuation vs reversal.

## References

* Hou, Xue & Zhang (2020) RFS; Chen & Zimmermann (2022) CFR
  ([SSRN 3604626](https://papers.ssrn.com/abstract=3604626)).
* Jensen, Kelly & Pedersen (2023) JF ([doi](https://doi.org/10.1111/jofi.13249);
  Egypt in [Documentation Table 10](https://jkpfactors-data.s3.amazonaws.com/documents/Documentation.pdf)).
* McLean & Pontiff (2016) JF; Harvey, Liu & Zhu (2016) RFS.
* Rouwenhorst (1999) JF; Cakici, Fabozzi & Tan (2013) EMR; de Groot, Pang &
  Swinkels (2012) JEF; Bassiouny & Ragab (2014) JAFB
  ([IDEAS](https://ideas.repec.org/a/spt/apfiba/v4y2014i5f4_5_7.html)).
* Hanauer & Lauterbach (2019) EMR; Blitz, Pang & van Vliet (2013) EMR;
  Liu, Liu & Ma (2011) JIMF.
* Amihud, Hameed, Kang & Zhang (2015) JFE; Bali, Cakici & Whitelaw (2011)
  JFE; Cheon & Lee (2018) MS; Kaniel, Ozoguz & Starks (2012) JFE.
* Chen, Hong & Stein (2001) JFE ([NBER w7687](https://www.nber.org/papers/w7687));
  Hung, Li & Wang (2015) RFS; Heston & Sadka (2010) JFQA.
* Bialkowski, Etebari & Wisniewski (2012) JBF; Farag (2015) QREF; Tooma
  (2011) IJB.
* Gu, Kelly & Xiu (2020) RFS; Avramov, Cheng & Metzker (2023) MS; Hanauer &
  Kalsbach (2023) EMR.
* Others (Jegadeesh & Titman 1993, Novy-Marx 2013, Frazzini & Pedersen 2014,
  George & Hwang 2004, Ang et al. 2006, Sloan 1996, Piotroski 2000,
  Martineau 2022, Cohen–Malloy–Pomorski 2012, Ikenberry et al. 1995, Kim &
  Rhee 1997) cited from memory.
