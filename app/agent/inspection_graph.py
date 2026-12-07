"""Inspection agent as a LangGraph StateGraph: detect -> classify -> decide -> route -> (hitl | finalize).

All decisions are deterministic rules (app/decision.py). Fail-safe: any error or a detection slower than
INSPECT_TIMEOUT_S ends in NEEDS_REVIEW + station signal HOLD. No checkpointer (stateless per image).
"""
import concurrent.futures as cf, time
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from .. import config
from ..decision import decide, enrich
from ..detector import get_detector

_pool = cf.ThreadPoolExecutor(max_workers=2, thread_name_prefix="detect")
FAILSAFE_REASON = "Lỗi hệ thống, giữ lại chờ kiểm"


class InspState(TypedDict, total=False):
    img: Any
    raw: bytes
    w: int
    h: int
    raw_dets: list
    dets: list
    decision: str
    reason: str
    error: str | None
    fail_safe: bool
    status: str
    final: str | None
    signal: str
    trace: list
    detect_ms: float


def _t(state, node, t0, summary):
    state.setdefault("trace", []).append({"node": node, "ms": round((time.perf_counter() - t0) * 1000, 1),
                                          "summary": summary})


def n_detect(s: InspState) -> InspState:
    t0 = time.perf_counter()
    out: InspState = {"trace": list(s.get("trace", []))}
    try:
        fut = _pool.submit(get_detector().predict, s["img"], s["raw"])
        out["raw_dets"] = fut.result(timeout=config.INSPECT_TIMEOUT_S)
        out["error"] = None
        _t(out, "detect", t0, f"{len(out['raw_dets'])} phát hiện thô")
    except cf.TimeoutError:
        out["raw_dets"], out["error"] = [], f"quá thời gian {config.INSPECT_TIMEOUT_S:.0f}s"
        _t(out, "detect", t0, "TIMEOUT -> fail-safe")
    except Exception as e:  # broken model / corrupt image
        out["raw_dets"], out["error"] = [], f"{type(e).__name__}"
        _t(out, "detect", t0, f"LỖI {type(e).__name__} -> fail-safe")
    out["detect_ms"] = out["trace"][-1]["ms"]
    return out


def n_classify(s: InspState) -> InspState:
    t0 = time.perf_counter()
    dets = enrich(s.get("raw_dets") or [], s["w"], s["h"])
    out = {"dets": dets, "trace": list(s["trace"])}
    sev = ", ".join(f"{d['cls']}:{d['severity']}" for d in dets) or "không lỗi"
    _t(out, "classify", t0, sev)
    return out


def n_decide(s: InspState) -> InspState:
    t0 = time.perf_counter()
    if s.get("error"):
        dec, reason, fs = "NEEDS_REVIEW", f"{FAILSAFE_REASON} ({s['error']})", True
    else:
        dec, reason = decide(s["dets"])
        fs = False
    out = {"decision": dec, "reason": reason, "fail_safe": fs, "trace": list(s["trace"])}
    _t(out, "decide", t0, f"{dec}: {reason}")
    return out


def n_route(s: InspState) -> InspState:
    t0 = time.perf_counter()
    out = {"trace": list(s["trace"])}
    _t(out, "route", t0, "-> hitl" if s["decision"] == "NEEDS_REVIEW" else "-> finalize")
    return out


def n_hitl(s: InspState) -> InspState:
    t0 = time.perf_counter()
    out = {"status": "PENDING_REVIEW", "final": None, "signal": "HOLD", "trace": list(s["trace"])}
    _t(out, "hitl", t0, "Vào hàng chờ Trưởng QC, trạm GIỮ LẠI (không loại bỏ khi chưa duyệt)")
    return out


def n_finalize(s: InspState) -> InspState:
    t0 = time.perf_counter()
    if s["decision"] == "PASS":
        out = {"status": "PASS", "final": "PASS", "signal": "RELEASE"}
        msg = "Cho qua (RELEASE)"
    else:  # FAIL: held aside; physical scrap (REJECT) only after lead confirms
        out = {"status": "FAIL", "final": "FAIL", "signal": "HOLD"}
        msg = "FAIL theo luật, trạm GIỮ LẠI; lệnh loại bỏ chỉ sau khi Trưởng QC xác nhận"
    out["trace"] = list(s["trace"])
    _t(out, "finalize", t0, msg)
    return out


def _build():
    g = StateGraph(InspState)
    for name, fn in [("detect", n_detect), ("classify", n_classify), ("decide", n_decide), ("route", n_route),
                     ("hitl", n_hitl), ("finalize", n_finalize)]:
        g.add_node(name, fn)
    g.add_edge(START, "detect")
    g.add_edge("detect", "classify")
    g.add_edge("classify", "decide")
    g.add_edge("decide", "route")
    g.add_conditional_edges("route", lambda s: "hitl" if s["decision"] == "NEEDS_REVIEW" else "finalize",
                            {"hitl": "hitl", "finalize": "finalize"})
    g.add_edge("hitl", END)
    g.add_edge("finalize", END)
    return g.compile()


GRAPH = _build()


def run(img, raw: bytes) -> InspState:
    w, h = img.size
    try:
        return GRAPH.invoke({"img": img, "raw": raw, "w": w, "h": h, "trace": []})
    except Exception as e:  # last-resort fail-safe: never crash the station
        return {"dets": [], "decision": "NEEDS_REVIEW", "reason": f"{FAILSAFE_REASON} ({type(e).__name__})",
                "fail_safe": True, "status": "PENDING_REVIEW", "final": None, "signal": "HOLD",
                "trace": [{"node": "error", "ms": 0, "summary": type(e).__name__}], "detect_ms": 0}
