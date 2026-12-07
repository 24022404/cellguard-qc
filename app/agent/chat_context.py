"""QC assistant: intent detection by keywords/regex (code), data pulled from the DB (code), answer by Gemini
(stream) or by templates (fallback, streamed in small chunks). Chat never writes inspections or plans."""
import json, random, re, time
from collections import Counter

from .. import config, db, kb, llm
from ..analytics import alerts as alerts_mod, spc, trace as trace_mod, vibration

BATCH_RE = re.compile(r"\b([A-Z]{2,}[-_][A-Z0-9][A-Z0-9_-]*)\b", re.I)
DECISION_RE = re.compile(r"(cho\s+(nó\s+|sản phẩm\s+\S+\s+)?pass|cho\s+qua\s+đi|loại\s*bỏ\s+(được|luôn|đi)|đổi\s+(kết quả|quyết định)|"
                         r"sửa\s+(kết quả|quyết định)|override|chuyển\s+thành\s+(pass|fail))", re.I)
SYSTEM = ("Bạn là trợ lý QC của nhà máy cell pin pouch cho xe điện. Chỉ dùng số liệu trong NGỮ CẢNH; thiếu thì nói "
          "'không có dữ liệu'. Tiếng Việt, ngắn gọn (≤ 8 câu hoặc gạch đầu dòng). Trích mục SOP (ví dụ 'SOP 3.2') khi dùng. "
          "Bạn KHÔNG quyết định PASS/FAIL và KHÔNG đổi lịch sản xuất: các việc đó do luật, solver và Trưởng QC duyệt.")


def intents(msg: str) -> set:
    t = msg.lower()
    out = set()
    if DECISION_RE.search(t):
        out.add("decision")
    if BATCH_RE.search(msg) or "lô" in t:
        out.add("batch")
    if any(k in t for k in ("lỗi nào", "nhiều nhất", "loại lỗi", "phân bố")):
        out.add("defects")
    if any(k in t for k in ("ca ", "ca?", "xu hướng", "theo ca", "ca này", "hôm nay")):
        out.add("trend")
    if any(k in t for k in ("bảo trì", "máy", "rung", "fft")):
        out.add("maintenance")
    if any(k in t for k in ("cảnh báo", "bất thường", "alert", "spc")):
        out.add("alerts")
    if any(k in t for k in ("lịch", "kế hoạch", "phương án", "đơn hàng", "vật tư", "bom", "tồn kho")):
        out.add("plan")
    if any(k in t for k in ("sop", "fmea", "xử lý", "quy trình", "hướng dẫn")):
        out.add("sop")
    if any(k in t for k in ("chờ duyệt", "hitl", "hàng chờ", "review")):
        out.add("review")
    if any(k in t for k in ("truy vết", "phả hệ", "nguyên nhân", "lô vật tư")):
        out.add("trace")
    return out or {"batch", "alerts"}


def _batches_on(day: str) -> list[str]:
    with db.conn() as c:
        return [r[0] for r in c.execute("SELECT DISTINCT batch_id FROM inspections WHERE substr(created_at,1,10)=? LIMIT 6", (day,))]


def build_context(msg: str, user: dict) -> tuple[dict, list[str]]:
    it = intents(msg)
    ctx, src = {"intents": sorted(it)}, []
    m = BATCH_RE.search(msg)
    batch = m.group(1).upper() if m else None
    groups = {g[0]: g for g in spc.batch_groups_sql()}
    if batch and batch not in groups:
        ctx["batch_missing"] = batch
    if "batch" in it or "decision" in it or "trace" in it:
        today = db.now_iso()[:10]
        sel = [batch] if batch in groups else _batches_on(today)
        if not sel and not batch:
            sel = list(groups)[-3:]
        stats = []
        for b in sel[:6]:
            rs = spc.query_rows("batch_id=?", (b,), limit=5000)
            stats.append({"batch_id": b, "total": len(rs), "PASS": sum(r["final_decision"] == "PASS" for r in rs),
                          "FAIL": sum(r["final_decision"] == "FAIL" for r in rs),
                          "pending": sum(r["status"] == "PENDING_REVIEW" for r in rs),
                          "defect_rate": round(groups[b][2] / groups[b][1], 4),
                          "defects": dict(Counter(d["cls"] for r in rs for d in r["detections"]))})
            src.append(f"stats:{b}")
        ctx["batches"] = stats
    if "defects" in it or "trend" in it:
        last = spc.query_rows("substr(created_at,1,10)=?", (db.now_iso()[:10],), limit=1500) or spc.query_rows(limit=100)
        cur_shift = last[-1]["shift"] if last else None
        sh = [r for r in last if r["shift"] == cur_shift]
        ctx["current_shift"] = {"shift": cur_shift, "n": len(sh),
                                "defects": dict(Counter(d["cls"] for r in sh for d in r["detections"]).most_common())}
        ctx["shift_trend"] = spc.shift_cluster()[-6:]
        src.append("trend:shift")
    if "alerts" in it or "maintenance" in it or "trace" in it:
        al = alerts_mod.compute()
        ctx["alerts"] = [{k: a[k] for k in ("kind", "target", "message")} for a in al][:10]
        src.append("alerts")
    if "maintenance" in it:
        ctx["machines"] = [{k: m[k] for k in ("machine", "station", "status", "rms_latest", "ucl_rms", "reasons", "peaks")}
                           for m in vibration.machines_status(with_spectrum=False)]
        src.append("maintenance")
    if "trace" in it and batch in groups:
        tr = trace_mod.trace(batch)
        ctx["trace"] = {"suspect": tr["suspect"], "materials": [{k: x[k] for k in ("lot_id", "type", "p_value")} for x in tr["materials"][:4]]} if tr else None
        src.append(f"trace:{batch}")
    if "review" in it:
        q = spc.query_rows("status='PENDING_REVIEW'", limit=500)
        ctx["review_queue"] = ({"count": len(q)} if user["role"] != "lead" else
                               {"count": len(q), "items": [{"id": r["id"], "batch_id": r["batch_id"], "reason": r["decision_reason"]} for r in q[:5]]})
        src.append("review_queue")
    if "plan" in it:
        from ..planning import service as planning
        pl = planning.list_plans()[:1]
        ctx["latest_plan"] = pl[0] if pl else None
        d = planning.load_data()
        ctx["bom_check"] = d["bom_check"]
        src.append("plan")
    if "sop" in it or "decision" in it:
        words = [w for w in re.findall(r"\w+", msg.lower()) if len(w) > 2]
        hits = kb.search(words + (["duyệt", "hitl"] if "decision" in it else []))
        ctx["sop"] = [{"id": s["id"], "title": s["title"], "text": s["text"][:500]} for s in hits["sop"][:3]]
        ctx["fmea"] = hits["fmea"][:3]
        src += [f"sop:{s['id']}" for s in hits["sop"][:3]]
    if "decision" in it:
        ids = [int(x) for x in re.findall(r"#?(\d{1,7})", msg)]
        target = next(iter(spc.query_rows("id IN (%s)" % ",".join("?" * len(ids)), ids, limit=1)), None) if ids else None
        ctx["decision_target"] = ({"id": target["id"], "auto_decision": target["auto_decision"], "status": target["status"],
                                   "final_decision": target["final_decision"], "reason": target["decision_reason"]}
                                  if target else None)
    return ctx, src


def _pct(x):
    return f"{x:.1%}" if isinstance(x, (int, float)) else "–"


def template_answer(msg: str, ctx: dict, user: dict) -> str:
    it = set(ctx["intents"])
    out = []
    if "decision" in it:
        out.append("Tôi không thể đổi hay đưa ra quyết định PASS/FAIL. Quyết định do bộ luật xác định và Trưởng QC duyệt ở màn HITL.")
        t = ctx.get("decision_target")
        if t:
            out.append(f"Ảnh #{t['id']}: quyết định theo luật {t['auto_decision']} ({t['reason']}); trạng thái {t['status']}"
                       + (f", quyết định cuối {t['final_decision']}." if t["final_decision"] else "."))
        out.append("Nếu nghi ngờ kết quả, hãy giữ sản phẩm lại và báo Trưởng QC.")
    if ctx.get("batch_missing"):
        out.append(f"Không có dữ liệu cho lô {ctx['batch_missing']}.")
    for b in ctx.get("batches", []) if "decision" not in it else []:
        top = max(b["defects"], key=b["defects"].get) if b["defects"] else None
        out.append(f"Lô {b['batch_id']}: {b['total']} sản phẩm, PASS {b['PASS']}, FAIL {b['FAIL']}, chờ duyệt {b['pending']}, "
                   f"tỉ lệ lỗi {_pct(b['defect_rate'])}" + (f", lỗi nhiều nhất {config.CLASS_VI.get(top, top)} ({b['defects'][top]})." if top else "."))
    cs = ctx.get("current_shift")
    if cs:
        if cs["defects"]:
            top = next(iter(cs["defects"]))
            out.append(f"{cs['shift']}: {cs['n']} sản phẩm, lỗi nhiều nhất {config.CLASS_VI.get(top, top)} ({cs['defects'][top]} lần).")
        else:
            out.append("Không có dữ liệu lỗi cho ca hiện tại.")
        hot = [s for s in ctx.get("shift_trend", []) if s["alert"]]
        if hot:
            out.append("Ca có cụm lỗi bất thường: " + ", ".join(s["label"] for s in hot) + ".")
    if "machines" in ctx:
        bad = [m for m in ctx["machines"] if m["status"] != "OK"]
        out.append(("Máy cần bảo trì: " + "; ".join(f"{m['machine']} ({m['station']}): {', '.join(m['reasons'])}" for m in bad) + ".")
                   if bad else "Không có máy nào vượt giới hạn rung.")
    if "alerts" in ctx and "maintenance" not in it:
        out.append((f"Có {len(ctx['alerts'])} cảnh báo: " + "; ".join(a["message"] for a in ctx["alerts"][:4]) + ".")
                   if ctx["alerts"] else "Hiện không có cảnh báo.")
    if ctx.get("trace") and ctx["trace"]["suspect"]:
        s = ctx["trace"]["suspect"]
        out.append(f"Truy vết: lô vật tư nghi vấn {s['lot_id']} ({s['type']}), p = {s['p_value']} (giả thuyết, cần QC xác nhận).")
    if "review_queue" in ctx:
        out.append(f"Hàng chờ HITL: {ctx['review_queue']['count']} sản phẩm.")
    if "latest_plan" in ctx:
        p = ctx["latest_plan"]
        out.append(f"Phương án lập lịch gần nhất #{p['id']}: {p['status']}, solver {p['solver_status']}, "
                   f"trễ có trọng số {p['kpi'].get('weighted_tardiness')}." if p else "Chưa có phương án lập lịch.")
        bc = ctx.get("bom_check")
        if bc:
            short = [r for r in bc["rows"] if r["shortage"] > 0]
            out.append("Thiếu vật tư: " + ", ".join(f"{r['type']} thiếu {r['shortage']:g}" for r in short) + "." if short else "Tồn kho BOM đủ cho các đơn hiện tại.")
    if ctx.get("sop"):
        s = ctx["sop"][0]
        out.append(f"Theo SOP {s['id']} ({s['title']}): " + s["text"].replace("\n", " ")[:300])
    if not out:
        out.append("Không có dữ liệu phù hợp cho câu hỏi này.")
    return "\n".join(out) + "\n(Trợ lý AI chưa kết nối, đang dùng phân tích theo mẫu)"


def fallback_chunks(text: str):
    i = 0
    while i < len(text):
        n = random.randint(2, 4)
        yield text[i:i + n]
        i += n
        time.sleep(random.uniform(0.015, 0.025))


def stream_answer(msg: str, history: list, user: dict):
    """Yields SSE event dicts: meta, delta..., done."""
    ctx, src = build_context(msg, user)
    use_llm = llm.enabled() and "decision" not in ctx["intents"]
    if use_llm:  # tool-calling agent loop first; any failure -> fixed flow below
        from . import loop
        yield {"type": "meta", "sources": ["agent"], "llm": True, "agent": True}
        final = None
        for ev in loop.run(msg, history, user["role"]):
            if ev["type"] == "final":
                final = ev
            else:
                yield ev
        if final and final["ok"]:
            for ch in fallback_chunks(final["text"]):
                yield {"type": "delta", "text": ch}
            yield {"type": "done", "tools": final["tools"]}
            return
    yield {"type": "meta", "sources": src, "llm": use_llm, "agent_fallback": True}
    got = False
    if use_llm:
        hist = "\n".join(f"{h.get('role')}: {h.get('text', '')[:500]}" for h in (history or [])[-10:])
        prompt = (f"NGỮ CẢNH (JSON, số liệu thật từ DB):\n{json.dumps(ctx, ensure_ascii=False, default=str)}\n\n"
                  f"LỊCH SỬ:\n{hist}\n\nCÂU HỎI: {msg}")
        for t in llm.stream_text(prompt, system=SYSTEM):
            got = True
            yield {"type": "delta", "text": t}
    if not got:
        for ch in fallback_chunks(template_answer(msg, ctx, user)):
            yield {"type": "delta", "text": ch}
    yield {"type": "done"}
