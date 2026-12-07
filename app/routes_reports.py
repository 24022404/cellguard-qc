"""v4: lot reports (CSV/PDF), audit log listing, user profile for the menu, About."""
import csv, io, json
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from . import auth, config, db, llm
from .analytics import spc, trace as trace_mod
from .detector import get_detector

router = APIRouter(prefix="/api")
VERSION = "1.0.0"
BUILT = "2026-12-07"
SEV_VI = {"minor": "Nhẹ", "major": "Nặng", "critical": "Nghiêm trọng"}
SEV_RANK = {"minor": 1, "major": 2, "critical": 3}
DEC_VI = {"PASS": "Đạt", "FAIL": "Loại", "NEEDS_REVIEW": "Cần người kiểm"}
ROLE_VI = {"worker": "Công nhân trạm QC", "lead": "Trưởng QC"}
ROLE_PERMS = {
    "worker": ["Tải ảnh và kiểm tra sản phẩm", "Xem kết quả và thống kê lô", "Hỏi trợ lý AI"],
    "lead": ["Duyệt các ca nghi ngờ", "Chỉnh ngưỡng và nạp mô hình", "Duyệt kế hoạch sản xuất",
             "Xem cảnh báo, truy vết và nhật ký", "Xuất báo cáo lô"],
}
ACTION_VI = {
    "hitl_review": "Duyệt ca nghi ngờ", "settings": "Đổi cấu hình", "model_upload": "Nạp mô hình mới",
    "doc_upload": "Tải tài liệu SOP/FMEA", "plan_proposed": "Đề xuất kế hoạch", "plan_approved": "Duyệt kế hoạch",
    "plan_rejected": "Từ chối kế hoạch", "login": "Đăng nhập",
}


def _parse(v):
    if v is None:
        return None
    try:
        return json.loads(v)
    except Exception:
        return v


def _lot_rows(batch_id: str) -> list[dict]:
    with db.conn() as c:
        rows = [db.row_to_dict(r) for r in c.execute("SELECT * FROM inspections WHERE batch_id=? ORDER BY id LIMIT 20000", (batch_id,))]
    if not rows:
        raise HTTPException(404, "Không có lô này")
    return rows


def _max_sev(r) -> str:
    s = [d["severity"] for d in r["detections"]]
    return max(s, key=lambda x: SEV_RANK.get(x, 0)) if s else ""


def _summary(rows) -> dict:
    s = {"total": len(rows), "PASS": 0, "FAIL": 0, "pending": 0, "review": 0, "overridden": 0}
    cls, sev = Counter(), Counter()
    for r in rows:
        f = r["final_decision"]
        if f in ("PASS", "FAIL"):
            s[f] += 1
        else:
            s["pending"] += 1
        if r["auto_decision"] == "NEEDS_REVIEW":
            s["review"] += 1
        if r["status"] == "REVIEWED" and r["auto_decision"] != f:
            s["overridden"] += 1
        for d in r["detections"]:
            cls[d["cls"]] += 1
            sev[d["severity"]] += 1
    dec = s["PASS"] + s["FAIL"]
    s["fail_rate"] = s["FAIL"] / dec if dec else None
    s["review_rate"] = s["review"] / len(rows) if rows else 0
    s["defective"] = sum(1 for r in rows if r["detections"])
    return s | {"cls": cls, "sev": sev}


def _fname(batch_id: str, ext: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in batch_id)
    return f"bao-cao-lo-{safe}.{ext}"


def _attach(name: str) -> dict:
    return {"Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}"}


@router.get("/lots/{batch_id}/report.csv")
def lot_csv(batch_id: str, user=Depends(auth.current_user)):
    rows = _lot_rows(batch_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "lot", "station", "shift", "time", "auto_decision", "final_decision", "status", "defect_count",
                "defect_classes", "max_severity", "reviewer", "review_note"])
    for r in rows:
        w.writerow([r["id"], r["batch_id"], r["station"], r["shift"], r["created_at"], r["auto_decision"],
                    r["final_decision"] or "", r["status"], len(r["detections"]),
                    ";".join(sorted({d["cls"] for d in r["detections"]})), _max_sev(r),
                    r.get("reviewer") or "", r.get("review_note") or ""])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers=_attach(_fname(batch_id, "csv")))


_fonts_done = False


def _fonts():
    global _fonts_done
    if not _fonts_done:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        d = Path(__file__).parent / "assets"
        pdfmetrics.registerFont(TTFont("QC", str(d / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("QC-B", str(d / "DejaVuSans-Bold.ttf")))
        pdfmetrics.registerFontFamily("QC", normal="QC", bold="QC-B")
        _fonts_done = True


def build_pdf(batch_id: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    _fonts()
    rows = _lot_rows(batch_id)
    s = _summary(rows)
    base = ParagraphStyle("b", fontName="QC", fontSize=9.5, leading=13)
    h1 = ParagraphStyle("h1", parent=base, fontName="QC-B", fontSize=18, leading=22, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=base, fontName="QC-B", fontSize=12, leading=16, spaceBefore=12, spaceAfter=4,
                        textColor=colors.HexColor("#1f4e79"))
    small = ParagraphStyle("s", parent=base, fontSize=8, textColor=colors.grey)
    now = datetime.now(__import__("zoneinfo").ZoneInfo(config.TIMEZONE)).strftime("%d/%m/%Y %H:%M")

    def table(data, widths, zebra=True):
        t = Table(data, colWidths=widths, repeatRows=1)
        st = [("FONTNAME", (0, 0), (-1, -1), "QC"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
              ("FONTNAME", (0, 0), (-1, 0), "QC-B"), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f4e79")),
              ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#bbbbbb")),
              ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if zebra:
            st += [("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f6fa")])]
        t.setStyle(TableStyle(st))
        return t

    pct = lambda v: "—" if v is None else f"{v * 100:.1f}%"
    first, last = rows[0]["created_at"], rows[-1]["created_at"]
    el = [Paragraph(f"Báo cáo chất lượng lô {batch_id}", h1),
          Paragraph(f"Lập lúc {now} · Trạm {', '.join(sorted({r['station'] for r in rows if r['station']})) or '—'} · "
                    f"Từ {first[:16].replace('T', ' ')} đến {last[:16].replace('T', ' ')}", small),
          Paragraph("1. Tóm tắt", h2)]
    el.append(table([["Chỉ tiêu", "Giá trị"],
                     ["Tổng số sản phẩm đã kiểm", s["total"]],
                     ["Đạt (quyết định cuối)", s["PASS"]], ["Loại (quyết định cuối)", s["FAIL"]],
                     ["Đang chờ Trưởng QC duyệt", s["pending"]],
                     ["Sản phẩm có lỗi", f"{s['defective']} ({pct(s['defective'] / s['total'])})"],
                     ["Tỉ lệ loại", pct(s["fail_rate"])], ["Tỉ lệ chuyển người kiểm", pct(s["review_rate"])],
                     ["Số ca người sửa quyết định của AI", s["overridden"]]], [90 * mm, 70 * mm]))
    el.append(Paragraph("2. Lỗi theo loại và mức nghiêm trọng", h2))
    d = [["Loại lỗi", "Số lỗi"]] + [[config.CLASS_VI.get(k, k), v] for k, v in s["cls"].most_common()]
    el.append(table(d if len(d) > 1 else [["Loại lỗi", "Số lỗi"], ["Không phát hiện lỗi", 0]], [90 * mm, 40 * mm]))
    el.append(Spacer(1, 4))
    el.append(table([["Mức nghiêm trọng", "Số lỗi"]] + [[SEV_VI[k], s["sev"].get(k, 0)] for k in ("minor", "major", "critical")],
                    [90 * mm, 40 * mm]))
    # SPC verdict (computed by code)
    try:
        pc = spc.p_chart(spc.batch_groups_sql())
        p = next((x for x in pc["points"] if x["batch_id"] == batch_id), None)
        if p:
            over = p["p"] > p["ucl"] and len(pc["points"]) >= 2
            el.append(Paragraph("3. Theo dõi biến động chất lượng (SPC)", h2))
            el.append(Paragraph(
                f"Tỉ lệ lỗi của lô: <b>{pct(p['p'])}</b>; trung bình các lô: {pct(pc['pbar'])}; giới hạn trên (UCL): {pct(p['ucl'])}. "
                + ("<b>Lô vượt giới hạn trên — bất thường, cần xem xét.</b>" if over else "Lô nằm trong giới hạn bình thường."), base))
    except Exception:
        pass
    try:
        tr = trace_mod.trace(batch_id)
        if tr and tr.get("suspect"):
            sp = tr["suspect"]
            el.append(Paragraph("4. Nguyên liệu nghi ngờ (truy vết)", h2))
            el.append(Paragraph(f"Lô nguyên liệu <b>{sp['lot_id']}</b> ({sp['type']}) có liên quan rõ rệt đến tỉ lệ lỗi cao "
                                f"(kiểm định Fisher, p = {sp['p_value']}). Nên cách ly và kiểm tra lại.", base))
    except Exception:
        pass
    el.append(Paragraph("5. Chi tiết quyết định (tối đa 60 sản phẩm gần nhất)", h2))
    data = [["#", "Giờ", "Trạm", "Ca", "Số lỗi", "Mức cao nhất", "AI", "Cuối"]]
    for r in rows[-60:]:
        data.append([r["id"], r["created_at"][5:16].replace("T", " "), r["station"] or "", (r["shift"] or "")[:4],
                     len(r["detections"]), SEV_VI.get(_max_sev(r), "—"), DEC_VI.get(r["auto_decision"], r["auto_decision"]),
                     DEC_VI.get(r["final_decision"], "Chờ duyệt")])
    el.append(table(data, [14 * mm, 28 * mm, 18 * mm, 14 * mm, 16 * mm, 28 * mm, 30 * mm, 26 * mm]))
    el.append(Spacer(1, 10))
    el.append(Paragraph("Quyết định đạt/loại do quy tắc xác định trong mã; sản phẩm nghi ngờ hoặc lỗi nghiêm trọng đã qua Trưởng QC duyệt "
                        "trước khi loại bỏ. Báo cáo do hệ thống Visual QC Agent tạo tự động.", small))

    def footer(cv, doc):
        cv.saveState(); cv.setFont("QC", 8); cv.setFillColor(colors.grey)
        cv.drawString(15 * mm, 10 * mm, f"Visual QC Agent · Lô {batch_id}")
        cv.drawRightString(A4[0] - 15 * mm, 10 * mm, f"Trang {doc.page}")
        cv.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=18 * mm,
                      title=f"Báo cáo lô {batch_id}", author="Visual QC Agent").build(el, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


@router.get("/lots/{batch_id}/report.pdf")
def lot_pdf(batch_id: str, user=Depends(auth.current_user)):
    return Response(build_pdf(batch_id), media_type="application/pdf", headers=_attach(_fname(batch_id, "pdf")))


# ---------------- audit ----------------
def _audit_where(user, action, q, date_from, date_to):
    w, a = ["1=1"], []
    if user:
        w.append("user=?"); a.append(user)
    if action:
        w.append("action=?"); a.append(action)
    if q:
        w.append("(COALESCE(target,'')||' '||COALESCE(old,'')||' '||COALESCE(new,'')) LIKE ?"); a.append(f"%{q}%")
    if date_from:
        w.append("at>=?"); a.append(date_from)
    if date_to:
        w.append("at<?"); a.append(date_to + "T99")
    return " AND ".join(w), a


def _summary_line(r: dict) -> str:
    who = config.USERS.get(r["user"], {}).get("name", r["user"] or "Hệ thống")
    act = r["action"]
    old, new, t = r["old"], r["new"], r["target"]
    if act == "hitl_review":
        fin = new.get("final") if isinstance(new, dict) else new
        return f"{who} duyệt ca #{t}: " + (f"{DEC_VI.get(fin, fin)}" if fin else "đã xử lý")
    if act == "settings" and isinstance(new, dict) and isinstance(old, dict):
        ch = [f"{k} {old.get(k)} → {v}" for k, v in new.items() if old.get(k) != v and not isinstance(v, dict)]
        return f"{who} đổi ngưỡng " + (", ".join(ch[:3]) if ch else "cấu hình")
    if act == "model_upload":
        return f"{who} nạp mô hình {t}"
    if act == "doc_upload":
        return f"{who} tải tài liệu {t}"
    if act.startswith("plan_"):
        return f"{who}: {ACTION_VI.get(act, act).lower()} #{t}"
    return f"{who}: {ACTION_VI.get(act, act)} {t}".strip()


def _audit_item(row) -> dict:
    r = dict(row)
    r["old"], r["new"] = _parse(r["old"]), _parse(r["new"])
    r["user_name"] = config.USERS.get(r["user"], {}).get("name", r["user"])
    r["action_label"] = ACTION_VI.get(r["action"], r["action"])
    r["summary"] = _summary_line(r)
    return r


@router.get("/audit/log")
def audit_list(user: str | None = None, action: str | None = None, q: str | None = None, date_from: str | None = None,
               date_to: str | None = None, cursor: int | None = None, limit: int = 50, me=Depends(auth.require_lead)):
    limit = max(1, min(limit, 200))
    w, a = _audit_where(user, action, q, date_from, date_to)
    with db.conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM audit_log WHERE {w}", a).fetchone()[0]
        cur = " AND id<?" if cursor else ""
        rows = c.execute(f"SELECT * FROM audit_log WHERE {w}{cur} ORDER BY id DESC LIMIT ?",
                         a + ([cursor] if cursor else []) + [limit + 1]).fetchall()
        acts = [r[0] for r in c.execute("SELECT DISTINCT action FROM audit_log ORDER BY 1")]
        users = [r[0] for r in c.execute("SELECT DISTINCT user FROM audit_log WHERE user IS NOT NULL ORDER BY 1")]
    nxt = rows[limit - 1]["id"] if len(rows) > limit else None
    return {"items": [_audit_item(r) for r in rows[:limit]], "next_cursor": nxt, "total": total,
            "actions": [{"action": x, "label": ACTION_VI.get(x, x)} for x in acts], "users": users}


@router.get("/audit/export.csv")
def audit_csv(user: str | None = None, action: str | None = None, q: str | None = None, date_from: str | None = None,
              date_to: str | None = None, me=Depends(auth.require_lead)):
    w, a = _audit_where(user, action, q, date_from, date_to)
    with db.conn() as c:
        rows = c.execute(f"SELECT * FROM audit_log WHERE {w} ORDER BY id DESC LIMIT 5000", a).fetchall()
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(["id", "time", "user", "action", "target", "old", "new", "summary"])
    for r in rows:
        i = _audit_item(r)
        wr.writerow([i["id"], i["at"], i["user"], i["action"], i["target"], r["old"] or "", r["new"] or "", i["summary"]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers=_attach("nhat-ky-he-thong.csv"))


# ---------------- profile / about ----------------
@router.get("/me/profile")
def my_profile(user=Depends(auth.current_user)):
    uname = user["username"]
    today = datetime.now(__import__("zoneinfo").ZoneInfo(config.TIMEZONE)).strftime("%Y-%m-%d")
    with db.conn() as c:
        n_i = c.execute("SELECT COUNT(*) FROM inspections WHERE created_by=? AND created_at>=?", (uname, today)).fetchone()[0]
        n_r = c.execute("SELECT COUNT(*) FROM audit_log WHERE user=? AND action='hitl_review' AND at>=?", (uname, today)).fetchone()[0]
    words = [w for w in user["name"].split() if w]
    initials = (words[0][0] + words[-1][0]).upper() if len(words) > 1 else user["name"][:2].upper()
    return {"username": uname, "name": user["name"], "role": user["role"], "role_label": ROLE_VI.get(user["role"], user["role"]),
            "permissions": ROLE_PERMS.get(user["role"], []), "session_hours": config.TOKEN_TTL_HOURS,
            "today": {"inspections": n_i, "reviews": n_r}, "initials": initials}


def _eval():
    p = config.REPORTS_DIR / "eval.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


@router.get("/about")
def about(user=Depends(auth.current_user)):
    d = get_detector()
    with db.conn() as c:
        tot = c.execute("SELECT COUNT(*) FROM inspections").fetchone()[0]
        sim = c.execute("SELECT COUNT(*) FROM inspections WHERE sim_set IS NOT NULL OR COALESCE(is_demo,0)=1").fetchone()[0]
        lots = c.execute("SELECT COUNT(DISTINCT batch_id) FROM inspections").fetchone()[0]
    classes = [{"cls": k, "label_vi": config.CLASS_VI.get(k, k)} for k in d.class_names]
    return {
        "product": "Visual QC Agent", "version": VERSION, "built": BUILT,
        "model": {"name": d.name, "file": Path(d.path).name if d.path else None, "task": d.task, "classes": classes,
                  "loaded_at": d.loaded_at, "is_stub": d.is_stub},
        "eval": _eval(),
        "dataset": {"name": "BatterySurAD (vỏ pin túi)",
                    "text": "Mô hình phát hiện lỗi được huấn luyện trên bộ ảnh BatterySurAD gồm 4 loại lỗi vỏ pin túi: "
                            "nhiễm bẩn, móp, gấp/nhăn, xước."},
        "data_note": ("Ảnh trong hệ thống là ảnh thật của bộ dữ liệu công khai, không phải ảnh từ dây chuyền của một nhà máy cụ thể. "
                      "Mã lô, trạm, ca, máy và lịch sử sản xuất hiển thị trong hệ thống được mô phỏng để minh hoạ quy trình vận hành; "
                      f"{sim} trong {tot} bản ghi là dữ liệu mô phỏng (đánh dấu nội bộ). Kết quả ảnh bạn tải lên mới là kiểm tra thật."),
        "llm": {"enabled": llm.enabled(), "model": llm.model_name()},
        "solver": "OR-Tools CP-SAT (lập lịch), SciPy (SPC, FFT, kiểm định Fisher)",
        "stack": ["FastAPI", "YOLO (Ultralytics)", "LangGraph", "OR-Tools", "SciPy", "SQLite", "CellGuard AI Agent"],
        "counts": {"inspections": tot, "real": tot - sim, "simulated": sim, "lots": lots},
        "limits": ["Quyết định loại bỏ sản phẩm luôn cần Trưởng QC duyệt khi AI nghi ngờ hoặc lỗi nghiêm trọng.",
                   "Độ chính xác phụ thuộc mô hình đã nạp; xem số liệu đánh giá nếu có.",
                   "Không thay thế kiểm tra an toàn pin theo quy định."],
    }
