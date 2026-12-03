# omie-govdata

Government-document acquisition for OMIE: discovery, provenance, deduplication.

Documents are discovered from listing pages the caller supplies, downloaded
only when new, hashed with SHA-256, and recorded in an append-only provenance
log. Raw bytes, metadata and failures are kept separately.

Automated access to a source is **fail-closed**: a source with no recorded
`AccessPolicy` is refused. See `docs/data-sources/fra.md`.
