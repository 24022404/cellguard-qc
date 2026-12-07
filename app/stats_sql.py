"""Aggregated statistics in SQL (GROUP BY), keyset pagination. Designed for 50k+ rows on a CPU laptop:
nothing here loads detection JSON into Python except json_each/json_array_length inside SQLite."""
import json, time

from . import db

DEF = ("(CASE WHEN i.final_decision IS NOT NULL AND i.final_decision<>'' THEN i.final_decision='FAIL' "
       "ELSE i.auto_decision<>'PASS' END)")
DIMS = {  # by -> (SQL key expression, extra FROM/JOIN)
    "batch": ("i.batch_id", ""), "station": ("i.station", ""), "shift": ("i.shift", ""),
    "machine": ("i.machine", ""), "order": ("i.order_id", ""), "day": ("substr(i.created_at,1,10)", ""),
    "material_lot": ("g.material_lot", " JOIN lot_genealogy g ON g.batch_id=i.batch_id"),
}
FILTER_KEYS = ("station", "shift", "machine", "batch_id", "order_id", "sim", "date_from", "date_to",
               "status", "decision", "cls", "defective")


def where(f: dict, extra: str = "", args=None) -> tuple[str, list]:
    w, a = ["1=1"], list(args or [])
    for k, col in (("station", "i.station"), ("shift", "i.shift"), ("machine", "i.machine"),
                   ("batch_id", "i.batch_id"), ("order_id", "i.order_id"), ("status", "i.status"),
                   ("decision", "i.auto_decision")):
        if f.get(k):
            w.append(f"{col}=?"); a.append(f[k])
    sim = f.get("sim")
    if sim == "big":
        w.append("i.sim_set='big'")
    elif sim == "demo":
        w.append("i.is_demo=1 AND i.sim_set IS NULL")
    elif sim == "real":
        w.append("COALESCE(i.is_demo,0)=0")
    if f.get("date_from"):
        w.append("i.created_at>=?"); a.append(f["date_from"])
    if f.get("date_to"):
        w.append("i.created_at<?"); a.append(f["date_to"] + "~")
    if f.get("cls"):
        w.append("EXISTS(SELECT 1 FROM json_each(i.detections) j WHERE json_extract(j.value,'$.cls')=?)"); a.append(f["cls"])
    if f.get("defective") in ("1", "0", 1, 0, True, False):
        w.append(f"{DEF}={1 if str(f['defective']) in ('1', 'True') else 0}")
    if extra:
        w.append(extra)
    return " AND ".join(w), a


def _rate(d, n):
    return round(d / n, 4) if n else None


def dimension(by: str, f: dict, sort="n", order="desc", min_n=1, limit=50, offset=0) -> dict:
    t0 = time.perf_counter()
    w, a = where(f)
    limit, offset = max(1, min(int(limit), 500)), max(0, int(offset))
    direction = "ASC" if order == "asc" else "DESC"
    with db.conn() as c:
        if by == "class":
            q = (f"SELECT json_extract(j.value,'$.cls') k, COUNT(*) n FROM inspections i, json_each(i.detections) j "
                 f"WHERE {w} GROUP BY k ORDER BY n DESC")
            rows = [{"key": r[0], "n": r[1]} for r in c.execute(q, a)]
            return {"by": by, "total_groups": len(rows), "offset": 0, "limit": len(rows), "rows": rows[offset:offset + limit],
                    "took_ms": round((time.perf_counter() - t0) * 1000, 1)}
        key, join = DIMS[by]
        sort_sql = {"rate": "1.0*SUM(%s)/COUNT(*)" % DEF, "key": "k", "n": "COUNT(*)"}.get(sort, "COUNT(*)")
        base = f"FROM inspections i{join} WHERE {w} AND {key} IS NOT NULL GROUP BY {key} HAVING COUNT(*)>=?"
        total = c.execute(f"SELECT COUNT(*) FROM (SELECT 1 {base})", a + [int(min_n)]).fetchone()[0]
        q = (f"SELECT {key} k, COUNT(*) n, SUM({DEF}) d, SUM(json_array_length(i.detections)) nd, "
             f"SUM(i.final_decision='FAIL') ff {base} ORDER BY {sort_sql} {direction}, k LIMIT ? OFFSET ?")
        rows = [{"key": r[0], "n": r[1], "defective": r[2] or 0, "rate": _rate(r[2] or 0, r[1]),
                 "n_defects": r[3] or 0, "fail_final": r[4] or 0} for r in c.execute(q, a + [int(min_n), limit, offset])]
    return {"by": by, "total_groups": total, "offset": offset, "limit": limit, "rows": rows,
            "took_ms": round((time.perf_counter() - t0) * 1000, 1)}


def overview(f: dict) -> dict:
    t0 = time.perf_counter()
    w, a = where(f)
    with db.conn() as c:
        r = c.execute(f"SELECT COUNT(*), SUM({DEF}), SUM(i.final_decision='FAIL'), SUM(i.final_decision='PASS'), "
                      f"SUM(i.final_decision IS NULL), SUM(i.auto_decision='NEEDS_REVIEW'), "
                      f"SUM(json_array_length(i.detections)), MIN(i.created_at), MAX(i.created_at), "
                      f"SUM(i.sim_set IS NOT NULL OR i.is_demo=1) FROM inspections i WHERE {w}", a).fetchone()
        total = r[0] or 0
        auto = {x[0]: x[1] for x in c.execute(f"SELECT i.auto_decision, COUNT(*) FROM inspections i WHERE {w} GROUP BY 1", a)}
        fin = {x[0]: x[1] for x in c.execute(
            f"SELECT i.final_decision, COUNT(*) FROM inspections i WHERE {w} AND i.final_decision IS NOT NULL GROUP BY 1", a)}
        by_class = {x[0]: x[1] for x in c.execute(
            f"SELECT json_extract(j.value,'$.cls'), COUNT(*) FROM inspections i, json_each(i.detections) j WHERE {w} GROUP BY 1 ORDER BY 2 DESC", a)}
        sev = {"minor": 0, "major": 0, "critical": 0}
        for x in c.execute(f"SELECT json_extract(j.value,'$.severity'), COUNT(*) FROM inspections i, json_each(i.detections) j WHERE {w} GROUP BY 1", a):
            sev[x[0]] = x[1]
    out = {"total": total, "defective": r[1] or 0, "defect_rate": _rate(r[1] or 0, total), "fail_final": r[2] or 0,
           "pass_final": r[3] or 0, "pending": r[4] or 0, "needs_review_auto": r[5] or 0,
           "review_rate": _rate(r[5] or 0, total), "n_defects": r[6] or 0, "from": r[7], "to": r[8], "simulated": r[9] or 0,
           "by_decision": {"auto": auto, "final": fin}, "by_class": by_class, "by_severity": sev}
    out["by_station"] = dimension("station", f, sort="key", order="asc")["rows"]
    out["by_shift"] = dimension("shift", f, sort="key", order="asc")["rows"]
    out["took_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out


def timeseries(f: dict, bucket="auto", max_points=240) -> dict:
    t0 = time.perf_counter()
    w, a = where(f)
    max_points = max(24, min(int(max_points), 2000))
    with db.conn() as c:
        lo, hi = c.execute(f"SELECT MIN(i.created_at), MAX(i.created_at) FROM inspections i WHERE {w}", a).fetchone()
        if not lo:
            return {"bucket": bucket if bucket != "auto" else "hour", "points": [], "took_ms": 0.0}
        from datetime import datetime
        hours = max(1.0, (datetime.fromisoformat(hi) - datetime.fromisoformat(lo)).total_seconds() / 3600)
        if bucket == "auto":
            bucket = "hour" if hours <= max_points else ("shift" if hours / 8 <= max_points else "day")
        key = {"hour": "substr(i.created_at,1,13)||':00'", "day": "substr(i.created_at,1,10)",
               "shift": "substr(i.created_at,1,10)||' '||i.shift"}[bucket]
        q = (f"SELECT {key} k, MIN(i.created_at), COUNT(*), SUM({DEF}), SUM(json_array_length(i.detections)) "
             f"FROM inspections i WHERE {w} GROUP BY k ORDER BY MIN(i.created_at)")
        pts = [{"t": r[1][:13] + ":00" if bucket == "hour" else r[1][:10], "label": r[0], "n": r[2],
                "defective": r[3] or 0, "rate": _rate(r[3] or 0, r[2]), "n_defects": r[4] or 0} for r in c.execute(q, a)]
    return {"bucket": bucket, "points": pts, "took_ms": round((time.perf_counter() - t0) * 1000, 1)}


HEAVY = ("agent_trace", "explanation", "explanation_llm", "llm_analysis", "llm_source", "explanation_llm_source")


def page(f: dict, cursor=None, limit=50, count=False) -> dict:
    w, a = where(f)
    limit = max(1, min(int(limit), 200))
    if cursor:
        w += " AND i.id<?"; a = a + [int(cursor)]
    with db.conn() as c:
        rows = c.execute(f"SELECT i.* FROM inspections i WHERE {w} ORDER BY i.id DESC LIMIT ?", a + [limit + 1]).fetchall()
        total = None
        if count:
            w2, a2 = where(f)
            total = c.execute(f"SELECT COUNT(*) FROM inspections i WHERE {w2}", a2).fetchone()[0]
    more = len(rows) > limit
    items = []
    for r in rows[:limit]:
        d = db.row_to_dict(r)
        for k in HEAVY:
            d.pop(k, None)
        d["defective"] = (d["final_decision"] == "FAIL") if d.get("final_decision") else d["auto_decision"] != "PASS"
        items.append(d)
    out = {"items": items, "next_cursor": items[-1]["id"] if more and items else None}
    if total is not None:
        out["total"] = total
    return out


def sim_status() -> dict:
    with db.conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key='sim_big_meta'").fetchone()
        meta = json.loads(r[0]) if r else {}
        n, lo, hi, nb, no, nm = c.execute(
            "SELECT COUNT(*), MIN(created_at), MAX(created_at), COUNT(DISTINCT batch_id), COUNT(DISTINCT order_id), "
            "COUNT(DISTINCT machine) FROM inspections WHERE sim_set='big'").fetchone()
        real = c.execute("SELECT COUNT(*) FROM inspections WHERE COALESCE(is_demo,0)=0").fetchone()[0]
    return {"big_loaded": n > 0, "n": n, "seed": meta.get("seed"), "generated_at": meta.get("generated_at"),
            "from": lo, "to": hi, "batches": nb, "orders": no, "machines": nm, "real_rows": real,
            "label": "MÔ PHỎNG: dữ liệu lớn sinh bằng scripts/seed_big.py (không phải kết quả model thật, không phải dữ liệu nhà máy)"}
