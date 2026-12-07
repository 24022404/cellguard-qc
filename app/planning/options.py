"""Trade-off options for a plan: the solver is re-run under different levers; code ranks them by explicit rules.
No LLM decides any number here (Gemini may only explain these results)."""
from .. import db
from . import scheduler, service

OVERALL_SQL = ("SELECT COUNT(*), SUM(CASE WHEN final_decision IS NOT NULL AND final_decision<>'' THEN final_decision='FAIL' "
               "ELSE auto_decision<>'PASS' END) FROM inspections")


def lot_quality(lots: list[str]) -> dict:
    """Defect rate of finished batches that used these material lots vs overall (SQL, deterministic)."""
    out = {}
    with db.conn() as c:
        n0, d0 = c.execute(OVERALL_SQL).fetchone()
        overall = (d0 or 0) / n0 if n0 else 0.0
        for lot in lots:
            r = c.execute(
                "SELECT COUNT(*), SUM(CASE WHEN i.final_decision IS NOT NULL AND i.final_decision<>'' THEN i.final_decision='FAIL' "
                "ELSE i.auto_decision<>'PASS' END) FROM inspections i WHERE i.batch_id IN "
                "(SELECT batch_id FROM lot_genealogy WHERE material_lot=?)", (lot,)).fetchone()
            n, d = r[0], r[1] or 0
            out[lot] = {"n": n, "rate": round(d / n, 4) if n else None, "overall": round(overall, 4)}
    return out


def _mk(oid, name, desc, res, data, deferred_extra=None, quality=None, feasible=True, pros=None, cons=None):
    short = [{"type": r["type"], "shortage": r["shortage"]} for r in (res.get("bom_check") or {}).get("rows", []) if r["shortage"] > 0]
    return {"id": oid, "name_vi": name, "description": desc, "kpi": res.get("kpi", {}), "deferred": res.get("deferred", []),
            "material_shortage": short, "quality_risk": quality or {"level": "none", "detail": "Không dùng lô nghi ngờ"},
            "feasible": feasible, "pros": pros or [], "cons": cons or [], "is_recommended": False}


def build(plan_id: int) -> dict | None:
    p = service.get_plan(plan_id)
    if not p:
        return None
    data, c = service.load_data(), p.get("constraints") or {}
    opts = []
    strict = scheduler.solve(data, c)
    if strict["solver_status"] in ("OPTIMAL", "FEASIBLE"):
        k = strict["kpi"]
        opts.append(_mk("A", "Lịch tối ưu đúng yêu cầu", "Giữ mọi ràng buộc (dừng chuyền, cách ly lô, đủ vật tư); solver tối thiểu độ trễ có trọng số.",
                        strict, data, pros=["Không dùng vật tư bị cách ly", "Không hoãn đơn nào"],
                        cons=[f"Trễ có trọng số {k['weighted_tardiness']}", f"Đơn trễ: {', '.join(k['late_orders']) or 'không'}"]))
    else:
        opts.append(_mk("A", "Lịch đúng yêu cầu (không khả thi)", "Với mọi ràng buộc, solver không tìm được lịch xếp đủ mọi đơn.",
                        {"kpi": {}, "bom_check": None}, data, feasible=False,
                        cons=scheduler.diagnose(data, c)))
    d = scheduler.solve(data, c, allow_defer=True)
    if d["solver_status"] in ("OPTIMAL", "FEASIBLE") and d["deferred"]:
        opts.append(_mk("B", "Hoãn bớt đơn thiếu vật tư", "Cho phép hoãn đơn để phần còn lại chạy đúng hạn trong giới hạn vật tư.", d, data,
                        pros=["Khả thi với vật tư hiện có"], cons=[f"Hoãn {len(d['deferred'])} đơn: {', '.join(d['deferred'])}"]))
    free = scheduler.solve(data, c, use_material=False)
    if free["solver_status"] in ("OPTIMAL", "FEASIBLE") and any(r["shortage"] > 0 for r in (free.get("bom_check") or {}).get("rows", [])):
        o = _mk("C", "Mua gấp vật tư để chạy đủ đơn", "Giả định bổ sung vật tư kịp thời; lịch chạy đủ đơn nhưng cần mua thêm.", free, data,
                pros=["Không hoãn đơn"], cons=["Cần mua gấp: " + ", ".join(f"{s['type']} {s['shortage']:g}" for s in
                                                                     [{"type": r["type"], "shortage": r["shortage"]} for r in free["bom_check"]["rows"] if r["shortage"] > 0]),
                                                 "Phụ thuộc tiến độ nhà cung cấp"])
        opts.append(o)
    q = c.get("quarantine_lots") or []
    if q:
        c2 = dict(c, quarantine_lots=[])
        r2 = scheduler.solve(data, c2)
        if r2["solver_status"] in ("OPTIMAL", "FEASIBLE"):
            lq = lot_quality(q)
            worst = max((v["rate"] or 0 for v in lq.values()), default=0)
            ov = next(iter(lq.values()))["overall"] if lq else 0
            level = "high" if worst > max(0.15, 2 * ov) else "low"
            detail = "; ".join(f"lô {k}: lỗi {v['rate']:.1%} ({v['n']} sp) so với TB {v['overall']:.1%}" if v["rate"] is not None
                               else f"lô {k}: chưa có dữ liệu thành phẩm" for k, v in lq.items())
            opts.append(_mk("D", "Không cách ly lô nghi ngờ", "Dùng lại lô đang bị đề xuất cách ly để lấy thêm vật tư.", r2, data,
                            quality={"level": level, "detail": detail}, pros=["Có thêm vật tư, ít hoãn/trễ hơn"],
                            cons=["Rủi ro chất lượng: " + detail]))
    # deterministic ranking: feasible, no high quality risk, no shortage, then fewest deferred, then lowest weighted tardiness
    def score(o):
        k = o["kpi"] or {}
        return (not o["feasible"], o["quality_risk"]["level"] == "high", bool(o["material_shortage"]), len(o["deferred"]),
                k.get("weighted_tardiness", 1e9))
    best = min(opts, key=score)
    best["is_recommended"] = True
    reason = (f"Phương án {best['id']} được chọn theo thứ tự ưu tiên cố định: khả thi, không rủi ro chất lượng cao, không thiếu vật tư, "
              f"ít đơn bị hoãn nhất ({len(best['deferred'])}), trễ có trọng số thấp nhất ({(best['kpi'] or {}).get('weighted_tardiness', '–')}).")
    return {"plan_id": plan_id, "options": opts, "recommended": best["id"], "recommendation_reason": reason,
            "computed_by": "OR-Tools CP-SAT + luật xếp hạng cố định",
            "note": "Con số do solver/SQL tính; Trợ lý AI chỉ giải thích. Trưởng QC/kế hoạch quyết định."}
