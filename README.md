# Visual QC Agent – kiểm tra bề mặt cell pin pouch (MFG-04)

## Bối cảnh và nguồn dữ liệu

> Kịch bản ứng dụng giả định: trạm QC cell pouch dạng laminated cho pin xe điện, tham chiếu định dạng cell của Nissan LEAF.
> Dữ liệu huấn luyện: BatterySurAD (CC BY 4.0), ảnh cell pouch công nghiệp, KHÔNG phải ảnh từ xe Nissan. Mô hình cũng không do Nissan cung cấp.

- Nissan nói "The battery cell is laminated": https://www.nissan-global.com/EN/INNOVATION/TECHNOLOGY/ARCHIVE/LI_ION_EV
- Số liệu LEAF gen 1 (AESC laminated, 32,5 Ah, 290×216×7,1 mm, 4 cell/module, 192 cell/pack): https://www.batterydesign.net/2010-nissan-leaf/ (**nguồn bên thứ ba, cần kiểm lại**).
- Ảnh trong bộ dữ liệu in chữ "SK Innovation", không phải Nissan. Dữ liệu chuyền, BOM, rung động, phả hệ lô là mô phỏng.

### Xem 3D (minh họa)
Trong chi tiết một lần kiểm tra bấm **🧊 Xem 3D**: ảnh thật được dán lên một cell pouch dựng sẵn (viền nhôm, 2 tab, độ dày phóng đại), vùng lỗi hiện thành viền/marker phát sáng. Kéo chuột để xoay, cuộn để phóng to, nhấp đúp để về lại, nút "Nhìn quanh" cho cell nghiêng theo chuột. **Đây là mô hình minh họa, không phải dựng lại 3D từ ảnh.** Trang giới thiệu cũng kéo xoay được. Thư viện: three 0.187 + OrbitControls (MIT), nằm sẵn trong `static/vendor/`, chạy offline.

AI Agent nhận ảnh cell pin pouch cho xe điện từ trạm kiểm tra, phát hiện và khoanh vùng lỗi (YOLOv8-seg), quyết định **PASS / FAIL / CẦN NGƯỜI KIỂM** theo luật, đưa ca nghi ngờ vào hàng chờ HITL cho Trưởng QC, thống kê theo lô, SPC/cụm lỗi, bảo trì dự đoán bằng FFT rung động, truy vết phả hệ lô vật tư, phân tích nguyên nhân (Ishikawa 6M + 5-Whys, đối chiếu SOP/FMEA), lập lại lịch chuyền bằng OR-Tools CP-SAT có ràng buộc tồn kho BOM, và một supervisor đa tác tử (LangGraph) tự chạy chuỗi Inspection → Analytics → Trace/RCA → Planning → HITL khi có cảnh báo.

Lớp lỗi (bộ dữ liệu công khai BatterySurAD, không gắn với hãng xe nào): `pouch_contamination`, `pouch_dent`, `pouch_fold`, `pouch_scratch`.

> **Chạy local, không Docker, không deploy** (lựa chọn có chủ ý thay cho "web deploy" của đề). Dữ liệu chuyền, đơn hàng, BOM, tồn kho, rung động và phả hệ lô là **mô phỏng** (`is_demo=1`). SOP/FMEA trong `docs/` là **tài liệu mẫu tự soạn cho demo**.

## 0. Chạy nhanh bằng MỘT lệnh (khuyên dùng)

1. Cài **Python 3.10, 3.11 hoặc 3.12** (Windows: https://www.python.org/downloads/release/python-3128/, tick *Add python.exe to PATH*).
2. Giải nén `visual-qc-app.zip`, mở thư mục `visual-qc-app`.
3. Chạy:
   - **Windows:** bấm đúp `run.bat` (hoặc gõ `run.bat` trong cmd ở thư mục này)
   - **macOS/Linux:** `python3 run.py` (hoặc `sh run.sh`)

Lần đầu script tự tạo `.venv`, cài torch CPU + `requirements.txt` (5–15 phút, cần mạng), tạo `.env` từ `.env.example`, tạo dữ liệu demo, chạy server và mở trình duyệt tại http://localhost:8000. Các lần sau khởi động trong vài giây. Dừng bằng **Ctrl+C**.

- Trợ lý AI CellGuard (tuỳ chọn): điền `GEMINI_API_KEY=` trong file `.env` rồi chạy lại. Không có key app vẫn chạy đủ.
- Model thật: đăng nhập `lead / lead123` → tab **Cài đặt** → chọn `best.pt`.
- Tuỳ chọn: `python run.py --port 8080`, `--no-browser`, `--reinstall` (cài lại thư viện), `--reset-demo` (tạo lại dữ liệu demo).

Muốn cài tay từng bước thì xem mục 1.

## 1. Cài đặt (Python 3.10–3.12, chỉ CPU)

```bash
cd visual-qc-app
python -m venv .venv
# Windows: .venv\Scripts\activate    |  macOS/Linux: source .venv/bin/activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu   # torch CPU trước
pip install -r requirements.txt
copy .env.example .env      # (Linux/macOS: cp .env.example .env) rồi điền GEMINI_API_KEY nếu có
python scripts/seed_demo.py --reset      # dữ liệu demo (ảnh thật nếu có trong data/demo_images/)
uvicorn app.main:app --port 8000
```
Mở http://localhost:8000 (landing 3D → đăng nhập → app). Swagger: http://localhost:8000/docs. Hợp đồng API cho frontend: [`docs/API.md`](docs/API.md).

Tài khoản demo: `worker / worker123` (Công nhân trạm QC), `lead / lead123` (Trưởng QC). Mọi API của Trưởng QC trả **403 ở backend** cho worker.

## 2. Gắn model `best.pt` (train trên Kaggle)

Đăng nhập `lead` → tab **Cài đặt** → chọn `best.pt` (≤ 200 MB). Sau khi gắn model, chạy `run.bat --reset-demo` (hoặc `python scripts/seed_demo.py --reset`) để dữ liệu demo được model chấm lại (mục 2b). Server lưu `models/<thời gian>_best.pt`, nạp thử + warm-up 640×640, rồi **hot-swap** không cần khởi động lại. Nạp lỗi → trả 400, giữ model cũ. Tên lớp lạ → vẫn nạp, cảnh báo, lớp lạ mặc định mức major. Chưa có model → **detector giả lập** (có banner cảnh báo).

## 2b. Ảnh demo thật (`data/demo_images/`)

Mặc định dữ liệu demo (240 bản ghi, 8 lô) dùng **ảnh vẽ mô phỏng** cell pouch, ghi rõ `SEED (dữ liệu mô phỏng, ảnh vẽ)`. Để demo bằng **ảnh pin thật**:

1. Tải vài chục ảnh từ tập **test** của Kaggle dataset `minhbodoi/battery-defects`:
   - `batterysurad/images/test/*.jpg` → `data/demo_images/images/test/`
   - (tuỳ chọn) `batterysurad/labels/test/*.txt` → `data/demo_images/labels/test/`, `batterysurad/data.yaml` → `data/demo_images/data.yaml`
   - (tuỳ chọn) ảnh pin **không lỗi** → `data/demo_images/ok/`
2. Tạo lại dữ liệu demo (dừng server trước): `run.bat --reset-demo` hoặc `python run.py --reset-demo` (tương đương `python scripts/seed_demo.py --reset`, thêm `--max-images N` để giới hạn số ảnh, mặc định 120).

Nguồn khung lỗi/quyết định của mỗi bản ghi (cột *Detector* trong lịch sử):

| Điều kiện | Detector hiển thị | Ý nghĩa |
|---|---|---|
| Có `models/best.pt` (hoặc model upload ở *Cài đặt*) | `YOLO (...)` | Khung + PASS/FAIL do **model thật** chạy trên ảnh |
| Không model, có file nhãn `.txt` | `NHÃN GỐC DATASET` | Khung là nhãn gốc của dataset, không phải model |
| Ảnh trong `ok/`, không model | `ẢNH TỐT (thư mục ok/)` | PASS, không khung |
| Không có ảnh phù hợp với kịch bản | `MÔ PHỎNG GÁN NHÃN` | Ảnh thật nhưng kết quả được **gán** để giữ kịch bản |

Kịch bản cài sẵn (PB2412-06/G tỉ lệ lỗi cao do lô màng nhôm AL-2412-03, cụm lỗi ô 2 góc trên-phải) được giữ bằng cách **chọn ảnh** có kết quả phù hợp, không sửa kết quả model. BatterySurAD không có ảnh tốt, nên nếu model thấy lỗi trên mọi ảnh thì các ô PASS sẽ là `MÔ PHỎNG GÁN NHÃN`; thêm ảnh tốt vào `ok/` để giảm số này. Ảnh trong `data/demo_images/` **không** được đóng vào zip (trừ khi `make_zip.py --with-demo-images`).

Ghi công: ảnh BatterySurAD (Kaggle `roseannejiwonpark/batterysurad`) theo giấy phép **CC BY 4.0**, bản quyền thuộc nhóm tác giả BatterySurAD; dự án chỉ dùng lại để minh hoạ, không chỉnh sửa nội dung ảnh ngoài thu nhỏ kích thước.

## 3. Biến môi trường (`.env`, đọc bằng python-dotenv)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `GEMINI_API_KEY` | trống | Key Trợ lý AI CellGuard. Không có key app vẫn chạy đủ bằng văn bản theo luật |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Bản Flash mới nhất theo trang models của Trợ lý AI CellGuard API (07/12/2026). Gọi báo 404 → tự chọn model `flash` đầu tiên trong `models.list()` |
| `LLM_PROVIDER` | `gemini` | `gemini` (API đám mây) hoặc `openai_compat` (model nội bộ qua endpoint tương thích OpenAI: Ollama, vLLM, LM Studio). Đổi được ngay ở Cài đặt |
| `LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` | trống | Chỉ dùng khi `openai_compat`. Ví dụ Ollama: `http://localhost:11434/v1` + `qwen2.5:7b-instruct`, key để trống |
| `AGENT_MAX_STEPS` | `5` | Số bước gọi công cụ tối đa của agent trong một câu hỏi |
| `LLM_SEND_IMAGE` | `0` | `1` = gửi thêm **ảnh crop vùng lỗi ≤ 256 px** cho Trợ lý AI CellGuard mô tả; không bao giờ gửi ảnh gốc |
| `SECRET_KEY` | `change-me-in-production` | Khóa ký token |
| `DEMO_IMAGES_DIR` | `data/demo_images` | thư mục ảnh thật cho dữ liệu demo |
| `USERS` | 2 tài khoản demo | `user:pass:role:Tên,...` |
| `DATA_DIR` | `./data` | SQLite, ảnh đã kiểm, thư mục trạm `station_inbox/` |
| `MODEL_PATH` | `models/best.pt` | Trọng số khởi động (upload trên web được nhớ lại) |
| `INSPECT_TIMEOUT_S` | `3` | Quá thời gian → giữ lại chờ kiểm (fail-safe) |
| `STATIONS` | `QC-01,QC-02,QC-03` | Danh sách trạm |
| `DEVICE`, `IMG_SIZE` | `cpu`, `640` | Suy luận |

Ngưỡng `CONF_MIN`, `CONF_HIGH`, `AREA_UPGRADE`, severity gốc từng lớp chỉnh trong **Cài đặt** (`PUT /api/settings/thresholds`, kiểm `0 < CONF_MIN < CONF_HIGH < 1`), lưu bảng `settings`, ghi `audit_log`.

## 4. Kiến trúc agent

**Inspection agent** (`app/agent/inspection_graph.py`)
```mermaid
graph LR
  START --> detect --> classify --> decide --> route
  route -- NEEDS_REVIEW --> hitl[hitl: PENDING_REVIEW, trạm HOLD] --> END
  route -- PASS/FAIL --> finalize[finalize: PASS=RELEASE, FAIL=HOLD] --> END
```
Mỗi node ghi `{node, ms, summary}` vào `agent_trace`. Giải thích Trợ lý AI CellGuard chạy nền (`BackgroundTasks`) sau khi trả kết quả, lưu cột `explanation_llm`.

**Supervisor đa tác tử** (`app/agent/supervisor.py`, chạy nền sau mỗi lần kiểm, debounce 2 s)
```mermaid
graph LR
  START --> inspection --> analytics
  analytics -- có cảnh báo mới --> trace_rca --> planning --> hitl[HITL: phương án PROPOSED] --> END
  analytics -- không --> END
```
Analytics tính SPC/cụm/rung; Trace/RCA truy vết lô vật tư (Fisher exact) + RCA; Planning tự đề xuất cách ly lô vật tư nghi lỗi và/hoặc chèn khung bảo trì cho chuyền của máy rung, giải lại lịch, so sánh trước/sau. **Không agent nào tự áp dụng**: Trưởng QC duyệt/từ chối (`/api/plan/{id}/approve|reject`). Chuỗi lưu bảng `agent_runs`.

## 5. Luật quyết định (xác định, không dùng LLM)
1. Không có lỗi ≥ `CONF_MIN` → **PASS** (trạm RELEASE)
2. Có lỗi `critical` → **NEEDS_REVIEW** (bắt buộc Trưởng QC duyệt trước khi loại bỏ)
3. Có lỗi mơ hồ (`CONF_MIN` ≤ conf < `CONF_HIGH`) → **NEEDS_REVIEW**
4. Còn lại → **FAIL** (trạm HOLD; lệnh **REJECT** chỉ phát sau khi Trưởng QC xác nhận FAIL)

Severity gốc: nhiễm bẩn, xước = minor; móp, gấp = major; +1 bậc khi diện tích > `AREA_UPGRADE`.
**Fail-safe trạm:** model lỗi, ảnh hỏng, quá `INSPECT_TIMEOUT_S` → `NEEDS_REVIEW` "lỗi hệ thống, giữ lại chờ kiểm", không trả 500. `GET /api/station/{station}/signal` chỉ trả `HOLD`/`RELEASE`, `REJECT` chỉ khi có người duyệt.

## 6. Stream ảnh từ trạm
Thread nền quét `data/station_inbox/<trạm>/[<lô>/]` mỗi 1 s; ảnh mới → inspection graph → chuyển vào `processed/`; kết quả đẩy qua SSE `GET /api/stream/inspections`. Giả lập camera:
```bash
python scripts/simulate_camera.py --src data/test/images --station QC-01 --interval 1.5
python scripts/simulate_camera.py --synthetic 5 --station QC-02 --batch PB2412-06 --interval 1   # không cần dataset
```

## 7. Phân tích thống kê, bảo trì, truy vết (code tính, không LLM)
- **p-chart theo lô** `p̄ ± 3·sqrt(p̄(1−p̄)/nᵢ)` (LCL cắt 0); **u-chart** lỗi/sản phẩm theo ca; **Western Electric** (1 điểm ngoài 3σ, 2/3 điểm ngoài 2σ cùng phía, 8 điểm cùng phía). Sản phẩm lỗi = FAIL cuối, hoặc chưa duyệt và quyết định tự động ≠ PASS.
- **Cụm theo ca:** mật độ lỗi > TB + 2σ các ca trước. **Cụm theo vị trí:** lưới 3×3 trên 200 sản phẩm gần nhất, `scipy.stats.binomtest` so với 1/9, p < 0.01 và ≥ 5 lỗi.
- **Rung động** (`app/analytics/vibration.py`): RMS, kurtosis, FFT (`numpy.fft.rfft`), năng lượng dải tần lỗi bạc đạn ±3 Hz; UCL 3σ từ 10 mẫu baseline của chính máy; RMS tăng 8 điểm liên tiếp → cảnh báo. Rung + tỉ lệ lỗi trạm tăng cùng lúc → **sự cố gộp** cho RCA.
- **Truy vết phả hệ:** lô thành phẩm ↔ lô vật tư ↔ máy ↔ trạm ↔ ca; xếp hạng lô vật tư nghi vấn bằng Fisher exact (lô dùng vật tư X vs không dùng).
- **RCA:** code gom bằng chứng → Trợ lý AI CellGuard trả JSON (6M + 5-Whys + hành động + trích SOP/FMEA), code kiểm schema; không có Trợ lý AI CellGuard → dựng từ FMEA (RPN = S×O×D tính bằng code) + kết quả truy vết. Luôn ghi "Giả thuyết, cần QC xác nhận".

## 7b. Dữ liệu lớn MÔ PHỎNG và thống kê nhanh (v3)

```
python scripts/seed_demo.py --reset                       # bộ demo nhỏ (240 bản ghi)
python scripts/seed_big.py --n 20000 --seed 42 --reset    # bộ lớn mô phỏng, 1.000..200.000 bản ghi
python scripts/benchmark.py                               # đo thời gian thật, ghi reports/benchmark.md
```

- **Mô phỏng và xác định theo seed**: cùng `--seed` và cùng `--end` cho đúng cùng số liệu (test `test_seed_is_deterministic`). Mọi bản ghi có `sim_set='big'`, `is_demo=1`, detector "MÔ PHỎNG-BIG"; UI phải hiện nhãn "mô phỏng". Đây không phải kết quả model thật cũng không phải dữ liệu nhà máy.
- Không ghi đè dữ liệu thật: `--reset` chỉ xóa `sim_set='big'`; `seed_demo.py --reset` không động vào bộ lớn (dùng chung file ảnh nên chỉ xóa ảnh không còn bản ghi nào dùng).
- Không sinh file ảnh: bản ghi dùng lại ảnh đã có trong `data/images/`. Nếu chưa chạy `seed_demo.py` trước thì `/api/images/{id}` trả 404 "Ảnh không còn trên máy".
- Nhiều chiều: ~80 bản ghi/lô, lô vật tư, 3 trạm, 6 máy, đơn hàng `SO-xxxx`, 3 ca. Có lỗi cài sẵn để phân tích tìm ra: lô màng nhôm `ALB-2501-BAD`, máy M-QC02 xuống cấp 6 ngày cuối, ca 2 trạm QC-03 lệch 5 ngày cuối. Lô vật tư mô phỏng có tồn kho 0 nên không đổi bài toán lập lịch.
- Thống kê bằng SQL gộp (`app/stats_sql.py`, `app/analytics/spc.py`) và chỉ mục (`app/db.py: INDEXES`). Danh sách phân trang cursor `GET /api/inspections/page`. Số đo thật nằm trong `reports/benchmark.md` (máy đo ghi ở đầu file).
- Giới hạn đã biết: `json_each` quét JSON phát hiện của mọi dòng khi tính phân bố lớp lỗi (50.000 dòng khoảng 20 ms trên máy đo); trên 500.000 dòng nên chuyển lớp lỗi thành bảng riêng.

### Mở rộng (chỉ mô tả, không cài thêm)
- **Hàng đợi (queue)**: đặt `POST /api/inspect` vào hàng đợi (Redis/RQ hoặc Celery), trả `202` kèm mã việc, UI nhận kết quả qua SSE đang có.
- **Suy luận theo lô (batch inference)**: gom N ảnh mỗi 50 ms rồi đưa model một lần để tăng thông lượng trên CPU/GPU.
- **Tách worker**: tách tiến trình suy luận khỏi API; DB chuyển từ SQLite sang PostgreSQL khi nhiều worker cùng ghi.
- **Lưu ảnh**: `app/storage.py` đã có giao diện put/get để thay bằng MinIO/S3.

## 8. Lập lịch OR-Tools CP-SAT + BOM (`app/planning/`)
- **BOM** (`bom.py`): nhu cầu = định mức/cell × Σ số lượng đơn; khả dụng = Σ(tồn − giữ chỗ) của lô không bị cách ly; thiếu hụt = max(0, nhu cầu − khả dụng).
- **Biến:** mỗi đơn × chuyền một optional interval (đơn vị 15 phút, thời lượng = ⌈số lượng / công suất⌉), mỗi đơn đúng 1 chuyền.
- **Ràng buộc:** `AddNoOverlap` mỗi chuyền gồm cả khung bảo trì/dừng chuyền cố định; Σ vật tư các đơn được xếp ≤ tồn khả dụng.
- **Mục tiêu:** min Σ trọng số ưu tiên × trễ hạn (ưu tiên 1/2/3 → 1/3/6, đơn được ưu tiên gấp → 20), phụ: makespan. Giới hạn 10 s. KPI so sánh trước/sau dùng trọng số gốc.
- **INFEASIBLE:** chỉ ra ràng buộc thiếu (ví dụ "Thiếu vật tư al_film: cần 237, khả dụng 210, thiếu 27") và kèm phương án dự phòng hoãn đơn.
- **Ràng buộc phát sinh bằng lời:** "Chuyền 2 bảo trì đến 14h, ưu tiên đơn ORD-05" → Trợ lý AI CellGuard trả JSON theo schema `{line_downtime, priority_orders, quarantine_lots}` (không có key → regex) → **code validate** (mã tồn tại, giờ hợp lệ) → solver. Giờ tương đối: mốc 0 = 06:00. Trợ lý AI CellGuard chỉ giải thích, không đổi số. Cách ly lô vật tư chỉ có hiệu lực sau khi Trưởng QC duyệt phương án.

### 8b. Phương án đánh đổi (`GET /api/plan/{id}/options`)
Chạy lại solver với các đòn bẩy khác nhau (đúng yêu cầu, hoãn đơn, mua gấp vật tư, không cách ly lô nghi ngờ) rồi xếp hạng bằng luật cố định: khả thi, không rủi ro chất lượng cao, không thiếu vật tư, ít đơn hoãn, trễ ít. Rủi ro chất lượng của lô tính bằng SQL từ tỉ lệ lỗi các lô thành phẩm đã dùng lô đó. Trợ lý AI CellGuard chỉ diễn giải kết quả này.

## 9. Chatbot trợ lý QC (`POST /api/chat`, SSE)
Code nhận diện ý định + mã lô, lấy số liệu thật từ DB (lô, ca, cảnh báo, máy, hàng chờ HITL – worker chỉ thấy số lượng, phả hệ, phương án lập lịch, SOP/FMEA). Trợ lý AI CellGuard stream câu trả lời; không có key → câu trả lời theo mẫu, vẫn stream 2–4 ký tự mỗi 15–25 ms, nhãn "(trả lời theo luật, chưa bật Trợ lý AI CellGuard)". Yêu cầu kiểu "cho PASS đi / loại bỏ / đổi kết quả" bị từ chối, kèm quyết định theo luật hiện tại. Chat không ghi vào `inspections` hay `plans`.

## 10. Bảo mật ảnh
Ảnh chỉ qua `GET /api/images/{id}` có đăng nhập (`Cache-Control: private, no-store`), lưu qua lớp `app/storage.py` (`put/get`, sau thay MinIO/S3). Mặc định Trợ lý AI CellGuard chỉ nhận văn bản có cấu trúc. Key chỉ ở `.env`/bảng settings, không trả về trình duyệt, không ghi log; `make_zip.py` chặn đóng gói nếu thấy chuỗi giống key.

## 11. Kiểm thử, đánh giá, đóng gói
```bash
python -m pytest -q tests                     # SPC, rung/FFT, scheduler, BOM
python scripts/smoke_test.py                  # server đang chạy + đã seed; in PASS/FAIL 11 mục
python scripts/evaluate.py --model models/<file>.pt --data <thư mục test có images/ labels/> --yaml <data.yaml>
python scripts/make_zip.py [--with-model]     # tạo ../visual-qc-app.zip
```
`evaluate.py` đo mAP50/mAP50-95, precision/recall từng lớp, recall theo quyết định, false reject trên crop nền (bộ dữ liệu không có ảnh tốt), latency CPU p50/p95 ở 640 và 480, quét `CONF_HIGH` 0.40→0.80 và đề xuất ngưỡng; ghi `reports/eval.json|md` (hiện trên Cài đặt). Chưa có model/dữ liệu → ghi "chờ best.pt", không điền số.

**Kết quả best.pt hiện tại** (notebook Kaggle T4, 07/12/2026, chi tiết `reports/eval.md`): YOLOv8n-seg trên 5.533 ảnh BatterySurAD sau khi bỏ 226 ảnh trùng giữa các split. Trên 815 ảnh test: box mAP50 0,908 (P 0,929, R 0,896), bắt được 98,0% ảnh có lỗi ở conf ≥ 0,25, CPU 4 nhân 91 ms/ảnh. Lớp `pouch_dent` yếu nhất (box mAP50 0,760). Chưa đo false reject vì bộ dữ liệu không có ảnh cell tốt.

## 12. Giới hạn và hướng phát triển
- Không có ảnh cell tốt thật → chưa đo được false reject của best.pt (`evaluate.py` có thể đo tạm bằng crop vùng nền). Dữ liệu chuyền/BOM/rung/phả hệ là mô phỏng; SOP/FMEA tự soạn.
- Chạy local thay vì deploy; lưu ảnh thư mục local thay MinIO; frontend JS thuần thay React (lựa chọn có chủ ý vì thời gian).
- Hướng phát triển: deploy GPU cloud, MinIO/S3 cho ảnh, React frontend, camera thật qua GigE/RTSP, PLC thật cho tín hiệu HOLD/RELEASE/REJECT.

Kịch bản demo 7 phút: [`docs/demo_script.md`](docs/demo_script.md). Bảng bàn giao: [`docs/HANDOFF.md`](docs/HANDOFF.md).


## Báo cáo, nhật ký, giới thiệu hệ thống (v4)

- **Báo cáo lô**: `GET /api/lots/{lô}/report.pdf` (A4, tiếng Việt, font DejaVu đóng gói trong `app/assets/`, thư viện `reportlab`) và `report.csv` (UTF-8, mở được bằng Excel). Số liệu do code/SQL tính, SPC và truy vết nguyên liệu lấy từ module phân tích.
- **Nhật ký hệ thống**: `GET /api/audit/log` (lọc theo người, hành động, từ khoá, ngày; phân trang) và `/api/audit/export.csv`. Chỉ Trưởng QC.
- **Menu người dùng**: `GET /api/me/profile`. **Về hệ thống**: `GET /api/about` (phiên bản, model đang nạp, bộ dữ liệu, ghi chú trung thực về dữ liệu mô phỏng).
- **Dữ liệu mẫu**: mã lô dạng `PB2412-06`, `B261207-003`; lịch sử nhật ký được tạo cùng dữ liệu mẫu. Cờ `is_demo`/`sim_set` vẫn nằm trong DB; ảnh bạn tải lên (is_demo=0) là kiểm tra thật.
- Chi tiết: `docs/API.md` mục 6.


## Chu kỳ dữ liệu: đặt lại và phát lại theo thời gian thực
- Khi khởi động, hệ thống nạp lịch sử nền rồi **phát tiếp** mỗi ~6 giây một ảnh kiểm mới (kèm lô, rung động máy, cảnh báo sinh từ phân tích) qua luồng SSE của trang Trạm trực tiếp.
- Trưởng QC: Cài đặt → "Chu kỳ dữ liệu vận hành": nút **Chạy lại từ đầu** (xóa HẾT dữ liệu vận hành, kể cả quyết định duyệt, chỉ giữ 1 dòng nhật ký ghi việc đặt lại) và công tắc **Tự đặt lại** (mặc định TẮT, chu kỳ mặc định 3 giờ, chỉnh được).
- **Ảnh pin thật cần tự chép vào máy**: tải bộ Kaggle `minhbodoi/battery-defects` về, chép vài chục ảnh test của `batterysurad/images/test/*.jpg` vào `data/demo_images/images/test/` (xem `data/demo_images/README.txt`). Không có ảnh thì hệ thống KHÔNG phát ảnh mới (chỉ rung động máy) và lịch sử nền dùng ảnh vẽ mô phỏng, có ghi rõ.
- Chưa kiểm chứng: phát ảnh với ảnh BatterySurAD thật và best.pt thật; chạy trên Windows.


## Agent gọi công cụ và đổi nhà cung cấp AI

Trợ lý AI CellGuard là agent tự viết (`app/agent/loop.py`): AI chọn công cụ xác định (thống kê lô, SPC, FFT rung động, truy vết lô, chạy thử bộ giải lập lịch, tra SOP/FMEA, xem ảnh đã kiểm), đọc kết quả, lặp tối đa 5 bước rồi trả lời; giao diện hiện từng bước "Đang gọi công cụ…". Mọi con số do công cụ tính. Chưa kết nối AI thì chạy luồng cố định theo luật.

Bộ não AI đổi được ở Cài đặt (hoặc `.env`), thử bằng nút "Kiểm tra kết nối AI". Ví dụ model nội bộ với Ollama: `ollama pull qwen2.5:7b-instruct`, rồi chọn "Model nội bộ / tương thích OpenAI", Base URL `http://localhost:11434/v1`, Model `qwen2.5:7b-instruct`. Chưa kiểm chứng với LLM thật (chỉ test bằng LLM giả và máy chủ tương thích giả).

## Sắp ra mắt: model mở nội bộ và tinh chỉnh LoRA
Chưa triển khai. Lớp `app/llm.py` đã hỗ trợ endpoint tương thích OpenAI (Ollama, vLLM) nên có thể chạy model mở trong nhà máy chỉ bằng cấu hình. Tinh chỉnh LoRA bằng dữ liệu riêng cần GPU và bộ dữ liệu mẫu, chưa làm. Giao diện hiện nhãn "Sắp ra mắt" ở trang Về hệ thống và Cài đặt.

## Quản trị ẩn
Các chức năng quản trị (Cài đặt: chạy lại từ đầu, khóa AI, model, tài liệu...) bị ẩn. Bấm liên tiếp 10 lần vào logo CellGuard ở menu trái (vai nào cũng được) để hiện; bấm 10 lần nữa để ẩn. Đây là ẩn giao diện phục vụ trình bày, không phải bảo mật mạnh (API cần đăng nhập và header `X-Admin-Unlock: 1`); mọi thao tác vẫn vào nhật ký kiểm toán.

## Ghi chú: trạng thái ban đầu của hàng chờ duyệt

Lịch sử nền nạp lúc khởi động và sau "Chạy lại từ đầu" đều ở trạng thái đã duyệt, nên hàng "Ảnh cần duyệt" bắt đầu trống (huy hiệu = 0). Chỉ ảnh do phát lại theo vòng sinh ra sau đó và rơi vào ngưỡng mơ hồ hoặc lỗi nghiêm trọng mới vào hàng chờ, nên số tăng dần. Quy tắc HITL không đổi.
