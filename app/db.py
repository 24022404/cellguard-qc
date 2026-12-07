import json, sqlite3, threading
from contextlib import contextmanager
from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS inspections (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  batch_id TEXT NOT NULL,
  station TEXT,
  image_file TEXT NOT NULL,
  orig_name TEXT,
  width INTEGER, height INTEGER,
  created_at TEXT NOT NULL,
  shift TEXT,
  created_by TEXT,
  detector TEXT,
  detections TEXT,
  auto_decision TEXT,
  decision_reason TEXT,
  status TEXT,             -- PASS / FAIL / PENDING_REVIEW / REVIEWED
  final_decision TEXT,     -- PASS / FAIL (after auto or HITL)
  reviewer TEXT, review_note TEXT, reviewed_at TEXT,
  explanation TEXT,
  latency_ms REAL
);
CREATE INDEX IF NOT EXISTS ix_batch ON inspections(batch_id);
CREATE INDEX IF NOT EXISTS ix_status ON inspections(status);

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, user TEXT, action TEXT NOT NULL,
  target TEXT, old TEXT, new TEXT
);

CREATE TABLE IF NOT EXISTS station_state (
  station TEXT PRIMARY KEY, open_batch TEXT, last_signal TEXT, last_inspection_id INTEGER, updated_at TEXT
);

CREATE TABLE IF NOT EXISTS material_lots (
  lot_id TEXT PRIMARY KEY, type TEXT NOT NULL, supplier TEXT, received TEXT,
  qty REAL DEFAULT 0, reserved REAL DEFAULT 0, quarantined INTEGER DEFAULT 0, is_demo INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS lot_genealogy (
  id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT NOT NULL, material_lot TEXT NOT NULL,
  machine TEXT, station TEXT, shift TEXT, is_demo INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_gen_batch ON lot_genealogy(batch_id);

CREATE TABLE IF NOT EXISTS machines (machine TEXT PRIMARY KEY, station TEXT, rpm_hz REAL, fault_hz REAL, is_demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS vibration_samples (
  id INTEGER PRIMARY KEY AUTOINCREMENT, machine TEXT NOT NULL, t TEXT NOT NULL, fs REAL NOT NULL,
  signal TEXT NOT NULL, is_demo INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_vib ON vibration_samples(machine, t);

CREATE TABLE IF NOT EXISTS prod_lines (line TEXT PRIMARY KEY, capacity_per_h REAL, maintenance TEXT, is_demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders (
  order_id TEXT PRIMARY KEY, qty INTEGER, due_h REAL, priority INTEGER, is_demo INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS bom (material_type TEXT PRIMARY KEY, qty_per_cell REAL, is_demo INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS plans (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, created_by TEXT, trigger TEXT, status TEXT,
  solver_status TEXT, constraints TEXT, result TEXT, approved_by TEXT, approved_at TEXT, note TEXT
);

CREATE TABLE IF NOT EXISTS agent_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, trigger TEXT, status TEXT, steps TEXT, plan_id INTEGER
);
"""

NEW_INSPECTION_COLS = {
    "llm_analysis": "TEXT", "llm_source": "TEXT",
    "agent_trace": "TEXT", "explanation_llm": "TEXT", "explanation_llm_source": "TEXT",
    "station_signal": "TEXT", "fail_safe": "INTEGER DEFAULT 0", "is_demo": "INTEGER DEFAULT 0",
    "machine": "TEXT", "order_id": "TEXT", "sim_set": "TEXT",   # v3: big simulated dataset dimensions
}
INDEXES = [  # v3: stats/pagination run on indexes (checked by scripts/benchmark.py with EXPLAIN QUERY PLAN)
    "CREATE INDEX IF NOT EXISTS ix_created ON inspections(created_at)",
    "CREATE INDEX IF NOT EXISTS ix_station_created ON inspections(station, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_shift_created ON inspections(shift, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_batch_dec ON inspections(batch_id, auto_decision, final_decision)",
    "CREATE INDEX IF NOT EXISTS ix_status_id ON inspections(status, id)",
    "CREATE INDEX IF NOT EXISTS ix_auto ON inspections(auto_decision)",
    "CREATE INDEX IF NOT EXISTS ix_machine ON inspections(machine)",
    "CREATE INDEX IF NOT EXISTS ix_order ON inspections(order_id)",
    "CREATE INDEX IF NOT EXISTS ix_sim ON inspections(sim_set)",
    "CREATE INDEX IF NOT EXISTS ix_gen_lot ON lot_genealogy(material_lot)",
]
_init_lock = threading.Lock()


def init():
    with _init_lock, conn() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(inspections)")}
        for col, typ in NEW_INSPECTION_COLS.items():
            if col not in cols:
                c.execute(f"ALTER TABLE inspections ADD COLUMN {col} {typ}")
        for ddl in INDEXES:
            c.execute(ddl)


@contextmanager
def conn():
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def row_to_dict(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["detections"] = json.loads(d.get("detections") or "[]")
    d["agent_trace"] = json.loads(d.get("agent_trace") or "[]")
    d["fail_safe"] = bool(d.get("fail_safe"))
    d.pop("image_file", None)  # internal storage key, never exposed
    return d


def now_iso() -> str:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(config.TIMEZONE)).isoformat(timespec="seconds")


def audit(user: str, action: str, target: str = "", old=None, new=None):
    enc = lambda v: v if v is None or isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    with conn() as c:
        c.execute("INSERT INTO audit_log(at,user,action,target,old,new) VALUES(?,?,?,?,?,?)",
                  (now_iso(), user, action, str(target), enc(old), enc(new)))
