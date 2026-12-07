# Benchmark (số đo thật)

- Máy đo: Intel(R) Xeon(R) Processor @ 2.30GHz · Linux 6.18.44-fc-v1300 · Python 3.13.18
- Dữ liệu: 50,240 bản ghi kiểm tra, 633 lô (đa số là MÔ PHỎNG, sim_set='big' nếu có)
- Mỗi truy vấn chạy 5 lần: lấy trung vị và giá trị lớn nhất, đơn vị ms
- Truy vấn chậm nhất (trung vị): 103 ms

| Truy vấn | Trung vị (ms) | Lớn nhất (ms) |
|---|---:|---:|
| Tổng quan (overview) | 102.9 | 107.1 |
| Nhóm theo lô (dimension batch, top 50) | 17.4 | 18.0 |
| Nhóm theo ca | 18.8 | 19.3 |
| Nhóm theo máy | 16.8 | 17.1 |
| Nhóm theo lô vật tư (JOIN genealogy) | 54.8 | 55.9 |
| Phân bố lớp lỗi (json_each) | 19.9 | 20.3 |
| Chuỗi thời gian tự gộp (auto bucket) | 32.2 | 32.5 |
| Trang danh sách đầu (50 dòng, cursor) | 0.7 | 0.9 |
| Trang danh sách có lọc trạm+ca+lớp lỗi | 8.0 | 8.2 |
| SPC (p-chart, u-chart, cụm ca/vị trí) | 43.9 | 44.2 |
| Cảnh báo tổng hợp (alerts.compute) | 94.7 | 122.6 |
| Truy vết phả hệ 1 lô (Fisher) | 25.4 | 28.9 |

## EXPLAIN QUERY PLAN (có dùng chỉ mục)

| Truy vấn | Kế hoạch SQLite |
|---|---|
| Danh sách theo trạm + thời gian | SEARCH inspections USING COVERING INDEX ix_station_created (station=? AND created_at>?) |
| Hàng chờ duyệt | SEARCH inspections USING COVERING INDEX ix_status (status=?) |
| Theo lô | SEARCH inspections USING COVERING INDEX ix_batch (batch_id=?) |
| Theo máy | SEARCH inspections USING COVERING INDEX ix_machine (machine=?) |
| Phân trang cursor (id) | SEARCH inspections USING INTEGER PRIMARY KEY (rowid<?) |

Lưu ý: số đo là của máy chạy script, không phải cam kết cho máy khác. Trợ lý AI CellGuard/ảnh không nằm trong các phép đo này.