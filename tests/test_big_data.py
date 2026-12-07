import sys, json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from app import db  # noqa: E402


@pytest.fixture(scope="module")
def client():
    import seed_big, seed_demo
    from app import settings_store
    from app.main import app
    db.init(); settings_store.load()
    sys.argv = ["seed_big", "--n", "4000", "--seed", "7", "--end", "2026-12-01", "--reset"]
    seed_big.main()
    seed_demo.seed_materials_and_plan()
    with TestClient(app) as c:
        tok = c.post("/api/login", json={"username": "lead", "password": "lead123"}).json()["token"]
        c.headers["Authorization"] = f"Bearer {tok}"
        yield c


def test_seed_is_deterministic(client):
    import seed_big
    from datetime import datetime
    from app.inspection_service import TZ
    end = datetime(2026, 12, 1, tzinfo=TZ)
    a = seed_big.generate(1500, 5, 10, end)
    b = seed_big.generate(1500, 5, 10, end)
    assert a[0] == b[0] and a[1] == b[1]
    assert a[0] != seed_big.generate(1500, 6, 10, end)[0]


def test_sim_status_and_labels(client):
    s = client.get("/api/sim/status").json()
    assert s["big_loaded"] and s["n"] == 4000 and s["seed"] == 7 and "MÔ PHỎNG" in s["label"]
    it = client.get("/api/inspections/page?limit=3").json()["items"][0]
    assert it["sim_set"] == "big" and "MÔ PHỎNG" in it["detector"] and it["is_demo"] == 1 and "agent_trace" not in it


def test_cursor_pagination_covers_all_without_duplicates(client):
    seen, cur = [], None
    while True:
        r = client.get("/api/inspections/page", params={"limit": 200, "sim": "big", **({"cursor": cur} if cur else {})}).json()
        seen += [i["id"] for i in r["items"]]
        cur = r["next_cursor"]
        if not cur:
            break
    assert len(seen) == 4000 == len(set(seen))
    assert seen == sorted(seen, reverse=True)
    r = client.get("/api/inspections/page?limit=5&count=1&station=QC-01&sim=big").json()
    assert r["total"] > 5 and all(i["station"] == "QC-01" for i in r["items"])


def test_overview_matches_python_recount(client):
    ov = client.get("/api/stats/overview?sim=big").json()
    rows = [i for i in _all(client)]
    assert ov["total"] == len(rows)
    assert ov["defective"] == sum(i["defective"] for i in rows)
    assert ov["n_defects"] == sum(len(i["detections"]) for i in rows)
    assert sum(ov["by_class"].values()) == ov["n_defects"]
    assert ov["took_ms"] < 1000


def _all(client):
    out, cur = [], None
    while True:
        r = client.get("/api/inspections/page", params={"limit": 200, "sim": "big", **({"cursor": cur} if cur else {})}).json()
        out += r["items"]; cur = r["next_cursor"]
        if not cur:
            return out


def test_dimension_timeseries_filters(client):
    d = client.get("/api/stats/dimension?by=station&sim=big").json()
    assert sum(r["n"] for r in d["rows"]) == 4000
    d = client.get("/api/stats/dimension?by=batch&sort=rate&limit=5&min_n=20").json()
    assert len(d["rows"]) == 5 and d["rows"][0]["rate"] >= d["rows"][-1]["rate"]
    assert client.get("/api/stats/dimension?by=nope").status_code == 400
    ts = client.get("/api/stats/timeseries?sim=big&max_points=100").json()
    assert ts["bucket"] in ("shift", "day") and 0 < len(ts["points"]) <= 100 and sum(p["n"] for p in ts["points"]) == 4000
    assert client.get("/api/stats/timeseries?bucket=bad").status_code == 400
    assert client.get("/api/stats/overview?machine=M-QC02&sim=big").json()["total"] > 0


def test_batches_paged_and_trend(client):
    r = client.get("/api/stats/batches?limit=10&sort=rate").json()
    assert len(r["batches"]) == 10 and r["total_batches"] > 40
    rates = [b["defect_rate"] for b in r["batches"]]
    assert rates == sorted(rates, reverse=True)
    assert client.get("/api/stats/trend").json()


def test_planted_bad_lot_is_found(client):
    top = client.get("/api/stats/dimension?by=material_lot&sort=rate&min_n=200&limit=1").json()["rows"][0]
    assert top["key"] == "ALB-2501-BAD"
    bad_batch = client.get("/api/stats/dimension?by=batch&sort=rate&limit=1&min_n=40").json()["rows"][0]["key"]
    tr = client.get(f"/api/trace/{bad_batch}").json()
    assert tr["suspect"] and tr["suspect"]["lot_id"] == "ALB-2501-BAD"


def test_spc_alerts_scale(client):
    s = client.get("/api/analytics/spc?last_batches=20").json()
    assert len(s["p_chart"]["points"]) == 20 and s["p_chart"]["total_batches"] > 20
    a = client.get("/api/alerts?limit=5").json()
    assert len(a["alerts"]) <= 5 and a["counts"]["total"] >= len(a["alerts"])
    assert any(x["kind"] == "spc_batch" for x in client.get("/api/alerts?limit=1000").json()["alerts"])


def test_glossary_and_agents(client):
    t = client.get("/api/glossary").json()["terms"]
    names = {x["term"] for x in t}
    assert {"SPC", "p-chart", "UCL", "FFT", "HITL", "RCA", "conf", "BOM", "CP-SAT"} <= names
    assert all(x["plain"] and x["tip"] for x in t)
    ag = client.get("/api/agents").json()["agents"]
    assert {a["id"] for a in ag} == {"inspection", "analytics", "maintenance", "rca", "planning", "supervisor"}


def test_plan_options_tradeoffs(client):
    p = client.post("/api/plan/replan", json={"constraints": {"line_downtime": [{"line": "L2", "start_h": 0, "end_h": 6}],
                                                             "priority_orders": [], "quarantine_lots": ["AL-2412-03"]}}).json()
    o = client.get(f"/api/plan/{p['id']}/options").json()
    ids = [x["id"] for x in o["options"]]
    assert "A" in ids and o["recommended"] in ids and sum(x["is_recommended"] for x in o["options"]) == 1
    assert any(x["id"] == "D" and x["quality_risk"]["level"] in ("low", "high") for x in o["options"])
    assert client.get("/api/plan/9999/options").status_code == 404
    w = TestClient.__call__  # noqa
    worker = client.post("/api/login", json={"username": "worker", "password": "worker123"}).json()["token"]
    assert client.get(f"/api/plan/{p['id']}/options", headers={"Authorization": f"Bearer {worker}"}).status_code == 403


def test_demo_reset_keeps_big_rows(client):
    import seed_demo
    seed_demo.reset()
    assert client.get("/api/sim/status").json()["n"] == 4000
