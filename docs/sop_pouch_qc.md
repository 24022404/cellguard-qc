# SOP kiểm tra bề mặt cell pin pouch (tài liệu mẫu tự soạn cho demo)

> Tài liệu mẫu phục vụ demo dự án, không phải SOP của bất kỳ doanh nghiệp nào.

## 1. Phạm vi
Áp dụng cho trạm kiểm tra bề mặt vỏ nhôm (pouch) của cell pin dùng cho xe điện, sau công đoạn đóng gói và trước công đoạn hóa thành.

## 2. Trách nhiệm
### 2.1 Công nhân trạm QC
Đặt cell đúng đồ gá, chụp ảnh, theo dõi kết quả agent. Không tự loại bỏ cell khi hệ thống báo GIỮ LẠI (HOLD); đặt cell vào khay chờ kiểm có dán nhãn.
### 2.2 Trưởng QC
Duyệt hàng chờ HITL trong ca, xác nhận FAIL trước khi loại bỏ (REJECT), duyệt phương án lập lịch lại và chỉnh ngưỡng tin cậy.

## 3. Xử lý theo loại lỗi
### 3.1 Xước (pouch_scratch)
Xước nông, dài < 5 mm, không lộ lớp nhôm: minor. Xước lộ lớp nhôm hoặc diện tích lớn: nâng mức, giữ lại chờ Trưởng QC. Kiểm tra băng tải, khay và mép đồ gá có gờ sắc.
### 3.2 Móp (pouch_dent)
Mọi vết móp: tối thiểu major, cách ly cell. Vết móp lớn (diện tích > 3% ảnh) là critical: bắt buộc HITL, không đưa sang hóa thành vì nguy cơ chập trong. Kiểm tra lực kẹp đồ gá, robot gắp và khay vận chuyển.
### 3.3 Gấp / nhăn vỏ (pouch_fold)
Nhăn ở mép seal hoặc gấp sai: major. Kiểm tra khuôn gấp mép, sức căng màng nhôm và lô màng nhôm đang dùng.
### 3.4 Nhiễm bẩn / dị vật (pouch_contamination)
Vết bẩn lau được: làm sạch và kiểm lại. Dị vật bám chặt hoặc cặn điện giải: major, cách ly và kiểm tra đầu bơm điện giải, đếm hạt phòng sạch.

## 4. Quyết định và HITL
### 4.1 Quy tắc quyết định
PASS/FAIL/CẦN NGƯỜI KIỂM do bộ luật xác định theo ngưỡng tin cậy (CONF_MIN, CONF_HIGH) và mức nghiêm trọng. Chatbot và LLM không được thay đổi quyết định.
### 4.2 Duyệt HITL
Cell mơ hồ hoặc critical vào hàng chờ. Trưởng QC xem ảnh, vùng khoanh và lý do, chọn PASS hoặc FAIL, ghi chú. Mọi lần duyệt được ghi audit log.
### 4.3 An toàn tích hợp trạm
Khi hệ thống lỗi, quá thời gian hoặc model không phản hồi: trạm GIỮ LẠI cell (HOLD). Lệnh loại bỏ (REJECT) chỉ phát sau khi Trưởng QC xác nhận FAIL.

## 5. Cảnh báo thống kê và vật tư
### 5.1 SPC
Tỉ lệ lỗi lô vượt UCL 3σ hoặc vi phạm luật Western Electric: báo Trưởng QC, truy vết lô vật tư và máy liên quan.
### 5.2 Cụm lỗi cùng vị trí
Lỗi dồn vào cùng ô lưới (kiểm định nhị thức p < 0.01): nghi khuôn/đồ gá, dừng kiểm tra đồ gá trước ca tiếp.
### 5.3 Lô vật tư nghi lỗi
Lô màng nhôm/điện cực có tỉ lệ lỗi cao bất thường (Fisher p < 0.05): đề xuất cách ly lô, IQC kiểm lại, lập lịch lại sản xuất bằng solver và Trưởng QC duyệt.

## 6. Bảo trì thiết bị
### 6.1 Rung động
RMS hoặc năng lượng dải tần lỗi bạc đạn vượt UCL 3σ của chính máy đó, hoặc RMS tăng 8 điểm liên tiếp: lên lịch bảo trì, kiểm tra bạc đạn và trục. Lỗi bạc đạn có thể gây rung làm xước/móp cell trên băng tải.
