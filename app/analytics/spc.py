"""Statistical process control, computed by code only (no LLM).

Nonconforming item = final_decision FAIL, or (not yet reviewed and auto decision != PASS).
"""
import math
from collections import Counter, defaultdict

from scipy.stats import binomtest

from .. import db


def is_defective(r: dict) -> bool:
    if r.get("final_decision"):
        return r["final_decision"] == "FAIL"
    return r.get("auto_decision") != "PASS"


# SQL expression for "nonconforming item" (same rule as is_defective)
DEF_SQL = ("(CASE WHEN final_decision IS NOT NULL AND final_decision<>'' THEN final_decision='FAIL' "
           "ELSE auto_decision<>'PASS' END)")


def query_rows(where: str = "1=1", args=(), limit: int = 1000, newest_first: bool = False) -> list[dict]:
    """Load only the rows needed (never the whole table)."""
    order = "DESC" if newest_first else "ASC"
    inner = f"SELECT * FROM inspections WHERE {where} ORDER BY id DESC LIMIT {int(limit)}"
    q = f"SELECT * FROM ({inner}) ORDER BY id {order}"
    with db.conn() as c:
        return [db.row_to_dict(r) for r in c.execute(q, tuple(args))]


def batch_groups_sql() -> list[tuple[str, int, int]]:
    with db.conn() as c:
        return [(r[0], r[1], r[2] or 0) for r in c.execute(
            f"SELECT batch_id, COUNT(*), SUM({DEF_SQL}) FROM inspections GROUP BY batch_id ORDER BY MIN(created_at), MIN(id)")]


def shift_groups_sql() -> list[tuple[str, int, int]]:
    with db.conn() as c:
        return [(f"{r[0]} {r[1]}", r[2], r[3] or 0) for r in c.execute(
            "SELECT substr(created_at,1,10) d, shift, COUNT(*), SUM(json_array_length(detections)) "
            "FROM inspections GROUP BY d, shift ORDER BY d, shift")]


def _cluster_from_groups(groups):
    out = []
    for i, (label, n, c) in enumerate(groups):
        prev = [cc / max(1, nn) for _, nn, cc in groups[:i]]
        cur = c / max(1, n)
        alert, m, sd = False, None, None
        if len(prev) >= 3:
            m = sum(prev) / len(prev)
            sd = math.sqrt(sum((p - m) ** 2 for p in prev) / len(prev))
            alert = cur > m + 2 * sd and cur > m
        out.append({"label": label, "n": n, "defects": c, "density": round(cur, 4),
                    "mean_prev": None if m is None else round(m, 4),
                    "limit": None if m is None else round(m + 2 * sd, 4), "alert": alert})
    return out


def load_rows(limit: int | None = None) -> list[dict]:
    q = "SELECT * FROM inspections ORDER BY id" if not limit else \
        f"SELECT * FROM (SELECT * FROM inspections ORDER BY id DESC LIMIT {int(limit)}) ORDER BY id"
    with db.conn() as c:
        return [db.row_to_dict(r) for r in c.execute(q)]


def p_chart(groups: list[tuple[str, int, int]]) -> dict:
    """groups: [(label, n, defectives)] in time order. Limits p̄ ± 3·sqrt(p̄(1−p̄)/n_i), LCL clipped at 0."""
    N = sum(n for _, n, _ in groups)
    D = sum(d for _, _, d in groups)
    pbar = D / N if N else 0.0
    pts = []
    for label, n, d in groups:
        p = d / n if n else 0.0
        s = math.sqrt(pbar * (1 - pbar) / n) if n else 0.0
        pts.append({"batch_id": label, "n": n, "d": d, "p": round(p, 4), "sigma": s,
                    "ucl": round(min(1.0, pbar + 3 * s), 4), "lcl": round(max(0.0, pbar - 3 * s), 4)})
    for p in pts:
        p["out"] = p["p"] > p["ucl"] or p["p"] < p["lcl"]
    return {"pbar": round(pbar, 4), "points": pts,
            "violations": western_electric([p["p"] for p in pts], pbar, [p["sigma"] for p in pts],
                                           [p["batch_id"] for p in pts])}


def u_chart(groups: list[tuple[str, int, int]]) -> dict:
    """groups: [(label, n_items, n_defects)]. ū ± 3·sqrt(ū/n_i)."""
    N = sum(n for _, n, _ in groups)
    C = sum(c for _, _, c in groups)
    ubar = C / N if N else 0.0
    pts = []
    for label, n, c in groups:
        u = c / n if n else 0.0
        s = math.sqrt(ubar / n) if n else 0.0
        pts.append({"label": label, "n": n, "c": c, "u": round(u, 4), "sigma": s,
                    "ucl": round(ubar + 3 * s, 4), "lcl": round(max(0.0, ubar - 3 * s), 4)})
    for p in pts:
        p["out"] = p["u"] > p["ucl"] or p["u"] < p["lcl"]
    return {"ubar": round(ubar, 4), "points": pts,
            "violations": western_electric([p["u"] for p in pts], ubar, [p["sigma"] for p in pts],
                                           [p["label"] for p in pts])}


def western_electric(values, center, sigmas, labels=None) -> list[dict]:
    """Rule 1: 1 point beyond 3σ. Rule 2: 2 of 3 consecutive beyond 2σ on the same side.
    Rule 4: 8 consecutive points on the same side of the centre line."""
    labels = labels or list(range(len(values)))
    out = []
    z = [((v - center) / s) if s else 0.0 for v, s in zip(values, sigmas)]
    for i, zi in enumerate(z):
        if abs(zi) > 3:
            out.append({"rule": "WE1: 1 điểm ngoài 3σ", "index": i, "label": labels[i]})
        if i >= 2:
            w = z[i - 2:i + 1]
            for sign in (1, -1):
                if sum(1 for x in w if x * sign > 2) >= 2 and z[i] * sign > 2:
                    out.append({"rule": "WE2: 2/3 điểm liên tiếp ngoài 2σ cùng phía", "index": i, "label": labels[i]})
        if i >= 7:
            w = [values[j] - center for j in range(i - 7, i + 1)]
            if all(x > 0 for x in w) or all(x < 0 for x in w):
                out.append({"rule": "WE4: 8 điểm liên tiếp cùng phía đường tâm", "index": i, "label": labels[i]})
    return out


def batch_groups(rows) -> list[tuple[str, int, int]]:
    by = defaultdict(list)
    for r in rows:
        by[r["batch_id"]].append(r)
    order = sorted(by, key=lambda b: by[b][0]["created_at"])
    return [(b, len(by[b]), sum(is_defective(r) for r in by[b])) for b in order]


def shift_groups(rows) -> list[tuple[str, int, int]]:
    by = defaultdict(list)
    for r in rows:
        by[(r["created_at"][:10], r["shift"])].append(r)
    return [(f"{d} {s}", len(rs), sum(len(r["detections"]) for r in rs)) for (d, s), rs in sorted(by.items())]


def shift_cluster(rows=None) -> list[dict]:
    """Defect density of each day/shift vs mean + 2σ of all previous buckets (needs ≥ 3 previous)."""
    return _cluster_from_groups(shift_groups(rows) if rows is not None else shift_groups_sql())


def location_cluster(rows=None, last_n: int = 200, alpha: float = 0.01, min_count: int = 5) -> dict:
    """Count defects per 3×3 grid cell over the last N items; one-sided binomial test vs uniform 1/9."""
    rows = rows[-last_n:] if rows is not None else query_rows(limit=last_n)
    cells = Counter()
    for r in rows:
        for d in r["detections"]:
            if d.get("grid_cell") is not None:
                cells[int(d["grid_cell"])] += 1
    total = sum(cells.values())
    out = []
    for k in range(9):
        cnt = cells.get(k, 0)
        p = binomtest(cnt, total, 1 / 9, alternative="greater").pvalue if total else 1.0
        out.append({"cell": k, "count": cnt, "p_value": float(f"{p:.3g}"), "flag": bool(p < alpha and cnt >= min_count)})
    return {"cells": out, "n_items": len(rows), "n_defects": total}


def summary(rows=None, last_batches: int | None = None) -> dict:
    """rows=None -> SQL aggregates (scales to 50k+ rows); rows given -> in-memory (tests / small data)."""
    if rows is None:
        bg, sg = batch_groups_sql(), shift_groups_sql()
    else:
        bg, sg = batch_groups(rows), shift_groups(rows)
    pc = p_chart(bg)
    pc["total_batches"] = len(pc["points"])
    if last_batches:
        pc["points"] = pc["points"][-last_batches:]
    return {"p_chart": pc, "u_chart": u_chart(sg), "location": location_cluster(rows),
            "shift_cluster": _cluster_from_groups(sg)}
