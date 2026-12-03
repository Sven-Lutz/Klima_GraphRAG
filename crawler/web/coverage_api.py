"""Coverage dashboard API over the snapshot-bound coverage matrix (read-only, PRD R3)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from fastapi import HTTPException

LEVELS = {
    "L5_TOPIC_PASSAGES_IN_OWN_FRAME": "Eigene Quellen mit Wärmeplanungsbezug",
    "L4_INDEXED_NO_TOPIC_PASSAGE_FOUND": "Eigene Quellen, kein Wärmeplanungstreffer",
    "L3_ARCHIVED_NOT_INDEXED": "Archiviert, nicht indexiert",
    "L2_ONLY_MENTIONED_IN_OTHER_SOURCES": "Nur in fremden Quellen erwähnt",
    "L1_ATTEMPTED_NO_DOCUMENT": "Abruf versucht, kein Dokument",
    "L0_IDENTITY_ONLY": "Nur amtliche Identität",
}


def matrix_path(service):
    manifest = getattr(service, "manifest_path", None)
    if not manifest:
        return None
    snapshot = json.loads(Path(manifest).read_text()).get("snapshot_id", "")
    short = snapshot.split(":")[-1][:8]
    path = Path(manifest).resolve().parents[1] / "data" / "coverage" / f"matrix-{short}.json"
    return path if path.exists() else None


def attach(app, service):
    cache = {}

    def rows():
        path = matrix_path(service)
        if path is None:
            raise HTTPException(404, "No coverage matrix for the active snapshot")
        if path not in cache:
            cache.clear()
            cache[path] = json.loads(path.read_text())
        return cache[path]

    @app.get("/api/coverage/summary")
    def summary():
        data = rows()
        regions = sorted({r["region"] for r in data})
        return dict(
            municipalities=len(data),
            identity_from_official_list=sum(1 for r in data if r["identity_source"]),
            levels=[
                dict(id=k, label=v, count=sum(r["level"] == k for r in data))
                for k, v in LEVELS.items()
            ],
            by_region=[
                dict(
                    region=g,
                    **{
                        k: sum(1 for r in data if r["region"] == g and r["level"] == k)
                        for k in LEVELS
                    },
                )
                for g in regions
            ],
            blocked=Counter(r["blocking"] for r in data if r["blocking"]),
            semantics=(
                "Stufen sind getrennt. Kein Wärmeplanungstreffer ist kein Nachweis, "
                "dass es keine Planung gibt."
            ),
        )

    @app.get("/api/coverage/municipalities")
    def search(q: str = "", level: str = "", limit: int = 50):
        if len(q) > 80 or limit > 200:
            raise HTTPException(422, "Bounded search required")
        key = q.casefold()
        hits = [
            r
            for r in rows()
            if (not key or key in r["name"].casefold() or r["ags"].startswith(key))
            and (not level or r["level"] == level)
        ]
        return dict(total=len(hits), items=hits[:limit])
