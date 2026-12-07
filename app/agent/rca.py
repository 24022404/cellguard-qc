"""Trace/RCA agent: code gathers evidence, Gemini writes Ishikawa 6M + 5-Whys as JSON (validated);
fallback builds the same structure from FMEA (sorted by RPN) + trace results."""
from collections import Counter

from .. import config, kb, llm
from ..analytics import alerts as alerts_mod, spc, trace as trace_mod
from ..explain import FMEA

SIX_M = ["Man", "Machine", "Method", "Material", "Measurement", "Environment"]
SIX_M_VI = {"Man": "Con người", "Machine": "Máy móc", "Method": "Phương pháp", "Material": "Vật liệu",
            "Measurement": "Đo lường", "Environment": "Môi trường"}
NOTE = "Giả thuyết, cần QC xác nhận"

SCHEMA = {
    "type": "object",
    "properties": {
        "ishikawa": {"type": "object", "properties": {m: {"type": "object", "properties": {
            "hypothesis": {"type": "string"}, "evidence": {"type": "string"}}, "required": ["hypothesis", "evidence"]}
            for m in SIX_M}, "required": SIX_M},
        "five_whys": {"type": "array", "items": {"type": "string"}},
        "actions": {"type": "array", "items": {"type": "string"}},
        "citations": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "string", "enum": ["thấp", "trung bình", "cao"]},
    },
    "required": ["ishikawa", "five_whys", "actions", "citations", "confidence"],
}


def gather(batch_id: str) -> dict | None:
    mine = spc.query_rows("batch_id=?", (batch_id,), limit=5000)
    tr = trace_mod.trace(batch_id)
    if not mine and not tr:
        return None
    cls = Counter(d["cls"] for r in mine for d in r["detections"])
    cells = Counter(d.get("grid_cell") for r in mine for d in r["detections"])
    shifts = Counter(r["shift"] for r in mine if spc.is_defective(r))
    stations = sorted({r["station"] for r in mine})
    al = [a for a in alerts_mod.compute()
          if a["target"] == batch_id or a.get("station") in stations or a["kind"] in ("location_cluster",)
          or (a["kind"] == "incident" and a["target"] in stations)]
    kws = [k for c in cls for k in kb.CLASS_KEYWORDS.get(c, [c])]
    if tr and tr["suspect"]:
        kws += [tr["suspect"]["type"] or ""]
    if any(a["kind"] == "vibration" for a in al):
        kws += ["rung", "bạc đạn"]
    docs = kb.search(kws + ["màng nhôm"])
    return {"batch_id": batch_id, "n": len(mine), "defective": sum(spc.is_defective(r) for r in mine),
            "defects_by_class": dict(cls), "defects_by_cell": {str(k): v for k, v in cells.items()},
            "defective_by_shift": dict(shifts), "stations": stations,
            "alerts": [{k: a[k] for k in ("kind", "target", "message", "rule")} for a in al][:10],
            "trace": {"suspect": tr["suspect"] if tr else None,
                      "materials": [{k: m[k] for k in ("lot_id", "type", "supplier", "with", "without", "p_value")}
                                    for m in (tr["materials"] if tr else [])][:5],
                      "machines": tr["machines"] if tr else []},
            "sop": [{"id": s["id"], "title": s["title"], "text": s["text"][:400]} for s in docs["sop"]],
            "fmea": docs["fmea"][:5]}


def _fallback(ev: dict) -> dict:
    top = max(ev["defects_by_class"], key=ev["defects_by_class"].get) if ev["defects_by_class"] else None
    k = FMEA.get(top, {})
    ish_src = k.get("ishikawa", {})
    m_map = {"Man": "Con người", "Machine": "Máy móc", "Method": "Phương pháp", "Material": "Vật liệu",
             "Measurement": "Đo lường", "Environment": "Môi trường"}
    sus = ev["trace"]["suspect"]
    vib = [a for a in ev["alerts"] if a["kind"] == "vibration"]
    ish = {}
    for m in SIX_M:
        hyp = ish_src.get(m_map[m], "chưa có dữ liệu")
        evid = "FMEA tham khảo"
        if m == "Material" and sus:
            hyp = f"Lô vật tư {sus['lot_id']} ({sus['type']}) nghi lỗi"
            evid = f"Fisher exact p={sus['p_value']}: tỉ lệ lỗi các lô dùng {sus['lot_id']} cao hơn hẳn"
        if m == "Machine" and vib:
            hyp = vib[0]["message"]
            evid = vib[0]["rule"]
        ish[m] = {"hypothesis": hyp, "evidence": evid}
    whys = list(k.get("whys", []))[:5] or ["Không đủ dữ liệu"] * 5
    if sus:
        whys[-1] = f"Lô vật tư {sus['lot_id']} không đạt nhưng chưa bị chặn ở kiểm tra đầu vào (IQC)"
    actions = []
    if sus:
        actions.append(f"Cách ly lô vật tư {sus['lot_id']} và kiểm tra lại IQC")
    if vib:
        actions.append(f"Lên lịch bảo trì {vib[0]['target']} (kiểm tra bạc đạn)")
    actions += [r["action"] for r in ev["fmea"][:2] if r.get("action")]
    if k.get("action"):
        actions.append(k["action"])
    cites = [f"SOP {s['id']}" for s in ev["sop"][:3]] + [f"FMEA {r['item']}/{r['failure_mode']} (RPN {r['RPN']})" for r in ev["fmea"][:3]]
    return {"ishikawa": ish, "five_whys": whys, "actions": actions[:5], "citations": cites,
            "confidence": "trung bình" if sus or vib else "thấp"}


def _valid(d) -> bool:
    try:
        return (all(m in d["ishikawa"] and d["ishikawa"][m].get("hypothesis") for m in SIX_M)
                and len(d["five_whys"]) >= 3 and isinstance(d["actions"], list))
    except Exception:
        return False


def run(batch_id: str) -> dict | None:
    ev = gather(batch_id)
    if ev is None:
        return None
    res, source = None, "template"
    if llm.enabled():
        import json
        prompt = ("Phân tích nguyên nhân gốc rễ cho lô cell pin pouch dưới đây. Chỉ dùng số liệu trong BẰNG CHỨNG, "
                  "trích mục SOP (ví dụ 'SOP 3.2') và FMEA khi dùng. Ishikawa 6M với khóa tiếng Anh "
                  f"{SIX_M}, nội dung tiếng Việt. 5-Whys đúng 5 câu. Không thay đổi quyết định PASS/FAIL.\n\n"
                  "BẰNG CHỨNG (JSON):\n" + json.dumps(ev, ensure_ascii=False, default=str))
        out = llm.generate_json(prompt, SCHEMA, system="Bạn là kỹ sư chất lượng nhà máy pin. Trả lời đúng JSON schema.")
        if out and _valid(out):
            res, source = out, f"gemini:{llm.model_name()}"
    if res is None:
        res = _fallback(ev)
    res["five_whys"] = (list(res["five_whys"]) + ["(không đủ dữ liệu)"] * 5)[:5]
    return {"batch_id": batch_id, "source": source, **res, "note": NOTE, "labels_vi": SIX_M_VI, "evidence": ev}
