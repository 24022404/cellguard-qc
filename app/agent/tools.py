"""Deterministic tools the tool-calling agent may use. Every number comes from these functions (SQL / SPC / FFT /
Fisher trace / CP-SAT solver / SOP+FMEA lookup). All are READ-ONLY: none writes an inspection, a decision or a plan.
Results are compacted to short JSON text; images are never returned."""
import json, re
from collections import Counter

from .. import config, db, kb
from ..analytics import alerts as alerts_mod, spc, trace as trace_mod, vibration

MAXLEN = 3500


def _batch_stats(batch_id: str | None = None):
    groups = {g[0]: g for g in spc.batch_groups_sql()}
    if not batch_id:
        return {"batches": [{"batch_id": b, "total": g[1], "defective": g[2], "defect_rate": round(g[2] / g[1], 4) if g[1] else None}
                            for b, g in list(groups.items())[-12:]]}
    b = batch_id.strip().upper()
    if b not in groups:
        return {"error": f"không có dữ liệu cho lô {b}", "known_batches": list(groups)[-12:]}
    rs = spc.query_rows("batch_id=?", (b,), limit=5000)
    return {"batch_id": b, "total": len(rs), "PASS": sum(r["final_decision"] == "PASS" for r in rs),
            "FAIL": sum(r["final_decision"] == "FAIL" for r in rs), "pending_review": sum(r["status"] == "PENDING_REVIEW" for r in rs),
            "defect_rate": round(groups[b][2] / groups[b][1], 4),
            "defects_by_class": {config.CLASS_VI.get(k, k): v for k, v in Counter(d["cls"] for r in rs for d in r["detections"]).items()}}


def _defect_trend():
    rows = spc.query_rows("substr(created_at,1,10)=?", (db.now_iso()[:10],), limit=1500) or spc.query_rows(limit=100)
    shift = rows[-1]["shift"] if rows else None
    cur = [r for r in rows if r["shift"] == shift]
    return {"current_shift": shift, "n": len(cur),
            "defects": {config.CLASS_VI.get(k, k): v for k, v in Counter(d["cls"] for r in cur for d in r["detections"]).most_common()},
            "shift_trend": [{k: s.get(k) for k in ("label", "n", "defective", "rate", "alert") if k in s} for s in spc.shift_cluster()[-6:]]}


def _alerts():
    return {"alerts": [{k: a.get(k) for k in ("id", "kind", "severity", "target", "message")} for a in alerts_mod.compute()][:12]}


def _vibration(machine: str | None = None):
    ms = vibration.machines_status(with_spectrum=False)
    if machine:
        ms = [m for m in ms if m["machine"].lower() == machine.lower()] or ms
    return {"machines": [{k: m.get(k) for k in ("machine", "station", "status", "rms_latest", "ucl_rms", "reasons", "peaks")} for m in ms]}


def _trace(batch_id: str):
    tr = trace_mod.trace(batch_id.strip().upper())
    if not tr:
        return {"error": f"không truy vết được lô {batch_id}"}
    return {"batch_id": batch_id.upper(), "suspect": tr.get("suspect"),
            "materials": [{k: x.get(k) for k in ("lot_id", "type", "supplier", "p_value", "rank")} for x in tr["materials"][:5]],
            "note": "p_value từ kiểm định Fisher; chỉ là giả thuyết, cần QC xác nhận"}


def _plan_status():
    from ..planning import service as planning
    pl = planning.list_plans()[:1]
    d = planning.load_data()
    bc = d["bom_check"]
    return {"latest_plan": ({k: pl[0].get(k) for k in ("id", "status", "solver_status", "kpi", "trigger")} if pl else None),
            "bom_shortage": ([{"type": r["type"], "shortage": r["shortage"]} for r in bc["rows"] if r["shortage"] > 0] if bc else None),
            "lines": [l["line"] for l in d["lines"]], "orders": [o["order"] for o in d["orders"]],
            "lots": [l["lot_id"] for l in d["inventory"]]}


def _schedule_whatif(line_downtime=None, quarantine_lots=None):
    """Dry-run of the CP-SAT solver: NOT persisted, no plan is created."""
    from ..planning import scheduler, service as planning
    data = planning.load_data()
    raw = {"line_downtime": line_downtime or [], "priority_orders": [], "quarantine_lots": quarantine_lots or []}
    new_c, errs = planning.validate(raw, data)
    base = planning.latest_approved_constraints()
    before, after = scheduler.solve(data, base), scheduler.solve(data, planning.merge(base, new_c))
    return {"constraints": new_c, "validation_errors": errs, "solver_status": after["solver_status"],
            "kpi_before": before.get("kpi"), "kpi_after": after.get("kpi"),
            "note": "Mô phỏng, chưa lưu. Muốn áp dụng phải lập phương án ở trang Lập lịch để Trưởng QC duyệt."}


def _sop(query: str):
    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 2]
    h = kb.search(words)
    return {"sop": [{"id": s["id"], "title": s["title"], "text": s["text"][:500]} for s in h["sop"][:3]], "fmea": h["fmea"][:3]}


def _inspection(inspection_id: int):
    r = next(iter(spc.query_rows("id=?", (int(inspection_id),), limit=1)), None)
    if not r:
        return {"error": f"không có ảnh #{inspection_id}"}
    return {"id": r["id"], "batch_id": r["batch_id"], "station": r.get("station"), "auto_decision": r["auto_decision"],
            "final_decision": r["final_decision"], "status": r["status"], "reason": r["decision_reason"],
            "detections": [{"cls": d["cls"], "conf": d.get("conf"), "severity": d.get("severity")} for d in r["detections"]][:8]}


def _review_queue():
    q = spc.query_rows("status='PENDING_REVIEW'", limit=500)
    return {"count": len(q), "items": [{"id": r["id"], "batch_id": r["batch_id"], "reason": r["decision_reason"]} for r in q[:5]]}


def _fn(name, desc, props=None, req=None):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props or {}, "required": req or []}}}


S = {"type": "string"}
REGISTRY = {
    "batch_stats": (_fn("batch_stats", "Thống kê một lô (PASS/FAIL/chờ duyệt, tỉ lệ lỗi, lỗi theo loại). Bỏ batch_id để liệt kê các lô gần nhất.",
                        {"batch_id": S}), _batch_stats, False),
    "defect_trend": (_fn("defect_trend", "Xu hướng lỗi ca hiện tại và các ca gần đây, có cờ cụm lỗi bất thường."), _defect_trend, False),
    "spc_alerts": (_fn("spc_alerts", "Cảnh báo hiện có: SPC theo lô, rung động máy, cụm lỗi vị trí, sự cố."), _alerts, False),
    "vibration_status": (_fn("vibration_status", "Trạng thái rung động/FFT của máy (RMS, đỉnh tần số, vượt giới hạn).", {"machine": S}), _vibration, False),
    "trace_batch": (_fn("trace_batch", "Truy vết phả hệ lô: lô vật tư/máy/ca nghi vấn bằng kiểm định thống kê.", {"batch_id": S}, ["batch_id"]), _trace, False),
    "plan_status": (_fn("plan_status", "Phương án lập lịch gần nhất, thiếu hụt vật tư theo BOM, danh sách chuyền/đơn/lô vật tư."), _plan_status, False),
    "schedule_whatif": (_fn("schedule_whatif", "Chạy thử bộ giải CP-SAT với ràng buộc giả định (không lưu). line_downtime: [{line,start_h,end_h}], quarantine_lots: [lot_id].",
                            {"line_downtime": {"type": "array", "items": {"type": "object"}}, "quarantine_lots": {"type": "array", "items": S}}), _schedule_whatif, True),
    "search_sop": (_fn("search_sop", "Tra cứu SOP và FMEA theo từ khóa.", {"query": S}, ["query"]), _sop, False),
    "get_inspection": (_fn("get_inspection", "Xem kết quả một ảnh đã kiểm (không trả ảnh gốc).", {"inspection_id": {"type": "integer"}}, ["inspection_id"]), _inspection, False),
    "review_queue": (_fn("review_queue", "Hàng chờ HITL (chờ Trưởng QC duyệt).", None), _review_queue, True),
}


def specs(role: str) -> list[dict]:
    return [spec for spec, _, lead_only in REGISTRY.values() if role == "lead" or not lead_only]


def run(name: str, args: dict, role: str) -> str:
    """Execute a tool, never raises. Returns compact JSON text (what the LLM sees)."""
    ent = REGISTRY.get(name)
    if not ent or (ent[2] and role != "lead"):
        return json.dumps({"error": f"công cụ {name} không có hoặc không được phép"}, ensure_ascii=False)
    try:
        out = ent[1](**(args or {}))
    except TypeError as e:
        out = {"error": f"tham số không hợp lệ: {e}"}
    except Exception as e:
        out = {"error": f"công cụ lỗi: {type(e).__name__}"}
    t = json.dumps(out, ensure_ascii=False, default=str)
    return t if len(t) <= MAXLEN else t[:MAXLEN] + "…(đã cắt)"
