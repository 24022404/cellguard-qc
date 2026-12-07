import math

from app.analytics import spc


def test_p_chart_limits_formula():
    groups = [("A", 50, 5), ("B", 100, 10), ("C", 40, 4)]
    r = spc.p_chart(groups)
    pbar = 19 / 190
    assert abs(r["pbar"] - round(pbar, 4)) < 1e-9
    for (lbl, n, _), p in zip(groups, r["points"]):
        s = math.sqrt(pbar * (1 - pbar) / n)
        assert abs(p["ucl"] - round(pbar + 3 * s, 4)) < 1e-9
        assert p["lcl"] == round(max(0.0, pbar - 3 * s), 4)


def test_p_chart_out_of_control_point():
    r = spc.p_chart([("A", 30, 3), ("B", 30, 2), ("C", 30, 3), ("D", 30, 21)])
    assert [p["batch_id"] for p in r["points"] if p["out"]] == ["D"]


def test_western_electric_8_points_same_side():
    vals = [0.5] * 3 + [0.6] * 8
    v = spc.western_electric(vals, 0.5 - 0.0, [0.2] * len(vals))
    # centre 0.5: first 3 are on the line, then 8 above
    assert any(x["rule"].startswith("WE4") and x["index"] == 10 for x in v)
    assert not any(x["rule"].startswith("WE4") and x["index"] < 10 for x in v)


def test_western_electric_2_of_3_beyond_2sigma():
    v = spc.western_electric([0, 2.5, 0.1, 2.6], 0, [1, 1, 1, 1])
    assert any(x["rule"].startswith("WE2") and x["index"] == 3 for x in v)
    assert not any(x["rule"].startswith("WE1") for x in v)


def test_location_cluster_binomial_flags_hot_cell():
    rows = []
    for i in range(200):
        dets = [{"grid_cell": i % 9}] if i % 4 == 0 else []
        if i % 5 == 0:
            dets.append({"grid_cell": 2})
        rows.append({"detections": dets})
    r = spc.location_cluster(rows)
    flagged = [c["cell"] for c in r["cells"] if c["flag"]]
    assert flagged == [2]


def test_location_cluster_uniform_no_flag():
    rows = [{"detections": [{"grid_cell": i % 9}]} for i in range(180)]
    assert not any(c["flag"] for c in spc.location_cluster(rows)["cells"])
