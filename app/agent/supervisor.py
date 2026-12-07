"""Multi-agent supervisor (LangGraph): Inspection -> Analytics -> Trace/RCA -> Planning -> HITL.

Triggered in the background after every inspection (debounced) and manually by the lead. Only NEW alerts
start the chain. Planning produces a PROPOSED plan; nothing is applied until the lead approves it.
"""
import json, logging, queue, threading, time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .. import config, db, events
from ..analytics import alerts as alerts_mod
from ..planning import service as planning
from . import rca

log = logging.getLogger("supervisor")
STATION_LINE = {"QC-01": "L1", "QC-02": "L2", "QC-03": "L3"}
SEEN_KEY = "supervisor_seen_alerts"


class SupState(TypedDict, total=False):
    trigger: str
    inspection: dict | None
    batch_id: str | None
    force: bool
    new_alerts: list
    trace_rca: dict | None
    plan_id: int | None
    steps: list


def _seen() -> set:
    with db.conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (SEEN_KEY,)).fetchone()
    return set(json.loads(r["value"])) if r else set()


def _mark_seen(ids):
    s = _seen() | set(ids)
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (SEEN_KEY, json.dumps(sorted(s))))


def _step(state, agent, t0, inp, out):
    return list(state.get("steps", [])) + [{"agent": agent, "ms": round((time.perf_counter() - t0) * 1000, 1),
                                            "input": inp, "output": out}]


def n_inspection(s: SupState) -> SupState:
    t0 = time.perf_counter()
    r = s.get("inspection")
    out = (f"#{r['id']} lô {r['batch_id']} {r['station']}: {r['auto_decision']}" if r else "kích hoạt thủ công")
    return {"steps": _step(s, "inspection", t0, s["trigger"], out)}


def n_analytics(s: SupState) -> SupState:
    t0 = time.perf_counter()
    al = alerts_mod.compute()
    seen = set() if s.get("force") else _seen()
    new = [a for a in al if a["id"] not in seen and a["kind"] in ("spc_batch", "vibration", "incident", "location_cluster")]
    for a in new:
        events.publish("alert", a)
    return {"new_alerts": new, "steps": _step(s, "analytics", t0, f"{len(al)} cảnh báo hiện có",
                                              f"{len(new)} cảnh báo mới: " + "; ".join(a["id"] for a in new[:6]))}


def n_trace_rca(s: SupState) -> SupState:
    t0 = time.perf_counter()
    batch = s.get("batch_id")
    if not batch:
        spc_b = [a["target"] for a in s["new_alerts"] if a["kind"] == "spc_batch"]
        batch = spc_b[0] if spc_b else (s["inspection"]["batch_id"] if s.get("inspection") else None)
    res = rca.run(batch) if batch else None
    sus = res["evidence"]["trace"]["suspect"] if res else None
    out = (f"Lô {batch}: nghi lô vật tư {sus['lot_id']} (p={sus['p_value']}); RCA {res['source']}" if sus
           else f"Lô {batch}: không có lô vật tư nghi vấn có ý nghĩa thống kê" if res else "không có lô để truy vết")
    return {"batch_id": batch, "trace_rca": res, "steps": _step(s, "trace_rca", t0, f"lô {batch}", out)}


def n_planning(s: SupState) -> SupState:
    t0 = time.perf_counter()
    cons = {"line_downtime": [], "priority_orders": [], "quarantine_lots": []}
    sus = (s.get("trace_rca") or {}).get("evidence", {}).get("trace", {}).get("suspect")
    if sus:
        cons["quarantine_lots"].append(sus["lot_id"])
    for a in s["new_alerts"]:
        if a["kind"] == "vibration" and a["severity"] == "critical":
            line = STATION_LINE.get(a.get("station"))
            if line:
                cons["line_downtime"].append({"line": line, "start_h": 0, "end_h": 4})
    if not cons["quarantine_lots"] and not cons["line_downtime"]:
        return {"plan_id": None, "steps": _step(s, "planning", t0, "không có ràng buộc mới", "không cần lập lại lịch")}
    try:
        plan = planning.replan(None, cons, "supervisor", trigger="supervisor: " + ", ".join(a["id"] for a in s["new_alerts"][:4]))
        out = (f"Phương án #{plan['id']} {plan['solver_status']}: trễ có trọng số "
               f"{plan['compare']['before'].get('weighted_tardiness')} → {plan['compare']['after'].get('weighted_tardiness')}")
        return {"plan_id": plan["id"], "steps": _step(s, "planning", t0, json.dumps(cons, ensure_ascii=False), out)}
    except Exception as e:
        log.exception("planning failed")
        return {"plan_id": None, "steps": _step(s, "planning", t0, json.dumps(cons, ensure_ascii=False), f"LỖI {e}")}


def n_hitl(s: SupState) -> SupState:
    t0 = time.perf_counter()
    msg = (f"Phương án #{s['plan_id']} ở trạng thái PROPOSED, chờ Trưởng QC duyệt" if s.get("plan_id")
           else "Không có phương án cần duyệt")
    return {"steps": _step(s, "hitl", t0, "", msg)}


def _build():
    g = StateGraph(SupState)
    for n, f in [("inspection", n_inspection), ("analytics", n_analytics), ("trace_rca", n_trace_rca),
                 ("planning", n_planning), ("hitl", n_hitl)]:
        g.add_node(n, f)
    g.add_edge(START, "inspection")
    g.add_edge("inspection", "analytics")
    g.add_conditional_edges("analytics", lambda s: "trace_rca" if s["new_alerts"] or s.get("force") else END,
                            {"trace_rca": "trace_rca", END: END})
    g.add_edge("trace_rca", "planning")
    g.add_edge("planning", "hitl")
    g.add_edge("hitl", END)
    return g.compile()


GRAPH = _build()


def run(trigger: str, inspection: dict | None = None, batch_id: str | None = None, force: bool = False) -> dict:
    started = db.now_iso()
    try:
        st = GRAPH.invoke({"trigger": trigger, "inspection": inspection, "batch_id": batch_id, "force": force, "steps": []})
        status = "done"
    except Exception as e:
        log.exception("supervisor failed")
        st, status = {"steps": [{"agent": "error", "ms": 0, "input": trigger, "output": str(e)}], "new_alerts": []}, "error"
    if not st.get("new_alerts") and not force and status == "done":
        return {"skipped": True, "steps": st["steps"]}
    _mark_seen(a["id"] for a in st.get("new_alerts", []))
    with db.conn() as c:
        cur = c.execute("INSERT INTO agent_runs(started_at,trigger,status,steps,plan_id) VALUES(?,?,?,?,?)",
                        (started, trigger, status, json.dumps(st["steps"], ensure_ascii=False), st.get("plan_id")))
        rid = cur.lastrowid
    run_ = get_run(rid)
    events.publish("agent_run", run_)
    return run_


def get_run(rid: int) -> dict | None:
    with db.conn() as c:
        r = c.execute("SELECT * FROM agent_runs WHERE id=?", (rid,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["steps"] = json.loads(d["steps"] or "[]")
    return d


def list_runs(limit: int = 20) -> list[dict]:
    with db.conn() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM agent_runs ORDER BY id DESC LIMIT ?", (min(limit, 200),))]
    return [get_run(i) for i in ids]


# ---------- background trigger (debounced, never blocks the line) ----------
_q: "queue.Queue[dict]" = queue.Queue()
_started = False


def notify_inspection(row: dict):
    if config.SUPERVISOR_ENABLED:
        _q.put(row)


def _worker():
    while True:
        row = _q.get()
        time.sleep(2.0)  # debounce bursts from the camera stream
        while not _q.empty():
            row = _q.get_nowait()
        try:
            run(f"inspection #{row['id']}", inspection=row)
        except Exception as e:
            log.warning("supervisor background run failed: %s", e)


def start():
    global _started
    if not _started:
        _started = True
        threading.Thread(target=_worker, daemon=True, name="supervisor").start()
