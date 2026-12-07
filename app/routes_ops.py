"""Routes for streaming, station signals, analytics, trace/RCA, planning, supervisor and chat."""
import asyncio, json, queue

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import agents_info, auth, config, db, events, glossary, kb, llm, station, stats_sql
from .agent import chat_context, rca, supervisor
from .analytics import alerts as alerts_mod, spc, trace as trace_mod, vibration
from .inspection_service import EXPLAIN_SYSTEM, explain_prompt, get_row, save_llm_explanation
from .planning import options as plan_options, service as planning

router = APIRouter(prefix="/api")
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _sse_response(gen):
    return StreamingResponse((events.sse(e) for e in gen), media_type="text/event-stream", headers=SSE_HEADERS)


def _text_stream(prompt, system, fallback_text: str, sources: list, on_done=None):
    """Gemini stream, or the rule-based text streamed in small chunks."""
    use = llm.enabled()
    yield {"type": "meta", "sources": sources, "llm": use}
    buf = []
    if use:
        for t in llm.stream_text(prompt, system=system):
            buf.append(t)
            yield {"type": "delta", "text": t}
    if not buf:
        text = fallback_text + "\n(Trợ lý AI chưa kết nối, đang dùng phân tích theo mẫu)"
        for ch in chat_context.fallback_chunks(text):
            yield {"type": "delta", "text": ch}
    elif on_done:
        on_done("".join(buf))
    yield {"type": "done"}


# ---------------- live stream + stations ----------------
@router.get("/stream/inspections")
async def stream_inspections(user=Depends(auth.current_user)):
    q = events.subscribe()

    async def gen():
        try:
            yield events.sse({"type": "ping"})
            while True:
                try:
                    msg = await asyncio.to_thread(q.get, True, 15)
                    yield events.sse(msg)
                except queue.Empty:
                    yield events.sse({"type": "ping"})
        finally:
            events.unsubscribe(q)
    return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/station/{st}/signal")
def station_signal(st: str, user=Depends(auth.current_user)):
    with db.conn() as c:
        r = c.execute("SELECT * FROM station_state WHERE station=?", (st,)).fetchone()
        if not r or not r["last_inspection_id"]:
            return {"station": st, "inspection_id": None, "signal": "HOLD", "reason": "Chưa có kết quả", "at": None}
        i = c.execute("SELECT id, status, final_decision, reviewer, decision_reason, station_signal FROM inspections WHERE id=?",
                      (r["last_inspection_id"],)).fetchone()
    sig = i["station_signal"] or "HOLD"
    if sig == "REJECT" and not i["reviewer"]:  # defence in depth: never REJECT without a lead review
        sig = "HOLD"
    reason = {"RELEASE": "PASS, cho qua", "REJECT": f"Trưởng QC {i['reviewer']} xác nhận FAIL, loại bỏ",
              "HOLD": f"Giữ lại: {i['decision_reason']}"}[sig]
    return {"station": st, "inspection_id": i["id"], "signal": sig, "reason": reason, "at": r["updated_at"]}


class BatchIn(BaseModel):
    batch_id: str = Field(min_length=1, max_length=64)


@router.put("/station/{st}/batch")
def set_station_batch(st: str, body: BatchIn, user=Depends(auth.current_user)):
    station.set_open_batch(st, body.batch_id.strip())
    return {"station": st, "batch_id": body.batch_id.strip()}


@router.get("/stations")
def stations(user=Depends(auth.current_user)):
    with db.conn() as c:
        st = {r["station"]: dict(r) for r in c.execute("SELECT * FROM station_state")}
    return [{"station": s, "open_batch": station.open_batch(s), "inbox": f"data/station_inbox/{s}",
             "last_signal": st.get(s, {}).get("last_signal")} for s in sorted(set(config.STATIONS) | set(st))]


@router.post("/inspections/{iid}/explain")
def explain_stream(iid: int, user=Depends(auth.current_user)):
    r = get_row(iid)
    if not r:
        raise HTTPException(404)
    if r.get("explanation_llm"):
        def cached():
            yield {"type": "meta", "sources": [f"inspection:{iid}"], "llm": True}
            for ch in chat_context.fallback_chunks(r["explanation_llm"]):
                yield {"type": "delta", "text": ch}
            yield {"type": "done"}
        return _sse_response(cached())
    prompt = explain_prompt(r)
    return _sse_response(_text_stream(prompt, EXPLAIN_SYSTEM, r["explanation"], [f"inspection:{iid}"],
                                      on_done=lambda t: save_llm_explanation(iid, t, f"gemini:{llm.model_name()}")))


# ---------------- analytics ----------------
@router.get("/analytics/spc")
def analytics_spc(last_batches: int = 60, user=Depends(auth.current_user)):
    return spc.summary(last_batches=max(1, min(last_batches, 1000)))


@router.get("/alerts")
def get_alerts(limit: int = 100, severity: str | None = None, user=Depends(auth.require_lead)):
    al = alerts_mod.compute()
    counts = {"total": len(al), "critical": sum(a["severity"] == "critical" for a in al)}
    if severity:
        al = [a for a in al if a["severity"] == severity]
    al.sort(key=lambda a: a["severity"] != "critical")  # stable: critical first
    return {"alerts": al[:max(1, min(limit, 1000))], "counts": counts}


@router.get("/maintenance")
def maintenance(user=Depends(auth.require_lead)):
    return {"machines": vibration.machines_status()}


# ---------------- trace / RCA / docs ----------------
@router.get("/trace/{batch_id}")
def trace(batch_id: str, user=Depends(auth.require_lead)):
    r = trace_mod.trace(batch_id)
    if r is None:
        raise HTTPException(404, "Không có dữ liệu phả hệ cho lô này")
    return r


@router.post("/rca/{batch_id}")
def rca_batch(batch_id: str, user=Depends(auth.require_lead)):
    r = rca.run(batch_id)
    if r is None:
        raise HTTPException(404, "Không có dữ liệu cho lô này")
    return r


@router.get("/docs/sop")
def docs_sop(user=Depends(auth.current_user)):
    return {"sections": kb.sop_sections()}


@router.get("/docs/fmea")
def docs_fmea(user=Depends(auth.current_user)):
    return {"rows": kb.fmea_rows()}


# ---------------- planning ----------------
class ReplanIn(BaseModel):
    text: str | None = None
    constraints: dict | None = None


class NoteIn(BaseModel):
    note: str = ""


@router.get("/plan/data")
def plan_data(user=Depends(auth.require_lead)):
    return planning.load_data()


@router.get("/plan")
def plans(user=Depends(auth.require_lead)):
    return planning.list_plans()


@router.post("/plan/replan")
def replan(body: ReplanIn, user=Depends(auth.require_lead)):
    if not body.text and not body.constraints:
        raise HTTPException(400, "Cần text hoặc constraints")
    if not planning.load_data()["orders"]:
        raise HTTPException(400, "Chưa có dữ liệu đơn hàng/chuyền: chạy scripts/seed_demo.py")
    return planning.replan(body.text, body.constraints, user["username"])


@router.get("/plan/{pid}")
def plan_get(pid: int, user=Depends(auth.require_lead)):
    p = planning.get_plan(pid)
    if not p:
        raise HTTPException(404)
    return p


def _set_plan(pid, status, user, note):
    try:
        p = planning.set_status(pid, status, user["username"], note)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not p:
        raise HTTPException(404)
    events.publish("plan", planning.summary(p))
    return p


@router.post("/plan/{pid}/approve")
def plan_approve(pid: int, body: NoteIn = NoteIn(), user=Depends(auth.require_lead)):
    return _set_plan(pid, "APPROVED", user, body.note)


@router.post("/plan/{pid}/reject")
def plan_reject(pid: int, body: NoteIn = NoteIn(), user=Depends(auth.require_lead)):
    return _set_plan(pid, "REJECTED", user, body.note)


@router.post("/plan/{pid}/explain")
def plan_explain(pid: int, user=Depends(auth.require_lead)):
    p = planning.get_plan(pid)
    if not p:
        raise HTTPException(404)
    return _sse_response(_text_stream(planning.explain_prompt(p),
                                      "Bạn là kỹ sư kế hoạch sản xuất. Không đổi số liệu, chỉ giải thích.",
                                      p.get("explanation", ""), [f"plan:{pid}"]))


# ---------------- supervisor ----------------
@router.get("/agent/runs")
def agent_runs(limit: int = 20, user=Depends(auth.require_lead)):
    return supervisor.list_runs(limit)


@router.get("/agent/runs/{rid}")
def agent_run(rid: int, user=Depends(auth.require_lead)):
    r = supervisor.get_run(rid)
    if not r:
        raise HTTPException(404)
    return r


class SupIn(BaseModel):
    batch_id: str | None = None


@router.post("/agent/supervisor/run")
def supervisor_run(body: SupIn = SupIn(), user=Depends(auth.require_lead)):
    return supervisor.run(f"manual by {user['username']}", batch_id=body.batch_id, force=True)


# ---------------- chat ----------------
class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[dict] = []


@router.post("/chat")
def chat(body: ChatIn, user=Depends(auth.current_user)):
    return _sse_response(chat_context.stream_answer(body.message, body.history[-10:], user))


# ---------------- v3: big data, stats, glossary, agents, trade-offs ----------------
def _filters(station: str | None = None, shift: str | None = None, machine: str | None = None, batch_id: str | None = None,
             order_id: str | None = None, sim: str | None = None, date_from: str | None = None, date_to: str | None = None,
             status: str | None = None, decision: str | None = None, cls: str | None = None, defective: str | None = None):
    if sim and sim not in ("big", "demo", "real"):
        raise HTTPException(400, "sim phải là big, demo hoặc real")
    return {k: v for k, v in dict(station=station, shift=shift, machine=machine, batch_id=batch_id, order_id=order_id, sim=sim,
                                  date_from=date_from, date_to=date_to, status=status, decision=decision, cls=cls,
                                  defective=defective).items() if v not in (None, "")}


@router.get("/sim/status")
def sim_status(user=Depends(auth.current_user)):
    return stats_sql.sim_status()


@router.get("/inspections/page")
def inspections_page(cursor: int | None = None, limit: int = 50, count: int = 0, f: dict = Depends(_filters),
                     user=Depends(auth.current_user)):
    return stats_sql.page(f, cursor, limit, bool(count))


@router.get("/stats/overview")
def stats_overview(f: dict = Depends(_filters), user=Depends(auth.current_user)):
    return stats_sql.overview(f)


@router.get("/stats/dimension")
def stats_dimension(by: str = "batch", sort: str = "n", order: str = "desc", min_n: int = 1, limit: int = 50, offset: int = 0,
                    f: dict = Depends(_filters), user=Depends(auth.current_user)):
    if by not in list(stats_sql.DIMS) + ["class"]:
        raise HTTPException(400, "by phải là: " + ", ".join(list(stats_sql.DIMS) + ["class"]))
    return stats_sql.dimension(by, f, sort, order, min_n, limit, offset)


@router.get("/stats/timeseries")
def stats_timeseries(bucket: str = "auto", max_points: int = 240, f: dict = Depends(_filters), user=Depends(auth.current_user)):
    if bucket not in ("auto", "hour", "shift", "day"):
        raise HTTPException(400, "bucket phải là auto, hour, shift hoặc day")
    return stats_sql.timeseries(f, bucket, max_points)


@router.get("/glossary")
def get_glossary(user=Depends(auth.current_user)):
    return {"terms": glossary.terms()}


@router.get("/agents")
def get_agents(user=Depends(auth.current_user)):
    return agents_info.info()


@router.get("/plan/{pid}/options")
def plan_options_route(pid: int, user=Depends(auth.require_lead)):
    r = plan_options.build(pid)
    if not r:
        raise HTTPException(404, "Không có phương án này")
    return r
