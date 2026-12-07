"""The ONLY place that talks to the external LLM backend of the CellGuard AI assistant (google-genai SDK).

Gemini never decides PASS/FAIL, schedules or stock numbers: it only explains, translates free-text constraints
into JSON (validated by code afterwards), cross-checks SOP/FMEA and answers chat. Every call degrades to
`None` / an empty stream so callers can fall back to rule-based text. The API key is never logged.
"""
import io, json, logging, threading
from . import config

log = logging.getLogger("llm")
_client = None
_client_key = None
_resolved_model = None
_lock = threading.Lock()


last_error: str | None = None
FALLBACK_MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-lite-latest"]


GEMINI_OAI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"


def _key() -> str:
    return (config.GEMINI_API_KEY or "").strip().strip('"').strip("'")


def provider() -> str:
    return "openai_compat" if config.LLM_PROVIDER == "openai_compat" else "gemini"


def is_compat() -> bool:
    return provider() == "openai_compat"


def enabled() -> bool:
    if is_compat():
        return bool((config.LLM_BASE_URL or "").strip() and (config.LLM_MODEL or "").strip())
    return bool(_key())


# ---------- OpenAI-compatible transport (used for on-prem models and for the tool-calling agent loop) ----------
def _oa_target() -> tuple[str, str, str]:
    """(base_url, api_key, model) for the active provider. Gemini is reached via its OpenAI-compatible endpoint."""
    if is_compat():
        return (config.LLM_BASE_URL.strip().rstrip("/"), (config.LLM_API_KEY or "").strip(), config.LLM_MODEL.strip())
    return GEMINI_OAI_BASE, _key(), model_name()


def _oa_post(path: str, payload: dict, timeout_s: float, stream: bool = False):
    import httpx
    base, key, _ = _oa_target()
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    return httpx.Client(timeout=timeout_s), base + path, headers


def _oa_chat(messages: list, tools: list | None = None, temperature: float = 0.3, max_tokens: int = 1500,
             json_mode: bool = False, timeout_s: float | None = None) -> dict:
    """One non-streaming chat/completions call. Returns the assistant message dict. Raises on error."""
    _, _, model = _oa_target()
    payload = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    client, url, headers = _oa_post("/chat/completions", payload, timeout_s or config.GEMINI_STREAM_TIMEOUT_S)
    with client:
        r = client.post(url, json=payload, headers=headers)
    if r.status_code >= 400:
        raise RuntimeError(f"HTTP {r.status_code}")
    return r.json()["choices"][0]["message"]


def _oa_stream(messages: list, system: str | None, timeout_s: float):
    _, _, model = _oa_target()
    msgs = ([{"role": "system", "content": system}] if system else []) + messages
    payload = {"model": model, "messages": msgs, "temperature": 0.3, "max_tokens": 1500, "stream": True}
    client, url, headers = _oa_post("/chat/completions", payload, timeout_s)
    with client, client.stream("POST", url, json=payload, headers=headers) as r:
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code}")
        for line in r.iter_lines():
            if not line.startswith("data:"):
                continue
            d = line[5:].strip()
            if d == "[DONE]":
                break
            try:
                t = json.loads(d)["choices"][0]["delta"].get("content")
            except Exception:
                continue
            if t:
                yield t


def chat_tools(messages: list, tools: list | None) -> dict | None:
    """Provider-neutral tool-calling step used by the agent loop. Returns the assistant message
    ({"content", "tool_calls"?}) or None on any error (caller falls back to the fixed flow)."""
    global last_error
    if not enabled():
        return None
    try:
        try:
            m = _oa_chat(messages, tools, temperature=0.2, max_tokens=1500)
        except RuntimeError as e:
            if "404" in str(e) and not is_compat():  # unknown Gemini model name -> pick a flash model once
                alt = _pick_flash_model(_get_client(15))
                if not alt or alt == model_name():
                    raise
                global _resolved_model
                _resolved_model = alt
                m = _oa_chat(messages, tools, temperature=0.2, max_tokens=1500)
            else:
                raise
        last_error = None
        return m
    except Exception as e:
        _fail("chat_tools", e)
        return None


def explain_error(e: Exception) -> str:
    """Map an SDK/network exception to a short Vietnamese message (never contains the key)."""
    m = str(e)
    if isinstance(e, ImportError):
        return "Thiếu thư viện kết nối AI (chạy lại: pip install -r requirements.txt)."
    if m.startswith("HTTP "):
        code = m[5:8]
        return {"401": "Khóa API bị từ chối (401).", "403": "Khóa API không có quyền dùng dịch vụ này (403).",
                "404": "Không tìm thấy model hoặc đường dẫn (404). Kiểm tra Base URL và tên model.",
                "429": "Hết hạn mức gọi (429). Đợi một lúc hoặc dùng khóa khác."}.get(code, f"Máy chủ AI trả lỗi {code}.")
    if "API_KEY_INVALID" in m or "API key not valid" in m or " 400" in m and "key" in m.lower():
        return "Khóa API không hợp lệ. Kiểm tra lại khóa đã dán (thừa dấu cách, thiếu ký tự)."
    if "PERMISSION_DENIED" in m or "403" in m:
        return "Khóa API không có quyền dùng dịch vụ này (403)."
    if "NOT_FOUND" in m or "404" in m:
        return "Tên model không tồn tại với khóa này. Chọn model trong danh sách khả dụng."
    if "RESOURCE_EXHAUSTED" in m or "429" in m:
        return "Hết hạn mức gọi (429). Đợi một lúc hoặc dùng khóa khác."
    if "timeout" in m.lower() or "Timeout" in type(e).__name__:
        return "Quá thời gian chờ phản hồi. Kiểm tra mạng."
    if "Connect" in type(e).__name__ or "connection" in m.lower() or "proxy" in m.lower():
        return "Không kết nối được tới dịch vụ AI. Kiểm tra mạng/proxy/tường lửa."
    return f"Lỗi {type(e).__name__}."


def _fail(where: str, e: Exception):
    global last_error
    last_error = explain_error(e)
    log.warning("AI %s failed: %s (%s)", where, type(e).__name__, last_error)


def _get_client(timeout_s: float):
    from google import genai
    from google.genai import types
    return genai.Client(api_key=_key(),
                        http_options=types.HttpOptions(timeout=int(timeout_s * 1000)))


def model_name() -> str:
    if is_compat():
        return config.LLM_MODEL
    return _resolved_model or config.GEMINI_MODEL


def provider_label() -> str:
    return f"on-prem/compatible: {config.LLM_MODEL}" if is_compat() else f"cloud: {model_name()}"


def list_models(client) -> list[str]:
    out = []
    for m in client.models.list():
        name = (m.name or "").replace("models/", "")
        actions = getattr(m, "supported_actions", None) or []
        if ("generateContent" in actions or not actions) and "embedding" not in name:
            out.append(name)
    return out


def _pick_flash_model(client) -> str | None:
    try:
        names = list_models(client)
        for pref in FALLBACK_MODELS:
            if pref in names:
                return pref
        return next((n for n in names if "flash" in n), names[0] if names else None)
    except Exception as e:
        log.warning("AI models.list failed: %s", type(e).__name__)
    return None


def _with_model_fallback(fn, client):
    """Run fn(model); on 404 (model name unknown) pick the first flash model from models.list() once."""
    global _resolved_model
    try:
        return fn(model_name())
    except Exception as e:
        if "404" in str(e) or "NOT_FOUND" in str(e) or "not found" in str(e).lower():
            alt = _pick_flash_model(client)
            if alt and alt != model_name():
                log.warning("AI model %s not found, using %s", model_name(), alt)
                _resolved_model = alt
                return fn(alt)
        raise


def image_part(crop_jpeg: bytes):
    from google.genai import types
    return types.Part.from_bytes(data=crop_jpeg, mime_type="image/jpeg")


def generate_text(prompt, system: str | None = None, timeout_s: float | None = None) -> str | None:
    if not enabled():
        return None
    if is_compat():
        try:
            msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": str(prompt)}]
            return (_oa_chat(msgs, timeout_s=timeout_s or config.GEMINI_STREAM_TIMEOUT_S).get("content") or "").strip() or None
        except Exception as e:
            _fail("generate_text", e)
            return None
    try:
        from google.genai import types
        client = _get_client(timeout_s or config.GEMINI_TIMEOUT_S)
        cfg = types.GenerateContentConfig(temperature=0.3, max_output_tokens=1500, system_instruction=system)
        r = _with_model_fallback(lambda m: client.models.generate_content(model=m, contents=prompt, config=cfg), client)
        global last_error
        last_error = None
        return (r.text or "").strip() or None
    except Exception as e:
        _fail("generate_text", e)
        return None


def generate_json(prompt, schema: dict, system: str | None = None) -> dict | None:
    """Structured output; returns parsed dict or None (caller validates every field anyway)."""
    if not enabled():
        return None
    if is_compat():
        try:
            sysm = (system or "") + "\nTrả lời DUY NHẤT một JSON hợp lệ theo schema: " + json.dumps(schema, ensure_ascii=False)
            msgs = [{"role": "system", "content": sysm}, {"role": "user", "content": str(prompt)}]
            txt = _oa_chat(msgs, temperature=0.2, max_tokens=2048, json_mode=True, timeout_s=config.GEMINI_STREAM_TIMEOUT_S).get("content") or ""
            txt = txt.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
            return json.loads(txt)
        except Exception as e:
            _fail("generate_json", e)
            return None
    try:
        from google.genai import types
        client = _get_client(config.GEMINI_TIMEOUT_S)
        cfg = types.GenerateContentConfig(temperature=0.2, max_output_tokens=2048, system_instruction=system,
                                          response_mime_type="application/json", response_schema=schema)
        r = _with_model_fallback(lambda m: client.models.generate_content(model=m, contents=prompt, config=cfg), client)
        return json.loads(r.text)
    except Exception as e:
        _fail("generate_json", e)
        return None


def stream_text(prompt, system: str | None = None):
    """Yield text chunks from Gemini. Without a key (or on error) yields nothing -> caller uses fallback."""
    if not enabled():
        return
    if is_compat():
        try:
            yield from _oa_stream([{"role": "user", "content": str(prompt)}], system, config.GEMINI_STREAM_TIMEOUT_S)
        except Exception as e:
            _fail("stream", e)
        return
    try:
        from google.genai import types
        client = _get_client(config.GEMINI_STREAM_TIMEOUT_S)
        cfg = types.GenerateContentConfig(temperature=0.3, max_output_tokens=1500, system_instruction=system)
        stream = _with_model_fallback(
            lambda m: client.models.generate_content_stream(model=m, contents=prompt, config=cfg), client)
        for chunk in stream:
            if chunk.text:
                yield chunk.text
    except Exception as e:
        _fail("stream", e)
        return


def defect_crop(image_path, box, max_side: int = 256) -> bytes | None:
    """Crop only the defect region (bbox + 10% margin), downscale to <= max_side px. Never the full image."""
    try:
        from PIL import Image
        img = Image.open(image_path).convert("RGB")
        w, h = img.size
        x1, y1, x2, y2 = box
        mx, my = (x2 - x1) * 0.1, (y2 - y1) * 0.1
        crop = img.crop((max(0, x1 - mx), max(0, y1 - my), min(w, x2 + mx), min(h, y2 + my)))
        crop.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        crop.save(buf, "JPEG", quality=85)
        return buf.getvalue()
    except Exception:
        return None


def test_connection() -> dict:
    """Used by the Settings 'Kiểm tra kết nối AI' button: real call, specific Vietnamese error, model list."""
    global _resolved_model, last_error
    if is_compat():
        if not enabled():
            return {"ok": False, "error": "Chưa nhập Base URL và tên model.", "models": []}
        models = []
        try:
            client, url, headers = _oa_post("/models", {}, 10)
            with client:
                r = client.get(url, headers=headers)
            if r.status_code < 400:
                models = [m.get("id") for m in r.json().get("data", []) if m.get("id")]
            m = _oa_chat([{"role": "user", "content": "Trả lời đúng một từ: OK"}], max_tokens=20, timeout_s=30)
            last_error = None
            return {"ok": True, "model": config.LLM_MODEL, "reply": (m.get("content") or "").strip()[:40], "models": models,
                    "switched": False, "provider": "openai_compat"}
        except Exception as e:
            last_error = explain_error(e)
            return {"ok": False, "error": last_error, "models": models}
    if not enabled():
        return {"ok": False, "error": "Chưa nhập khóa API.", "models": []}
    try:
        client = _get_client(15)
    except Exception as e:
        return {"ok": False, "error": explain_error(e), "models": []}
    try:
        models = list_models(client)
    except Exception as e:
        last_error = explain_error(e)
        return {"ok": False, "error": last_error, "models": []}
    tried = [model_name()] + [m for m in FALLBACK_MODELS if m in models and m != model_name()]
    err = None
    for m in tried:
        try:
            r = client.models.generate_content(model=m, contents="Trả lời đúng một từ: OK")
            _resolved_model = m if m != config.GEMINI_MODEL else None
            last_error = None
            return {"ok": True, "model": m, "reply": (r.text or "").strip()[:40], "models": models,
                    "switched": m != config.GEMINI_MODEL}
        except Exception as e:
            err = explain_error(e)
    last_error = err
    return {"ok": False, "error": err, "models": models}


if __name__ == "__main__":
    for t in stream_text("Chào ngắn gọn"):
        print(t, end="|", flush=True)
    print("\n[gemini]" if enabled() else "[fallback: chưa có GEMINI_API_KEY]")
