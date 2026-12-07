import json, logging, math, os, shutil, tempfile, time
from collections import Counter, defaultdict

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from datetime import datetime
from zoneinfo import ZoneInfo

from . import auth, config, db, events, llm, settings_store, stats_sql
from . import detector as detector_mod
from .analytics import spc
from .detector import get_detector
from .explain import analyze
from .inspection_service import explain_llm_background, get_row, inspect_bytes, set_station_signal
from .storage import storage

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("qc")
app = FastAPI(title="Visual QC Agent – Pouch battery surface")
MAX_BYTES = 20 * 1024 * 1024
MAX_MODEL_BYTES = 200 * 1024 * 1024
MAX_DOC_BYTES = 1024 * 1024


@app.on_event("startup")
def _startup():
    db.init()
    settings_store.load()
    get_detector()
    from . import station
    from .agent import supervisor
    station.start()
    supervisor.start()
    from . import replay
    replay.start()


class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginIn):
    u = config.USERS.get(body.username)
    if not u or u["password"] != body.password:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    return {"token": auth.make_token(body.username), "role": u["role"], "name": u["name"], "username": body.username}


@app.get("/api/me")
def me(user=Depends(auth.current_user)):
    return user


@app.get("/api/config")
def get_config(user=Depends(auth.current_user)):
    d = get_detector()
    classes = dict(config.CLASS_VI)
    for c in d.class_names:
        classes.setdefault(c, c)
    return {"detector": d.name, "is_stub": d.is_stub, "task": d.task, "model_classes": d.class_names,
            "conf_min": config.CONF_MIN, "conf_high": config.CONF_HIGH, "area_upgrade": config.AREA_UPGRADE,
            "classes": classes, "base_severity": {c: config.SEVERITY_NAME[l] for c, l in config.BASE_SEVERITY.items()},
            "gemini": llm.enabled(), "gemini_model": llm.model_name(), "llm_provider": llm.provider(), "llm_send_image": config.LLM_SEND_IMAGE,
            "stations": config.STATIONS}


# ---------------- inspection ----------------
@app.post("/api/inspect")
async def inspect(background: BackgroundTasks, files: list[UploadFile] = File(...), batch_id: str = Form(...),
                  station: str = Form("QC-01"), user=Depends(auth.current_user)):
    from starlette.concurrency import run_in_threadpool
    batch_id = batch_id.strip()
    if not batch_id:
        raise HTTPException(400, "Thiếu mã lô")
    results = []
    for f in files:
        raw = await f.read()
        if len(raw) > MAX_BYTES:
            raise HTTPException(413, f"{f.filename} quá lớn")
        row = await run_in_threadpool(inspect_bytes, raw, f.filename or "image", batch_id, station.strip() or "QC-01",
                                      user["username"])
        background.add_task(explain_llm_background, row["id"])
        results.append(row)
    return results


@app.get("/api/inspections")
def list_inspections(batch_id: str | None = None, status: str | None = None, station: str | None = None,
                     limit: int = 100, user=Depends(auth.current_user)):
    q, args = "SELECT * FROM inspections WHERE 1=1", []
    for k, v in (("batch_id", batch_id), ("status", status), ("station", station)):
        if v:
            q += f" AND {k}=?"; args.append(v)
    q += " ORDER BY id DESC LIMIT ?"; args.append(max(1, min(limit, 1000)))
    with db.conn() as c:
        return [db.row_to_dict(r) for r in c.execute(q, args)]


@app.get("/api/inspections/{iid:int}")
def get_inspection(iid: int, user=Depends(auth.current_user)):
    r = get_row(iid)
    if not r:
        raise HTTPException(404, "Không tìm thấy")
    return r


@app.get("/api/images/{iid}")
def get_image(iid: int, user=Depends(auth.current_user)):
    # images are design-confidential: only served to logged-in users, never as public static files
    with db.conn() as c:
        r = c.execute("SELECT image_file FROM inspections WHERE id=?", (iid,)).fetchone()
    if not r:
        raise HTTPException(404)
    p = storage.path(r["image_file"])
    if not p.exists():
        raise HTTPException(404, "Ảnh không còn trên máy")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


# ---------------- HITL ----------------
@app.get("/api/review/queue")
def review_queue(user=Depends(auth.require_lead)):
    with db.conn() as c:
        return [db.row_to_dict(r) for r in
                c.execute("SELECT * FROM inspections WHERE status='PENDING_REVIEW' ORDER BY id")]


class ReviewIn(BaseModel):
    decision: str  # PASS | FAIL
    note: str = ""


@app.post("/api/review/{iid}")
def review(iid: int, body: ReviewIn, user=Depends(auth.require_lead)):
    if body.decision not in ("PASS", "FAIL"):
        raise HTTPException(400, "decision phải là PASS hoặc FAIL")
    old = get_row(iid)
    if not old:
        raise HTTPException(404)
    signal = "REJECT" if body.decision == "FAIL" else "RELEASE"  # REJECT only ever comes from a lead review
    with db.conn() as c:
        c.execute("UPDATE inspections SET status='REVIEWED', final_decision=?, reviewer=?, review_note=?, reviewed_at=?, "
                  "station_signal=? WHERE id=?", (body.decision, user["username"], body.note, db.now_iso(), signal, iid))
    set_station_signal(old["station"], iid, signal)
    db.audit(user["username"], "hitl_review", iid, {"status": old["status"], "final": old["final_decision"]},
             {"final": body.decision, "note": body.note})
    row = get_row(iid)
    events.publish("review", row)
    return row


# ---------------- stats ----------------
def _summ(rows) -> dict:
    s = {"total": len(rows), "auto": Counter(), "final": Counter(), "pending": 0,
         "defects": Counter(), "severity": Counter(), "overridden": 0}
    for r in rows:
        s["auto"][r["auto_decision"]] += 1
        if r["final_decision"]:
            s["final"][r["final_decision"]] += 1
        else:
            s["pending"] += 1
        if r["status"] == "REVIEWED" and r["auto_decision"] != r["final_decision"]:
            s["overridden"] += 1
        for d in r["detections"]:
            s["defects"][d["cls"]] += 1
            s["severity"][d["severity"]] += 1
    decided = s["final"]["PASS"] + s["final"]["FAIL"]
    s["fail_rate"] = round(s["final"]["FAIL"] / decided, 4) if decided else None
    s["review_rate"] = round(s["auto"]["NEEDS_REVIEW"] / len(rows), 4) if rows else None
    return {k: (dict(v) if isinstance(v, Counter) else v) for k, v in s.items()}


@app.get("/api/stats/batches")
def stats_batches(limit: int = 100, offset: int = 0, sort: str = "recent", min_n: int = 1, user=Depends(auth.current_user)):
    """Per-batch stats + p-chart limits. SQL GROUP BY (scales to 50k rows); paged for big data."""
    limit, offset = max(1, min(limit, 500)), max(0, offset)
    groups = spc.batch_groups_sql()
    pc = spc.p_chart(groups)
    lim = {p["batch_id"]: p for p in pc["points"]}
    order = {"recent": "MAX(i.created_at) DESC", "rate": "1.0*SUM(%s)/COUNT(*) DESC" % stats_sql.DEF, "n": "COUNT(*) DESC"}.get(sort, "MAX(i.created_at) DESC")
    with db.conn() as c:
        total = c.execute("SELECT COUNT(*) FROM (SELECT 1 FROM inspections GROUP BY batch_id HAVING COUNT(*)>=?)", (min_n,)).fetchone()[0]
        base = c.execute(
            "SELECT i.batch_id, COUNT(*), MIN(i.created_at), MAX(i.created_at), SUM(i.final_decision='PASS'), SUM(i.final_decision='FAIL'), "
            "SUM(i.final_decision IS NULL), SUM(i.auto_decision='PASS'), SUM(i.auto_decision='FAIL'), SUM(i.auto_decision='NEEDS_REVIEW'), "
            "SUM(i.status='REVIEWED' AND i.auto_decision<>i.final_decision) FROM inspections i GROUP BY i.batch_id "
            f"HAVING COUNT(*)>=? ORDER BY {order} LIMIT ? OFFSET ?", (min_n, limit, offset)).fetchall()
        ids = [r[0] for r in base]
        ph = ",".join("?" * len(ids)) or "''"
        defects = defaultdict(dict); sev = defaultdict(dict)
        for b, cls, n in c.execute(f"SELECT i.batch_id, json_extract(j.value,'$.cls'), COUNT(*) FROM inspections i, json_each(i.detections) j "
                                   f"WHERE i.batch_id IN ({ph}) GROUP BY 1,2", ids):
            defects[b][cls] = n
        for b, sv, n in c.execute(f"SELECT i.batch_id, json_extract(j.value,'$.severity'), COUNT(*) FROM inspections i, json_each(i.detections) j "
                                  f"WHERE i.batch_id IN ({ph}) GROUP BY 1,2", ids):
            sev[b][sv] = n
    out = []
    for b, n, first, last, fp, ff, pend, ap, af, an, ov in base:
        p = lim[b]
        dec = (fp or 0) + (ff or 0)
        out.append({"batch_id": b, "total": n, "auto": {k: v for k, v in (("PASS", ap), ("FAIL", af), ("NEEDS_REVIEW", an)) if v},
                    "final": {k: v for k, v in (("PASS", fp), ("FAIL", ff)) if v}, "pending": pend or 0,
                    "defects": defects.get(b, {}), "severity": sev.get(b, {}), "overridden": ov or 0,
                    "fail_rate": round(ff / dec, 4) if dec else None, "review_rate": round(an / n, 4) if n else None,
                    "first_at": first, "last_at": last, "n_decided": dec, "defect_rate": p["p"], "ucl": p["ucl"], "lcl": p["lcl"],
                    "alert": p["p"] > p["ucl"] and len(groups) >= 2})
    return {"pbar": pc["pbar"], "batches": out, "total_batches": total, "offset": offset, "limit": limit}


@app.get("/api/stats/batch/{batch_id}")
def stats_batch(batch_id: str, user=Depends(auth.current_user)):
    with db.conn() as c:
        rows = [db.row_to_dict(r) for r in c.execute("SELECT * FROM inspections WHERE batch_id=? ORDER BY id LIMIT 5000", (batch_id,))]
    if not rows:
        raise HTTPException(404, "Không có lô này")
    s = _summ(rows); s["batch_id"] = batch_id
    return s


@app.get("/api/stats/trend")
def stats_trend(days: int | None = None, user=Depends(auth.current_user)):
    cl = {b["label"]: b for b in spc.shift_cluster()}
    where, args = "1=1", []
    if days:
        from datetime import timedelta
        where, args = "created_at>=?", [(datetime.now(ZoneInfo(config.TIMEZONE)) - timedelta(days=days)).isoformat()]
    with db.conn() as c:
        tot = c.execute(
            f"SELECT substr(created_at,1,10) d, shift, COUNT(*), SUM(final_decision='PASS'), SUM(final_decision='FAIL') FROM inspections "
            f"WHERE {where} GROUP BY d, shift ORDER BY d, shift", args).fetchall()
        cls = defaultdict(dict)
        for d, sh, k, n in c.execute(
                f"SELECT substr(i.created_at,1,10) d, i.shift, json_extract(j.value,'$.cls'), COUNT(*) FROM inspections i, json_each(i.detections) j "
                f"WHERE {where.replace('created_at', 'i.created_at')} GROUP BY 1,2,3", args):
            cls[(d, sh)][k] = n
    out = []
    for d, sh, n, fp, ff in tot:
        dec = (fp or 0) + (ff or 0)
        out.append({"day": d, "shift": sh, "total": n, "defects": cls.get((d, sh), {}), "n_defects": sum(cls.get((d, sh), {}).values()),
                    "fail_rate": round(ff / dec, 4) if dec else None, "alert": cl.get(f"{d} {sh}", {}).get("alert", False)})
    return out


# ---------------- per-image LLM analysis (legacy) ----------------
def _facts(r: dict) -> str:
    lines = [f"Ảnh #{r['id']} lô {r['batch_id']} trạm {r['station']} {r['shift']}: agent quyết định {r['auto_decision']} "
             f"({r['decision_reason']}); quyết định cuối: {r['final_decision'] or 'chờ duyệt'}"]
    for d in r["detections"]:
        lines.append(f"- {d['label_vi']} ({d['cls']}), conf {d['conf']:.2f}, vị trí {d['location']}, "
                     f"diện tích {d['area_ratio']:.1%}, mức {d['severity']}")
    return "\n".join(lines)


@app.post("/api/inspections/{iid}/analyze")
def analyze_inspection(iid: int, user=Depends(auth.current_user)):
    r = get_inspection(iid, user)
    counts = Counter(d["cls"] for d in r["detections"])
    res = analyze(dict(counts), _facts(r), f"Phân tích 1 sản phẩm, quyết định {r['auto_decision']}")
    with db.conn() as c:
        c.execute("UPDATE inspections SET llm_analysis=?, llm_source=? WHERE id=?", (res["text"], res["source"], iid))
    return res


# ---------------- settings (QC lead) ----------------
def _docs_list():
    return sorted(p.name for p in config.DOCS_DIR.glob("*") if p.suffix in (".md", ".txt", ".csv") and p.name != "API.md")


@app.get("/api/settings")
def get_settings(user=Depends(auth.require_admin)):
    d = get_detector()
    ev = config.REPORTS_DIR / "eval.json"
    return get_config(user) | {
        "model": {"file": os.path.basename(d.path) if d.path else None, "task": d.task, "classes": d.class_names,
                  "loaded_at": d.loaded_at, "is_stub": d.is_stub, "class_warning": d.class_warning},
        "thresholds": settings_store.snapshot(), "gemini_key_set": llm.enabled(), "llm": {"provider": llm.provider(), "model": llm.model_name(), "base_url": config.LLM_BASE_URL, "gemini_model": config.GEMINI_MODEL, "key_set": bool(llm._key()), "compat_key_set": bool(config.LLM_API_KEY)}, "ai_last_error": llm.last_error,
        "eval": json.loads(ev.read_text()) if ev.exists() else None, "docs": _docs_list()}


class ThresholdsIn(BaseModel):
    CONF_MIN: float | None = None
    CONF_HIGH: float | None = None
    AREA_UPGRADE: float | None = None
    BASE_SEVERITY: dict[str, str] | None = None


def _save(vals: dict, user: dict):
    try:
        old, new = settings_store.update(vals)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.audit(user["username"], "settings", "thresholds", old, new)
    return get_settings(user)


@app.put("/api/settings/thresholds")
def put_thresholds(body: ThresholdsIn, user=Depends(auth.require_admin)):
    return _save(body.model_dump(exclude_none=True), user)


class SettingsIn(ThresholdsIn):
    GEMINI_MODEL: str | None = None
    GEMINI_API_KEY: str | None = None  # write-only, never returned
    LLM_SEND_IMAGE: bool | None = None
    LLM_PROVIDER: str | None = None   # "gemini" | "openai_compat"
    LLM_BASE_URL: str | None = None
    LLM_MODEL: str | None = None
    LLM_API_KEY: str | None = None    # write-only


@app.post("/api/settings")
def save_settings(body: SettingsIn, user=Depends(auth.require_admin)):
    vals = body.model_dump(exclude_none=True)
    for k in ("GEMINI_API_KEY", "LLM_API_KEY"):
        if vals.get(k, "x") == "":
            vals.pop(k)
    return _save(vals, user)


@app.post("/api/settings/ai-test")
def ai_test(user=Depends(auth.require_admin)):
    return llm.test_connection()


@app.post("/api/settings/model")
def upload_model(file: UploadFile = File(...), user=Depends(auth.require_admin)):
    if not (file.filename or "").endswith(".pt"):
        raise HTTPException(400, "Chỉ nhận file .pt (YOLOv8 best.pt)")
    config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    dest = config.MODELS_DIR / f"{time.strftime('%Y%m%d_%H%M%S')}_best.pt"
    fd, tmp = tempfile.mkstemp(suffix=".pt", dir=config.MODELS_DIR)
    size = 0
    with os.fdopen(fd, "wb") as out:
        while chunk := file.file.read(1 << 20):
            size += len(chunk)
            if size > MAX_MODEL_BYTES:
                out.close(); os.remove(tmp)
                raise HTTPException(413, "File model > 200 MB")
            out.write(chunk)
    old = get_detector().name
    try:
        os.replace(tmp, dest)
        detector_mod.load_new_model(str(dest))  # validate + warm up before swapping (keeps old on failure)
    except Exception as e:
        dest.unlink(missing_ok=True)
        msg = str(e).replace(str(config.BASE_DIR), "").split("\n")[0][:200]
        raise HTTPException(400, f"Không nạp được model, vẫn giữ model cũ: {type(e).__name__}: {msg}")
    config.MODEL_PATH = str(dest)
    with db.conn() as c:  # remembered across restarts
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('MODEL_PATH',?)", (json.dumps(str(dest)),))
    d = get_detector()
    d.name = f"YOLO ({dest.name}, upload {file.filename})"
    db.audit(user["username"], "model_upload", dest.name, old, {"classes": d.class_names, "task": d.task})
    return get_settings(user)


@app.post("/api/settings/docs")
def upload_doc(file: UploadFile = File(...), user=Depends(auth.require_admin)):
    name = os.path.basename(file.filename or "")
    if not name.lower().endswith((".md", ".txt", ".csv")):
        raise HTTPException(400, "Chỉ nhận .md / .txt / .csv")
    raw = file.file.read(MAX_DOC_BYTES + 1)
    if len(raw) > MAX_DOC_BYTES:
        raise HTTPException(413, "Tài liệu > 1 MB")
    safe = "".join(ch for ch in name if ch.isalnum() or ch in "._-")
    if not (safe.startswith(("sop", "fmea"))):
        safe = "uploaded_" + safe
    (config.DOCS_DIR / safe).write_bytes(raw)
    db.audit(user["username"], "doc_upload", safe)
    return {"saved": f"docs/{safe}", "docs": _docs_list()}


@app.get("/api/audit")
def audit_log(limit: int = 100, user=Depends(auth.require_admin)):
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (min(limit, 1000),))]


@app.get("/api/health")
def health():
    d = get_detector()
    return {"ok": True, "detector": d.name, "is_stub": d.is_stub}


from .routes_ops import router as ops_router  # noqa: E402

app.include_router(ops_router)
from .routes_replay import router as replay_router  # noqa: E402

app.include_router(replay_router)
from .routes_reports import router as reports_router  # noqa: E402

app.include_router(reports_router)
app.mount("/", StaticFiles(directory=str(config.BASE_DIR / "static"), html=True), name="static")
