# omie-web

The application layer (ARCHITECTURE.md §2–3): FastAPI + server-rendered
Jinja2 pages over a PostgreSQL application database, calling the OMIE engine
(`trader`, `warehouse`) rather than re-implementing it. **Owner-only and
local:** it binds to 127.0.0.1 and has no public mode until display rights
(ROADMAP F2) and legal review (D14) are settled.

    scripts/omie-appdb start
    uv run omie-web migrate
    uv run omie-web serve          # http://127.0.0.1:8765
