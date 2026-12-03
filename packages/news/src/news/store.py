"""Append-only, versioned item store with first-seen times.

One JSON line per *version* of a story in ``<root>/items.jsonl``. A story is
``(source, source_item_id)``; a new version is written only when its
``content_sha256`` changes, and it carries version 1's ``first_seen_at`` and
the hash it supersedes. Nothing is ever rewritten, so "what did OMIE know at
time T" is answered by filtering on ``first_seen_at`` / ``fetched_at`` —
the look-ahead guard.

The root belongs under the private warehouse (``egx_data/news``,
gitignored): items are source content.

**Licence enforcement happens here, not in the parsers.** A source whose
verdict is not ``collect_fulltext`` never has a body stored, whatever a
parser returned.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from news.model import ItemDraft, NewsItem, NewsSource, Verdict

__all__ = ["NewsStore", "RecordResult", "content_hash"]


def content_hash(draft: ItemDraft) -> str:
    """Over everything a reader could extract from, in a canonical form."""
    material = {
        "title": draft.title, "summary": draft.summary, "body": draft.body,
        "title_alt": draft.title_alt, "summary_alt": draft.summary_alt,
        "isin": draft.isin, "section": draft.section, "published": draft.published_at_raw,
        "attachments": list(draft.attachments),
    }
    blob = json.dumps(material, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


@dataclass
class RecordResult:
    new: list[NewsItem] = field(default_factory=list)
    updated: list[NewsItem] = field(default_factory=list)
    unchanged: int = 0


def _encode(item: NewsItem) -> str:
    row: dict[str, Any] = asdict(item)
    for key in ("published_at", "first_seen_at", "fetched_at"):
        value = row[key]
        row[key] = value.isoformat() if isinstance(value, datetime) else None
    row["attachments"] = list(item.attachments)
    return json.dumps(row, ensure_ascii=False, sort_keys=True)


def _decode(line: str) -> NewsItem:
    row = json.loads(line)
    for key in ("published_at", "first_seen_at", "fetched_at"):
        row[key] = datetime.fromisoformat(row[key]) if row[key] else None
    row["attachments"] = tuple(row.get("attachments") or ())
    return NewsItem(**row)


class NewsStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.path = root / "items.jsonl"
        self._latest: dict[str, NewsItem] = {}
        if self.path.exists():
            with self.path.open(encoding="utf-8") as handle:
                for line in handle:
                    if line.strip():
                        item = _decode(line)
                        self._latest[item.key] = item

    def latest(self, key: str) -> NewsItem | None:
        return self._latest.get(key)

    def items(self) -> list[NewsItem]:
        return sorted(self._latest.values(), key=lambda i: (i.first_seen_at, i.key))

    def history(self) -> list[NewsItem]:
        """Every version ever written, in write order."""
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as handle:
            return [_decode(line) for line in handle if line.strip()]

    def known_at(self, moment: datetime) -> list[NewsItem]:
        """The latest version of each story that OMIE held at ``moment``."""
        held: dict[str, NewsItem] = {}
        for item in self.history():
            if item.fetched_at <= moment:
                held[item.key] = item
        return sorted(held.values(), key=lambda i: (i.first_seen_at, i.key))

    def record(self, source: NewsSource, drafts: list[ItemDraft], fetched_at: datetime) -> RecordResult:
        result = RecordResult()
        lines: list[str] = []
        for draft in drafts:
            if source.verdict is not Verdict.COLLECT_FULLTEXT and draft.body is not None:
                draft = replace(draft, body=None)
            digest = content_hash(draft)
            key = f"{source.name}:{draft.source_item_id}"
            previous = self._latest.get(key)
            if previous and previous.content_sha256 == digest:
                result.unchanged += 1
                continue
            item = NewsItem(
                source=source.name, source_item_id=draft.source_item_id,
                version=(previous.version + 1) if previous else 1, url=draft.url,
                publisher=source.publisher, language=draft.language, title=draft.title,
                summary=draft.summary, body=draft.body, published_at=draft.published_at,
                published_at_raw=draft.published_at_raw, timezone_basis=draft.timezone_basis,
                first_seen_at=previous.first_seen_at if previous else fetched_at,
                fetched_at=fetched_at, content_sha256=digest,
                supersedes_sha256=previous.content_sha256 if previous else None,
                licence_basis=source.verdict.value, isin=draft.isin, section=draft.section,
                attachments=draft.attachments, title_alt=draft.title_alt,
                summary_alt=draft.summary_alt)
            self._latest[key] = item
            lines.append(_encode(item))
            (result.updated if previous else result.new).append(item)
        if lines:
            self.root.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")
        return result
