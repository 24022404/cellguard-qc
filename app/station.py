"""Station camera stream: watch data/station_inbox/<station>/[<batch>/]*.jpg every INBOX_POLL_S seconds.
New image -> inspection graph -> moved to data/station_inbox/<station>/processed/."""
import logging, shutil, threading, time
from pathlib import Path

from . import config, db
from .inspection_service import explain_llm_async, inspect_bytes

log = logging.getLogger("station")
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp"}
_stop = threading.Event()


def open_batch(station: str) -> str:
    with db.conn() as c:
        r = c.execute("SELECT open_batch FROM station_state WHERE station=?", (station,)).fetchone()
    return (r["open_batch"] if r and r["open_batch"] else f"{station}-{time.strftime('%Y%m%d')}")


def set_open_batch(station: str, batch_id: str):
    with db.conn() as c:
        c.execute("""INSERT INTO station_state(station,open_batch,updated_at) VALUES(?,?,?)
                     ON CONFLICT(station) DO UPDATE SET open_batch=excluded.open_batch, updated_at=excluded.updated_at""",
                  (station, batch_id, db.now_iso()))


def _stable(p: Path) -> bool:
    try:
        s1 = p.stat().st_size
        time.sleep(0.05)
        return s1 > 0 and s1 == p.stat().st_size
    except FileNotFoundError:
        return False


def scan_once() -> int:
    n = 0
    for sdir in sorted(config.INBOX_DIR.iterdir()) if config.INBOX_DIR.exists() else []:
        if not sdir.is_dir():
            continue
        station = sdir.name
        for p in sorted(sdir.rglob("*")):
            if "processed" in p.relative_to(sdir).parts or p.suffix.lower() not in IMG_EXT or not p.is_file():
                continue
            if not _stable(p):
                continue
            rel = p.relative_to(sdir)
            batch = rel.parts[0] if len(rel.parts) > 1 else open_batch(station)
            try:
                raw = p.read_bytes()
                row = inspect_bytes(raw, p.name, batch, station, f"camera:{station}")
                explain_llm_async(row["id"])
                n += 1
            except Exception as e:
                log.exception("inbox inspection failed for %s: %s", p, e)
            dest = sdir / "processed" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(str(p), str(dest))
            except Exception:
                p.unlink(missing_ok=True)
    return n


def _loop():
    while not _stop.is_set():
        try:
            scan_once()
        except Exception as e:
            log.warning("inbox scan error: %s", e)
        _stop.wait(config.INBOX_POLL_S)


def start():
    for s in config.STATIONS:
        (config.INBOX_DIR / s).mkdir(parents=True, exist_ok=True)
    threading.Thread(target=_loop, daemon=True, name="station-inbox").start()
