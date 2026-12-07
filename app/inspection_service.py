"""Shared inspection pipeline used by upload (/api/inspect) and the station inbox watcher."""
import io, json, logging, threading, time, uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from PIL import Image, ImageOps

from . import config, db, events, llm
from .agent import inspection_graph
from .detector import get_detector
from .explain import FMEA, rule_based
from .storage import storage

log = logging.getLogger("inspect")
TZ = ZoneInfo(config.TIMEZONE)


def shift_of(dt: datetime) -> str:
    h = dt.hour
    return "Ca 1 (06-14)" if 6 <= h < 14 else ("Ca 2 (14-22)" if 14 <= h < 22 else "Ca 3 (22-06)")


def get_row(iid: int) -> dict | None:
    with db.conn() as c:
        r = c.execute("SELECT * FROM inspections WHERE id=?", (iid,)).fetchone()
    return db.row_to_dict(r) if r else None


def set_station_signal(station: str, iid: int, signal: str):
    with db.conn() as c:
        c.execute("""INSERT INTO station_state(station,last_signal,last_inspection_id,updated_at) VALUES(?,?,?,?)
                     ON CONFLICT(station) DO UPDATE SET last_signal=excluded.last_signal,
                     last_inspection_id=excluded.last_inspection_id, updated_at=excluded.updated_at""",
                  (station, signal, iid, db.now_iso()))


def inspect_bytes(raw: bytes, name: str, batch_id: str, station: str, username: str,
                  notify: bool = True) -> dict:
    """Run the inspection graph and persist. Never raises for bad images (fail-safe NEEDS_REVIEW)."""
    t0 = time.perf_counter()
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
        state = inspection_graph.run(img, raw)
    except Exception as e:
        img = Image.new("RGB", (320, 240), (90, 90, 90))
        state = {"dets": [], "decision": "NEEDS_REVIEW", "fail_safe": True, "status": "PENDING_REVIEW",
                 "final": None, "signal": "HOLD",
                 "reason": f"{inspection_graph.FAILSAFE_REASON} (ảnh hỏng hoặc không đọc được)",
                 "trace": [{"node": "decode", "ms": 0, "summary": f"Ảnh không đọc được -> fail-safe"}]}
    w, h = img.size
    dets = state.get("dets", [])
    expl = rule_based(dets, state["decision"], state["reason"])
    fname = f"{uuid.uuid4().hex}.jpg"
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    storage.put(fname, buf.getvalue())
    latency = (time.perf_counter() - t0) * 1000
    now = datetime.now(TZ)
    with db.conn() as c:
        cur = c.execute(
            """INSERT INTO inspections(batch_id,station,image_file,orig_name,width,height,created_at,shift,created_by,
               detector,detections,auto_decision,decision_reason,status,final_decision,explanation,latency_ms,
               agent_trace,station_signal,fail_safe,is_demo)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
            (batch_id, station, fname, name, w, h, now.isoformat(timespec="seconds"), shift_of(now), username,
             get_detector().name, json.dumps(dets), state["decision"], state["reason"], state["status"],
             state["final"], expl, round(latency, 1), json.dumps(state.get("trace", []), ensure_ascii=False),
             state["signal"], int(state.get("fail_safe", False))))
        iid = cur.lastrowid
    set_station_signal(station, iid, state["signal"])
    row = get_row(iid)
    if notify:
        events.publish("inspection", row)
        try:
            from .agent import supervisor
            supervisor.notify_inspection(row)
        except Exception as e:  # supervisor must never block inspection
            log.warning("supervisor notify failed: %s", e)
    return row


# ---------- LLM explanation (off the hot path) ----------
EXPLAIN_SYSTEM = ("Bạn là kỹ sư QC nhà máy cell pin pouch cho xe điện. Quyết định PASS/FAIL đã do hệ thống luật xác định, "
                  "KHÔNG được thay đổi kết luận, KHÔNG bịa số. Viết tiếng Việt, 4-6 câu ngắn, cho công nhân trạm hiểu: "
                  "lỗi gì, ở đâu, vì sao ra quyết định đó, nên làm gì tiếp, nguyên nhân có thể (ghi là giả thuyết).")


def explain_prompt(r: dict):
    lines = [f"Lô {r['batch_id']}, trạm {r['station']}, {r['shift']}. Quyết định theo luật: {r['auto_decision']} "
             f"({r['decision_reason']})."]
    for d in r["detections"]:
        lines.append(f"- {d['label_vi']} ({d['cls']}), conf {d['conf']:.2f}, ô lưới 3x3 số {d.get('grid_cell')} "
                     f"({d['location']}), diện tích {d['area_ratio']:.1%}, mức {d['severity']}"
                     + (", mơ hồ" if d.get("ambiguous") else ""))
        if d["cls"] in FMEA:
            lines.append(f"  FMEA: nguyên nhân thường gặp: {FMEA[d['cls']]['cause']}; hành động: {FMEA[d['cls']]['action']}")
    text = "\n".join(lines)
    if config.LLM_SEND_IMAGE and r["detections"]:
        with db.conn() as c:
            f = c.execute("SELECT image_file FROM inspections WHERE id=?", (r["id"],)).fetchone()["image_file"]
        crop = llm.defect_crop(storage.path(f), r["detections"][0]["box"])
        if crop:
            return [text + "\n(Kèm ảnh crop vùng lỗi đầu tiên, hãy mô tả bề mặt lỗi.)", llm.image_part(crop)]
    return text


def save_llm_explanation(iid: int, text: str, source: str):
    with db.conn() as c:
        c.execute("UPDATE inspections SET explanation_llm=?, explanation_llm_source=? WHERE id=?", (text, source, iid))


def explain_llm_background(iid: int):
    """BackgroundTasks target: fill explanation_llm via Gemini (no-op without key)."""
    if not llm.enabled():
        return
    r = get_row(iid)
    if not r or r.get("explanation_llm"):
        return
    text = llm.generate_text(explain_prompt(r), system=EXPLAIN_SYSTEM, timeout_s=config.GEMINI_STREAM_TIMEOUT_S)
    if text:
        save_llm_explanation(iid, text, f"gemini:{llm.model_name()}")


def explain_llm_async(iid: int):
    threading.Thread(target=explain_llm_background, args=(iid,), daemon=True).start()
