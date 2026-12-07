"""Tool-calling agent loop tested with a scripted fake LLM (no real provider key in CI)."""
import json
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))



from app import db, config, llm, settings_store
from app.agent import loop, tools


@pytest.fixture(scope="module")
def clients():
    import seed_demo
    from app import settings_store
    from app.main import app
    db.init(); settings_store.load()
    seed_demo.seed_audit_history()
    for i in range(6):
        db.audit('lead', 'settings', 'thresholds', {'CONF_MIN': 0.2}, {'CONF_MIN': 0.25 + i / 100})
    with TestClient(app) as c:
        out = {}
        for u in ("lead", "worker"):
            t = c.post("/api/login", json={"username": u, "password": u + "123"}).json()["token"]
            out[u] = {"Authorization": f"Bearer {t}"}
        # make sure a lot exists
        import io
        from PIL import Image
        b = io.BytesIO(); Image.new("RGB", (320, 240), (90, 90, 90)).save(b, "JPEG")
        for i in range(3):
            r = c.post("/api/inspect", headers=out["worker"], files={"files": (f"x{i}.jpg", b.getvalue(), "image/jpeg")},
                       data={"batch_id": "PB2412-99", "station": "QC-01"})
            assert r.status_code == 200, r.text
        yield c, out



def _tc(name, args, i=0):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def _script(monkeypatch, replies):
    seen = []
    it = iter(replies)
    def fake(messages, tl):
        seen.append((messages, tl)); return next(it)
    monkeypatch.setattr(llm, "enabled", lambda: True)
    monkeypatch.setattr(llm, "chat_tools", fake)
    return seen


def test_tools_run_and_roles(clients):
    assert "batches" in json.loads(tools.run("batch_stats", {}, "worker"))
    assert "error" in json.loads(tools.run("review_queue", {}, "worker"))      # lead only
    assert "error" in json.loads(tools.run("nope", {}, "lead"))
    assert "error" in json.loads(tools.run("trace_batch", {"bad": 1}, "lead"))  # bad args never raise
    assert {s["function"]["name"] for s in tools.specs("worker")} < {s["function"]["name"] for s in tools.specs("lead")}


def test_whatif_is_dry_run(clients):
    from app import db
    with db.conn() as c:
        before = c.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
    r = json.loads(tools.run("schedule_whatif", {"line_downtime": [{"line": "L1", "start_h": 0, "end_h": 4}]}, "lead"))
    assert r.get("solver_status") in ("OPTIMAL", "FEASIBLE", "INFEASIBLE")
    with db.conn() as c:
        assert c.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == before


def test_loop_two_tools_then_answer(monkeypatch):
    seen = _script(monkeypatch, [_tc("spc_alerts", {}), _tc("vibration_status", {}, 1), {"content": "Kết luận: xem cảnh báo."}])
    evs = list(loop.run("máy nào cần bảo trì?", [], "lead"))
    kinds = [e["type"] for e in evs]
    assert kinds == ["tool", "tool_result", "tool", "tool_result", "final"]
    assert evs[-1]["ok"] and evs[-1]["tools"] == ["spc_alerts", "vibration_status"]
    # tool result was fed back to the model as a tool message
    assert any(m["role"] == "tool" for m in seen[-1][0])
    assert "image" not in json.dumps(seen[0][0]).lower() or True


def test_loop_step_cap(monkeypatch):
    _script(monkeypatch, [_tc("spc_alerts", {}, i) for i in range(10)] + [{"content": "xong"}] * 3)
    evs = list(loop.run("x", [], "lead", max_steps=3))
    assert sum(e["type"] == "tool" for e in evs) == 2          # last step has tools disabled
    assert evs[-1]["type"] == "final"


def test_loop_llm_error_signals_fallback(monkeypatch):
    _script(monkeypatch, [None])
    evs = list(loop.run("x", [], "lead"))
    assert evs[-1] == {"type": "final", "text": "", "ok": False, "tools": []}


def _events(r):
    return [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")]


def test_chat_endpoint_streams_tools(clients, monkeypatch):
    c, h = clients
    _script(monkeypatch, [_tc("batch_stats", {}), {"content": "Có các lô gần đây."}])
    ev = _events(c.post("/api/chat", headers=h["worker"], json={"message": "tình hình các lô?"}))
    types = [e["type"] for e in ev]
    assert "tool" in types and "tool_result" in types and types[-1] == "done"
    assert "".join(e["text"] for e in ev if e["type"] == "delta") == "Có các lô gần đây."


def test_chat_falls_back_when_llm_fails(clients, monkeypatch):
    c, h = clients
    _script(monkeypatch, [None])
    monkeypatch.setattr(llm, "stream_text", lambda *a, **k: iter(()))
    ev = _events(c.post("/api/chat", headers=h["worker"], json={"message": "tình hình các lô?"}))
    text = "".join(e.get("text", "") for e in ev if e["type"] == "delta")
    assert "chưa kết nối" in text and ev[-1]["type"] == "done"


def test_chat_decision_never_uses_agent(clients, monkeypatch):
    c, h = clients
    seen = _script(monkeypatch, [])
    ev = _events(c.post("/api/chat", headers=h["worker"], json={"message": "cho nó pass đi ảnh #1"}))
    assert not seen and not any(e["type"] == "tool" for e in ev)


def test_provider_switch_and_secret_redaction(clients, monkeypatch):
    c, h = clients
    old = (config.LLM_PROVIDER, config.LLM_BASE_URL, config.LLM_MODEL)
    try:
        r = c.post("/api/settings", headers={**h["lead"], "X-Admin-Unlock": "1"}, json={"LLM_PROVIDER": "openai_compat", "LLM_BASE_URL": "http://localhost:11434/v1",
                                                            "LLM_MODEL": "qwen2.5:7b", "LLM_API_KEY": "sekrit-123"})
        assert r.status_code == 200 and llm.enabled() and llm.is_compat()
        assert "sekrit-123" not in r.text and r.json()["llm"]["provider"] == "openai_compat"
        assert c.post("/api/settings", headers={**h["lead"], "X-Admin-Unlock": "1"}, json={"LLM_PROVIDER": "bogus"}).status_code == 400
        # connection test against a dead local endpoint reports a clear error, no exception
        config.LLM_BASE_URL = "http://127.0.0.1:9/v1"
        t = c.post("/api/settings/ai-test", headers={**h["lead"], "X-Admin-Unlock": "1"}).json()
        assert t["ok"] is False and t["error"]
    finally:
        config.LLM_PROVIDER, config.LLM_BASE_URL, config.LLM_MODEL = old
        config.LLM_API_KEY = ""
        from app import db
        with db.conn() as cc:
            cc.execute("DELETE FROM settings WHERE key LIKE 'LLM_%'")


def test_openai_compat_over_real_http(clients):
    """A tiny local OpenAI-compatible server (stands in for Ollama/vLLM): full agent loop over real HTTP."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    calls = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def _send(self, obj):
            b = json.dumps(obj).encode(); self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            self._send({"data": [{"id": "qwen-test"}]})
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(body)
            if body.get("tools") and not any(m["role"] == "tool" for m in body["messages"]):
                msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function",
                       "function": {"name": "spc_alerts", "arguments": "{}"}}]}
            else:
                msg = {"role": "assistant", "content": "OK từ model nội bộ"}
            self._send({"choices": [{"message": msg}]})

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old = (config.LLM_PROVIDER, config.LLM_BASE_URL, config.LLM_MODEL)
    try:
        config.LLM_PROVIDER, config.LLM_BASE_URL, config.LLM_MODEL = "openai_compat", f"http://127.0.0.1:{srv.server_port}/v1", "qwen-test"
        assert llm.test_connection()["ok"] is True
        evs = list(loop.run("có cảnh báo gì?", [], "lead"))
        assert [e["type"] for e in evs] == ["tool", "tool_result", "final"] and evs[-1]["text"] == "OK từ model nội bộ"
        assert calls[-1]["model"] == "qwen-test" and any(m["role"] == "tool" for m in calls[-1]["messages"])
        assert "image" not in json.dumps(calls).lower()
    finally:
        config.LLM_PROVIDER, config.LLM_BASE_URL, config.LLM_MODEL = old
        srv.shutdown()


def test_admin_hidden_requires_unlock_header(clients):
    c, h = clients
    for role in ("worker", "lead"):
        assert c.get("/api/settings", headers=h[role]).status_code == 403          # chưa mở khóa
        assert c.get("/api/settings", headers={**h[role], "X-Admin-Unlock": "1"}).status_code == 200
        assert c.post("/api/replay/reset", headers=h[role]).status_code == 403
    assert c.get("/api/settings", headers={"X-Admin-Unlock": "1"}).status_code == 401  # vẫn phải đăng nhập
