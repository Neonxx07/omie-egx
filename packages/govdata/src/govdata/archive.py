"""Where documents, metadata and failures are kept, and how "already seen" is answered.

Three separate places, because they answer three different questions:

* ``raw/``       — the bytes, unchanged. Never rewritten.
* ``metadata/``  — one provenance record per document, and the append-only log.
* ``failed/``    — what could not be fetched, and why.

Keeping failures beside successes would make "how many documents does this
archive hold" unanswerable without filtering, and the whole point of recording
a failure is that it is *not* a document.

The archive is **append-only**, following ADR 0011 (an amendment is a new
full-state row, not a patch) and ADR 0032, which found a vendor's history
mutating between two observations. Originals must survive their own source
changing its mind.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

from govdata.documents import DocumentStatus, ProvenanceRecord

#: Layout under the archive root.
RAW_DIR = "raw"
METADATA_DIR = "metadata"
FAILED_DIR = "failed"

PROVENANCE_LOG = "download_log.jsonl"

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def sha256_hex(content: bytes) -> str:
    """SHA-256 of the bytes exactly as received, before any parsing."""
    return hashlib.sha256(content).hexdigest()


def safe_filename(url: str, fallback: str = "document") -> str:
    """A filesystem-safe name derived from the URL's last path segment.

    Arabic filenames are common and legitimate on Egyptian regulator sites,
    but they do not survive every filesystem intact. The URL-derived name is
    sanitised for storage; the *original* name and title are preserved
    verbatim in the provenance record, which is what citation uses.
    """
    path = urlparse(url).path
    raw = unquote(path.rsplit("/", 1)[-1]) or fallback

    # Split the extension off before sanitising. An Arabic stem sanitises to
    # nothing, and stripping punctuation from the whole name would take the
    # dot with it -- turning "تقرير.pdf" into "pdf" and losing the file type.
    stem, dot, extension = raw.rpartition(".")
    if not dot:
        stem, extension = raw, ""
    cleaned_stem = _UNSAFE.sub("_", stem).strip("._-") or fallback
    cleaned_ext = _UNSAFE.sub("", extension).lower()
    return f"{cleaned_stem}.{cleaned_ext}" if cleaned_ext else cleaned_stem


def url_digest(url: str) -> str:
    """Short, stable, collision-proof key for one URL."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def original_filename(url: str, fallback: str = "document") -> str:
    """The last path segment, percent-decoded, unmodified otherwise."""
    path = urlparse(url).path
    return unquote(path.rsplit("/", 1)[-1]) or fallback


class DocumentArchive:
    """Filesystem archive with a SHA-256 index and an append-only log."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.raw = self.root / RAW_DIR
        self.metadata = self.root / METADATA_DIR
        self.failed = self.root / FAILED_DIR
        for directory in (self.raw, self.metadata, self.failed):
            directory.mkdir(parents=True, exist_ok=True)

        self.log_path = self.metadata / PROVENANCE_LOG
        self._known_urls: set[str] = set()
        self._hash_to_url: dict[str, str] = {}
        self._load_index()

    # ---- index ---------------------------------------------------------

    def _load_index(self) -> None:
        """Rebuild "already seen" from the log on every construction.

        The log is the authority, not an in-memory cache that happens to
        agree with it. A collector started twice must reach the same
        conclusions the second time.
        """
        if not self.log_path.exists():
            return
        for line in self.log_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            status = record.get("status")
            url = record.get("url")
            digest = record.get("sha256")
            # A failed attempt does NOT mark a URL as known. Refusing to
            # retry a transient failure forever would turn one bad afternoon
            # into a permanent hole in the archive.
            if status == DocumentStatus.FAILED.value:
                continue
            if isinstance(url, str):
                self._known_urls.add(url)
            if isinstance(digest, str) and digest not in self._hash_to_url:
                if isinstance(url, str):
                    self._hash_to_url[digest] = url

    def knows_url(self, url: str) -> bool:
        return url in self._known_urls

    def content_seen_at(self, digest: str) -> str | None:
        """The URL this content was first stored under, if any."""
        return self._hash_to_url.get(digest)

    # ---- writes --------------------------------------------------------

    def store_document(self, source: str, url: str, content: bytes, digest: str) -> Path:
        """Write the bytes unchanged, under a hash-prefixed name.

        The digest prefix makes the filename collision-proof without needing a
        counter, and makes the stored file self-identifying: a file whose name
        disagrees with its own hash has been tampered with or truncated.
        """
        directory = self.raw / source
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{digest[:16]}_{safe_filename(url)}"
        if not path.exists():
            path.write_bytes(content)
        return path

    def record(self, entry: ProvenanceRecord) -> None:
        """Append one provenance record, and index it."""
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry.to_json(), ensure_ascii=False) + "\n")

        if entry.status is DocumentStatus.FAILED:
            self._write_failure(entry)
            return

        self._known_urls.add(entry.url)
        if entry.sha256 and entry.sha256 not in self._hash_to_url:
            self._hash_to_url[entry.sha256] = entry.url

        # No sidecar for a skip. The document already has one from the run
        # that stored it, and a skip carries no hash or path -- writing it
        # would replace a complete record with an emptier one.
        if entry.status is not DocumentStatus.SKIPPED_KNOWN_URL:
            self._write_sidecar(entry)

    def _write_sidecar(self, entry: ProvenanceRecord) -> None:
        """One metadata file per document, beside the log.

        Redundant with the log by design: the log is the append-only history,
        the sidecar is the current answer for one document, and a reader
        should not have to replay a log to cite a file.
        """
        directory = self.metadata / entry.source
        directory.mkdir(parents=True, exist_ok=True)
        # Keyed on the URL, not the content. Two URLs serving identical bytes
        # are two documents with two provenances; naming the sidecar after the
        # content hash made the duplicate overwrite the original's record.
        path = directory / f"{url_digest(entry.url)}_{safe_filename(entry.url)}.json"
        path.write_text(
            json.dumps(entry.to_json(), indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def _write_failure(self, entry: ProvenanceRecord) -> None:
        directory = self.failed / entry.source
        directory.mkdir(parents=True, exist_ok=True)
        stamp = entry.discovered_at.strftime("%Y%m%dT%H%M%S")
        path = directory / f"{stamp}_{safe_filename(entry.url)}.json"
        path.write_text(
            json.dumps(entry.to_json(), indent=2, ensure_ascii=False), encoding="utf-8"
        )

    # ---- reads ---------------------------------------------------------

    def records(self) -> list[dict[str, object]]:
        if not self.log_path.exists():
            return []
        out: list[dict[str, object]] = []
        for line in self.log_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                parsed: dict[str, object] = json.loads(line)
                out.append(parsed)
        return out
