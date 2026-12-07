"""Pluggable detector.

If MODEL_PATH exists and ultralytics is installed, a YOLOv8 (detect or segment) model is used.
Otherwise a STUB detector returns deterministic fake defects so the full workflow can be demoed.
Every detection: {cls, conf, box:[x1,y1,x2,y2] (pixels), polygon:[[x,y],...] | None}
"""
import hashlib, logging, os, random, threading, time
from PIL import Image
from . import config

log = logging.getLogger("detector")


class StubDetector:
    name = "STUB (giả lập, chưa có model)"
    is_stub = True
    path = None
    loaded_at = None
    class_warning = None
    task = "stub"
    class_names = config.CLASSES

    def predict(self, img: Image.Image, raw: bytes) -> list[dict]:
        rnd = random.Random(int(hashlib.md5(raw).hexdigest()[:8], 16))
        w, h = img.size
        n = rnd.choices([0, 1, 2, 3], weights=[35, 35, 20, 10])[0]
        out = []
        for _ in range(n):
            bw, bh = rnd.uniform(0.05, 0.25) * w, rnd.uniform(0.05, 0.25) * h
            x1, y1 = rnd.uniform(0, w - bw), rnd.uniform(0, h - bh)
            cx, cy = x1 + bw / 2, y1 + bh / 2
            poly = [[cx, y1], [x1 + bw, cy], [cx, y1 + bh], [x1, cy]]
            out.append({
                "cls": rnd.choice(config.CLASSES),
                "conf": round(rnd.uniform(0.3, 0.97), 3),
                "box": [round(v, 1) for v in (x1, y1, x1 + bw, y1 + bh)],
                "polygon": [[round(x, 1), round(y, 1)] for x, y in poly],
            })
        return out


class YoloDetector:
    is_stub = False

    def __init__(self, path: str):
        from ultralytics import YOLO
        self.model = YOLO(path)
        self.path = path
        self.loaded_at = time.strftime("%Y-%m-%dT%H:%M:%S")
        self._plock = threading.Lock()
        self.name = f"YOLO ({os.path.basename(path)})"
        self.class_names = list(self.model.names.values()) if isinstance(self.model.names, dict) else list(self.model.names)
        self.task = getattr(self.model, "task", "detect")
        unknown = [c for c in self.class_names if c not in config.CLASSES]
        self.class_warning = (f"Lớp không khớp 4 lớp chuẩn: {unknown} (mặc định mức major)" if unknown else None)
        # warm-up so the first real request meets line takt time
        self.model.predict(Image.new("RGB", (config.IMG_SIZE, config.IMG_SIZE)), imgsz=config.IMG_SIZE,
                           device=config.DEVICE, verbose=False)

    def predict(self, img: Image.Image, raw: bytes) -> list[dict]:
        with self._plock:
            r = self._predict(img)
        return self._parse(r)

    def _predict(self, img):
        return self.model.predict(img, imgsz=config.IMG_SIZE, conf=config.CONF_MIN * 0.8,
                                  device=config.DEVICE, verbose=False)[0]

    def _parse(self, r) -> list[dict]:
        names = r.names
        polys = r.masks.xy if r.masks is not None else None
        out = []
        for i, b in enumerate(r.boxes):
            poly = None
            if polys is not None and i < len(polys) and len(polys[i]) >= 3:
                pts = polys[i]
                step = max(1, len(pts) // 60)  # keep payload small
                poly = [[round(float(x), 1), round(float(y), 1)] for x, y in pts[::step]]
            out.append({
                "cls": names[int(b.cls)],
                "conf": round(float(b.conf), 3),
                "box": [round(float(v), 1) for v in b.xyxy[0].tolist()],
                "polygon": poly,
            })
        return out


_detector = None
_lock = threading.Lock()


def load_new_model(path: str):
    """Load and warm up a model; raises on failure so the caller can keep the old one."""
    det = YoloDetector(path)
    global _detector
    with _lock:
        _detector = det
    return det


def get_detector():
    global _detector
    if _detector is None:
        if os.path.isfile(config.MODEL_PATH):
            try:
                _detector = YoloDetector(config.MODEL_PATH)
                log.info("Loaded YOLO model %s", config.MODEL_PATH)
            except Exception as e:  # missing ultralytics, bad weights...
                log.warning("Cannot load YOLO model (%s), falling back to stub", e)
        if _detector is None:
            _detector = StubDetector()
    return _detector
