"""Simulate a station camera: copy images one by one into data/station_inbox/<station>/<batch>/.
The server's inbox watcher inspects each new file and pushes the result over SSE.

  python scripts/simulate_camera.py --src data/test/images --station QC-01 --interval 1.5 [--batch LOT-X] [--n 5]
  python scripts/simulate_camera.py --synthetic 5 --station QC-02 --batch PB2412-06   # no dataset needed
"""
import argparse, io, os, random, shutil, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR") or ROOT / "data")
EXT = {".jpg", ".jpeg", ".png", ".bmp"}


def synthetic(i: int) -> bytes:
    from PIL import Image, ImageDraw
    rnd = random.Random(time.time_ns() + i)
    img = Image.new("RGB", (640, 480), (40, 44, 52))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([40, 30, 600, 450], 24, fill=(178, 182, 188))
    for _ in range(rnd.randint(0, 3)):
        x, y = rnd.randint(60, 560), rnd.randint(50, 420)
        d.ellipse([x, y, x + rnd.randint(10, 50), y + rnd.randint(10, 50)], fill=(110, 110, 115))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(ROOT / "data" / "test" / "images"))
    ap.add_argument("--station", default="QC-01")
    ap.add_argument("--batch", default=None, help="batch subfolder (default: station's open batch)")
    ap.add_argument("--interval", type=float, default=1.5)
    ap.add_argument("--n", type=int, default=0, help="max images (0 = all)")
    ap.add_argument("--synthetic", type=int, default=0, help="generate N synthetic images instead of --src")
    a = ap.parse_args()
    dest = DATA_DIR / "station_inbox" / a.station
    if a.batch:
        dest = dest / a.batch
    dest.mkdir(parents=True, exist_ok=True)
    if a.synthetic:
        items = [(f"cam_{int(time.time())}_{i:03d}.jpg", synthetic(i)) for i in range(a.synthetic)]
    else:
        src = Path(a.src)
        if not src.is_dir():
            sys.exit(f"Không thấy thư mục ảnh {src}. Dùng --synthetic N để tạo ảnh giả lập.")
        files = sorted(p for p in src.iterdir() if p.suffix.lower() in EXT)
        if a.n:
            files = files[:a.n]
        items = [(p.name, p) for p in files]
    for i, (name, data) in enumerate(items, 1):
        tmp = dest / f".{name}.part"
        if isinstance(data, Path):
            shutil.copyfile(data, tmp)
        else:
            tmp.write_bytes(data)
        os.replace(tmp, dest / f"{time.strftime('%H%M%S')}_{i:03d}_{name}")
        print(f"[{i}/{len(items)}] -> {dest.relative_to(DATA_DIR.parent) if DATA_DIR.parent in dest.parents else dest}", flush=True)
        if i < len(items):
            time.sleep(a.interval)


if __name__ == "__main__":
    main()
