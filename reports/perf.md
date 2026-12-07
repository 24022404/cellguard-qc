# Đo hiệu năng chuyển động (giao diện v4)

Đo ngày 07/12/2026 bằng Playwright + Chromium trong môi trường cloud, **không có GPU**: WebGL chạy bằng SwiftShader (phần mềm), nên số 3D dưới đây là mức xấu hơn máy thật. Giới hạn CPU dùng `Emulation.setCPUThrottlingRate` (1x = không giới hạn, 4x = chậm gấp 4). Số khung hình lấy từ `requestAnimationFrame`.

## Khung hình
| CPU | Phép đo | Khung hình | FPS TB | p50 (ms) | p95 (ms) | Tệ nhất (ms) | Khung > 33 ms |
|---|---|---|---|---|---|---|---|
| 1x | page switch (6 trang) | 371 | 59.7 | 16.7 | 16.8 | 33.4 | 1 |
| 1x | mở 3D và để tự xoay 5 giây | 155 | 28 | 33.3 | 50 | 350 | 37 |
| 4x | page switch (6 trang) | 354 | 56 | 16.7 | 16.8 | 166.7 | 6 |
| 4x | mở 3D và để tự xoay 5 giây | 144 | 26.1 | 33.3 | 50.1 | 383.4 | 52 |

## Thời gian từ lúc bấm đến khi trang có nội dung (ms)
Đo từ lúc gọi mở trang đến khi khung trang có nội dung thật (hết skeleton), gồm cả 100 ms hiệu ứng thoát của trang cũ.

| CPU | history | stats | review | home | inspect |
|---|---|---|---|---|---|
| 1x | 105 | 112 | 113 | 114 | 113 |
| 4x | 123 | 123 | 128 | 154 | 115 |

## Nhận xét thẳng
- **Chuyển trang**: khoảng 110 đến 150 ms, dưới mục tiêu 250 ms. Ở CPU 1x gần 60 fps; ở 4x còn khoảng 56 fps nhưng có vài khung giật (khung tệ nhất 167 ms, xảy ra lúc Chart.js vẽ biểu đồ lần đầu, không phải do hiệu ứng).
- **3D**: khoảng 26 đến 28 fps với WebGL phần mềm. **Chưa đạt mục tiêu gần 60 fps trong môi trường này**; chưa đo trên GPU thật hoặc laptop yếu thật. Khung tệ nhất 350 ms là lúc nạp three.js và dựng cảnh lần đầu. 3D đã giữ nhẹ: pixelRatio tối đa 1.5, ngừng vẽ khi ẩn, không thêm thư viện.
- Chỉ dùng `transform` và `opacity` cho hiệu ứng vào/ra; còn transition màu viền/nền nhỏ ở nút và ô nhập. Các vòng lặp nền (ping, spin, shimmer) giữ nguyên thời lượng riêng vì là hiệu ứng trạng thái, không phải chuyển cảnh.
- `prefers-reduced-motion` tắt gần hết chuyển động (CSS cũ ở `motion.css`), đã kiểm bằng Playwright: với tùy chọn này bật, thời lượng animation của trang rút còn ~0 ms.
