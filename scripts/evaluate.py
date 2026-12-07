"""Evaluate a trained model on CPU and write reports/eval.json + reports/eval.md (shown in Settings).

  python scripts/evaluate.py --model models/best.pt --data data/test --imgsz 640

--data: YOLO split folder with images/ and labels/ (YOLO-seg or detect txt), optionally a data.yaml next to
it or passed with --yaml for model.val(). Without a model or data the script runs a dry run with the stub
detector and writes "chờ best.pt" WITHOUT any numbers.

Measured (all from this run, nothing typed in by hand):
  * model.val(): mAP50, mAP50-95, per-class precision/recall (needs --yaml)
  * decision-level recall: % defective test images NOT decided PASS (escape = PASS on a defective image)
  * false reject: background crops that avoid every labelled defect -> % FAIL, % NEEDS_REVIEW
  * CPU latency p50/p95 per image at imgsz 640 and 480 after 3 warm-ups, vs takt 1 s
  * CONF_HIGH sweep 0.40 -> 0.80 step 0.05 (escape / false reject / review rate) + recommended default
"""
import argparse, json, statistics, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from app import config  # noqa: E402
from app.decision import decide, enrich  # noqa: E402

TAKT_S = 1.0
REPORTS = ROOT / "reports"


def label_boxes(lbl: Path, w: int, h: int):
    boxes = []
    if not lbl.exists():
        return boxes
    for line in lbl.read_text().splitlines():
        v = line.split()
        if len(v) < 5:
            continue
        nums = list(map(float, v[1:]))
        if len(nums) == 4:  # detect: cx cy bw bh
            cx, cy, bw, bh = nums
            boxes.append(((cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h))
        else:  # seg polygon
            xs, ys = nums[0::2], nums[1::2]
            boxes.append((min(xs) * w, min(ys) * h, max(xs) * w, max(ys) * h))
    return boxes


def background_crop(img, boxes, size_frac=0.4, tries=40):
    import random
    w, h = img.size
    cw, ch = int(w * size_frac), int(h * size_frac)
    rnd = random.Random(0)
    for _ in range(tries):
        x, y = rnd.randint(0, w - cw), rnd.randint(0, h - ch)
        if all(x + cw <= b[0] or b[2] <= x or y + ch <= b[1] or b[3] <= y for b in boxes):
            return img.crop((x, y, x + cw, y + ch))
    return None


def decisions_at(raw_list, conf_high):
    old = config.CONF_HIGH
    config.CONF_HIGH = conf_high
    try:
        return [decide(enrich(r, w, h))[0] for r, w, h in raw_list]
    finally:
        config.CONF_HIGH = old


def write(report: dict, md: str):
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "eval.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    (REPORTS / "eval.md").write_text(md, encoding="utf-8")
    print(md)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=str(ROOT / "models" / "best.pt"))
    ap.add_argument("--data", default=str(ROOT / "data" / "test"))
    ap.add_argument("--yaml", default=None)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--max-images", type=int, default=300)
    a = ap.parse_args()
    model_p, data_p = Path(a.model), Path(a.data)
    img_dir = data_p / "images" if (data_p / "images").is_dir() else data_p
    imgs = sorted(p for p in img_dir.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp"))[:a.max_images] \
        if img_dir.is_dir() else []
    if not model_p.is_file() or not imgs:
        from app.detector import StubDetector
        det = StubDetector()
        ok = sum(1 for _ in range(3) if det.predict(Image.new("RGB", (64, 64)), b"x") is not None)
        reason = ("không thấy model " + str(model_p)) if not model_p.is_file() else ("không thấy ảnh test trong " + str(img_dir))
        rep = {"status": "waiting", "message": f"Chờ best.pt / data test ({reason}). Chưa có số liệu.",
               "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "dry_run_stub_calls": ok}
        write(rep, f"# Đánh giá model\n\n**Chờ best.pt** ({reason}). Script đã chạy thử với stub detector, "
                   f"không điền số liệu nào.\n")
        return

    from ultralytics import YOLO
    model = YOLO(str(model_p))
    rep = {"status": "ok", "model": model_p.name, "n_images": len(imgs), "imgsz": a.imgsz,
           "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "device": "cpu"}
    yaml = a.yaml or next((str(p) for p in (data_p / "data.yaml", data_p.parent / "data.yaml") if p.exists()), None)
    if yaml:
        try:
            m = model.val(data=yaml, imgsz=a.imgsz, device="cpu", split="test", verbose=False)
            box = getattr(m, "seg", None) or m.box
            rep["val"] = {"source": "mask" if getattr(m, "seg", None) else "box", "mAP50": round(float(box.map50), 4),
                          "mAP50_95": round(float(box.map), 4),
                          "per_class": {model.names[int(c)]: {"precision": round(float(box.p[i]), 4), "recall": round(float(box.r[i]), 4)}
                                        for i, c in enumerate(box.ap_class_index)}}
        except Exception as e:
            rep["val"] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    else:
        rep["val"] = {"error": "không có data.yaml (dùng --yaml) nên chưa chạy model.val()"}

    def predict(img, imgsz):
        r = model.predict(img, imgsz=imgsz, conf=config.CONF_MIN * 0.8, device="cpu", verbose=False)[0]
        return [{"cls": r.names[int(b.cls)], "conf": float(b.conf), "box": [float(v) for v in b.xyxy[0].tolist()],
                 "polygon": None} for b in r.boxes]

    lat = {}
    for sz in (640, 480):
        warm = Image.open(imgs[0]).convert("RGB")
        for _ in range(3):
            predict(warm, sz)
        ts = []
        for p in imgs[:50]:
            im = Image.open(p).convert("RGB")
            t0 = time.perf_counter()
            predict(im, sz)
            ts.append((time.perf_counter() - t0) * 1000)
        ts.sort()
        p50, p95 = statistics.median(ts), ts[min(len(ts) - 1, int(0.95 * len(ts)))]
        lat[str(sz)] = {"p50_ms": round(p50, 1), "p95_ms": round(p95, 1), "n": len(ts), "takt_ok": p95 / 1000 <= TAKT_S}
    rep["latency_cpu"] = lat

    defect_raw, bg_raw = [], []
    for p in imgs:
        im = Image.open(p).convert("RGB")
        w, h = im.size
        boxes = label_boxes(data_p / "labels" / (p.stem + ".txt"), w, h)
        if boxes:
            defect_raw.append((predict(im, a.imgsz), w, h))
        crop = background_crop(im, boxes)
        if crop is not None:
            bg_raw.append((predict(crop, a.imgsz), *crop.size))
    sweep = []
    for k in range(9):
        ch = round(0.40 + 0.05 * k, 2)
        if ch <= config.CONF_MIN:
            continue
        dd, bd = decisions_at(defect_raw, ch), decisions_at(bg_raw, ch)
        nd, nb = max(1, len(dd)), max(1, len(bd))
        sweep.append({"CONF_HIGH": ch, "escape_rate": round(dd.count("PASS") / nd, 4),
                      "decision_recall": round(1 - dd.count("PASS") / nd, 4),
                      "false_reject_fail": round(bd.count("FAIL") / nb, 4),
                      "false_to_review": round(bd.count("NEEDS_REVIEW") / nb, 4),
                      "review_rate": round((dd.count("NEEDS_REVIEW") + bd.count("NEEDS_REVIEW")) / (nd + nb), 4)})
    rep["n_defective_images"], rep["n_background_crops"] = len(defect_raw), len(bg_raw)
    rep["sweep"] = sweep
    ok = [s for s in sweep if s["false_reject_fail"] <= 0.01] or sweep
    best = min(ok, key=lambda s: (s["review_rate"], -s["CONF_HIGH"]))
    rep["recommended_CONF_HIGH"] = best["CONF_HIGH"]
    rep["rule"] = "CONF_HIGH nhỏ nhất về tỉ lệ chuyển người trong các mức có false reject (FAIL trên nền) ≤ 1%"
    cur = next((s for s in sweep if abs(s["CONF_HIGH"] - config.CONF_HIGH) < 1e-9), None)
    rep["at_current"] = cur
    md = [f"# Đánh giá model `{model_p.name}` ({time.strftime('%Y-%m-%d %H:%M')}, CPU)", "",
          f"- Ảnh test: {len(imgs)} (có lỗi: {len(defect_raw)}), crop nền: {len(bg_raw)}"]
    v = rep["val"]
    md.append(f"- mAP50 = {v['mAP50']}, mAP50-95 = {v['mAP50_95']} ({v['source']})" if "mAP50" in v else f"- model.val(): {v.get('error')}")
    for sz, l in lat.items():
        md.append(f"- Latency imgsz {sz}: p50 {l['p50_ms']} ms, p95 {l['p95_ms']} ms → {'đạt' if l['takt_ok'] else 'KHÔNG đạt'} nhịp ≤ {TAKT_S:.0f} s")
    md += ["", "| CONF_HIGH | Lọt lỗi (PASS trên ảnh lỗi) | Recall quyết định | Loại nhầm FAIL (nền) | Nền → người kiểm | Tỉ lệ chuyển người |",
           "|---|---|---|---|---|---|"]
    md += [f"| {s['CONF_HIGH']:.2f} | {s['escape_rate']:.1%} | {s['decision_recall']:.1%} | {s['false_reject_fail']:.1%} | "
           f"{s['false_to_review']:.1%} | {s['review_rate']:.1%} |" for s in sweep]
    md += ["", f"**Đề xuất CONF_HIGH = {best['CONF_HIGH']:.2f}** ({rep['rule']})."]
    write(rep, "\n".join(md) + "\n")


if __name__ == "__main__":
    main()
