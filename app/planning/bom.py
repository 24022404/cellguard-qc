"""Deterministic BOM / inventory arithmetic (no LLM).

need[type]      = qty_per_cell[type] × Σ order qty
available[type] = Σ over lots of that type (qty − reserved), excluding quarantined lots
shortage[type]  = max(0, need − available)
"""


def requirements(orders: list[dict], bom: dict) -> dict:
    total = sum(o["qty"] for o in orders)
    return {t: round(per * total, 4) for t, per in bom.items()}


def available(lots: list[dict], extra_quarantine: set | None = None) -> dict:
    q = extra_quarantine or set()
    out = {}
    for l in lots:
        if l.get("quarantined") or l["lot_id"] in q:
            continue
        out[l["type"]] = out.get(l["type"], 0.0) + max(0.0, l["qty"] - l.get("reserved", 0.0))
    return {t: round(v, 4) for t, v in out.items()}


def check(orders: list[dict], bom: dict, lots: list[dict], extra_quarantine: set | None = None) -> dict:
    need = requirements(orders, bom)
    av = available(lots, extra_quarantine)
    rows = []
    for t in bom:
        a = av.get(t, 0.0)
        rows.append({"type": t, "per_cell": bom[t], "need": need[t], "available": a,
                     "shortage": round(max(0.0, need[t] - a), 4),
                     "max_cells": int(a // bom[t]) if bom[t] else None})
    return {"rows": rows, "ok": all(r["shortage"] == 0 for r in rows),
            "max_cells": min((r["max_cells"] for r in rows if r["max_cells"] is not None), default=None)}
