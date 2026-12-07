import json, sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from app import db  # noqa: E402


@pytest.fixture(scope="module")
def clients():
    import seed_demo
    from app import settings_store
    from app.main import app
    db.init(); settings_store.load()
    seed_demo.seed_audit_history()
    for i in range(6):
        db.audit('lead', 'settings', 'thresholds', {'CONF_MIN': 0.2}, {'CONF_MIN': 0.25 + i / 100})
    with TestClient(app) as c:
        out = {}
        for u in ("lead", "worker"):
            t = c.post("/api/login", json={"username": u, "password": u + "123"}).json()["token"]
            out[u] = {"Authorization": f"Bearer {t}"}
        # make sure a lot exists
        import io
        from PIL import Image
        b = io.BytesIO(); Image.new("RGB", (320, 240), (90, 90, 90)).save(b, "JPEG")
        for i in range(3):
            r = c.post("/api/inspect", headers=out["worker"], files={"files": (f"x{i}.jpg", b.getvalue(), "image/jpeg")},
                       data={"batch_id": "PB2412-99", "station": "QC-01"})
            assert r.status_code == 200, r.text
        yield c, out


def test_lot_csv_pdf(clients):
    c, h = clients
    r = c.get("/api/lots/PB2412-99/report.csv", headers=h["worker"])
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.text.lstrip("﻿").splitlines()[0].startswith("id,lot,station")
    assert len(r.text.strip().splitlines()) == 4
    r = c.get("/api/lots/PB2412-99/report.pdf", headers=h["worker"])
    assert r.status_code == 200 and r.content[:4] == b"%PDF" and len(r.content) > 2000
    assert c.get("/api/lots/NOPE/report.pdf", headers=h["worker"]).status_code == 404
    assert c.get("/api/lots/PB2412-99/report.pdf?token=" + h["worker"]["Authorization"][7:]).status_code == 200


def test_audit_log(clients):
    c, h = clients
    assert c.get("/api/audit/log", headers=h["worker"]).status_code == 403
    r = c.get("/api/audit/log?limit=2", headers=h["lead"]).json()
    assert r["total"] >= 6 and len(r["items"]) == 2 and r["next_cursor"]
    assert r["items"][0]["summary"] and r["items"][0]["action_label"]
    r2 = c.get(f"/api/audit/log?limit=2&cursor={r['next_cursor']}", headers=h["lead"]).json()
    assert r2["items"][0]["id"] < r["items"][-1]["id"]
    f = c.get("/api/audit/log?action=settings", headers=h["lead"]).json()
    assert f["items"] and all(i["action"] == "settings" for i in f["items"])
    assert c.get("/api/audit/export.csv", headers=h["lead"]).status_code == 200


def test_profile_about(clients):
    c, h = clients
    p = c.get("/api/me/profile", headers=h["lead"]).json()
    assert p["role_label"] == "Trưởng QC" and p["permissions"] and p["initials"]
    a = c.get("/api/about", headers=h["worker"]).json()
    assert a["version"] and a["model"]["classes"] and a["data_note"] and a["counts"]["inspections"] >= 3
