"""Coverage API contracts over a synthetic snapshot-bound matrix."""

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from crawler.web.coverage_api import attach


def app_for(tmp_path, with_matrix=True):
    (tmp_path / "config").mkdir()
    manifest = tmp_path / "config" / "workspace.json"
    manifest.write_text(json.dumps({"snapshot_id": "bavaria-workspace-sha256:abcdef1234"}))
    if with_matrix:
        (tmp_path / "data" / "coverage").mkdir(parents=True)
        row = dict(
            ags="09577151",
            name="Nennslingen",
            region="Mittelfranken",
            district="WUG",
            level="L5_TOPIC_PASSAGES_IN_OWN_FRAME",
            blocking="",
            identity_source="x",
        )
        (tmp_path / "data" / "coverage" / "matrix-abcdef12.json").write_text(json.dumps([row]))

    class Service:
        manifest_path = manifest

    app = FastAPI()
    attach(app, Service())
    return TestClient(app)


def test_summary_and_bounded_search(tmp_path):
    c = app_for(tmp_path)
    s = c.get("/api/coverage/summary").json()
    assert s["municipalities"] == 1 and s["levels"][0]["count"] == 1
    assert c.get("/api/coverage/municipalities?q=nenn").json()["total"] == 1
    assert c.get("/api/coverage/municipalities?limit=500").status_code == 422


def test_missing_matrix_is_explicit(tmp_path):
    assert app_for(tmp_path, with_matrix=False).get("/api/coverage/summary").status_code == 404
