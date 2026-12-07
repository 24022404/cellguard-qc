"""Seed a LARGE SIMULATED dataset (default 20,000 inspection records) for scale/benchmark demos.

 * Deterministic: same --seed and same --end give identical rows (python random only, no wall-clock in the data).
 * Every row: is_demo=1, sim_set='big', detector 'MÔ PHỎNG-BIG ...' -> the UI shows a "mô phỏng" badge.
 * Never touches real rows or the small demo set (seed_demo.py). Re-run with --reset to replace only sim_set='big'.
 * Images are NOT generated: rows reuse existing photos already stored by the app (data/images/*).
 * Many lots/shifts/stations/machines/work orders. Planted anomalies (so analytics have something honest to find):
     - one aluminium-film lot (ALB-2501-BAD) used by ~15 consecutive batches -> high defect rate (trace must rank it 1st)
     - machine M-QC02 degrades in the last 6 days -> more defects, concentrated in grid cell 2
     - Ca 2 (14-22) at QC-03 drifts up in the last 5 days -> shift cluster
Usage: python scripts/seed_big.py [--n 20000] [--seed 42] [--days 30] [--end YYYY-MM-DD] [--reset]
"""
import argparse, json, random, sys, time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, db  # noqa: E402
from app.decision import decide, enrich  # noqa: E402
from app.inspection_service import TZ, shift_of  # noqa: E402

LABEL = "MÔ PHỎNG-BIG (dữ liệu giả lập, không phải kết quả model thật)"
STATIONS = {"QC-01": ["M-QC01", "M-QC01B"], "QC-02": ["M-QC02", "M-QC02B"], "QC-03": ["M-QC03", "M-QC03B"]}
CLS_W = {"pouch_scratch": 4, "pouch_dent": 2, "pouch_fold": 3, "pouch_contamination": 2}
BAD_LOT = "ALB-2501-BAD"
BATCH_SIZE = 80


def reset():
    with db.conn() as c:
        n = c.execute("DELETE FROM inspections WHERE sim_set='big'").rowcount
        c.execute("DELETE FROM lot_genealogy WHERE is_demo=2")
        c.execute("DELETE FROM material_lots WHERE is_demo=2")
        c.execute("DELETE FROM settings WHERE key IN ('sim_big_meta','supervisor_seen_alerts')")
    print(f"reset: removed {n} big-sim rows (real rows and the small demo set were not touched)")


def image_pool():
    with db.conn() as c:
        rows = c.execute("SELECT DISTINCT image_file, width, height FROM inspections WHERE sim_set IS NULL "
                         "AND image_file<>'' LIMIT 400").fetchall()
    return [(r[0], r[1] or 480, r[2] or 320) for r in rows] or [("sim_no_image.jpg", 480, 320)]


def fake_det(rnd, cls, cell, w, h):
    r, c_ = divmod(cell, 3)
    bw, bh = rnd.uniform(0.04, 0.12) * w, rnd.uniform(0.04, 0.12) * h
    x1 = rnd.uniform(c_ * w / 3, (c_ + 1) * w / 3 - bw)
    y1 = rnd.uniform(r * h / 3, (r + 1) * h / 3 - bh)
    conf = rnd.uniform(0.62, 0.97) if rnd.random() < 0.8 else rnd.uniform(0.3, 0.59)
    return {"cls": cls, "conf": round(conf, 3), "box": [round(x1, 1), round(y1, 1), round(x1 + bw, 1), round(y1 + bh, 1)],
            "polygon": None}


def generate(n, seed, days, end):
    rnd = random.Random(seed)
    pool = image_pool()
    nb = max(1, n // BATCH_SIZE)
    start = end - timedelta(days=days)
    span = (end - start).total_seconds()
    bad_from, bad_to = int(nb * 0.45), int(nb * 0.45) + 15
    rows, gen, lots = [], [], {}
    order_no, in_order = 0, 0
    per = [n // nb + (1 if k < n % nb else 0) for k in range(nb)]
    for k in range(nb):
        t0 = start + timedelta(seconds=span * k / nb)
        station = rnd.choices(list(STATIONS), weights=[4, 3, 3])[0]
        machine = rnd.choice(STATIONS[station])
        if in_order == 0:
            order_no += 1
        in_order = (in_order + 1) % rnd.choice([3, 4, 5])
        order_id = f"SO-{order_no:04d}"
        al = BAD_LOT if bad_from <= k < bad_to else f"ALB-2501-{k // 9:02d}"
        ec, ely = f"ECB-2501-{k // 14:02d}", f"ELB-2501-{k // 25:02d}"
        for lot, typ, sup in ((al, "al_film", "NCC Màng (mô phỏng)"), (ec, "electrode", "NCC Điện cực (mô phỏng)"),
                              (ely, "electrolyte", "NCC Điện giải (mô phỏng)")):
            lots[lot] = (lot, typ, sup, t0.date().isoformat())
        batch_id = f"B{t0:%y%m%d}-{k:03d}"
        p_batch = max(0.02, min(0.5, rnd.gauss(0.07, 0.015)))
        if al == BAD_LOT:
            p_batch = 0.32
        gen.append((batch_id, al, machine, station, shift_of(t0)))
        gen.append((batch_id, ec, machine, station, shift_of(t0)))
        gen.append((batch_id, ely, machine, station, shift_of(t0)))
        dt = (span / nb) / per[k]
        for i in range(per[k]):
            t = t0 + timedelta(seconds=dt * i)
            sh = shift_of(t)
            days_left = (end - t).total_seconds() / 86400
            p = p_batch * (1.3 if sh.startswith("Ca 3") else 1.0)
            cell_bias = 0.0
            if machine == "M-QC02" and days_left <= 6:
                p, cell_bias = p + 0.15, 0.7
            if station == "QC-03" and sh.startswith("Ca 2") and days_left <= 5:
                p += 0.12
            img, w, h = pool[rnd.randrange(len(pool))]
            n_def = (rnd.choice([1, 1, 1, 2, 3]) if rnd.random() < p else 0)
            raw = []
            for _ in range(n_def):
                cls = rnd.choices(list(CLS_W), weights=list(CLS_W.values()))[0]
                if al == BAD_LOT:
                    cls = rnd.choice(["pouch_fold", "pouch_fold", "pouch_dent", "pouch_scratch"])
                cell = 2 if rnd.random() < 0.12 + cell_bias else rnd.randrange(9)
                raw.append(fake_det(rnd, cls, cell, w, h))
            dets = enrich(raw, w, h)
            dec, reason = decide(dets)
            status = {"PASS": "PASS", "FAIL": "FAIL", "NEEDS_REVIEW": "PENDING_REVIEW"}[dec]
            final, reviewer, rev_at, signal = (dec if dec != "NEEDS_REVIEW" else None), None, None, \
                {"PASS": "RELEASE", "FAIL": "HOLD", "NEEDS_REVIEW": "HOLD"}[dec]
            ts = t.isoformat(timespec="seconds")
            if dec == "NEEDS_REVIEW" and days_left > 0.5 and rnd.random() < 0.9:  # recent items still await the lead
                final = "FAIL" if rnd.random() < 0.7 else "PASS"
                status, reviewer, rev_at, signal = "REVIEWED", "lead", ts, ("REJECT" if final == "FAIL" else "RELEASE")
            lat = round(rnd.uniform(40, 140) if n_def else rnd.uniform(35, 90), 1)
            rows.append((batch_id, station, img, f"sim_{k:03d}_{i:03d}.jpg", w, h, ts, sh, "sim", LABEL,
                         json.dumps(dets), dec, reason, status, final, reviewer, rev_at, "[mô phỏng] " + reason, lat,
                         signal, machine, order_id))
    return rows, gen, list(lots.values()), nb, order_no


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--end", default=None, help="YYYY-MM-DD (end of data, 00:00). Default: today, so two runs on one day match")
    ap.add_argument("--reset", action="store_true", help="delete previous big-sim rows first (only sim_set='big')")
    a = ap.parse_args()
    if not 1000 <= a.n <= 200000:
        sys.exit("--n phải trong 1.000..200.000")
    db.init()
    from app import settings_store
    settings_store.load()
    with db.conn() as c:
        have = c.execute("SELECT COUNT(*) FROM inspections WHERE sim_set='big'").fetchone()[0]
    if have and not a.reset:
        sys.exit(f"Đã có {have} bản ghi mô phỏng lớn. Dùng --reset để thay thế (chỉ xóa bản ghi sim_set='big').")
    if a.reset:
        reset()
    end = datetime.fromisoformat(a.end).replace(tzinfo=TZ) if a.end else datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    t0 = time.perf_counter()
    rows, gen, lots, nb, no = generate(a.n, a.seed, a.days, end)
    with db.conn() as c:
        c.executemany("""INSERT INTO inspections(batch_id,station,image_file,orig_name,width,height,created_at,shift,created_by,
                         detector,detections,auto_decision,decision_reason,status,final_decision,reviewer,reviewed_at,
                         explanation,latency_ms,station_signal,machine,order_id,fail_safe,is_demo,sim_set)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,1,'big')""", rows)
        c.executemany("INSERT INTO lot_genealogy(batch_id,material_lot,machine,station,shift,is_demo) VALUES(?,?,?,?,?,2)", gen)
        for lot, typ, sup, rec in lots:  # qty 0: simulated lots must not change the planning inventory
            c.execute("INSERT OR IGNORE INTO material_lots(lot_id,type,supplier,received,qty,reserved,quarantined,is_demo) "
                      "VALUES(?,?,?,?,0,0,0,2)", (lot, typ, sup, rec))
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('sim_big_meta',?)",
                  (json.dumps({"seed": a.seed, "n": len(rows), "generated_at": db.now_iso(), "end": end.date().isoformat(),
                               "days": a.days}),))
        c.execute("ANALYZE")
    print(f"seeded {len(rows)} SIMULATED inspections (seed={a.seed}), {nb} batches, {no} work orders, "
          f"{len(STATIONS)} stations, {sum(len(v) for v in STATIONS.values())} machines, {len(lots)} material lots "
          f"in {time.perf_counter() - t0:.1f}s. Planted: lot {BAD_LOT}, machine M-QC02 (last 6 days), QC-03 Ca 2 (last 5 days).")


if __name__ == "__main__":
    main()
