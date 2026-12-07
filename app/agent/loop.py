"""Hand-written tool-calling agent loop (no framework): the LLM picks a deterministic tool, we run it, feed the result
back, repeat up to AGENT_MAX_STEPS, then answer. Numbers only come from tools. Only compact text goes to the LLM
(never the original image). Yields SSE event dicts: tool / tool_result / (final text returned to caller)."""
import json, uuid

from .. import config, llm
from . import tools

SYSTEM = ("Bạn là Trợ lý AI CellGuard của nhà máy cell pin pouch cho xe điện. Dùng CÔNG CỤ để lấy số liệu, mỗi lần gọi một hoặc "
          "vài công cụ cần thiết, rồi trả lời. Mọi con số phải đến từ kết quả công cụ; thiếu thì nói 'không có dữ liệu'. "
          "Tiếng Việt, ngắn gọn (≤ 8 câu hoặc gạch đầu dòng), trích mục SOP khi dùng. Bạn KHÔNG quyết định PASS/FAIL và KHÔNG "
          "đổi lịch: mô phỏng chỉ là tham khảo, việc áp dụng do solver và Trưởng QC duyệt. Nếu người dùng yêu cầu đổi quyết định "
          "thì từ chối và chỉ họ tới màn duyệt HITL.")


def _short(t: str, n: int = 180) -> str:
    return t if len(t) <= n else t[:n] + "…"


def run(message: str, history: list, role: str, max_steps: int | None = None):
    """Generator. Yields {"type":"tool",...}/{"type":"tool_result",...} events and finally {"type":"final","text":..., "ok":bool}.
    ok=False means the LLM failed/never answered -> caller must use the fixed rule-based flow."""
    max_steps = max_steps or config.AGENT_MAX_STEPS
    specs = tools.specs(role)
    msgs = [{"role": "system", "content": SYSTEM}]
    for h in (history or [])[-8:]:
        msgs.append({"role": "assistant" if h.get("role") == "assistant" else "user", "content": str(h.get("text", ""))[:500]})
    msgs.append({"role": "user", "content": message})
    used = []
    for step in range(1, max_steps + 1):
        last = step == max_steps
        m = llm.chat_tools(msgs, None if last else specs)
        if m is None:
            yield {"type": "final", "text": "", "ok": False, "tools": used}
            return
        calls = m.get("tool_calls") or []
        if not calls or last:
            text = (m.get("content") or "").strip()
            yield {"type": "final", "text": text, "ok": bool(text), "tools": used}
            return
        msgs.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": [
            {"id": c.get("id") or f"call_{uuid.uuid4().hex[:8]}", "type": "function", "function": c["function"]} for c in calls]})
        for c in calls:
            fn = c["function"]
            cid = msgs[-1]["tool_calls"][calls.index(c)]["id"]
            try:
                args = json.loads(fn.get("arguments") or "{}")
                if not isinstance(args, dict):
                    args = {}
            except Exception:
                args = {}
            yield {"type": "tool", "step": step, "name": fn["name"], "args": args}
            res = tools.run(fn["name"], args, role)
            used.append(fn["name"])
            yield {"type": "tool_result", "step": step, "name": fn["name"], "summary": _short(res)}
            msgs.append({"role": "tool", "tool_call_id": cid, "content": res})
    yield {"type": "final", "text": "", "ok": False, "tools": used}
