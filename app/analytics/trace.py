"""Lot genealogy tracing: finished batch -> material lots -> other batches sharing them.
Suspect ranking by Fisher exact test (defectives in batches using lot X vs not using X)."""
from collections import defaultdict

from scipy.stats import fisher_exact

from .. import db
from . import spc


def _batch_stats(rows):
    st = defaultdict(lambda: [0, 0])
    for r in rows:
        st[r["batch_id"]][0] += 1
        st[r["batch_id"]][1] += int(spc.is_defective(r))
    return st


def trace(batch_id: str, rows=None) -> dict | None:
    if rows is not None:
        st = _batch_stats(rows)
    else:
        st = defaultdict(lambda: [0, 0])
        for b, n, d in spc.batch_groups_sql():
            st[b] = [n, d]
    with db.conn() as c:
        gen = [dict(r) for r in c.execute("SELECT * FROM lot_genealogy")]
        lots = {r["lot_id"]: dict(r) for r in c.execute("SELECT * FROM material_lots")}
    mine = [g for g in gen if g["batch_id"] == batch_id]
    if not mine and batch_id not in st:
        return None
    uses = defaultdict(set)  # lot -> batches
    for g in gen:
        uses[g["material_lot"]].add(g["batch_id"])
    all_batches = {g["batch_id"] for g in gen} & set(st)
    n, d = st.get(batch_id, [0, 0])
    materials = []
    for lot in sorted({g["material_lot"] for g in mine}):
        w = [b for b in uses[lot] if b in st]
        wo = [b for b in all_batches if b not in uses[lot]]
        wn, wd = sum(st[b][0] for b in w), sum(st[b][1] for b in w)
        on, od = sum(st[b][0] for b in wo), sum(st[b][1] for b in wo)
        p = fisher_exact([[wd, wn - wd], [od, on - od]], alternative="greater")[1] if wn and on else 1.0
        info = lots.get(lot, {})
        materials.append({
            "lot_id": lot, "type": info.get("type"), "supplier": info.get("supplier"), "received": info.get("received"),
            "quarantined": bool(info.get("quarantined")),
            "batches": [{"batch_id": b, "n": st[b][0], "fail_rate": round(st[b][1] / st[b][0], 4)} for b in sorted(w)],
            "with": {"n": wn, "fail": wd, "rate": round(wd / wn, 4) if wn else None},
            "without": {"n": on, "fail": od, "rate": round(od / on, 4) if on else None},
            "p_value": float(f"{p:.3g}")})
    materials.sort(key=lambda m: m["p_value"])
    for i, m in enumerate(materials, 1):
        m["rank"] = i
    def dim(key):
        vals = sorted({g[key] for g in mine if g.get(key)})
        return vals
    suspect = materials[0] if materials and materials[0]["p_value"] < 0.05 else None
    return {"batch_id": batch_id, "n": n, "fail_rate": round(d / n, 4) if n else None, "materials": materials,
            "machines": dim("machine"), "stations": dim("station"), "shifts": dim("shift"),
            "suspect": {"lot_id": suspect["lot_id"], "type": suspect["type"], "p_value": suspect["p_value"]} if suspect else None}
