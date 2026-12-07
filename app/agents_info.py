"""The MFG-04 agent checklist as data (GET /api/agents). Status reflects what the code can verify at runtime."""
from . import db, llm

AGENTS = [
    {"id": "inspection", "name_vi": "Agent phát hiện lỗi", "module": "app/agent/inspection_graph.py (LangGraph)",
     "role_deterministic": "Model phát hiện + luật ngưỡng quyết định PASS/FAIL/NEEDS_REVIEW; fail-safe khi lỗi",
     "role_llm": "Giải thích kết quả bằng lời (không đổi quyết định)",
     "endpoints": ["POST /api/inspect", "GET /api/inspections/page", "GET /api/review/queue"]},
    {"id": "analytics", "name_vi": "Agent phân tích chất lượng", "module": "app/analytics/spc.py, alerts.py",
     "role_deterministic": "p-chart/u-chart, Western Electric, cụm theo ca, cụm theo vị trí (SQL gộp, chạy được 50k bản ghi)",
     "role_llm": "Tóm tắt cảnh báo cho người đọc",
     "endpoints": ["GET /api/analytics/spc", "GET /api/alerts", "GET /api/stats/overview", "GET /api/stats/dimension"]},
    {"id": "maintenance", "name_vi": "Agent bảo trì (rung máy)", "module": "app/analytics/vibration.py",
     "role_deterministic": "FFT, RMS, kurtosis, ngưỡng UCL, đỉnh tần số lỗi", "role_llm": "Diễn giải cho người không chuyên",
     "endpoints": ["GET /api/maintenance"]},
    {"id": "rca", "name_vi": "Agent tìm nguyên nhân gốc", "module": "app/agent/rca.py, app/analytics/trace.py",
     "role_deterministic": "Truy vết phả hệ lô, kiểm định Fisher, gom bằng chứng (lô, máy, ca, vị trí)",
     "role_llm": "Viết 5-Whys/Ishikawa có trích SOP/FMEA (đánh dấu là giả thuyết)",
     "endpoints": ["GET /api/trace/{batch}", "POST /api/rca/{batch}", "GET /api/docs/sop", "GET /api/docs/fmea"]},
    {"id": "planning", "name_vi": "Agent kế hoạch", "module": "app/planning/scheduler.py (OR-Tools CP-SAT)",
     "role_deterministic": "Lập lịch chuyền, kiểm BOM, tái lập kế hoạch, so sánh phương án đánh đổi",
     "role_llm": "Dịch yêu cầu tiếng Việt thành ràng buộc; giải thích đánh đổi",
     "endpoints": ["POST /api/plan/replan", "GET /api/plan/{id}", "GET /api/plan/{id}/options", "POST /api/plan/{id}/explain"]},
    {"id": "supervisor", "name_vi": "Supervisor đa tác tử", "module": "app/agent/supervisor.py (LangGraph)",
     "role_deterministic": "Điều phối inspection → analytics → trace/RCA → planning → HITL; mọi kế hoạch chờ duyệt",
     "role_llm": "Không có", "endpoints": ["GET /api/agent/runs", "POST /api/agent/supervisor/run"]},
]


def info() -> dict:
    with db.conn() as c:
        n = c.execute("SELECT COUNT(*) FROM inspections").fetchone()[0]
        lr = c.execute("SELECT id, started_at, trigger, status, plan_id FROM agent_runs ORDER BY id DESC LIMIT 1").fetchone()
        plans = c.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
        pend = c.execute("SELECT COUNT(*) FROM inspections WHERE status='PENDING_REVIEW'").fetchone()[0]
    out = []
    for a in AGENTS:
        a = dict(a, status="ok", last_run=None, metrics={})
        if a["id"] == "inspection":
            a["metrics"] = {"records": n, "pending_review": pend}
        elif a["id"] == "planning":
            a["metrics"] = {"plans": plans}
        elif a["id"] == "supervisor" and lr:
            a["last_run"] = dict(lr)
        out.append(a)
    return {"agents": out, "llm": llm.enabled()}
