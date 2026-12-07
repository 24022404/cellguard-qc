"""Deterministic decision rules (no LLM involved in PASS/FAIL).

- conf < CONF_MIN                      -> ignored
- no remaining defects                 -> PASS
- any defect CONF_MIN <= conf < HIGH   -> NEEDS_REVIEW (ambiguous)
- any confident defect with severity critical -> NEEDS_REVIEW (HITL before scrapping)
- otherwise (confident minor/major defects)   -> FAIL
"""
from . import config


def location_label(box, w, h) -> str:
    cx, cy = (box[0] + box[2]) / 2 / w, (box[1] + box[3]) / 2 / h
    v = "trên" if cy < 1 / 3 else ("giữa" if cy < 2 / 3 else "dưới")
    hz = "trái" if cx < 1 / 3 else ("giữa" if cx < 2 / 3 else "phải")
    return "chính giữa" if v == hz == "giữa" else f"{v}-{hz}"


def grid_cell(box, w, h) -> int:
    cx, cy = (box[0] + box[2]) / 2 / w, (box[1] + box[3]) / 2 / h
    return min(2, int(cy * 3)) * 3 + min(2, int(cx * 3))


def enrich(dets: list[dict], w: int, h: int) -> list[dict]:
    out = []
    for d in dets:
        if d["conf"] < config.CONF_MIN:
            continue
        x1, y1, x2, y2 = d["box"]
        area = max(0.0, (x2 - x1) * (y2 - y1)) / float(w * h)
        sev = config.BASE_SEVERITY.get(d["cls"], 2)  # unknown class -> major
        if area > config.AREA_UPGRADE:
            sev = min(3, sev + 1)
        d = dict(d)
        d.update(
            area_ratio=round(area, 4),
            severity=config.SEVERITY_NAME[sev],
            severity_level=sev,
            ambiguous=d["conf"] < config.CONF_HIGH,
            label_vi=config.CLASS_VI.get(d["cls"], d["cls"]),
            location=location_label(d["box"], w, h),
            grid_cell=grid_cell(d["box"], w, h),
        )
        out.append(d)
    return out


def decide(dets: list[dict]) -> tuple[str, str]:
    if not dets:
        return "PASS", "Không phát hiện lỗi vượt ngưỡng tin cậy tối thiểu"
    amb = [d for d in dets if d["ambiguous"]]
    crit = [d for d in dets if not d["ambiguous"] and d["severity"] == "critical"]
    if crit:
        return "NEEDS_REVIEW", f"{len(crit)} lỗi mức nghiêm trọng (critical): bắt buộc Trưởng QC duyệt trước khi loại bỏ"
    if amb:
        return "NEEDS_REVIEW", (f"{len(amb)} phát hiện có độ tin cậy mơ hồ "
                                f"({config.CONF_MIN:.2f}–{config.CONF_HIGH:.2f}): chuyển người kiểm")
    return "FAIL", f"{len(dets)} lỗi chắc chắn (conf ≥ {config.CONF_HIGH:.2f}), mức minor/major"
