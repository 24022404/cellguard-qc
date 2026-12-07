"""Rule-based explanation (always) + Gemini analysis on demand (5-Whys / Ishikawa).

Gemini never decides PASS/FAIL; it only explains and suggests root causes. Only text is sent, never the image.
If Gemini is not configured or fails, a template-based 5-Whys/Ishikawa is returned instead.
"""
import logging
from . import config, llm

log = logging.getLogger("explain")

# Simplified FMEA-style knowledge for pouch cells (reference only, must be confirmed by QC).
FMEA = {
    "pouch_dent": {
        "cause": "va đập khi vận chuyển/xếp khay, lực kẹp đồ gá quá lớn, vật cứng rơi lên cell",
        "ishikawa": {"Máy móc": "đồ gá kẹp/robot gắp đặt lực quá lớn", "Con người": "thao tác tay mạnh, làm rơi cell",
                     "Phương pháp": "SOP xếp khay không có tấm đệm", "Vật liệu": "khay nhựa biến dạng, có gờ cứng",
                     "Môi trường": "rung động băng tải", "Đo lường": "chưa giám sát lực kẹp"},
        "whys": ["Vỏ pouch bị lõm cục bộ", "Có lực tập trung tác động lên bề mặt", "Cell bị ép/va trong khi gắp hoặc xếp khay",
                 "Lực kẹp đồ gá/robot vượt giới hạn hoặc khay có gờ cứng", "Thiếu kiểm soát định kỳ lực kẹp và tình trạng khay trong SOP"],
        "action": "kiểm tra lực kẹp đồ gá, thay khay biến dạng, bổ sung tấm đệm",
    },
    "pouch_scratch": {
        "cause": "ma sát băng tải/đồ gá, dị vật sắc trên khay, thao tác tay không đúng SOP",
        "ishikawa": {"Máy móc": "băng tải/thanh dẫn hướng mòn có cạnh sắc", "Con người": "kéo trượt cell thay vì nhấc",
                     "Phương pháp": "không có bước vệ sinh khay", "Vật liệu": "màng nhôm lớp ngoài mỏng",
                     "Môi trường": "bụi cứng trên bề mặt", "Đo lường": "không kiểm tra độ nhám băng tải"},
        "whys": ["Bề mặt pouch có vết xước dài", "Bề mặt bị cọ xát với vật cứng", "Cell trượt trên băng tải/khay có cạnh sắc",
                 "Thanh dẫn hướng mòn hoặc có dị vật", "Lịch bảo trì/vệ sinh băng tải chưa bao gồm kiểm tra cạnh sắc"],
        "action": "kiểm tra và làm nhẵn thanh dẫn hướng, vệ sinh khay, nhắc lại SOP thao tác",
    },
    "pouch_fold": {
        "cause": "lỗi ở công đoạn tạo hình/gấp mép túi nhôm, căn chỉnh màng sai, xếp chồng ép lệch",
        "ishikawa": {"Máy móc": "khuôn dập/gấp mép lệch tâm", "Con người": "cài đặt máy sai thông số",
                     "Phương pháp": "trình tự gấp mép chưa chuẩn", "Vật liệu": "màng nhôm-nhựa độ dày không đều",
                     "Môi trường": "nhiệt độ/độ ẩm làm màng co giãn", "Đo lường": "thiếu đo căn chỉnh màng trước dập"},
        "whys": ["Vỏ pouch có nếp gấp/nhăn", "Màng bị dồn khi tạo hình hoặc gấp mép", "Màng không được căng/căn đúng tâm khuôn",
                 "Cơ cấu căn chỉnh màng lệch hoặc sức căng màng sai", "Không có bước kiểm tra căn chỉnh đầu ca"],
        "action": "hiệu chỉnh khuôn gấp mép và sức căng màng, kiểm tra lô màng nhôm",
    },
    "pouch_contamination": {
        "cause": "bụi/hạt trong phòng sạch, cặn điện giải sau bơm, găng tay hoặc khay bẩn",
        "ishikawa": {"Máy móc": "đầu bơm điện giải rò/nhỏ giọt", "Con người": "găng tay bẩn, không thay theo quy định",
                     "Phương pháp": "thiếu bước lau sau bơm điện giải", "Vật liệu": "khay/màng bị bẩn từ nhà cung cấp",
                     "Môi trường": "số hạt bụi phòng sạch vượt mức", "Đo lường": "không giám sát đếm hạt liên tục"},
        "whys": ["Có vết bẩn/dị vật trên bề mặt pouch", "Vật lạ bám lên bề mặt trong quá trình sản xuất",
                 "Bề mặt tiếp xúc với điện giải rò hoặc bụi", "Đầu bơm nhỏ giọt hoặc phòng sạch vượt chuẩn hạt",
                 "Chưa có lịch kiểm tra đầu bơm và đếm hạt theo ca"],
        "action": "kiểm tra đầu bơm điện giải, đếm hạt phòng sạch, thay găng/khay",
    },
}
DECISION_VI = {"PASS": "ĐẠT", "FAIL": "KHÔNG ĐẠT", "NEEDS_REVIEW": "CẦN NGƯỜI KIỂM"}


def rule_based(dets: list[dict], decision: str, reason: str) -> str:
    lines = [f"Kết luận: {DECISION_VI[decision]} ({decision}). Lý do: {reason}."]
    if dets:
        lines.append(f"Phát hiện {len(dets)} vùng lỗi:")
        for i, d in enumerate(dets, 1):
            lines.append(
                f"  {i}. {d['label_vi']} ở vùng {d['location']}, độ tin cậy {d['conf']:.0%}, "
                f"chiếm {d['area_ratio']:.1%} diện tích ảnh, mức {d['severity']}"
                + (" (mơ hồ)" if d["ambiguous"] else "")
            )
        lines.append("Nguyên nhân có thể (tham khảo FMEA, cần QC xác nhận):")
        for c in sorted({d["cls"] for d in dets}):
            lines.append(f"  - {config.CLASS_VI.get(c, c)}: {FMEA.get(c, {}).get('cause', 'chưa có dữ liệu FMEA')}")
    return "\n".join(lines)


def template_rca(defect_counts: dict, context: str) -> str:
    if not defect_counts:
        return "Không có lỗi để phân tích nguyên nhân."
    top = max(defect_counts, key=defect_counts.get)
    k = FMEA.get(top)
    out = [f"[Phân tích theo mẫu FMEA, không dùng LLM] {context}",
           f"Lỗi chiếm ưu thế: {config.CLASS_VI.get(top, top)} ({defect_counts[top]} lần)."]
    if k:
        out.append("5-Whys:")
        out += [f"  Why {i}: {w}" for i, w in enumerate(k["whys"], 1)]
        out.append("Ishikawa (6M):")
        out += [f"  - {m}: {v}" for m, v in k["ishikawa"].items()]
        out.append(f"Hành động đề xuất: {k['action']}.")
    out.append("Lưu ý: đây là giả thuyết, cần Trưởng QC xác nhận bằng kiểm tra thực tế.")
    return "\n".join(out)


def gemini_enabled() -> bool:
    return llm.enabled()


SYSTEM = ("Bạn là kỹ sư chất lượng (QC) nhà máy sản xuất cell pin pouch cho xe điện. "
          "Quyết định PASS/FAIL đã được hệ thống luật xác định, bạn KHÔNG được thay đổi kết luận đó và KHÔNG bịa số liệu. "
          "Chỉ dựa vào dữ liệu được cung cấp và bảng FMEA tham khảo. Trả lời tiếng Việt, ngắn gọn, dạng gạch đầu dòng.\n")


def analyze(defect_counts: dict, facts: str, context: str) -> dict:
    """Root-cause analysis (5-Whys + Ishikawa). Returns {source, text}."""
    if not defect_counts:
        return {"source": "template", "text": "Không có lỗi để phân tích nguyên nhân."}
    if gemini_enabled():
        fmea = "\n".join(f"- {config.CLASS_VI.get(c, c)}: {FMEA[c]['cause']}; hành động: {FMEA[c]['action']}"
                         for c in defect_counts if c in FMEA)
        prompt = (SYSTEM + f"\nNgữ cảnh: {context}\n\nDữ liệu kiểm tra:\n{facts}\n\nBảng FMEA tham khảo:\n{fmea}\n\n"
                  "Hãy viết:\n1. Giải thích ngắn cho công nhân (2-3 câu).\n2. 5-Whys cho lỗi chính.\n"
                  "3. Sơ đồ Ishikawa dạng danh sách 6M (Máy móc, Con người, Phương pháp, Vật liệu, Môi trường, Đo lường).\n"
                  "4. 2-3 hành động khắc phục ưu tiên.\nGhi rõ đây là giả thuyết cần QC xác nhận.")
        text = llm.generate_text(prompt, timeout_s=config.GEMINI_STREAM_TIMEOUT_S)
        if text:
            return {"source": f"gemini:{llm.model_name()}", "text": text}
        return {"source": "template", "text": template_rca(defect_counts, context) + "\n(Trợ lý AI CellGuard chưa phản hồi" + (f": {llm.last_error}" if llm.last_error else "") + " · đang dùng phân tích theo mẫu)"}
    return {"source": "template", "text": template_rca(defect_counts, context)}
