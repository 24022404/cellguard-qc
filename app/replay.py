"""Chu kỳ dữ liệu vận hành: xóa HẾT dữ liệu vận hành (kể cả quyết định duyệt của trưởng QC), nạp lại lịch sử nền,
rồi phát tiếp kịch bản theo đồng hồ thật (vài giây một mục) qua SSE /api/stream/inspections.

Tự đặt lại: mặc định TẮT. Chu kỳ mặc định 3 giờ, chỉnh trong Cài đặt. Nút "Chạy lại từ đầu" cho trưởng QC.
Ảnh: lấy từ data/demo_images/ (ảnh pin thật BatterySurAD). Không có ảnh -> không phát ảnh, chỉ phát rung động máy."""
import importlib.util, json, logging, os, sys, threading, time, uuid
from datetime import datetime

import numpy as np

from . import config, db, events
from .inspection_service import TZ, get_row, set_station_signal, shift_of
from .storage import storage

log = logging.getLogger("replay")
STEP_S = float(os.getenv("REPLAY_STEP_S", "6"))
MAX_POOL = int(os.getenv("REPLAY_POOL", "60"))
WIPE_TABLES = ["inspections", "material_lots", "lot_genealogy", "machines", "vibration_samples", "prod_lines",
               "orders", "bom", "plans", "agent_runs", "audit_log", "station_state"]
LOCK = threading.RLock()
S = {"pool": None, "det": None, "step": 0, "next_at": 0.0, "last_reset": None, "started": False, "images": 0}
_seed = None


def seed_mod():
    global _seed
    if _seed is None:
        p = config.BASE_DIR / "scripts" / "seed_demo.py"
        spec = importlib.util.spec_from_file_location("qc_seed_demo", p)
        _seed = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_seed)
    return _seed


# ---- persisted settings (settings table; not wiped by a reset)
def _get(key, default):
    with db.conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    try:
        return json.loads(r["value"]) if r else default
    except Exception:
        return default


def _set(key, val):
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, json.dumps(val)))


def auto_enabled() -> bool:
    return bool(_get("replay_auto", False))


def cycle_hours() -> float:
    return float(_get("replay_hours", 3.0))


def configure(auto=None, hours=None):
    if hours is not None:
        hours = float(hours)
        if not 0.05 <= hours <= 168:
            raise ValueError("Chu kỳ phải từ 0,05 đến 168 giờ")
        _set("replay_hours", hours)
    if auto is not None:
        _set("replay_auto", bool(auto))
        if auto:  # bật tự đặt lại: đếm chu kỳ từ lúc bật để không reset bất ngờ
            _set("replay_cycle_start", time.time())


def status() -> dict:
    start = _get("replay_cycle_start", None)
    hrs, auto = cycle_hours(), auto_enabled()
    nxt = (start + hrs * 3600) if (auto and start) else None
    return {"auto": auto, "cycle_hours": hrs, "cycle_start": start and datetime.fromtimestamp(start, TZ).isoformat(timespec="seconds"),
            "next_reset_at": nxt and datetime.fromtimestamp(nxt, TZ).isoformat(timespec="seconds"),
            "seconds_to_reset": nxt and max(0, int(nxt - time.time())), "step": S["step"], "step_seconds": STEP_S,
            "images": S["images"], "has_images": S["images"] > 0,
            "last_reset": S["last_reset"]}


# ---- wipe + history
def wipe():
    with db.conn() as c:
        files = [r["image_file"] for r in c.execute("SELECT image_file FROM inspections")]
        for t in WIPE_TABLES:
            c.execute(f"DELETE FROM {t}")
        c.execute("DELETE FROM settings WHERE key='supervisor_seen_alerts'")
    for f in files:
        (config.IMAGE_DIR / f).unlink(missing_ok=True)
    return len(files)


def _load_pool():
    sd = seed_mod()
    pool, det = sd.load_pool(MAX_POOL)
    S["pool"], S["det"], S["images"] = pool, det, len(pool or [])
    sd.load_pool = lambda m, _p=(pool, det): _p  # history seeding reuses the same pool (model runs once)


def reset_cycle(user="system", reason="manual"):
    with LOCK:
        n = wipe()
        _load_pool()
        sd = seed_mod()
        rows = sd.seed_inspections(MAX_POOL)
        sd.seed_materials_and_plan()
        sd.seed_vibration()
        S["step"], S["next_at"] = 0, time.time() + STEP_S
        _set("replay_cycle_start", time.time())
        S["last_reset"] = db.now_iso()
        db.audit(user, "replay_reset", "operational_data", {"removed_images": n}, {"history_rows": rows, "reason": reason})
        events.publish("reset", {"at": S["last_reset"], "reason": reason})
        log.info("replay: reset by %s (%s): %d images removed, %d history rows", user, reason, n, rows)


# ---- playback
def _vib_sample(c, mach, n, fs=1000.0):
    sd = seed_mod()
    t = np.arange(int(fs)) / fs
    sig = 0.5 * np.sin(2 * np.pi * 25 * t + sd.np_rng.uniform(0, 6.28)) + 0.15 * np.sin(2 * np.pi * 50 * t)
    sig += sd.np_rng.normal(0, 0.12, t.size)
    if mach == "M-QC02":
        sig += min(0.9, 0.3 + 0.03 * n) * np.sin(2 * np.pi * 87 * t) * (1 + 0.5 * np.sin(2 * np.pi * 25 * t))
    c.execute("INSERT INTO vibration_samples(machine,t,fs,signal,is_demo) VALUES(?,?,?,?,1)",
              (mach, db.now_iso(), fs, json.dumps([round(float(v), 4) for v in sig])))


def _batch_for(step):
    k = step // 60
    bad = k % 2 == 0  # lô 09, 11, ...: dùng lô màng nhôm AL-2412-03 (nghi lỗi), trạm QC-02
    b = f"PB2412-{9 + k:02d}"
    p = 0.55 if (bad and step % 60 >= 20) else 0.10
    return (b, "QC-02", "AL-2412-03", "M-QC02", p) if bad else (b, "QC-01", "AL-2412-01", "M-QC01", p)


def _step():
    sd = seed_mod()
    i = S["step"]
    S["step"] += 1
    b, st, al, mach, p = _batch_for(i)
    with db.conn() as c:
        if i % 60 == 0:
            for lot in (al, "EC-2412-01", "ELY-2412-01"):
                c.execute("INSERT INTO lot_genealogy(batch_id,material_lot,machine,station,shift,is_demo) VALUES(?,?,?,?,?,1)",
                          (b, lot, mach, st, shift_of(datetime.now(TZ))))
        if i % 5 == 0:
            for m in ("M-QC01", "M-QC02", "M-QC03"):
                _vib_sample(c, m, i // 5)
    pool = S["pool"]
    if not pool:
        return
    want_defect = sd.rnd.random() < p
    it = sd.pick(pool, want_defect, sd.rnd.random() < 0.45)
    if it:
        w, h, img_bytes, dets, kind = it["w"], it["h"], it["img_bytes"], it["dets"], it["source"]
        det = S["det"]
        detector = det.name if kind == "model" else (sd.LBL_GT if kind == "gt" else "ẢNH TỐT (thư mục ok/, ảnh thật)")
        tag = ""
    else:  # không có ảnh khớp kịch bản: ảnh thật + nhãn gán, ghi rõ
        it = min(pool, key=lambda x: x["used"])
        w, h, img_bytes = it["w"], it["h"], it["img_bytes"]
        dets = sd.enrich(sd.planted_dets(b, 1 if want_defect else 0, w, h), w, h)
        detector, tag = sd.LBL_PLANTED, "[mô phỏng gán nhãn] "
    it["used"] += 1
    dec, reason = sd.decide(dets)
    status = {"PASS": "PASS", "FAIL": "FAIL", "NEEDS_REVIEW": "PENDING_REVIEW"}[dec]
    final = dec if dec != "NEEDS_REVIEW" else None
    signal = {"PASS": "RELEASE", "FAIL": "HOLD", "NEEDS_REVIEW": "HOLD"}[dec]
    fname = f"live_{uuid.uuid4().hex}.jpg"
    storage.put(fname, img_bytes)
    now = datetime.now(TZ)
    trace = [{"node": n, "ms": 0, "summary": s} for n, s in
             [("detect", f"{len(dets)} phát hiện ({detector})"), ("classify", "-"), ("decide", f"{dec}: {reason}"),
              ("route", "-> hitl" if dec == "NEEDS_REVIEW" else "-> finalize"),
              ("hitl" if dec == "NEEDS_REVIEW" else "finalize", "-")]]
    with db.conn() as c:
        cur = c.execute("""INSERT INTO inspections(batch_id,station,image_file,orig_name,width,height,created_at,shift,created_by,
                           detector,detections,auto_decision,decision_reason,status,final_decision,explanation,latency_ms,
                           agent_trace,station_signal,fail_safe,is_demo,machine)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,0,?)""",
                        (b, st, fname, it["name"], w, h, now.isoformat(timespec="seconds"), shift_of(now), f"camera:{st}",
                         detector, json.dumps(dets), dec, reason, status, final, f"{tag}{reason}",
                         it.get("ms", 0.0), json.dumps(trace, ensure_ascii=False), signal, mach))
        iid = cur.lastrowid
    set_station_signal(st, iid, signal)
    row = get_row(iid)
    events.publish("inspection", row)
    try:
        from .agent import supervisor
        supervisor.notify_inspection(row)
    except Exception as e:
        log.warning("supervisor notify failed: %s", e)


def _loop():
    while True:
        time.sleep(1)
        try:
            with LOCK:
                st = _get("replay_cycle_start", None)
                if auto_enabled() and st and time.time() >= st + cycle_hours() * 3600:
                    reset_cycle("system", "auto")
                elif time.time() >= S["next_at"]:
                    S["next_at"] = time.time() + STEP_S
                    _step()
        except Exception as e:
            log.exception("replay loop error: %s", e)


def start():
    if S["started"]:
        return
    S["started"] = True
    with db.conn() as c:
        empty = c.execute("SELECT COUNT(*) FROM inspections").fetchone()[0] == 0
    if empty:
        reset_cycle("system", "first_start")
    else:
        _load_pool()
        if _get("replay_cycle_start", None) is None:
            _set("replay_cycle_start", time.time())
        S["next_at"] = time.time() + STEP_S
    threading.Thread(target=_loop, daemon=True, name="replay").start()
