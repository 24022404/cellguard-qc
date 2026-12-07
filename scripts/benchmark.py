"""Measure the main read paths on the CURRENT database (run scripts/seed_big.py first) and write reports/benchmark.md.
Numbers are measured on the machine that runs this script (CPU/OS are printed in the report); nothing is estimated.
Usage: python scripts/benchmark.py [--repeat 5]"""
import argparse, platform, statistics, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db, stats_sql  # noqa: E402
from app.analytics import alerts, spc, trace  # noqa: E402


def cpu_name():
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def timed(fn, repeat):
    ts = []
    for _ in range(repeat):
        t = time.perf_counter(); fn(); ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts), max(ts)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--repeat", type=int, default=5); a = ap.parse_args()
    db.init()
    with db.conn() as c:
        n = c.execute("SELECT COUNT(*) FROM inspections").fetchone()[0]
        nb = c.execute("SELECT COUNT(DISTINCT batch_id) FROM inspections").fetchone()[0]
        sample = c.execute("SELECT batch_id FROM inspections ORDER BY id DESC LIMIT 1").fetchone()[0]
    cases = [
        ("Tổng quan (overview)", lambda: stats_sql.overview({})),
        ("Nhóm theo lô (dimension batch, top 50)", lambda: stats_sql.dimension("batch", {})),
        ("Nhóm theo ca", lambda: stats_sql.dimension("shift", {})),
        ("Nhóm theo máy", lambda: stats_sql.dimension("machine", {})),
        ("Nhóm theo lô vật tư (JOIN genealogy)", lambda: stats_sql.dimension("material_lot", {})),
        ("Phân bố lớp lỗi (json_each)", lambda: stats_sql.dimension("class", {})),
        ("Chuỗi thời gian tự gộp (auto bucket)", lambda: stats_sql.timeseries({})),
        ("Trang danh sách đầu (50 dòng, cursor)", lambda: stats_sql.page({}, None, 50)),
        ("Trang danh sách có lọc trạm+ca+lớp lỗi", lambda: stats_sql.page({"station": "QC-02", "cls": "pouch_fold"}, None, 50)),
        ("SPC (p-chart, u-chart, cụm ca/vị trí)", lambda: spc.summary(last_batches=60)),
        ("Cảnh báo tổng hợp (alerts.compute)", lambda: alerts.compute()),
        ("Truy vết phả hệ 1 lô (Fisher)", lambda: trace.trace(sample)),
    ]
    rows = []
    for name, fn in cases:
        med, mx = timed(fn, a.repeat)
        rows.append((name, med, mx))
        print(f"{name:55s} median {med:8.1f} ms   max {mx:8.1f} ms")
    plans = []
    for label, sql in [
        ("Danh sách theo trạm + thời gian", "SELECT id FROM inspections WHERE station='QC-01' AND created_at>='2026-01-01' ORDER BY created_at LIMIT 50"),
        ("Hàng chờ duyệt", "SELECT id FROM inspections WHERE status='PENDING_REVIEW' ORDER BY id LIMIT 50"),
        ("Theo lô", "SELECT COUNT(*) FROM inspections WHERE batch_id='B261201-001'"),
        ("Theo máy", "SELECT COUNT(*) FROM inspections WHERE machine='M-QC02'"),
        ("Phân trang cursor (id)", "SELECT id FROM inspections WHERE id<5000 ORDER BY id DESC LIMIT 50"),
    ]:
        with db.conn() as c:
            p = " | ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN " + sql))
        plans.append((label, p))
    worst = max(r[1] for r in rows)
    out = ["# Benchmark (số đo thật)", "",
           f"- Máy đo: {cpu_name()} · {platform.system()} {platform.release()} · Python {platform.python_version()}",
           f"- Dữ liệu: {n:,} bản ghi kiểm tra, {nb:,} lô (đa số là MÔ PHỎNG, sim_set='big' nếu có)",
           f"- Mỗi truy vấn chạy {a.repeat} lần: lấy trung vị và giá trị lớn nhất, đơn vị ms",
           f"- Truy vấn chậm nhất (trung vị): {worst:.0f} ms", "",
           "| Truy vấn | Trung vị (ms) | Lớn nhất (ms) |", "|---|---:|---:|"]
    out += [f"| {n_} | {m:.1f} | {x:.1f} |" for n_, m, x in rows]
    out += ["", "## EXPLAIN QUERY PLAN (có dùng chỉ mục)", "", "| Truy vấn | Kế hoạch SQLite |", "|---|---|"]
    out += [f"| {l} | {p} |" for l, p in plans]
    out += ["", "Lưu ý: số đo là của máy chạy script, không phải cam kết cho máy khác. Gemini/ảnh không nằm trong các phép đo này."]
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "benchmark.md").write_text("\n".join(out), encoding="utf-8")
    print(f"-> reports/benchmark.md (n={n})")


if __name__ == "__main__":
    main()
