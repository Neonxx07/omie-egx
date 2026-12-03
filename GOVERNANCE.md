# Governance

Required by [`docs/BRIEF.md`](docs/BRIEF.md) §11, which asks for this
"before the first PR" — because the licensing questions below are far
cheaper to settle at commit zero than at contributor forty.

This document makes decisions. Where a question genuinely cannot be settled
by engineering judgement, it says so explicitly and names who decides and by
when. A survey of tradeoffs without a decision is not governance.

---

## 1. Roles

| Role | Who | Decides |
|---|---|---|
| **Repository owner** | The sole maintainer at time of writing. Record the name here when the project accepts its first external contributor. | Licensing, legal posture, scope, anything requiring commercial or legal judgement |
| **Maintainer** | Same, currently | Merges, releases, ADR acceptance |
| **Contributor** | Anyone opening a PR | Nothing unilaterally; proposes via PR and ADR |

While owner and maintainer are the same person, the distinction still
matters: it marks which decisions need the *owner's* authority and cannot be
delegated to whoever is reviewing code that week.

## 2. How decisions are recorded

Every non-obvious decision gets an ADR in [`docs/adr/`](docs/adr/), written
at the time the decision is made (`docs/BRIEF.md` §10). ADRs are not edited
after merge; a reversal is a new ADR that supersedes the old one, and the
superseded one is struck through in place rather than deleted — an ADR that
was acted on should show its own correction (see ADR 0021 → 0022 for a
worked example).

An ADR is required for: schema changes, statistical methodology, data
sources, licensing, and anything that changes what a published number means.

## 3. Contribution licensing — DECIDED: DCO, not a CLA

**Decision: this project uses the Developer Certificate of Origin (DCO).
Contributors sign off commits (`git commit -s`). There is no CLA.**

Effective immediately, for all contributions.

**Reasoning.** Apache-2.0 already handles the ordinary case: §5 provides
that contributions are licensed inbound under the same terms outbound, and
the licence carries an explicit patent grant. A CLA buys one thing Apache-2.0
alone does not — the ability to *relicense* the project later, for instance
to dual-license a commercial edition. This project states plainly that it
makes no profitability claim and exists as an open research instrument
(`docs/BRIEF.md` §0), so it is not preserving an option it has no stated
intention of using, at the cost of the friction and suspicion a CLA imposes
on contributors to a young open-source project.

**The cost of this decision, stated honestly.** Choosing DCO *is* choosing
to give up cheap relicensing. Adopting a CLA later requires the agreement of
every prior contributor — the "contributor forty" problem the brief names.
So:

> **If the repository owner intends ever to dual-license, sell a commercial
> edition, or otherwise relicense this code, that decision must be made
> BEFORE merging the first contribution from anyone other than the owner.**
> After that point it becomes expensive and possibly impossible.

That gate is the deadline. It is an owner decision, not an engineering one.
Today the repository has a single contributor, so the option remains fully
open and costs nothing to preserve by deciding now.

## 4. Dataset ownership — UNRESOLVED, and deliberately so

**Status: unresolved. This cannot be decided by engineering judgement and is
not being faked.**

The question, per `docs/BRIEF.md` §11: is a corpus built from Egyptian
public filings (disclosures, statements, the Arabic entity-alias table)
something this project may call proprietary and restrict? The brief's own
read is that the right to *build* such a database from public filings is
likely fine, while the right to restrict it is much less clear — and that a
correct answer needs Egyptian counsel, since it turns on Egyptian database
and copyright law, FRA rules, and EGX's own terms.

| | |
|---|---|
| **Who decides** | The repository owner, on written advice from a lawyer qualified in Egyptian law. Not a maintainer, not a contributor, not a code review. |
| **By when** | Before **either** of: (a) any redistribution of a corpus or dataset derived from EGX/FRA filings, or (b) any public deployment. Calendar backstop for obtaining the advice: **2026-11-16**. |
| **Blocking?** | **No.** See the interim rule below. |

### 4.1 The interim rule, which is already in force

Work proceeds because the operative rule is conservative enough that the
unresolved question cannot be violated by accident:

> **Ship code that acquires data. Never ship data.** Users supply their own
> credentials and run acquisition locally. Derived research statistics
> (CAAR curves, divergence scores) are original analysis and are
> publishable. Raw and vendor data are not.

Concretely: the repository contains only synthetic fixtures, clearly
labelled (`fixtures/README.md`). No real EGX, FRA, LBMA or WGC data is
committed, and none may be. Every data source gets an entry in
[`docs/data-sources/`](docs/data-sources/) recording what it permits,
forbids, and whether output may be redistributed — including when that
position is unclear, which is itself a finding to record rather than a gap
to fill with an assumption.

This rule stands until the owner replaces it with a decision. A contributor
does not need the ownership question answered to work on the project; they
need only follow the interim rule.

## 5. Other open questions with owners and deadlines

| Question | Who decides | By when |
|---|---|---|
| **MENA pooling** — will the venue abstraction be exercised beyond EGX? It changes what "done" means for the data layer (`docs/BRIEF.md` §11). | Owner, with maintainer input | Before the data layer is called complete; suggested review **2026-10-16** |
| **Public deployment** — a public site redistributing EGX data breaches vendor and exchange terms; one issuing valuations into Egypt may constitute investment advice under FRA rules. | Owner, on legal advice | Before any deployment. No engineering work on deployment until answered (`docs/BRIEF.md` §6: "Do not build deployment code in v0.1") |
| **Relicensing / CLA** | Owner | Before the first external contribution is merged (§3 above) |

Deadlines here are event-triggered wherever possible, because an event gate
cannot silently pass the way a calendar date can.

## 6. Scope discipline

`docs/BRIEF.md` §1 defines v0.1 as exactly five things, and calls this a
ceiling rather than a wishlist: "The failure mode for this project is not
building the wrong thing — it is building nine things to 30%."

Accordingly:

- Anything outside the five v0.1 items requires the owner's explicit
  agreement before code is written — not a placeholder, not an empty
  directory, not "leaving room for it".
- Design work for future versions is recorded in
  [`docs/design/`](docs/design/) as documents only. A design record is not
  permission to start building.
- When scope is unclear, the instruction is to **ask, not add**.

## 7. Changing the rules

[`RESEARCH_ETHICS.md`](RESEARCH_ETHICS.md) constrains what the system may
output and how it may be framed. Those rules may be changed — some may turn
out to be unworkable — but only deliberately and in the open:

1. Open an issue describing the rule and why it does not work.
2. Propose an ADR recording the change and its reasoning.
3. Owner accepts or rejects.

Quietly weakening a rule to make a failing test pass is the specific failure
this section exists to prevent. If an ethics guard fires, the default
assumption is that the guard is right.

## 8. Security and ethics escalation

Suspected licence violation, a leak of real data into the repository, or a
system behaviour that conflicts with `RESEARCH_ETHICS.md`: raise privately
with the repository owner rather than in a public issue, so that a mistake
can be corrected before it is amplified.
