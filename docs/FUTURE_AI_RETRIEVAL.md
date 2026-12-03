# Future: semantic retrieval over documents

**Not implemented. Documented so the boundary is fixed before anything is
built against it.**

## The boundary

```mermaid
flowchart LR
    D[News · disclosure · filing] --> M[Structured metadata<br/>date · issuer · ISIN · type]
    D --> E[Embeddings<br/>chunk · vector]
    M --> P[(Parquet / DuckDB<br/>source of truth)]
    E --> L[(LanceDB<br/>retrieval index)]
    P --> A[OMIE AI]
    L --> A
    A --> R[Answer citing<br/>document + row]
```

**Financial facts stay structured.** A price, a turnover, an index level, a
reported earnings figure: each lives in Parquet with provenance, and is
queried with SQL. None of it is ever retrieved by vector similarity, because
"approximately the right number" is not a category this project accepts.

**LanceDB would hold only what is genuinely unstructured** — the text of a
disclosure, the body of a news item — and its job is *finding the document*,
never *supplying the number*.

## Why not now

1. **No document corpus exists.** `news-search` and `news-detail` are
   confirmed endpoints with nothing collected. An embedding store with
   nothing in it is scaffolding ahead of the phase that defines it.
2. **The structured layer is not finished.** Financial statements are the
   next ingestion and are not built.
3. **The failure mode is expensive.** A retrieval layer that surfaces a
   plausible-but-wrong passage, which then becomes a premise, is precisely
   the contamination the 2026-08-29 multi-agent survey declined LLM
   frameworks over.

## The rule when it arrives

Every AI-surfaced claim resolves to either a **row** (with its source and
ingestion run) or a **document span** (with its document id and offset).
Anything that resolves to neither does not get said.

AI sits on top of gold. It does not write to raw, bronze, silver or gold, and
no AI-generated value becomes part of the source of truth.
