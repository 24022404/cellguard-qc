# Bảng bàn giao backend (07/12/2026)

Trạng thái: **ĐÃ CHẠY KIỂM CHỨNG** (kèm lệnh) · **ĐÃ CODE, CHƯA KIỂM** (lý do) · **CHƯA LÀM**.
Môi trường kiểm: Linux, Python 3.12, CPU, không có `GEMINI_API_KEY` (mọi nhánh Trợ lý AI CellGuard chỉ kiểm phần fallback). Giao diện (`static/`) do thread frontend làm và tự kiểm.

| # | Yêu cầu | Trạng thái | Bằng chứng / lý do |
|---|---|---|---|
| C1 | 2 vai trò, phân quyền | ĐÃ CHẠY KIỂM CHỨNG | `smoke_test.py` mục 2, 3: worker 403 trên settings/review/alerts/maintenance/trace/plan/agent/audit, lead 200 |
| C2 | Upload + stream ảnh | ĐÃ CHẠY KIỂM CHỨNG | `simulate_camera.py --synthetic 5` → `curl -N /api/stream/inspections` nhận 5 sự kiện `inspection`, 5 file chuyển sang `processed/` |
| C3 | Phát hiện, khoanh vùng, PASS/FAIL, giải thích | ĐÃ CHẠY KIỂM CHỨNG (stub + model YOLOv8-seg thử) | trace đủ 5 node; giải thích theo luật luôn có. Giải thích Trợ lý AI CellGuard: ĐÃ CODE, CHƯA KIỂM (không có key) |
| C4 | HITL + audit | ĐÃ CHẠY KIỂM CHỨNG | smoke mục 6, 10 |
| C5 | Thống kê theo lô | ĐÃ CHẠY KIỂM CHỨNG | smoke mục 7; p-chart bắt PB2412-06 |
| N1 | Nhiều lớp + severity, chỉnh ngưỡng | ĐÃ CHẠY KIỂM CHỨNG | `PUT /api/settings/thresholds` CONF_MIN>CONF_HIGH → 400 |
| N2 | Xu hướng ca, Western Electric, cụm ca + vị trí | ĐÃ CHẠY KIỂM CHỨNG | `pytest tests/test_spc.py`; `/api/alerts` sau seed bắt PB2412-06, ô 2 (p=3.8e-16), cụm ca |
| N3 | RCA 6M + 5-Whys, SOP/FMEA | ĐÃ CHẠY KIỂM CHỨNG (fallback) | `POST /api/rca/PB2412-06` đủ 6 nhánh, 5-Whys, trích SOP/FMEA. Nhánh Trợ lý AI CellGuard JSON: CHƯA KIỂM (không có key) |
| N4 | Ngưỡng tin cậy tự chuyển người + quét ngưỡng | ĐÃ CODE, đường code đã chạy | `evaluate.py` chạy hết với model YOLOv8-seg thử 1 epoch (số vô nghĩa, đã xóa). Số thật của best.pt (Kaggle T4, 07/12): box mAP50 0,908 trên 815 ảnh test, xem `reports/eval.md`. Quét `CONF_HIGH` bằng `evaluate.py`: chưa chạy |
| N5 | SPC/FFT bảo trì | ĐÃ CHẠY KIỂM CHỨNG | `pytest tests/test_vibration.py` (đỉnh 87 Hz); `/api/maintenance` M-QC02 = MAINTENANCE, 2 máy kia OK |
| N6 | OR-Tools lập lịch + BOM | ĐÃ CHẠY KIỂM CHỨNG | `pytest tests/test_scheduler.py` (không chồng lấn, tránh bảo trì, không vượt tồn, cách ly đổi phương án, INFEASIBLE có lý do); replan bằng lời (regex) OPTIMAL ~0.1 s |
| N7 | Truy vết phả hệ lô | ĐÃ CHẠY KIỂM CHỨNG | `/api/trace/PB2412-06`: AL-2412-03 hạng 1 (Fisher p≈3.6e-11) |
| N8 | Supervisor đa tác tử | ĐÃ CHẠY KIỂM CHỨNG | sau seed + simulate 5 ảnh PB2412-06: agent_run đủ inspection → analytics → trace_rca → planning → hitl, phương án #1 PROPOSED trong vài giây |
| N9 | Bảo mật ảnh, độ trễ, cân bằng | Một phần | ảnh không token → 401 (smoke 5). Latency với model thử: 50–70 ms/ảnh CPU trong sandbox. best.pt thật: recall mức ảnh 98,0% (conf ≥ 0,25), CPU 4 nhân 91 ms/ảnh (`reports/eval.md`). False reject: **chưa đo** (không có ảnh tốt) |
| R1 | Fail-safe trạm | ĐÃ CHẠY KIỂM CHỨNG (ảnh hỏng) | ảnh hỏng → NEEDS_REVIEW + HOLD; không REJECT khi chưa duyệt. Nhánh timeout 3 s: ĐÃ CODE, CHƯA KIỂM |
| R2 | BOM bằng thuật toán | ĐÃ CHẠY KIỂM CHỨNG | `test_bom_arithmetic` |
| R3 | LLM dịch ràng buộc, code validate | ĐÃ CODE, CHƯA KIỂM nhánh Trợ lý AI CellGuard | nhánh regex + validate đã chạy (`parsed_by=rules`) |
| T1 | Đa phương thức crop ≤256 px | ĐÃ CODE, CHƯA KIỂM | cần key + `LLM_SEND_IMAGE=1` |
| T2 | Lưu ảnh qua lớp storage | ĐÃ CHẠY | `app/storage.py` dùng cho mọi ảnh |
| – | Hot-swap best.pt | ĐÃ CHẠY KIỂM CHỨNG | upload model seg thử → `/api/config` is_stub=false không restart; `bad.pt` → 400, model cũ vẫn chạy |
| – | requirements pin `==` | ĐÃ CHẠY KIỂM CHỨNG | pin theo `uv pip freeze` |
| – | Zip + chạy từ bản giải nén | ĐÃ CHẠY KIỂM CHỨNG | giải nén `/tmp/zipcheck`, venv mới, `pip install -r requirements.txt`, seed, `smoke_test.py` 13/13 PASS, pytest 16 passed; zip không có `.env`, `__pycache__`, `.venv`, `data/`, `.pt` |

## Rủi ro đã biết
1. Chưa có key Trợ lý AI CellGuard trong môi trường kiểm: mọi nhánh Trợ lý AI CellGuard (giải thích, chat stream, RCA JSON, dịch ràng buộc, crop ảnh) mới chạy fallback. Có key thì chạy `python -m app.llm` để thấy stream nhiều mảnh.
2. Trong sandbox, `download.pytorch.org` bị chặn nên torch được cài từ PyPI; trên máy người dùng dùng lệnh torch CPU trong README.
3. Một lần server tắt với lỗi `Intel oneMKL FATAL ERROR: Cannot load libtorch_cpu.so` khi upload model; khởi động lại thì upload chạy bình thường, chưa tái hiện được.
4. Cần Python 3.10–3.12 (3.13 chưa kiểm).
5. Đã có số đo best.pt thật từ notebook Kaggle (`reports/eval.md`). Còn thiếu: false reject (cần ảnh cell tốt) và quét `CONF_HIGH` bằng `scripts/evaluate.py`.

## Bối cảnh Nissan LEAF và xem 3D (07/12)
- Khung bối cảnh trung thực: xem README mục "Bối cảnh và nguồn dữ liệu". Số liệu cell LEAF là nguồn bên thứ ba, cần kiểm lại. Không khẳng định ảnh/model từ Nissan.
- **Xem 3D:** ĐÃ CHẠY KIỂM CHỨNG bằng Playwright (Chromium, WebGL phần mềm SwiftShader): landing kéo xoay được, tab 3D hiện ảnh thật + marker lỗi, kéo xoay, chế độ "Nhìn quanh", không lỗi console. CHƯA KIỂM: GPU thật, ảnh dọc (portrait) ngoài sandbox, hiệu năng trên laptop yếu, trình duyệt khác Chromium.
- File: `static/cell3d.js`, `static/vendor/OrbitControls.js` (đã sửa import trỏ vào bản three vendor), `static/landing.js`.
