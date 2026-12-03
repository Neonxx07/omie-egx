# OMIE — product vision

**OMIE is a community-powered financial intelligence platform, starting with
the Egyptian Exchange (EGX).** People contribute information and evidence;
OMIE validates, organises and analyses it; everyone receives research that is
transparent about where every statement came from, when it became known, and
how sure anyone can be.

This document says *what* OMIE is and *for whom*. The plan is
[`ROADMAP.md`](ROADMAP.md); the verified state is
[`STATE_OF_PLAY.md`](STATE_OF_PLAY.md); the design is
[`ARCHITECTURE.md`](ARCHITECTURE.md); the rules for contributions are
[`COMMUNITY_TRUST.md`](COMMUNITY_TRUST.md).

## The problem

Information about Egyptian listed companies is scattered across exchange
disclosures, regulator notices, Arabic and English press, social media and
word of mouth. It is hard to tell what is official, what is rumour, what was
known *before* a price move and what was explained *after* it. Most tools
either repeat claims without checking them or sell signals without showing
their evidence.

## What OMIE does

1. **Collects** information from permitted sources and from contributors.
2. **Extracts** the facts in it — who, what, when, how much — in Arabic and
   English, keeping the exact supporting text and its source.
3. **Validates** each claim against independent evidence, and says plainly
   when it cannot.
4. **Records** each event with its dates kept apart: when it happened, when it
   was published, when OMIE first knew it, and when it takes effect.
5. **Analyses** events with pre-registered, honestly reported statistics —
   including the results that find nothing.
6. **Shows** all of it with its evidence trail, so a reader can check every
   step.

## Trading signals

The **EGX Trader** ([`docs/design/egx-trader.md`](docs/design/egx-trader.md))
scans the market, plans entries, stops and targets, sizes positions, and
replays a plan against history before any money is at risk — modelled on
the capabilities of Jake Schincariol's Day Trader, built as part of the
platform and adapted to EGX. Each signal is a
statistical statement with its record attached, kept separate from the
neutral research pages.

## Who it serves

| person | needs | OMIE gives |
|---|---|---|
| **Reader** — individual investor, student, journalist | "What actually happened, and is it confirmed?" | event pages with evidence, status and dates; plain-language explanations |
| **Contributor** — someone who spots news or reads filings | a place where careful work is recognised | submission tools, review feedback, reputation earned by being right |
| **Reviewer** — experienced contributor | tools to check claims quickly and fairly | review queues, evidence side by side, dispute handling |
| **Researcher** | clean, dated, citable data and methods | pre-registered studies, provenance on every number |

## What the experience should feel like

* **A company page** answers: what has happened recently, which items are
  confirmed, which are disputed, and what the evidence is — in Arabic or
  English.
* **An event page** shows the claim, its sources, its four dates, its
  validation status, any corrections, and — where research exists — what
  similar events were followed by historically, with the sample size and
  uncertainty stated.
* **Every number** links to where it came from. **Every status** says who or
  what decided it.
* **Unconfirmed is labelled unconfirmed.** OMIE never presents a rumour as
  fact and never presents a statistic as a prediction.
* Works well on a phone; Arabic is a first-class language, right-to-left.

## What OMIE will not do

* **No signal without its evidence.** OMIE gives trading signals and
  recommendations ([ADR 0048](docs/adr/0048-recommendations-and-signals-are-in-scope.md)),
  but each one shows how often it worked before, the base rate it must beat
  and its own track record — and none is ever presented as certain. Orders
  are never executed for anyone.
* **No accusations** — OMIE describes information flow, never intent (§1).
* **No popularity contests.** Reputation measures demonstrated reliability,
  not likes or followers ([`COMMUNITY_TRUST.md`](COMMUNITY_TRUST.md)).
* **No use of data OMIE is not permitted to publish.** Licensing decides what
  can be shown, before design does ([`ROADMAP.md`](ROADMAP.md) F2).

## Principles that do not change

* Evidence before opinion; provenance on everything.
* Point-in-time honesty: nothing is shown as known before OMIE knew it.
* Null results are results.
* Arabic and English are equal.
* Start narrow (EGX), become reliable, then widen.

## What success looks like

* A reader can verify any event on OMIE in under a minute.
* Confirmed events are rarely reversed, and every reversal is visible.
* Contributors with high reputation are measurably more accurate than new
  ones.
* Coordinated or false campaigns are caught before they reach the public
  pages.
