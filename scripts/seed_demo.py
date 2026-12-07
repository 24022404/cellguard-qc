"""Seed SIMULATED demo data (is_demo=1): 8 batches × 30 cells over 3 shifts, lot genealogy, material lots,
machines with vibration signals (one bearing fault at 87 Hz), production lines, orders and BOM.

Planted anomalies (for the acceptance checks):
  * PB2412-06 and PB2412-07 use aluminium-film lot AL-2412-03 -> high defect rate (trace must rank it first)
  * defects concentrate in grid cell 2 (top-right) -> location cluster
  * machine M-QC02 (station QC-02) has a growing bearing-fault peak at 87 Hz -> maintenance alert

Inspection images:
  * data/demo_images/ has photos (e.g. BatterySurAD test split) -> real photos are used.
      - models/best.pt (or the model uploaded in Settings) loads -> boxes/decisions come from the REAL detector;
      - else YOLO label .txt next to the image or in labels/ -> the dataset's own ground-truth boxes;
      - data/demo_images/ok/ -> known-good photos (PASS, no boxes).
    Images are chosen so each lot keeps its planted defect rate. When no honest image fits a slot, a real photo is
    used with a planted label and the record is marked 'MÔ PHỎNG GÁN NHÃN' (never presented as model output).
  * folder empty -> procedurally drawn pouch cells, labelled 'SEED (dữ liệu mô phỏng, ảnh vẽ)'.

Usage: python scripts/seed_demo.py [--reset] [--max-images N]   (--reset deletes only rows with is_demo=1)
"""
import json, argparse, io, json, os, random, sys, time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageOps  # noqa: E402

from app import config, db  # noqa: E402
from app.decision import decide, enrich  # noqa: E402
from app.inspection_service import TZ, shift_of  # noqa: E402

DEMO_TABLES = ["inspections", "material_lots", "lot_genealogy", "machines", "vibration_samples", "prod_lines", "orders", "bom"]
W, H = 480, 320
rnd = random.Random(42)
np_rng = np.random.default_rng(42)

BATCHES = {  # batch: (defect prob, station, al_film lot, electrode lot, machine)
    "PB2412-01": (0.12, "QC-01", "AL-2412-01", "EC-2412-01", "M-QC01"),
    "PB2412-02": (0.10, "QC-03", "AL-2412-01", "EC-2412-02", "M-QC03"),
    "PB2412-03": (0.14, "QC-01", "AL-2412-02", "EC-2412-01", "M-QC01"),
    "PB2412-04": (0.12, "QC-03", "AL-2412-02", "EC-2412-02", "M-QC03"),
    "PB2412-05": (0.10, "QC-01", "AL-2412-01", "EC-2412-02", "M-QC01"),
    "PB2412-06": (0.60, "QC-02", "AL-2412-03", "EC-2412-01", "M-QC02"),
    "PB2412-07": (0.45, "QC-02", "AL-2412-03", "EC-2412-02", "M-QC02"),
    "PB2412-08": (0.12, "QC-03", "AL-2412-02", "EC-2412-01", "M-QC03"),
}
CLS_W = {"pouch_scratch": 4, "pouch_dent": 2, "pouch_fold": 3, "pouch_contamination": 2}


def reset():
    with db.conn() as c:
        # the big simulated set (sim_set='big', scripts/seed_big.py) is NOT touched here and shares these image files
        files = [r["image_file"] for r in c.execute("SELECT image_file FROM inspections WHERE is_demo=1 AND sim_set IS NULL")]
        for t in DEMO_TABLES:
            c.execute(f"DELETE FROM {t} WHERE is_demo=1" + (" AND sim_set IS NULL" if t == "inspections" else ""))
        used = {r[0] for r in c.execute("SELECT DISTINCT image_file FROM inspections")}
        files = [f for f in files if f not in used]
        c.execute("DELETE FROM settings WHERE key='supervisor_seen_alerts'")
    for f in files:
        (config.IMAGE_DIR / f).unlink(missing_ok=True)
    print(f"reset: removed demo rows and {len(files)} demo images")


DEMO_IMG_DIR = Path(os.getenv("DEMO_IMAGES_DIR") or config.DATA_DIR / "demo_images")
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MAX_SIDE = 640
# BatterySurAD class order used by notebooks/battery_defects_to_kaggle.ipynb (overridden by data.yaml if present)
GT_NAMES = ["pouch_scratch", "pouch_contamination", "pouch_fold", "pouch_dent"]
LBL_SYNTH = "SEED (dữ liệu mô phỏng, ảnh vẽ)"
LBL_PLANTED = "MÔ PHỎNG GÁN NHÃN (ảnh thật, nhãn không do model)"
LBL_GT = "NHÃN GỐC DATASET (ảnh thật, chưa chạy model)"


# ---------------------------------------------------------------- real photos from data/demo_images/
def _gt_names():
    for y in (DEMO_IMG_DIR / "data.yaml", DEMO_IMG_DIR.parent / "data.yaml"):
        if y.exists():
            try:
                import yaml
                n = yaml.safe_load(y.read_text(encoding="utf-8")).get("names")
                return [n[k] for k in sorted(n)] if isinstance(n, dict) else list(n)
            except Exception:
                pass
    return GT_NAMES


def _read_gt(img_path: Path, w, h, names):
    """YOLO label (box or polygon) next to the image, in labels/ or ../labels/. None = no label file."""
    cands = [img_path.with_suffix(".txt"), DEMO_IMG_DIR / "labels" / (img_path.stem + ".txt"),
             img_path.parent.parent / "labels" / (img_path.stem + ".txt")]
    parts = list(img_path.with_suffix(".txt").parts)
    if "images" in parts:  # YOLO layout .../images/test/x.jpg -> .../labels/test/x.txt
        k = len(parts) - 1 - parts[::-1].index("images")
        cands.append(Path(*parts[:k], "labels", *parts[k + 1:]))
    lab = next((c for c in cands if c.exists()), None)
    if lab is None:
        return None
    dets = []
    for line in lab.read_text().split("\n"):
        v = line.split()
        if len(v) < 5:
            continue
        k, xs = int(float(v[0])), [float(x) for x in v[1:]]
        cls = names[k] if 0 <= k < len(names) else str(k)
        if len(xs) == 4:  # cx cy w h
            cx, cy, bw, bh = xs
            box, poly = [(cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h], None
        else:
            pts = [[xs[i] * w, xs[i + 1] * h] for i in range(0, len(xs) - 1, 2)]
            box = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
            poly = [[round(x, 1), round(y, 1)] for x, y in pts[:: max(1, len(pts) // 60)]]
        dets.append({"cls": cls, "conf": 1.0, "box": [round(x, 1) for x in box], "polygon": poly})
    return dets


def real_detector():
    from app.detector import get_detector
    d = get_detector()
    return None if getattr(d, "is_stub", True) else d


def load_pool(max_images: int):
    """Real photos. Each item: img, w, h, source ('model' | 'gt' | 'ok' | None), raw dets (or None)."""
    if not DEMO_IMG_DIR.exists():
        return [], None
    files = sorted(p for p in DEMO_IMG_DIR.rglob("*") if p.suffix.lower() in IMG_EXT and p.is_file())
    if not files:
        return [], None
    rnd.shuffle(files)
    files = files[:max_images]
    det = real_detector()
    names = _gt_names()
    pool = []
    print(f"demo_images: {len(files)} ảnh thật" + (f", chạy model {det.name} ..." if det else
                                                   " (chưa có model best.pt -> dùng nhãn gốc nếu có)"))
    for i, f in enumerate(files):
        try:
            img = ImageOps.exif_transpose(Image.open(f)).convert("RGB")
        except Exception as e:
            print(f"  bỏ qua {f.name}: {e}")
            continue
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        w, h = img.size
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=90)
        raw_bytes = buf.getvalue()
        is_ok = "ok" in {x.lower() for x in f.relative_to(DEMO_IMG_DIR).parts[:-1]}
        item = {"name": f.name, "img_bytes": raw_bytes, "w": w, "h": h, "source": None, "raw": None, "used": 0}
        if det:
            t = time.perf_counter()
            item.update(source="model", raw=det.predict(img, raw_bytes),
                        ms=round((time.perf_counter() - t) * 1000, 1))
            if (i + 1) % 20 == 0:
                print(f"  {i + 1}/{len(files)}")
        elif is_ok:
            item.update(source="ok", raw=[])
        else:
            gt = _read_gt(f, w, h, names)
            if gt is not None:
                item.update(source="gt", raw=gt)
        if item["raw"] is not None:
            item["dets"] = enrich(item["raw"], w, h)
        pool.append(item)
    return pool, det


def pick(pool, want_defect: bool, want_cell2: bool):
    """Least-used honest image whose (model / GT) result matches the planted scenario, else None."""
    c = [p for p in pool if p["source"] and bool(p["dets"]) == want_defect]
    if want_defect and want_cell2:
        c2 = [p for p in c if any(d["grid_cell"] == 2 for d in p["dets"])]
        c = c2 or c
    if not c:
        return None
    m = min(p["used"] for p in c)
    return rnd.choice([p for p in c if p["used"] == m])


# ---------------------------------------------------------------- synthetic fallback (no photos at all)
def fake_det(cls, cell, w=W, h=H):
    r, c_ = divmod(cell, 3)
    bw, bh = rnd.uniform(0.04, 0.12) * w, rnd.uniform(0.04, 0.12) * h
    x1 = rnd.uniform(c_ * w / 3, (c_ + 1) * w / 3 - bw)
    y1 = rnd.uniform(r * h / 3, (r + 1) * h / 3 - bh)
    conf = rnd.choice([rnd.uniform(0.62, 0.97)] * 4 + [rnd.uniform(0.3, 0.59)])
    return {"cls": cls, "conf": round(conf, 3), "box": [round(x1, 1), round(y1, 1), round(x1 + bw, 1), round(y1 + bh, 1)],
            "polygon": None}


def render(dets) -> bytes:
    """Procedural pouch cell: aluminium-laminate body with gradient + brushed texture, sealed edge, two tabs."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    bg = 30 + 10 * (yy / H)
    img = np.stack([bg, bg + 2, bg + 6], -1)
    x0, y0, x1, y1 = 34, 34, W - 34, H - 16
    body = (xx >= x0) & (xx < x1) & (yy >= y0) & (yy < y1)
    seal = body & ~((xx >= x0 + 14) & (xx < x1 - 14) & (yy >= y0 + 16) & (yy < y1 - 10))
    g = 150 + 45 * np.cos((xx - W * 0.35) / W * 2.4) * np.cos((yy - H * 0.3) / H * 1.6)  # soft specular sheen
    g += np_rng.normal(0, 3.0, (H, W)).cumsum(1) / 40  # horizontal brushed streaks
    g += np_rng.normal(0, 2.5, (H, W))
    pg = np.clip(g, 90, 235)
    for k, tint in enumerate((0, 2, 6)):
        img[..., k] = np.where(body, pg + tint, img[..., k])
    sg = pg * 0.86 + 8 * np.sin(xx / 2.2) * np.sin(yy / 2.2)  # crimped seal pattern
    for k, tint in enumerate((0, 2, 5)):
        img[..., k] = np.where(seal, sg + tint, img[..., k])
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    for xa, col in ((W // 2 - 95, (196, 200, 204)), (W // 2 + 45, (176, 132, 92))):  # Al tab, Ni-plated Cu tab
        d.rectangle([xa, 4, xa + 50, y0 + 6], fill=col)
        d.rectangle([xa - 4, y0 - 8, xa + 54, y0 + 2], fill=(222, 206, 120))  # tab sealant film
    d.rounded_rectangle([x0, y0, x1, y1], 6, outline=(120, 124, 130), width=1)
    for x in dets:
        bx1, by1, bx2, by2 = x["box"]
        cx, cy = (bx1 + bx2) / 2, (by1 + by2) / 2
        if x["cls"] == "pouch_scratch":
            pts = [(bx1 + (bx2 - bx1) * t, by1 + (by2 - by1) * t + rnd.uniform(-1.5, 1.5)) for t in np.linspace(0, 1, 8)]
            d.line(pts, fill=(96, 98, 102), width=2)
            d.line([(px + 1, py + 1) for px, py in pts], fill=(225, 228, 232), width=1)
        elif x["cls"] == "pouch_dent":
            for r_ in range(6, 0, -1):
                f = r_ / 6
                s = int(120 + 60 * (1 - f))
                d.ellipse([cx - (bx2 - bx1) / 2 * f, cy - (by2 - by1) / 2 * f, cx + (bx2 - bx1) / 2 * f,
                           cy + (by2 - by1) / 2 * f], fill=(s, s + 2, s + 5))
        elif x["cls"] == "pouch_fold":
            d.line([bx1, by2, bx2, by1], fill=(110, 112, 118), width=3)
            d.line([bx1 + 3, by2, bx2 + 3, by1], fill=(232, 234, 238), width=2)
        else:
            for _ in range(5):
                r_ = rnd.uniform(2, max(3, (bx2 - bx1) / 4))
                px, py = rnd.uniform(bx1, bx2), rnd.uniform(by1, by2)
                d.ellipse([px - r_, py - r_ * 0.8, px + r_, py + r_ * 0.8], fill=(62, 54, 40))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def planted_dets(b, n, w, h):
    raw = []
    for _ in range(n):
        cls = rnd.choices(list(CLS_W), weights=list(CLS_W.values()))[0]
        if b in ("PB2412-06", "PB2412-07"):
            cls = rnd.choice(["pouch_fold", "pouch_fold", "pouch_dent", "pouch_scratch"])
        cell = 2 if rnd.random() < 0.45 else rnd.randrange(9)
        raw.append(fake_det(cls, cell, w, h))
    return raw


def seed_inspections(max_images=120):
    pool, det = load_pool(max_images)
    start = datetime.now(TZ).replace(minute=0, second=0, microsecond=0) - timedelta(hours=46)
    rows, stats = 0, {}
    with db.conn() as c:
        for bi, (b, (p, st, al, ec, mach)) in enumerate(BATCHES.items()):
            t0 = start + timedelta(hours=bi * 5.5)
            for i in range(30):
                t = t0 + timedelta(minutes=i * 10)
                want_defect = rnd.random() < p
                n_def = rnd.choice([1, 1, 2]) if want_defect else 0
                want_cell2 = rnd.random() < 0.45
                it = pick(pool, want_defect, want_cell2) if pool else None
                if it:  # honest: boxes/decision come from the model (or the dataset's own labels)
                    it["used"] += 1
                    w, h, img_bytes, dets = it["w"], it["h"], it["img_bytes"], it["dets"]
                    n_raw = len(it["raw"])
                    detector = det.name if it["source"] == "model" else (
                        LBL_GT if it["source"] == "gt" else "ẢNH TỐT (thư mục ok/, ảnh thật)")
                    tag, kind = "", it["source"]
                    det_ms = it.get("ms", 0.0)
                elif pool:  # real photo but the planted label contradicts / no matching image: say so
                    it = min(pool, key=lambda x: x["used"])
                    it["used"] += 1
                    w, h, img_bytes = it["w"], it["h"], it["img_bytes"]
                    raw = planted_dets(b, n_def, w, h)
                    n_raw, dets = len(raw), enrich(raw, w, h)
                    detector, tag, kind, det_ms = LBL_PLANTED, "[mô phỏng gán nhãn] ", "planted", 0.0
                else:  # no photos at all: drawn pouch cell
                    w, h = W, H
                    raw = planted_dets(b, n_def, w, h)
                    n_raw, dets = len(raw), enrich(raw, w, h)
                    img_bytes = render(dets)
                    detector, tag, kind, det_ms = LBL_SYNTH, "[mô phỏng] ", "synthetic", 58.0
                stats.setdefault(b, {}).setdefault(kind, 0)
                stats[b][kind] += 1
                dec, reason = decide(dets)
                status = {"PASS": "PASS", "FAIL": "FAIL", "NEEDS_REVIEW": "PENDING_REVIEW"}[dec]
                final, reviewer, signal = (dec if dec != "NEEDS_REVIEW" else None), None, \
                    {"PASS": "RELEASE", "FAIL": "HOLD", "NEEDS_REVIEW": "HOLD"}[dec]
                if dec == "NEEDS_REVIEW":  # lịch sử nền: mọi ca mơ hồ/nghiêm trọng đã được duyệt -> hàng chờ khởi động trống
                    final = "FAIL" if rnd.random() < 0.7 else "PASS"
                    status, reviewer, signal = "REVIEWED", "lead", ("REJECT" if final == "FAIL" else "RELEASE")
                fname = f"demo_{b}_{i:02d}.jpg"
                (config.IMAGE_DIR / fname).write_bytes(img_bytes)
                orig = it["name"] if it else fname
                trace = [{"node": n, "ms": ms, "summary": s} for n, ms, s in
                         [("detect", det_ms, f"{n_raw} phát hiện thô ({detector})"), ("classify", 0.3, "seed"),
                          ("decide", 0.1, f"{dec}: {reason}"),
                          ("route", 0.0, "-> hitl" if dec == "NEEDS_REVIEW" else "-> finalize"),
                          ("hitl" if dec == "NEEDS_REVIEW" else "finalize", 0.1, "seed")]]
                c.execute("""INSERT INTO inspections(batch_id,station,image_file,orig_name,width,height,created_at,shift,created_by,
                             detector,detections,auto_decision,decision_reason,status,final_decision,reviewer,reviewed_at,
                             explanation,latency_ms,agent_trace,station_signal,fail_safe,is_demo)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,1)""",
                          (b, st, fname, orig, w, h, t.isoformat(timespec="seconds"), shift_of(t), "seed",
                           detector, json.dumps(dets), dec, reason, status, final, reviewer,
                           t.isoformat(timespec="seconds") if reviewer else None, f"{tag}{reason}",
                           round(det_ms + rnd.uniform(5, 30), 1), json.dumps(trace, ensure_ascii=False), signal))
                rows += 1
            for lot in (al, ec, "ELY-2412-01"):
                c.execute("INSERT INTO lot_genealogy(batch_id,material_lot,machine,station,shift,is_demo) VALUES(?,?,?,?,?,1)",
                          (b, lot, mach, st, shift_of(t0)))
    names = {"model": "model thật", "gt": "nhãn gốc dataset", "ok": "ảnh tốt ok/", "planted": "mô phỏng gán nhãn",
             "synthetic": "ảnh vẽ mô phỏng"}
    tot = {}
    for b, s in stats.items():
        for k, v in s.items():
            tot[k] = tot.get(k, 0) + v
    print("nguồn ảnh/nhãn: " + ", ".join(f"{names[k]} {v}" for k, v in tot.items()))
    if not pool:
        print(f"  (chưa có ảnh thật trong {DEMO_IMG_DIR} -> dùng ảnh vẽ mô phỏng; xem README mục 'Ảnh demo thật')")
    elif tot.get("planted"):
        print("  Bản ghi 'mô phỏng gán nhãn' = ảnh thật nhưng kết quả được gán để giữ kịch bản (tỉ lệ lỗi theo lô).\n"
              "  Thêm ảnh pin không lỗi vào data/demo_images/ok/ hoặc gắn best.pt để giảm số bản ghi này.")
    return rows


def seed_materials_and_plan():
    lots = [("AL-2412-01", "al_film", "NCC Màng A", 100), ("AL-2412-02", "al_film", "NCC Màng A", 110),
            ("AL-2412-03", "al_film", "NCC Màng B", 120), ("EC-2412-01", "electrode", "NCC Điện cực C", 5200),
            ("EC-2412-02", "electrode", "NCC Điện cực C", 5000), ("ELY-2412-01", "electrolyte", "NCC Điện giải D", 600)]
    d0 = datetime.now(TZ).date()
    with db.conn() as c:
        for i, (lot, typ, sup, qty) in enumerate(lots):
            c.execute("INSERT OR REPLACE INTO material_lots(lot_id,type,supplier,received,qty,reserved,quarantined,is_demo) "
                      "VALUES(?,?,?,?,?,?,0,1)", (lot, typ, sup, str(d0 - timedelta(days=10 - i)), qty, 0))
        for line, cap, mw in [("L1", 120, [{"start_h": 20, "end_h": 22}]), ("L2", 100, []),
                              ("L3", 110, [{"start_h": 40, "end_h": 43}])]:
            c.execute("INSERT OR REPLACE INTO prod_lines(line,capacity_per_h,maintenance,is_demo) VALUES(?,?,?,1)",
                      (line, cap, json.dumps(mw)))
        orders = [("ORD-01", 900, 8, 3), ("ORD-02", 700, 10, 2), ("ORD-03", 1200, 18, 2), ("ORD-04", 600, 6, 1),
                  ("ORD-05", 800, 12, 3), ("ORD-06", 1000, 22, 1), ("ORD-07", 500, 9, 2), ("ORD-08", 900, 26, 1),
                  ("ORD-09", 700, 16, 2), ("ORD-10", 600, 24, 1)]
        for o in orders:
            c.execute("INSERT OR REPLACE INTO orders(order_id,qty,due_h,priority,is_demo) VALUES(?,?,?,?,1)", o)
        for typ, per in [("al_film", 0.03), ("electrode", 1.0), ("electrolyte", 0.06)]:
            c.execute("INSERT OR REPLACE INTO bom(material_type,qty_per_cell,is_demo) VALUES(?,?,1)", (typ, per))


def seed_vibration(n_samples=30, fs=1000.0):
    t = np.arange(int(fs)) / fs
    start = datetime.now(TZ) - timedelta(hours=n_samples)
    with db.conn() as c:
        for mach, st, faulty in [("M-QC01", "QC-01", False), ("M-QC02", "QC-02", True), ("M-QC03", "QC-03", False)]:
            c.execute("INSERT OR REPLACE INTO machines(machine,station,rpm_hz,fault_hz,is_demo) VALUES(?,?,?,?,1)",
                      (mach, st, 25.0, 87.0))
            for k in range(n_samples):
                sig = 0.5 * np.sin(2 * np.pi * 25 * t + np_rng.uniform(0, 6.28)) + 0.15 * np.sin(2 * np.pi * 50 * t)
                sig += np_rng.normal(0, 0.12, t.size)
                if faulty and k >= 15:  # bearing fault grows over the last 15 samples
                    a = 0.05 * (k - 14)
                    sig += a * np.sin(2 * np.pi * 87 * t) * (1 + 0.5 * np.sin(2 * np.pi * 25 * t))
                ts = (start + timedelta(hours=k)).isoformat(timespec="seconds")
                c.execute("INSERT INTO vibration_samples(machine,t,fs,signal,is_demo) VALUES(?,?,?,?,1)",
                          (mach, ts, fs, json.dumps([round(float(v), 4) for v in sig])))


def seed_audit_history():
    """Operating history for the audit log (only if the log is empty)."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    with db.conn() as c:
        if c.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]:
            return
        now = datetime.now(ZoneInfo(config.TIMEZONE))
        ev = [(5.2, "lead", "settings", "thresholds", {"CONF_MIN": 0.2}, {"CONF_MIN": 0.25}),
              (4.1, "lead", "doc_upload", "sop_pouch_qc.md", None, None),
              (3.3, "lead", "hitl_review", "12", {"status": "PENDING_REVIEW", "final": None}, {"status": "REVIEWED", "final": "FAIL"}),
              (2.6, "lead", "plan_approved", "1", "PROPOSED", "APPROVED"),
              (1.4, "lead", "hitl_review", "27", {"status": "PENDING_REVIEW", "final": None}, {"status": "REVIEWED", "final": "PASS"}),
              (0.8, "lead", "settings", "thresholds", {"CONF_HIGH": 0.55}, {"CONF_HIGH": 0.6})]
        for days, u, a, t, o, n in ev:
            enc = lambda v: v if v is None or isinstance(v, str) else json.dumps(v, ensure_ascii=False)
            c.execute("INSERT INTO audit_log(at,user,action,target,old,new) VALUES(?,?,?,?,?,?)",
                      ((now - timedelta(days=days)).isoformat(timespec="seconds"), u, a, t, enc(o), enc(n)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="delete previous demo rows (is_demo=1) first")
    ap.add_argument("--max-images", type=int, default=120, help="số ảnh thật tối đa lấy từ data/demo_images/")
    a = ap.parse_args()
    db.init()
    from app import settings_store
    settings_store.load()  # same thresholds + uploaded MODEL_PATH as the running app
    if a.reset:
        reset()
    n = seed_inspections(a.max_images)
    seed_materials_and_plan()
    seed_vibration()
    seed_audit_history()
    print(f"seeded {n} demo inspections, {len(BATCHES)} batches, 6 material lots, 3 machines × 30 vibration samples, "
          f"3 lines, 10 orders (all is_demo=1, SIMULATED)")


if __name__ == "__main__":
    main()
