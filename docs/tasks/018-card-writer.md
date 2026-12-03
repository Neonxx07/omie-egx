# Task 018 — C4: the card writer (one plain card per stock)

Spec: roadmap `docs/ROADMAP_2027.md` §11a rules 11, 12, 13, 15, 18, 19, 24, 25 (read them;
**do not edit**), and the C3 outputs in `trader.case_count` (`COUNT_SCHEMA`, `VERDICT_SCHEMA`).
Pure functions with **fixed English text templates**; no model writes any word or number.
Tested on made-up rows. You never read `egx_data/`.

## 1. `packages/trader/src/trader/card.py` (new)

```python
BUY_CHANCE = 0.60
WATCH_CHANCE = 0.55
LIVE_CALLS_NEEDED = 30
MAX_SHARE_OF_VALUE_TRADED = 0.01
MIN_CASES = 30
SLOT = 0.10                       # "one slot (10% of your money)"

NAMES: dict[str, str]             # type id -> card name, exactly as below

@dataclass(frozen=True)
class Stock:
    ticker: str; close: float; day: date; held: bool
    round_trip: float              # fraction, e.g. 0.0075
    median_value_traded: float     # EGP, last 20 sessions
    order_egp: float               # the order the owner would place

@dataclass(frozen=True)
class Evidence:                     # one type's chosen-window row (from the count table)
    type_id: str; expects: str; window: int; status: str
    shown: float; usual: float; hits: int; episodes: int; months: int
    median_end: float; q25_end: float; q75_end: float; median_peak_hits: float | None

@dataclass(frozen=True)
class Card:
    ticker: str; day: date; type_id: str; expects: str; shown: float; usual: float
    target: float; low: float; high: float; sell_target: float | None
    action: str; lines: tuple[str, ...]

def evidence_from(table: pl.DataFrame, verdict: pl.DataFrame, type_id: str) -> Evidence | None
def action(expects: str, shown: float, *, market: str) -> str | None
def cost_line(stock: Stock) -> str
def calibration_line(live_calls: int, live_hits: int) -> str
def no_signal(ticker: str) -> str
def not_enough(cases: int) -> str
def make_card(stock: Stock, ev: Evidence, *, market: str, live_calls: int, live_hits: int,
              reasons: Sequence[str] = ()) -> Card | None
def pick(stock: Stock, matched: Sequence[Evidence]) -> Evidence | None
```

`NAMES` (cards_prereg §3 and addendum 1): R1 "Cheap and improving", R2 "Cheap turnaround",
R3 "Cheap pullback in an uptrend", R4 "Volume breakout", R5 "Growing in an uptrend",
F1 "Expensive and weakening", F2 "Turned to loss, falling", F3 "Expensive and
overstretched", F4 "Cheap but collapsing", F5 "Speculative spike", D1 "Bullish RSI
divergence", D2 "Bearish RSI divergence", U1 "Momentum turning up".

Exact behaviour:

* `evidence_from`: the verdict row of `type_id`; None unless its status is `"passes"`.
  The count row is the one with that type, the verdict's window, and period `"final"` if
  present, else `"check"`. `shown` from the verdict; the rest from that count row.
* `action` (rules 15, 18). `market` is `"stocks"` or `"tbills"`.
  - fall: shown ≥ 0.60 → `"Don't buy. If you hold it, sell half."`; 0.55 ≤ shown < 0.60 →
    `"Don't add."`; below → None.
  - rise: shown ≥ 0.60 → `"Can buy: one slot (10% of your money)."`; 0.55 ≤ shown < 0.60
    → `"Watch."`; below → None. When `market == "tbills"`, any rise action becomes
    `"Watch only."`.
* `cost_line` (rule 25): `"Cost to buy and sell ≈ {round_trip:.2%} on {order_egp:,.0f} EGP. "`
  + `"Easy to trade."` if order_egp ≤ 1% × median_value_traded, else `"Hard to trade: the
  order is large for this stock."`.
* `calibration_line` (rule 11): live_calls < 30 → `"New signal: history only, {live_calls}
  live calls scored."`; else `"Live record: {live_hits} of {live_calls} calls came true."`.
* `no_signal` → `"No clear signal. Nothing unusual in {ticker} today."`;
  `not_enough` → `"Not enough evidence: only {cases} similar past cases (30 needed)."`
  (rule 24, exact words).
* `make_card`: None when `action(...)` is None, or when the action is the buy action and
  order_egp > 1% × median_value_traded (rule 25: a buy card is hidden). Prices (rule 13):
  target = close × (1 + median_end); low/high = close × (1 + q25_end) / × (1 + q75_end);
  sell_target = close × (1 + median_peak_hits) for a rise card with the buy action, else None.
  `lines`, in this order (prices with 2 decimals, chances as whole percents):
  1. `"{ticker} — now {close:.2f}"`
  2. rise: `"Likely to rise toward {target:.2f} within {weeks} weeks (most past cases ended
     between {low:.2f} and {high:.2f})."`; fall: the same with `"fall"`. weeks = window / 5.
  3. `"Chance: {shown:.0%} ({hits} of {episodes} past cases, in {months} months). Usual for
     any stock: {usual:.0%}."`
  4. `"Why: {NAMES[type_id]}."` then one line `"Also: {reason}"` per reason given.
  5. `"What to do: {action}"`; plus, when sell_target is set, `" Sell half at
     {sell_target:.2f}."` appended to the same line. When the stock is held and the card is
     a fall card, prefix `"You hold it. "` to the action.
  6. `"Market rule: stay in T-bills. No buys."` only when market == "tbills" (rule 18).
  7. `cost_line(stock)`.
  8. `calibration_line(live_calls, live_hits)`.
* `pick`: among the matched evidence, keep those whose `action` with market "stocks" is not
  None. If both a rise and a fall remain → None (conflict: no clear signal). Otherwise the
  one with the largest shown − usual (ties: the earlier type id in `NAMES` order).

## 2. Tests — `packages/trader/tests/test_card.py`

1. `evidence_from`: a failing type → None; a passing one takes the check row, or the final
   row when present.
2. `action`: the four thresholds on both sides (0.60 and 0.55 inclusive); tbills turns
   "Can buy…" into "Watch only." and leaves fall actions unchanged.
3. `make_card`: a rise card's lines match the templates exactly for a hand-made example
   (close 100, median_end 0.12, q25 0.05, q75 0.2, peak 0.15, shown 0.62, usual 0.48, 31
   of 50 in 14 months, window 20 → "toward 112.00 within 4 weeks", "Sell half at 115.00");
   a buy card is hidden when the order is 2% of value traded; a held fall card starts its
   action with "You hold it.".
4. `cost_line`, `calibration_line`, `no_signal`, `not_enough`: exact strings.
5. `pick`: rise and fall together → None; the larger edge wins.

## Acceptance

```
.venv/bin/python -m pytest packages/trader/tests/test_card.py -q
.venv/bin/python -m mypy
```
Touch only `card.py` and `test_card.py`.
