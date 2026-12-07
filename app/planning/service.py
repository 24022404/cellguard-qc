"""Planning agent: NL constraint -> (Gemini JSON | regex rules) -> code validation -> CP-SAT -> before/after
comparison -> PROPOSED plan (lead approves; nothing is applied automatically)."""
import json, re

from .. import db, events, llm
from . import bom as bom_mod, scheduler

HORIZON_H = 72
DAY_START = 6  # plan hour 0 = 06:00 today (start of Ca 1)

CONSTRAINT_SCHEMA = {
    "type": "object",
    "properties": {
        "line_downtime": {"type": "array", "items": {"type": "object", "properties": {
            "line": {"type": "string"}, "start_h": {"type": "number"}, "end_h": {"type": "number"}},
            "required": ["line", "start_h", "end_h"]}},
        "priority_orders": {"type": "array", "items": {"type": "string"}},
        "quarantine_lots": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["line_downtime", "priority_orders", "quarantine_lots"],
}


def load_data() -> dict:
    with db.conn() as c:
        lines = [{"line": r["line"], "capacity_per_h": r["capacity_per_h"], "maintenance": json.loads(r["maintenance"] or "[]")}
                 for r in c.execute("SELECT * FROM prod_lines ORDER BY line")]
        orders = [{"order": r["order_id"], "qty": r["qty"], "due_h": r["due_h"], "priority": r["priority"]}
                  for r in c.execute("SELECT * FROM orders ORDER BY order_id")]
        bom = {r["material_type"]: r["qty_per_cell"] for r in c.execute("SELECT * FROM bom")}
        inv = [{"lot_id": r["lot_id"], "type": r["type"], "qty": r["qty"], "reserved": r["reserved"],
                "quarantined": bool(r["quarantined"]), "supplier": r["supplier"]}
               for r in c.execute("SELECT * FROM material_lots ORDER BY lot_id")]
    return {"lines": lines, "orders": orders, "bom": bom, "inventory": inv, "horizon_h": HORIZON_H,
            "bom_check": bom_mod.check(orders, bom, inv) if orders and bom else None}


def _clock_to_h(x: float) -> float:
    return max(0.0, float(x) - DAY_START)


def parse_rules(text: str, data: dict) -> dict:
    """Regex fallback (no Gemini). Hours like '14h' are clock hours today; plan hour 0 = 06:00."""
    t = text.lower()
    out = {"line_downtime": [], "priority_orders": [], "quarantine_lots": []}
    for m in re.finditer(r"chuy[eề]n\s*(?:l)?(\d+)[^,.;]*?(?:b[aả]o tr[iì]|d[uừ]ng|h[oỏ]ng)[^,.;]*?(?:t[uừ]\s*(\d{1,2})\s*h[^,.;]*?)?(?:đ[eế]n|toi|tới)\s*(\d{1,2})\s*h", t):
        start = _clock_to_h(m.group(2)) if m.group(2) else 0.0
        out["line_downtime"].append({"line": f"L{m.group(1)}", "start_h": start, "end_h": _clock_to_h(m.group(3))})
    for m in re.finditer(r"(?:b[aả]o tr[iì]|d[uừ]ng)\s*chuy[eề]n\s*(?:l)?(\d+)\s*(\d+)\s*(?:h|gi[oờ])", t):
        out["line_downtime"].append({"line": f"L{m.group(1)}", "start_h": 0.0, "end_h": float(m.group(2))})
    ids = {o["order"].lower(): o["order"] for o in data["orders"]}
    if "ưu tiên" in t or "uu tien" in t:
        out["priority_orders"] = [ids[k] for k in re.findall(r"ord-\d+", t) if k in ids]
    lots = {l["lot_id"].lower(): l["lot_id"] for l in data["inventory"]}
    if "cách ly" in t or "cach ly" in t or "quarantine" in t:
        out["quarantine_lots"] = [lots[k] for k in lots if k in t]
    return out


def validate(c: dict, data: dict) -> tuple[dict, list[str]]:
    errs, clean = [], {"line_downtime": [], "priority_orders": [], "quarantine_lots": []}
    lines = {l["line"] for l in data["lines"]}
    orders = {o["order"] for o in data["orders"]}
    lots = {l["lot_id"] for l in data["inventory"]}
    for d in c.get("line_downtime", []) or []:
        try:
            line, a, b = str(d["line"]).upper(), float(d["start_h"]), float(d["end_h"])
        except Exception:
            errs.append(f"line_downtime không hợp lệ: {d}"); continue
        if not line.startswith("L"):
            line = "L" + line
        if line not in lines:
            errs.append(f"Chuyền {line} không tồn tại"); continue
        if not (0 <= a < b <= HORIZON_H):
            errs.append(f"Khung giờ {a}–{b} của {line} không hợp lệ (0 ≤ bắt đầu < kết thúc ≤ {HORIZON_H})"); continue
        clean["line_downtime"].append({"line": line, "start_h": a, "end_h": b})
    for o in c.get("priority_orders", []) or []:
        (clean["priority_orders"].append(o) if o in orders else errs.append(f"Đơn {o} không tồn tại"))
    for l in c.get("quarantine_lots", []) or []:
        (clean["quarantine_lots"].append(l) if l in lots else errs.append(f"Lô vật tư {l} không tồn tại"))
    return clean, errs


def merge(a: dict, b: dict) -> dict:
    out = {k: list(a.get(k, [])) for k in ("line_downtime", "priority_orders", "quarantine_lots")}
    for k in out:
        for v in b.get(k, []):
            if v not in out[k]:
                out[k].append(v)
    return out


def latest_approved_constraints() -> dict:
    with db.conn() as c:
        r = c.execute("SELECT constraints FROM plans WHERE status='APPROVED' ORDER BY id DESC LIMIT 1").fetchone()
    return json.loads(r["constraints"]) if r else {}


def rule_explanation(before, after, changed, constraints, deferred) -> str:
    kb, ka = before.get("kpi", {}), after.get("kpi", {})
    parts = [f"Phương án mới (solver {after['solver_status']}): trễ hạn có trọng số {kb.get('weighted_tardiness', '–')} → "
             f"{ka.get('weighted_tardiness', '–')}, tổng trễ {kb.get('total_tardiness_h', '–')}h → {ka.get('total_tardiness_h', '–')}h, "
             f"makespan {kb.get('makespan_h', '–')}h → {ka.get('makespan_h', '–')}h."]
    if constraints.get("line_downtime"):
        parts.append("Dừng chuyền: " + ", ".join(f"{d['line']} {d['start_h']:g}–{d['end_h']:g}h" for d in constraints["line_downtime"]) + ".")
    if constraints.get("quarantine_lots"):
        parts.append("Cách ly lô vật tư: " + ", ".join(constraints["quarantine_lots"]) + " (không được dùng).")
    if constraints.get("priority_orders"):
        parts.append("Ưu tiên đơn: " + ", ".join(constraints["priority_orders"]) + ".")
    if changed:
        parts.append(f"{len(changed)} đơn đổi chuyền/giờ: " + ", ".join(changed[:8]) + ".")
    if ka.get("late_orders"):
        parts.append("Đơn trễ: " + ", ".join(ka["late_orders"]) + ".")
    if deferred:
        parts.append("Phải hoãn (thiếu vật tư): " + ", ".join(deferred) + ".")
    parts.append("Số liệu do OR-Tools CP-SAT tính; cần Trưởng QC/kế hoạch duyệt trước khi áp dụng.")
    return " ".join(parts)


def replan(text: str | None, manual: dict | None, user: str, trigger: str = "manual") -> dict:
    data = load_data()
    parsed_by, raw = "manual", dict(manual or {})
    if text:
        g = llm.generate_json(
            f"Dịch yêu cầu sau thành JSON ràng buộc lập lịch. Giờ là giờ đồng hồ hôm nay; quy đổi sang giờ tương đối với "
            f"mốc 0 = {DAY_START}:00 (ví dụ 14h → 8). Chuyền hợp lệ: {[l['line'] for l in data['lines']]}. "
            f"Đơn: {[o['order'] for o in data['orders']]}. Lô vật tư: {[l['lot_id'] for l in data['inventory']]}.\n"
            f"Yêu cầu: {text}", CONSTRAINT_SCHEMA) if llm.enabled() else None
        if g is not None:
            parsed_by = "gemini"
        else:
            g, parsed_by = parse_rules(text, data), "rules"
        raw = merge(raw, g)
    new_c, errs = validate(raw, data)
    base_c = latest_approved_constraints()
    full_c = merge(base_c, new_c)
    before = scheduler.solve(data, base_c)
    after = scheduler.solve(data, full_c)
    infeasible, deferred = [], []
    if after["solver_status"] == "INFEASIBLE":
        infeasible = scheduler.diagnose(data, full_c)
        alt = scheduler.solve(data, full_c, allow_defer=True)
        if alt["solver_status"] in ("OPTIMAL", "FEASIBLE"):
            deferred = alt["deferred"]
            after = alt | {"solver_status": "INFEASIBLE", "fallback_status": alt["solver_status"]}
    bmap = {a["order"]: (a["line"], a["start_h"]) for a in before.get("assignments", [])}
    changed = [a["order"] for a in after.get("assignments", []) if bmap.get(a["order"]) != (a["line"], a["start_h"])]
    expl = rule_explanation(before, after, changed, new_c, deferred)
    result = {"assignments": after.get("assignments", []), "kpi": after.get("kpi", {}), "bom_check": after.get("bom_check"),
              "deferred": deferred, "infeasible_reasons": infeasible, "fallback_status": after.get("fallback_status"), "parsed_by": parsed_by, "validation_errors": errs,
              "input_text": text, "compare": {"before": before.get("kpi", {}), "after": after.get("kpi", {}),
                                              "changed_orders": changed, "before_assignments": before.get("assignments", [])},
              "explanation": expl, "explanation_source": "rules", "lines": data["lines"], "base_constraints": base_c}
    with db.conn() as c:
        cur = c.execute("INSERT INTO plans(created_at,created_by,trigger,status,solver_status,constraints,result) "
                        "VALUES(?,?,?,?,?,?,?)", (db.now_iso(), user, trigger, "PROPOSED", after["solver_status"],
                                                   json.dumps(full_c), json.dumps(result, ensure_ascii=False)))
        pid = cur.lastrowid
    db.audit(user, "plan_proposed", pid, None, {"constraints": new_c, "solver": after["solver_status"]})
    plan = get_plan(pid)
    events.publish("plan", summary(plan))
    return plan


def get_plan(pid: int) -> dict | None:
    with db.conn() as c:
        r = c.execute("SELECT * FROM plans WHERE id=?", (pid,)).fetchone()
    if not r:
        return None
    res = json.loads(r["result"] or "{}")
    return {"id": r["id"], "status": r["status"], "created_at": r["created_at"], "created_by": r["created_by"],
            "trigger": r["trigger"], "solver_status": r["solver_status"], "constraints": json.loads(r["constraints"] or "{}"),
            "approved_by": r["approved_by"], "approved_at": r["approved_at"], "note": r["note"], **res}


def summary(p: dict) -> dict:
    return {k: p.get(k) for k in ("id", "status", "created_at", "created_by", "trigger", "solver_status", "kpi")}


def list_plans() -> list[dict]:
    with db.conn() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM plans ORDER BY id DESC LIMIT 50")]
    return [summary(get_plan(i)) for i in ids]


def set_status(pid: int, status: str, user: str, note: str = "") -> dict | None:
    p = get_plan(pid)
    if not p:
        return None
    if p["status"] != "PROPOSED":
        raise ValueError(f"Phương án đang ở trạng thái {p['status']}, chỉ duyệt/từ chối được phương án PROPOSED")
    with db.conn() as c:
        c.execute("UPDATE plans SET status=?, approved_by=?, approved_at=?, note=? WHERE id=?",
                  (status, user, db.now_iso(), note, pid))
        if status == "APPROVED":  # quarantine decisions become effective only after approval
            for lot in p["constraints"].get("quarantine_lots", []):
                c.execute("UPDATE material_lots SET quarantined=1 WHERE lot_id=?", (lot,))
    db.audit(user, f"plan_{status.lower()}", pid, p["status"], status)
    return get_plan(pid)


def explain_prompt(p: dict) -> str:
    try:
        from . import options
        opt = options.build(p["id"]) if p.get("id") else None
    except Exception:
        opt = None
    extra = ("\nCác phương án đánh đổi đã tính (nêu ưu/nhược từng phương án, giải thích vì sao phương án được đề xuất, "
             "không đổi số): " + json.dumps(opt, ensure_ascii=False, default=str)) if opt else ""
    return ("Giải thích ngắn (5-7 câu, tiếng Việt) cho Trưởng QC về đánh đổi của phương án lập lịch dưới đây. "
            "KHÔNG đổi bất kỳ con số nào, chỉ diễn giải. Nêu: ràng buộc mới, đơn bị ảnh hưởng, trễ hạn trước/sau, "
            "vật tư, rủi ro.\n" + json.dumps({k: p.get(k) for k in ("constraints", "compare", "deferred",
                                                                      "infeasible_reasons", "bom_check", "solver_status")},
                                             ensure_ascii=False, default=str)) + extra
