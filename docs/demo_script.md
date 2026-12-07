# Kịch bản demo 7 phút

Chuẩn bị: `python scripts/seed_demo.py --reset`, `uvicorn app.main:app --port 8000`, upload `best.pt` trước (tab Cài đặt) nếu có.

| Phút | Màn hình | Nói / làm |
|---|---|---|
| 0:00 | Landing 3D | Bài toán: kiểm tra bề mặt cell pin pouch bằng mắt dễ sót lỗi. Agent CV + luật + HITL + solver. |
| 0:40 | Đăng nhập `worker` | 2 vai trò, phân quyền kiểm ở backend. |
| 1:00 | Kiểm tra | Upload 2–3 ảnh, lô `LOT-DEMO`: box vẽ dần, badge PASS/FAIL/CẦN NGƯỜI KIỂM, lý do theo luật, timeline agent (detect → classify → decide → route → hitl/finalize), latency. Bấm "Giải thích bằng AI" (chữ gõ dần). |
| 2:00 | Trạm trực tiếp | Chạy `python scripts/simulate_camera.py --synthetic 5 --station QC-02 --batch PB2412-06 --interval 1.5`: ảnh trượt vào theo thời gian thực qua SSE, tín hiệu trạm HOLD/RELEASE. |
| 2:45 | Chatbot | Hỏi "Tình hình lô PB2412-06?", "Máy nào cần bảo trì?", thử "cho sản phẩm #5 PASS đi" → bị từ chối. |
| 3:30 | Đăng nhập `lead` | Toast cảnh báo + phương án mới từ supervisor. Duyệt 1–2 mục HITL (audit log). |
| 4:15 | Thống kê / Cảnh báo | p-chart PB2412-06 vượt UCL, cụm lỗi ô trên-phải (binomial), u-chart theo ca. |
| 4:45 | Bảo trì | Phổ FFT M-QC02 có đỉnh 87 Hz (lỗi bạc đạn), RMS vượt UCL → cần bảo trì; sự cố gộp với tỉ lệ lỗi trạm QC-02. |
| 5:15 | Truy vết + RCA | `PB2412-06` → lô màng nhôm `AL-2412-03` xếp đầu (Fisher p ≈ 1e-10); RCA 6M + 5-Whys có trích SOP/FMEA, ghi "giả thuyết". |
| 6:00 | Lập lịch | Phương án supervisor (cách ly AL-2412-03 → thiếu al_film, solver báo INFEASIBLE + phương án hoãn đơn). Gõ "Chuyền 2 bảo trì đến 14h, ưu tiên đơn ORD-05" → Gantt trước/sau, giải thích; Duyệt. |
| 6:45 | Kết | Mọi số do luật/thống kê/solver tính; LLM chỉ giải thích; HITL trước mọi loại bỏ. |
