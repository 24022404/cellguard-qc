"""Single source for the Thuật ngữ page, UI "?" tooltips and the chatbot. Terms stay; plain-Vietnamese gloss is added."""
TERMS = [
    ("SPC", "Theo dõi biến động chất lượng", "Dùng thống kê để biết quy trình đang ổn định hay đã lệch khỏi mức bình thường.", "quality", "Tỉ lệ lỗi của lô vượt UCL thì cảnh báo."),
    ("p-chart", "Biểu đồ tỉ lệ lỗi", "Vẽ tỉ lệ sản phẩm lỗi của từng lô cùng hai đường giới hạn; điểm nằm ngoài là bất thường.", "quality", "Lô F có 60% lỗi, cao hơn đường UCL."),
    ("u-chart", "Biểu đồ số lỗi trên mỗi sản phẩm", "Như p-chart nhưng đếm số lỗi (một sản phẩm có thể nhiều lỗi) theo ca.", "quality", ""),
    ("UCL", "Mức cảnh báo trên", "Giới hạn trên (trung bình + 3 độ lệch chuẩn); vượt mức này là hiếm khi xảy ra do ngẫu nhiên.", "quality", ""),
    ("LCL", "Mức cảnh báo dưới", "Giới hạn dưới của biểu đồ kiểm soát.", "quality", ""),
    ("Western Electric", "Bộ luật phát hiện xu hướng", "Các luật bổ sung (ví dụ nhiều điểm liên tiếp cùng một phía) để thấy lệch sớm trước khi vượt UCL.", "quality", ""),
    ("FFT", "Phân tích rung máy", "Tách tín hiệu rung thành các tần số để thấy đỉnh bất thường, ví dụ do bạc đạn mòn.", "maintenance", "Đỉnh 87 Hz tăng dần ở máy M-QC02."),
    ("RMS", "Mức rung trung bình", "Độ lớn rung tổng thể của máy.", "maintenance", ""),
    ("Kurtosis", "Độ nhọn của tín hiệu rung", "Cao khi có các xung va đập đột ngột, dấu hiệu sớm của hư hỏng.", "maintenance", ""),
    ("HITL", "Chờ người duyệt", "Human-in-the-loop: hệ thống không tự loại sản phẩm nghi ngờ hoặc nghiêm trọng mà chờ Trưởng QC xác nhận.", "ai", ""),
    ("RCA", "Tìm nguyên nhân gốc", "Root cause analysis: truy từ lỗi ra nguyên nhân gốc thay vì chỉ xử lý hiện tượng.", "ai", ""),
    ("5-Whys", "Hỏi 'vì sao' năm lần", "Hỏi vì sao liên tiếp để đi từ hiện tượng đến nguyên nhân gốc.", "ai", ""),
    ("Ishikawa 6M", "Sơ đồ xương cá sáu nhóm nguyên nhân", "Phân nguyên nhân vào: Người, Máy, Phương pháp, Vật liệu, Đo lường, Môi trường.", "ai", ""),
    ("conf", "Độ chắc chắn", "Mức tin cậy (0 đến 1) của model cho một phát hiện; thấp thì chuyển người kiểm.", "ai", ""),
    ("severity", "Mức nghiêm trọng", "minor (nhẹ), major (đáng kể), critical (nghiêm trọng, bắt buộc người duyệt).", "ai", ""),
    ("fail-safe", "Chế độ an toàn khi lỗi", "Khi ảnh hỏng hoặc quá thời gian, hệ thống chuyển sang cần người kiểm thay vì cho qua.", "ai", ""),
    ("bounding box", "Khung khoanh vùng lỗi", "Hình chữ nhật model vẽ quanh chỗ nghi có lỗi.", "ai", ""),
    ("YOLO", "Model nhận diện lỗi trên ảnh", "Họ model thị giác máy tính phát hiện và khoanh vùng lỗi trong một lần nhìn.", "ai", ""),
    ("SOP", "Quy trình thao tác chuẩn", "Tài liệu nêu cách kiểm tra và xử lý chuẩn tại trạm.", "quality", ""),
    ("FMEA", "Phân tích kiểu lỗi và tác động", "Bảng liệt kê kiểu lỗi, nguyên nhân, mức rủi ro (RPN) và hành động.", "quality", ""),
    ("RPN", "Điểm ưu tiên rủi ro", "Mức nghiêm trọng × tần suất × khả năng phát hiện; càng cao càng cần xử lý trước.", "quality", ""),
    ("BOM", "Định mức vật tư", "Danh sách và số lượng vật tư cần cho mỗi cell pin.", "planning", ""),
    ("CP-SAT", "Bộ giải lập lịch của OR-Tools", "Thuật toán toán học tìm lịch chuyền thỏa mọi ràng buộc; con số lịch do nó tính, không do AI đoán.", "planning", ""),
    ("OR-Tools", "Bộ công cụ tối ưu hóa của Google", "Thư viện giải bài toán lập lịch và phân bổ.", "planning", ""),
    ("Makespan", "Tổng thời gian hoàn thành", "Thời điểm xong đơn cuối cùng.", "planning", ""),
    ("Tardiness", "Độ trễ so với hạn giao", "Số giờ một đơn hoàn thành sau hạn.", "planning", ""),
    ("Replan", "Lập lại kế hoạch", "Tính lại lịch khi có sự cố (máy dừng, lô vật tư bị cách ly).", "planning", ""),
    ("Quarantine", "Cách ly lô vật tư", "Không cho dùng lô nghi ngờ cho đến khi QC xác nhận.", "planning", ""),
    ("Phả hệ lô", "Truy vết lô thành phẩm về lô vật tư", "Cho biết sản phẩm dùng lô nguyên liệu nào, máy nào, ca nào.", "quality", ""),
    ("Fisher exact", "Kiểm định so sánh hai nhóm", "Kiểm tra lô vật tư nghi ngờ có thật sự đi cùng tỉ lệ lỗi cao hay chỉ do ngẫu nhiên.", "quality", ""),
    ("p-value", "Xác suất do ngẫu nhiên", "Càng nhỏ (dưới 0,05) càng ít khả năng chỉ là trùng hợp.", "quality", ""),
    ("Supervisor", "Tác tử điều phối", "Chuỗi tự động nối: phát hiện, phân tích, truy vết, lập lại kế hoạch, chờ người duyệt.", "ai", ""),
    ("Trợ lý AI CellGuard", "Agent ngôn ngữ do công ty phát triển", "Chỉ diễn giải và dịch yêu cầu; không quyết định PASS/FAIL, không tự tính lịch.", "ai", ""),
    ("Mô phỏng", "Dữ liệu giả lập", "Số liệu sinh bằng chương trình để thử quy mô; không phải kết quả model thật.", "ui", ""),
    ("Virtual list", "Danh sách ảo", "Chỉ vẽ các dòng đang nhìn thấy nên cuộn mượt với hàng chục nghìn bản ghi.", "ui", ""),
]


def terms() -> list[dict]:
    return [{"term": t, "plain": p, "tip": tip, "group": g, "example": ex} for t, p, tip, g, ex in TERMS]


def for_prompt(max_items: int = 12) -> str:
    return "; ".join(f"{t} ({p})" for t, p, *_ in TERMS[:max_items])
