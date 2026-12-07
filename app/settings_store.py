"""Runtime settings editable from the Settings page, persisted in the SQLite `settings` table (overrides env).
A legacy data/settings.json (older version) is imported once."""
import json
from . import config, db

EDITABLE = {"CONF_MIN": float, "CONF_HIGH": float, "AREA_UPGRADE": float, "GEMINI_MODEL": str,
            "GEMINI_API_KEY": str, "LLM_PROVIDER": str, "LLM_BASE_URL": str, "LLM_MODEL": str, "LLM_API_KEY": str, "LLM_SEND_IMAGE": bool, "BASE_SEVERITY": dict, "MODEL_PATH": str}
SEV_LEVEL = {"minor": 1, "major": 2, "critical": 3}


def _apply(k, v):
    if k == "BASE_SEVERITY":
        sev = dict(config.BASE_SEVERITY)
        for cls, s in v.items():
            sev[cls] = SEV_LEVEL[s] if isinstance(s, str) else int(s)
        config.BASE_SEVERITY = sev
    elif k == "LLM_SEND_IMAGE":
        config.LLM_SEND_IMAGE = bool(v)
    else:
        setattr(config, k, EDITABLE[k](v))


def load():
    if config.SETTINGS_FILE.exists():  # legacy import
        try:
            legacy = json.loads(config.SETTINGS_FILE.read_text())
            with db.conn() as c:
                for k, v in legacy.items():
                    if k in EDITABLE:
                        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, json.dumps(v)))
            config.SETTINGS_FILE.rename(config.SETTINGS_FILE.with_suffix(".json.imported"))
        except Exception:
            pass
    with db.conn() as c:
        for r in c.execute("SELECT key, value FROM settings"):
            if r["key"] in EDITABLE:
                try:
                    _apply(r["key"], json.loads(r["value"]))
                except Exception:
                    pass


def snapshot() -> dict:
    return {"CONF_MIN": config.CONF_MIN, "CONF_HIGH": config.CONF_HIGH, "AREA_UPGRADE": config.AREA_UPGRADE,
            "BASE_SEVERITY": {c: config.SEVERITY_NAME[l] for c, l in config.BASE_SEVERITY.items()}}


def update(values: dict) -> tuple[dict, dict]:
    """Validate then persist. Returns (old, new) for the audit log. Raises ValueError."""
    new = {}
    for k, v in values.items():
        if k not in EDITABLE or v is None:
            continue
        if k == "BASE_SEVERITY":
            if not isinstance(v, dict) or any(s not in SEV_LEVEL for s in v.values()):
                raise ValueError("BASE_SEVERITY: mỗi lớp phải là minor/major/critical")
            new[k] = v
        else:
            new[k] = EDITABLE[k](v).strip() if EDITABLE[k] is str else EDITABLE[k](v)
    lo, hi = new.get("CONF_MIN", config.CONF_MIN), new.get("CONF_HIGH", config.CONF_HIGH)
    if not 0 < lo < hi < 1:
        raise ValueError("Cần 0 < CONF_MIN < CONF_HIGH < 1")
    if not 0 <= new.get("AREA_UPGRADE", config.AREA_UPGRADE) <= 1:
        raise ValueError("AREA_UPGRADE phải trong [0, 1]")
    if new.get("LLM_PROVIDER", config.LLM_PROVIDER) not in ("gemini", "openai_compat"):
        raise ValueError("LLM_PROVIDER phải là gemini hoặc openai_compat")
    old = snapshot() | {"GEMINI_MODEL": config.GEMINI_MODEL, "LLM_SEND_IMAGE": config.LLM_SEND_IMAGE,
                        "LLM_PROVIDER": config.LLM_PROVIDER, "LLM_BASE_URL": config.LLM_BASE_URL, "LLM_MODEL": config.LLM_MODEL}
    if any(k in new for k in ("GEMINI_MODEL", "GEMINI_API_KEY", "LLM_PROVIDER", "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY")):
        from . import llm
        llm._resolved_model = None
        llm.last_error = None
    with db.conn() as c:
        for k, v in new.items():
            _apply(k, v)
            c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (k, json.dumps(v)))
    secret = ("GEMINI_API_KEY", "LLM_API_KEY")
    redacted = {k: ("***" if k in secret else v) for k, v in new.items()}
    return {k: old.get(k) for k in redacted if k not in secret}, redacted
