"""The bitemporal registry.

This is the *only* way callers read point-in-time data (docs/BRIEF.md §1,
Phase 1: "All reads go through one asof-parameterized query API. Raw table
access is never exposed to callers."). The DuckDB connection is name-mangled
private and every read method takes an explicit ``asof`` and filters
``knowledge_date <= asof`` — no query here can return a fact from the future.

Writes are append-only. There is no update or delete: a restatement is a new
``FinancialStatement`` row with a later ``knowledge_date``, never an
overwrite of the original.

Boundary semantics (audited in full; stated once here per that audit —
every method below follows this and nothing overrides it):

- ``knowledge_date <= asof`` — inclusive. A fact known at the exact instant
  ``asof`` represents is visible. This applies uniformly to every table:
  bars, universe, corporate actions, structural breaks, financials.
- A validity window's *start* boundary (``listed_from``, ``effective_date``
  where it's compared at all) is inclusive: ``start <= asof``.
- A validity window's *end* boundary (``delisted_at``) is exclusive:
  ``end > asof``. Windows are half-open ``[start, end)`` — ``delisted_at``
  is the first date the fact no longer holds, so on that exact date the
  entity is already excluded.
- ``structural_breaks_asof`` deliberately does *not* filter on whether
  ``asof`` falls inside ``[starts, ends]``. It returns every break known as
  of ``asof``, full stop — a break that's long over is still something a
  model built today must not interpolate across, so "already ended" is not
  a reason to hide it.
- Every list-returning method returns ``[]`` when nothing is visible; it
  never raises for "not found". ``as_first_reported`` is the one
  single-item accessor and returns ``None`` in that case instead of an empty
  container — never an exception either way.
"""

import json
from datetime import date, datetime

import duckdb

from core.domain import (
    ExtractedFact,
    Bar,
    CorporateAction,
    CorporateActionType,
    ExperimentRun,
    FinancialStatement,
    MacroObservation,
    RunKind,
    StructuralBreak,
    UniverseMembership,
)
from core.seeds import STRUCTURAL_BREAKS
from core.types import Currency, EntityRef

_SCHEMA = """
CREATE TABLE IF NOT EXISTS bars (
    ticker VARCHAR NOT NULL,
    venue VARCHAR NOT NULL,
    effective_date DATE NOT NULL,
    knowledge_date DATE NOT NULL,
    open DOUBLE NOT NULL,
    high DOUBLE NOT NULL,
    low DOUBLE NOT NULL,
    close DOUBLE NOT NULL,
    volume BIGINT NOT NULL,
    currency VARCHAR NOT NULL,
    halt_flag BOOLEAN NOT NULL,
    limit_hit BOOLEAN NOT NULL,
    source VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS universe (
    ticker VARCHAR NOT NULL,
    venue VARCHAR NOT NULL,
    listed_from DATE NOT NULL,
    knowledge_date DATE NOT NULL,
    delisted_at DATE,
    delisting_reason VARCHAR,
    delisting_return DOUBLE,
    sector VARCHAR,
    suspended_at DATE,
    suspension_reason VARCHAR,
    ingest_seq BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS corporate_actions (
    ticker VARCHAR NOT NULL,
    venue VARCHAR NOT NULL,
    action_type VARCHAR NOT NULL,
    effective_date DATE NOT NULL,
    knowledge_date TIMESTAMP NOT NULL,
    source VARCHAR NOT NULL,
    ratio_or_amount DOUBLE,
    announcement_date TIMESTAMP,
    ex_date DATE,
    subscription_price DOUBLE
);

CREATE TABLE IF NOT EXISTS extracted_facts (
    source VARCHAR NOT NULL,
    document_url VARCHAR NOT NULL,
    document_sha256 VARCHAR NOT NULL,
    page INTEGER NOT NULL,
    page_label VARCHAR,
    label VARCHAR NOT NULL,
    value DOUBLE NOT NULL,
    unit VARCHAR NOT NULL,
    ticker VARCHAR,
    venue VARCHAR,
    effective_date DATE NOT NULL,
    knowledge_date TIMESTAMP NOT NULL,
    retrieval_date TIMESTAMP NOT NULL,
    publication_date DATE,
    extraction_method VARCHAR NOT NULL,
    confidence DOUBLE NOT NULL,
    note VARCHAR,
    ingest_seq BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS structural_breaks (
    description VARCHAR NOT NULL,
    starts DATE NOT NULL,
    knowledge_date DATE NOT NULL,
    ends DATE
);

CREATE TABLE IF NOT EXISTS financials (
    ticker VARCHAR NOT NULL,
    venue VARCHAR NOT NULL,
    fiscal_period VARCHAR NOT NULL,
    effective_date DATE NOT NULL,
    knowledge_date TIMESTAMP NOT NULL,
    currency VARCHAR NOT NULL,
    line_items VARCHAR NOT NULL,
    ingest_seq BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS macro_observations (
    series_id VARCHAR NOT NULL,
    source VARCHAR NOT NULL,
    effective_date DATE NOT NULL,
    knowledge_date TIMESTAMP NOT NULL,
    value DOUBLE NOT NULL,
    unit VARCHAR NOT NULL,
    ingest_seq BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiment_log (
    run_id VARCHAR NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    model_id VARCHAR NOT NULL,
    parameters VARCHAR NOT NULL,
    git_sha VARCHAR NOT NULL,
    result VARCHAR NOT NULL,
    kind VARCHAR NOT NULL
);
"""


class BitemporalStore:
    """The single asof-parameterized query API over the bitemporal registry."""

    def __init__(self, database: str = ":memory:") -> None:
        self.__conn = duckdb.connect(database)
        self.__conn.execute(_SCHEMA)
        # One shared, monotonically increasing counter across every table
        # that needs a deterministic tiebreaker for same-knowledge_date
        # rows — see ADR 0012. Assigned at seed time, in call order; never
        # exposed on a domain dataclass.
        self.__next_seq = 0
        for brk in STRUCTURAL_BREAKS:
            self.__insert_structural_break(brk)

    # ---- writes: append-only ----

    def seed_bars(self, bars: list[Bar]) -> None:
        for bar in bars:
            self.__conn.execute(
                "INSERT INTO bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    bar.entity.ticker,
                    bar.entity.venue,
                    bar.effective_date,
                    bar.knowledge_date,
                    bar.open,
                    bar.high,
                    bar.low,
                    bar.close,
                    bar.volume,
                    bar.currency.value,
                    bar.halt_flag,
                    bar.limit_hit,
                    bar.source,
                ],
            )

    def seed_universe(self, memberships: list[UniverseMembership]) -> None:
        """Append-only. Each row must be a full-state snapshot of the
        entity's membership as of its ``knowledge_date`` — see
        ``UniverseMembership``'s docstring and ADR 0011. ``ingest_seq``
        breaks ties when two amendments share a ``knowledge_date`` (ADR
        0012)."""
        for m in memberships:
            self.__conn.execute(
                "INSERT INTO universe VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    m.entity.ticker,
                    m.entity.venue,
                    m.listed_from,
                    m.knowledge_date,
                    m.delisted_at,
                    m.delisting_reason,
                    m.delisting_return,
                    m.sector,
                    m.suspended_at,
                    m.suspension_reason,
                    self.__next_seq,
                ],
            )
            self.__next_seq += 1

    def seed_corporate_actions(self, actions: list[CorporateAction]) -> None:
        for a in actions:
            self.__conn.execute(
                "INSERT INTO corporate_actions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    a.entity.ticker,
                    a.entity.venue,
                    a.action_type.value,
                    a.effective_date,
                    a.knowledge_date,
                    a.source,
                    a.ratio_or_amount,
                    a.announcement_date,
                    a.ex_date,
                    a.subscription_price,
                ],
            )

    def seed_facts(self, facts: list[ExtractedFact]) -> None:
        """Append-only, like everything else here.

        A revised statistic is a new fact with a later ``knowledge_date``, not
        an overwrite. CAPMAS revises CPI; a study positioned before the
        revision must still see the original print.
        """
        for f in facts:
            self.__conn.execute(
                "INSERT INTO extracted_facts VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    f.source,
                    f.document_url,
                    f.document_sha256,
                    f.page,
                    f.page_label,
                    f.label,
                    f.value,
                    f.unit,
                    f.entity.ticker if f.entity else None,
                    f.entity.venue if f.entity else None,
                    f.effective_date,
                    f.knowledge_date,
                    f.retrieval_date,
                    f.publication_date,
                    f.extraction_method,
                    f.confidence,
                    f.note,
                    self.__next_seq,
                ],
            )
            self.__next_seq += 1

    def facts_asof(
        self,
        asof: datetime,
        source: str | None = None,
        label: str | None = None,
        entity: EntityRef | None = None,
    ) -> list[ExtractedFact]:
        """Government facts knowable at ``asof``, oldest first.

        Every revision visible at ``asof`` is returned, not just the latest.
        Which vintage a study should use is the study's decision -- the same
        rule ``financials_asof`` follows, and for the same reason: collapsing
        to "latest known" here would silently hide that a number was revised.
        """
        clauses = ["knowledge_date <= ?"]
        params: list[object] = [asof]
        if source is not None:
            clauses.append("source = ?")
            params.append(source)
        if label is not None:
            clauses.append("label = ?")
            params.append(label)
        if entity is not None:
            clauses.append("ticker = ? AND venue = ?")
            params.extend([entity.ticker, entity.venue])

        rows = self.__conn.execute(
            "SELECT source, document_url, document_sha256, page, page_label, label, "
            "value, unit, ticker, venue, effective_date, knowledge_date, "
            "retrieval_date, publication_date, extraction_method, confidence, note "
            f"FROM extracted_facts WHERE {' AND '.join(clauses)} "
            "ORDER BY effective_date, knowledge_date, ingest_seq",
            params,
        ).fetchall()

        return [
            ExtractedFact(
                source=r[0],
                document_url=r[1],
                document_sha256=r[2],
                page=int(r[3]),
                page_label=r[4],
                label=r[5],
                value=float(r[6]),
                unit=r[7],
                entity=EntityRef(ticker=r[8], venue=r[9]) if r[8] else None,
                effective_date=r[10],
                knowledge_date=r[11],
                retrieval_date=r[12],
                publication_date=r[13],
                extraction_method=r[14],
                confidence=float(r[15]),
                note=r[16],
            )
            for r in rows
        ]

    def seed_financials(self, statements: list[FinancialStatement]) -> None:
        """Append-only. ``ingest_seq`` is assigned here, in call order, purely
        as a deterministic tiebreaker for ``as_first_reported``/``all_versions``
        when two versions of the same period share a ``knowledge_date`` —
        it is never exposed on ``FinancialStatement`` itself."""
        for s in statements:
            self.__conn.execute(
                "INSERT INTO financials VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    s.entity.ticker,
                    s.entity.venue,
                    s.fiscal_period,
                    s.effective_date,
                    s.knowledge_date,
                    s.currency.value,
                    json.dumps(s.line_items),
                    self.__next_seq,
                ],
            )
            self.__next_seq += 1

    def seed_macro_observations(self, observations: list[MacroObservation]) -> None:
        """Append-only, like every other table here. Two observations can
        share ``(series_id, effective_date)`` with different
        ``knowledge_date``/``value`` — a revision (e.g. a FRED vintage
        update) — and this never overwrites the earlier one, exactly like a
        financial restatement."""
        for o in observations:
            self.__conn.execute(
                "INSERT INTO macro_observations VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    o.series_id,
                    o.source,
                    o.effective_date,
                    o.knowledge_date,
                    o.value,
                    o.unit,
                    self.__next_seq,
                ],
            )
            self.__next_seq += 1

    def log_run(self, run: ExperimentRun) -> None:
        """Append-only, like everything else here. There is deliberately no
        method to delete or amend a logged run: a trial count that can be
        edited after the fact is not a trial count."""
        self.__conn.execute(
            "INSERT INTO experiment_log VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                run.run_id,
                run.timestamp,
                run.model_id,
                json.dumps(run.parameters),
                run.git_sha,
                json.dumps(run.result),
                run.kind.value,
            ],
        )

    def __insert_structural_break(self, brk: StructuralBreak) -> None:
        """Idempotent: the seed runs on every open of an existing file.

        It used to append unconditionally, so a store opened twelve times held
        each of its six breaks twelve times (found 2026-10-09). Breaks are
        constants from ``core.seeds``, not observations, so a second copy is
        never new information.
        """
        self.__conn.execute(
            "INSERT INTO structural_breaks "
            "SELECT ?, ?, ?, ? WHERE NOT EXISTS ("
            "  SELECT 1 FROM structural_breaks WHERE description = ? AND starts = ?"
            "  AND knowledge_date = ? AND ends IS NOT DISTINCT FROM ?)",
            [brk.description, brk.starts, brk.knowledge_date, brk.ends,
             brk.description, brk.starts, brk.knowledge_date, brk.ends],
        )

    # ---- reads: every one asof-parameterized ----

    def sources_for(self, entity: EntityRef) -> list[str]:
        """Every distinct source holding bars for ``entity``."""
        rows = self.__conn.execute(
            "SELECT DISTINCT source FROM bars WHERE ticker = ? AND venue = ? ORDER BY source",
            [entity.ticker, entity.venue],
        ).fetchall()
        return [r[0] for r in rows]

    def bars_asof(self, entity: EntityRef, asof: date, source: str | None = None) -> list[Bar]:
        """Bars visible at ``asof``, optionally restricted to one source.

        **Raises when two sources are stored and none is named.** Returning
        both would silently hand back two bars per session — every return
        computed downstream would be wrong, and nothing would look wrong.
        Making the caller choose is the only safe default once the store can
        hold more than one vendor (ADR 0032).
        """
        available = self.sources_for(entity)
        if source is None and len(available) > 1:
            raise ValueError(
                f"{entity.ticker}.{entity.venue} has bars from {len(available)} sources "
                f"({', '.join(available)}); pass source= to choose one. Returning all of them "
                "would give two bars per session and silently corrupt every return."
            )

        clause = " AND source = ?" if source is not None else ""
        params: list[object] = [entity.ticker, entity.venue, asof]
        if source is not None:
            params.append(source)

        rows = self.__conn.execute(
            "SELECT ticker, venue, effective_date, knowledge_date, open, high, "
            "low, close, volume, currency, halt_flag, limit_hit, source FROM bars "
            "WHERE ticker = ? AND venue = ? AND knowledge_date <= ?" + clause + " "
            "ORDER BY effective_date",
            params,
        ).fetchall()
        return [
            Bar(
                entity=EntityRef(ticker=r[0], venue=r[1]),
                effective_date=r[2],
                knowledge_date=r[3],
                open=r[4],
                high=r[5],
                low=r[6],
                close=r[7],
                volume=r[8],
                currency=Currency(r[9]),
                halt_flag=r[10],
                limit_hit=r[11],
                source=r[12],
            )
            for r in rows
        ]

    def universe_asof(self, venue: str, asof: date) -> list[UniverseMembership]:
        """Reconstruct venue membership as of ``asof`` — see docs/BRIEF.md §1:
        EGX listings dropped 595 → 435 in one enforcement cycle, so this is
        the survivorship-bias guard, not a convenience method.

        Filters both axes: a row must be *known* (``knowledge_date <=
        asof``) and, of the known rows, currently in effect (``listed_from
        <= asof < delisted_at``, treating a null ``delisted_at`` as "not yet
        delisted"). An entity whose listing is announced ahead of time
        (``knowledge_date`` before ``listed_from``) is correctly excluded
        until ``listed_from`` itself arrives — see
        ``tests/leakage/test_no_future_knowledge.py::test_universe_asof_excludes_a_known_but_not_yet_effective_listing``.

        A membership row is amended in place by inserting a new row for the
        same (ticker, venue) with a later ``knowledge_date`` — every field
        restated (ADR 0011), e.g. the original listing has no
        ``delisted_at``; a later row records the delisting once it's known.
        Only the most recently known row per entity, as of ``asof``, decides
        membership — earlier rows are history, not additional independent
        facts to OR together. ``ingest_seq`` (ADR 0012) breaks ties when two
        amendments share a ``knowledge_date``, favoring the one inserted
        later (it supersedes). (The latest-row-wins fix itself was found by
        the Phase 2 leakage suite: unioning every visible row let a stale
        "still listed" row outvote a visible-but-not-latest delisting row —
        see ADR 0010.)
        """
        rows = self.__conn.execute(
            "WITH latest_known AS ("
            "  SELECT *, ROW_NUMBER() OVER ("
            "    PARTITION BY ticker, venue ORDER BY knowledge_date DESC, ingest_seq DESC"
            "  ) AS rn"
            "  FROM universe"
            "  WHERE venue = ? AND knowledge_date <= ?"
            ")"
            "SELECT ticker, venue, listed_from, knowledge_date, delisted_at, "
            "delisting_reason, delisting_return, sector, suspended_at, "
            "suspension_reason FROM latest_known "
            "WHERE rn = 1 AND listed_from <= ? AND (delisted_at IS NULL OR delisted_at > ?)",
            [venue, asof, asof, asof],
        ).fetchall()
        return [
            UniverseMembership(
                entity=EntityRef(ticker=r[0], venue=r[1]),
                listed_from=r[2],
                knowledge_date=r[3],
                delisted_at=r[4],
                delisting_reason=r[5],
                delisting_return=r[6],
                sector=r[7],
                suspended_at=r[8],
                suspension_reason=r[9],
            )
            for r in rows
        ]

    def corporate_actions_asof(self, entity: EntityRef, asof: datetime) -> list[CorporateAction]:
        """``asof`` is a timestamp, not a date — see ADR 0013. Each row is an
        independent event (a dividend, a split); unlike ``universe_asof``,
        there is no "latest row wins" collapse here, because two rows can
        legitimately coexist (e.g. a dividend and a buyback in the same
        period). See ADR 0012 for why that pattern was audited and not
        applied here."""
        rows = self.__conn.execute(
            "SELECT ticker, venue, action_type, effective_date, knowledge_date, "
            "source, ratio_or_amount, announcement_date, ex_date, subscription_price "
            "FROM corporate_actions "
            "WHERE ticker = ? AND venue = ? AND knowledge_date <= ? "
            "ORDER BY effective_date",
            [entity.ticker, entity.venue, asof],
        ).fetchall()
        return [
            CorporateAction(
                entity=EntityRef(ticker=r[0], venue=r[1]),
                action_type=CorporateActionType(r[2]),
                effective_date=r[3],
                knowledge_date=r[4],
                source=r[5],
                ratio_or_amount=r[6],
                announcement_date=r[7],
                ex_date=r[8],
                subscription_price=r[9],
            )
            for r in rows
        ]

    def structural_breaks_asof(self, asof: date) -> list[StructuralBreak]:
        rows = self.__conn.execute(
            "SELECT description, starts, knowledge_date, ends FROM "
            "structural_breaks WHERE knowledge_date <= ? ORDER BY starts",
            [asof],
        ).fetchall()
        return [
            StructuralBreak(description=r[0], starts=r[1], knowledge_date=r[2], ends=r[3])
            for r in rows
        ]

    def financials_asof(self, entity: EntityRef, asof: datetime) -> list[FinancialStatement]:
        """``asof`` is a timestamp, not a date — see ADR 0013. Returns every
        visible row for this entity, across all fiscal periods, including
        both an original and a later restatement once each is individually
        visible. Picking "the current best figure" per fiscal period is an
        engine concern, not the store's — collapsing that here would hide
        exactly the kind of judgement call ``Evidence.assumptions`` exists
        to make explicit."""
        rows = self.__conn.execute(
            "SELECT ticker, venue, fiscal_period, effective_date, knowledge_date, "
            "currency, line_items FROM financials "
            "WHERE ticker = ? AND venue = ? AND knowledge_date <= ? "
            "ORDER BY effective_date, knowledge_date, ingest_seq",
            [entity.ticker, entity.venue, asof],
        ).fetchall()
        return [
            FinancialStatement(
                entity=EntityRef(ticker=r[0], venue=r[1]),
                fiscal_period=r[2],
                effective_date=r[3],
                knowledge_date=r[4],
                currency=Currency(r[5]),
                line_items=json.loads(r[6]),
            )
            for r in rows
        ]

    def all_versions(self, entity: EntityRef, fiscal_period: str, asof: datetime) -> list[FinancialStatement]:
        """Every version of one fiscal period visible as of ``asof``, oldest
        ``knowledge_date`` first — the original followed by any restatements
        that were already known by ``asof``."""
        return [s for s in self.financials_asof(entity, asof) if s.fiscal_period == fiscal_period]

    def as_first_reported(
        self, entity: EntityRef, fiscal_period: str, asof: datetime
    ) -> FinancialStatement | None:
        """The version the market actually saw first for this period, as of
        ``asof`` — i.e. the visible version with the earliest
        ``knowledge_date``, regardless of any later restatement. ``None`` if
        nothing for this period is visible yet."""
        versions = self.all_versions(entity, fiscal_period, asof)
        return versions[0] if versions else None

    def macro_observations_asof(self, series_id: str, asof: datetime) -> list[MacroObservation]:
        """Every visible observation for one series, oldest ``knowledge_date``
        first — including every visible revision of the same
        ``effective_date``, same posture as ``financials_asof``: collapsing
        to "the current best value" is a modeling decision for whichever
        engine reads this, not the store's to make silently."""
        rows = self.__conn.execute(
            "SELECT series_id, source, effective_date, knowledge_date, value, unit "
            "FROM macro_observations WHERE series_id = ? AND knowledge_date <= ? "
            "ORDER BY effective_date, knowledge_date, ingest_seq",
            [series_id, asof],
        ).fetchall()
        return [
            MacroObservation(
                series_id=r[0],
                source=r[1],
                effective_date=r[2],
                knowledge_date=r[3],
                value=r[4],
                unit=r[5],
            )
            for r in rows
        ]

    def experiment_runs(self) -> list[ExperimentRun]:
        """Read-back for tests/debugging only. Every gold adapter run logs
        one of these (Phase 3a) but nothing downstream reads the log back
        yet — by design (docs/BRIEF.md §1 Phase 1)."""
        rows = self.__conn.execute(
            "SELECT run_id, timestamp, model_id, parameters, git_sha, result, kind "
            "FROM experiment_log ORDER BY timestamp"
        ).fetchall()
        return [
            ExperimentRun(
                run_id=r[0],
                timestamp=r[1],
                model_id=r[2],
                parameters=json.loads(r[3]),
                git_sha=r[4],
                result=json.loads(r[5]),
                kind=RunKind(r[6]),
            )
            for r in rows
        ]
