# Community and trust

**2026-10-19.** How OMIE accepts contributions without becoming a channel for
rumours, spam or market manipulation. Built in roadmap Phase 4
([`ROADMAP.md`](ROADMAP.md) T1–T8); grounded in
[`RESEARCH_ETHICS.md`](RESEARCH_ETHICS.md) (information flow, never
accusation; never a recommendation) and [`GOVERNANCE.md`](GOVERNANCE.md)
(DCO for code; dataset ownership still open).

## 1. Principles

1. **Evidence decides, not people.** A claim becomes *verified* only by
   evidence of sufficient quality — never by votes or by who posted it.
2. **Reputation measures demonstrated reliability.** It is earned when a
   contributor's claims are later confirmed, and lost when they are refuted.
   Likes, followers and activity volume earn nothing.
3. **Unconfirmed is shown as unconfirmed**, and claims that could move a
   stock are held back until corroborated.
4. **Every decision is logged and reversible**, with the reason visible.
5. **Privacy by default.** Contributors are pseudonymous to the public; OMIE
   collects only what anti-abuse needs.

## 2. Evidence standards

| tier | evidence | can verify alone? |
|---|---|---|
| **A — primary official** | the issuer's or exchange's disclosure, a regulator's notice, a court or gazette record | yes |
| **B — independent reporting** | two or more independent, established outlets reporting the same fact | yes, when two independent B sources agree and nothing contradicts |
| **C — single report** | one outlet, an analyst note, a company statement to press | no — *corroborated* at most |
| **D — contributor observation** | a contributor's own account, a screenshot, an unnamed source | no — stays *unverified* until A or B evidence arrives |

Evidence is **linked, not copied**: OMIE stores the link, the time it was
seen, a content hash where permitted, and the contributor's own summary.
Copyrighted third-party text is not republished.

## 3. Claim lifecycle

```
submitted → extracted → unverified ─┬─► corroborated ─► verified
                                    ├─► disputed ─────► verified / refuted
                                    └─► refuted        (and any state ─► corrected)
```

| status | meaning | public? |
|---|---|---|
| unverified | no independent evidence yet | yes, labelled — **except** single-stock price-sensitive claims (§7) |
| corroborated | tier C support | yes, labelled |
| verified | tier A, or two independent B | yes |
| disputed | credible contrary evidence submitted | yes, with both sides' evidence |
| refuted | evidence shows it false | yes, kept visible with the reason |
| corrected | an earlier version was wrong in part | yes, with the version history |

Every claim keeps four times: event, publication, OMIE first-seen, effective.

## 4. Independent review

* Reviewers are **assigned at random** from eligible contributors, never
  chosen by the submitter.
* Reviews are **blind**: the reviewer does not see the submitter's identity
  or reputation.
* **Quorum:** two concurring reviews to move a claim to *verified* on tier B
  evidence; one reviewer plus a tier A document is enough.
* **Conflicts of interest** are declared (holdings, employment, relationship
  to the issuer); a declared conflict excludes the reviewer.
* Reviewers check the evidence against the claim; they do not judge whether
  the news is good or bad.

## 5. Reputation

* **What it is:** an estimate of how often a contributor's claims are right
  once resolved, per domain (disclosures, macro, corporate actions, news).
* **How it is computed:** each resolved claim updates a Beta-distributed
  reliability estimate. Confirmations count more when the claim was made
  early and on weaker public evidence (harder to get right); refutations
  count more when the contributor marked the claim as certain. Older outcomes
  decay.
* **What it is shown as:** a reliability band with its uncertainty and the
  number of resolved claims — never a raw score or a rank by volume.
* **What it does:** routes claims to faster review and makes a contributor
  eligible as a reviewer. **It never verifies a claim on its own.**
* **Calibration check:** reputation must predict accuracy on held-out claims.
  If it stops doing so, the formula is fixed before it is trusted again.

## 6. Corrections and disputes

* Anyone can **dispute** a public claim with evidence; a dispute without
  evidence is not accepted.
* A dispute is reviewed by reviewers who were not involved in the original
  decision.
* Outcomes: upheld (claim corrected or refuted), rejected (reason shown) or
  partially upheld (new version).
* Corrections never delete: earlier versions stay visible with what changed
  and why.
* Contributors may appeal a decision once, to a different reviewer pair.

## 7. Anti-manipulation safeguards

Spreading false or unverified information to move a price is market
manipulation; OMIE must never be its channel. (Legal review of Egyptian
capital-market rules is part of T1.)

| risk | safeguard |
|---|---|
| **pump-and-dump rumours** | an unverified claim that could move a *single* stock (results, deals, takeovers, regulatory action) is **held in quarantine** — visible to reviewers only — until corroborated |
| **coordinated campaigns** | detection of bursts of similar claims about one ticker, accounts created close together, shared devices or networks, and copy-paste text; matching claims are pooled and reviewed together |
| **sybil accounts** | probation for new accounts (low limits, no reviewer eligibility, quarantine of price-sensitive claims); email verification; one reputation per person |
| **timing abuse** | first-seen times are recorded by OMIE, never accepted from the contributor |
| **insider information** | claims that appear to rely on non-public information are not published; contributors are told why |
| **reviewer capture** | random assignment, blind review, rotation, and audits comparing each reviewer with later outcomes |

Every safeguard has a simulated test in Phase 4 (T7, T8).

## 8. Moderation and anti-spam

* **Rules** in plain Arabic and English: no false or unverifiable accusations,
  no personal data, no promotion of securities, no tips or calls by
  contributors (OMIE's own signals are computed and evidenced, ADR 0048), no spam,
  no harassment.
* **Ladder:** note → content removed → temporary limits → suspension → ban;
  every action logged with its reason, every action appealable.
* **Anti-spam:** per-account and per-network rate limits, link reputation
  checks, duplicate detection, probation limits.
* **Transparency report** each quarter: claims by status, reversals,
  moderation actions, disputes and outcomes.

## 9. Measures of success

| measure | target before open sign-up |
|---|---|
| verified claims later reversed | < 2% |
| median time from submission to first review | < 24 hours |
| reputation vs accuracy on held-out claims | positive and significant |
| simulated coordinated campaign reaching a public page | never |
| disputes with a reasoned outcome | 100% |
