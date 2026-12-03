"""Story clustering across sources. Clusters group; they never delete.

Cheapest evidence first, and each link records the method that made it:
same canonical URL, same content hash, then near-duplicate titles — Arabic
normalised character shingles, compared in *either* language a source gave
(an EGX disclosure carries both English and Arabic headings). The threshold
is a parameter and every link reports its score, so a borderline merge is
visible rather than silent.
"""

from __future__ import annotations

from dataclasses import dataclass

from news.model import NewsItem
from news.text import canonical_url, jaccard, shingles

__all__ = ["StoryCluster", "cluster_stories"]


@dataclass(frozen=True)
class StoryCluster:
    cluster_id: str
    members: tuple[str, ...]                 # item keys
    links: tuple[tuple[str, str, str, float], ...]   # (a, b, method, score)


def _titles(item: NewsItem) -> list[frozenset[str]]:
    return [shingles(t) for t in (item.title, item.title_alt) if t]


def cluster_stories(items: list[NewsItem], *, threshold: float = 0.6) -> list[StoryCluster]:
    parent = {i.key: i.key for i in items}

    def find(k: str) -> str:
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    links: list[tuple[str, str, str, float]] = []
    by_url: dict[str, str] = {}
    by_hash: dict[str, str] = {}
    for item in items:
        for index, method in ((by_url, "url"), (by_hash, "content_hash")):
            token = canonical_url(item.url) if method == "url" else item.content_sha256
            if not token:
                continue
            if token in index and find(index[token]) != find(item.key):
                links.append((index[token], item.key, method, 1.0))
                parent[find(item.key)] = find(index[token])
            index.setdefault(token, item.key)

    titled = [(i, _titles(i)) for i in items]
    for x in range(len(titled)):
        for y in range(x + 1, len(titled)):
            a, ta = titled[x]
            b, tb = titled[y]
            if a.source == b.source or find(a.key) == find(b.key):
                continue
            score = max((jaccard(p, q) for p in ta for q in tb), default=0.0)
            if score >= threshold:
                links.append((a.key, b.key, "title_shingles", round(score, 3)))
                parent[find(b.key)] = find(a.key)

    groups: dict[str, list[str]] = {}
    for item in items:
        groups.setdefault(find(item.key), []).append(item.key)
    out = []
    for root, members in sorted(groups.items()):
        member_set = set(members)
        out.append(StoryCluster(root, tuple(sorted(members)),
                                tuple(l for l in links if l[0] in member_set)))
    return out
