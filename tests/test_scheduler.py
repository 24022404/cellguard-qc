from app.planning import bom, scheduler


def data(al_qty=(100, 110, 120)):
    return {
        "horizon_h": 72,
        "lines": [{"line": "L1", "capacity_per_h": 120, "maintenance": [{"start_h": 4, "end_h": 6}]},
                  {"line": "L2", "capacity_per_h": 100, "maintenance": []}],
        "orders": [{"order": f"O{i}", "qty": q, "due_h": d, "priority": p}
                   for i, (q, d, p) in enumerate([(600, 6, 3), (500, 8, 2), (800, 14, 1), (400, 10, 2), (700, 20, 1)])],
        "bom": {"al_film": 0.03, "electrode": 1.0},
        "inventory": [{"lot_id": f"AL{i}", "type": "al_film", "qty": q, "reserved": 0, "quarantined": False}
                      for i, q in enumerate(al_qty)] +
                     [{"lot_id": "EC1", "type": "electrode", "qty": 5000, "reserved": 0, "quarantined": False}],
    }


def _overlap(a, b):
    return a[0] < b[1] and b[0] < a[1]


def test_no_overlap_and_no_maintenance():
    d = data()
    r = scheduler.solve(d)
    assert r["solver_status"] in ("OPTIMAL", "FEASIBLE")
    assert len(r["assignments"]) == 5
    for line in ("L1", "L2"):
        iv = [(a["start_h"], a["end_h"]) for a in r["assignments"] if a["line"] == line]
        for i in range(len(iv)):
            for j in range(i + 1, len(iv)):
                assert not _overlap(iv[i], iv[j])
        if line == "L1":
            assert all(not _overlap(x, (4, 6)) for x in iv)


def test_downtime_constraint_respected():
    r = scheduler.solve(data(), {"line_downtime": [{"line": "L2", "start_h": 0, "end_h": 10}]})
    assert all(a["start_h"] >= 10 for a in r["assignments"] if a["line"] == "L2")


def test_stock_not_exceeded():
    d = data()
    r = scheduler.solve(d)
    used = sum(a["qty"] for a in r["assignments"]) * 0.03
    assert used <= sum(l["qty"] for l in d["inventory"] if l["type"] == "al_film") + 1e-9
    assert r["bom_check"]["ok"]


def test_quarantine_changes_plan_and_reports_shortage():
    d = data(al_qty=(40, 50, 30))  # total 120 m2 vs need 90 -> ok; quarantine AL1 (50) -> 70 < 90
    assert scheduler.solve(d)["solver_status"] in ("OPTIMAL", "FEASIBLE")
    c = {"quarantine_lots": ["AL1"]}
    strict = scheduler.solve(d, c)
    assert strict["solver_status"] == "INFEASIBLE"
    reasons = scheduler.diagnose(d, c)
    assert any("al_film" in x and "thiếu 20" in x for x in reasons)
    alt = scheduler.solve(d, c, allow_defer=True)
    assert alt["deferred"] and sum(a["qty"] for a in alt["assignments"]) * 0.03 <= 70 + 1e-9


def test_priority_boost_reduces_lateness_of_order():
    d = data()
    base = {a["order"]: a for a in scheduler.solve(d)["assignments"]}
    boosted = {a["order"]: a for a in scheduler.solve(d, {"priority_orders": ["O2"]})["assignments"]}
    assert boosted["O2"]["late_h"] <= base["O2"]["late_h"]


def test_bom_arithmetic():
    orders = [{"qty": 100}, {"qty": 50}]
    lots = [{"lot_id": "A", "type": "al_film", "qty": 3, "reserved": 0.5, "quarantined": False},
            {"lot_id": "B", "type": "al_film", "qty": 2, "reserved": 0, "quarantined": True}]
    r = bom.check(orders, {"al_film": 0.03}, lots)
    row = r["rows"][0]
    assert row["need"] == 4.5 and row["available"] == 2.5 and row["shortage"] == 2.0 and not r["ok"]
    assert bom.available(lots, {"A"}) == {}
