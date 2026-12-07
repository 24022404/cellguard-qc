# Duyệt thiết kế cuối (giao diện v4)

Ảnh chụp ở `docs/screens/` (tên `<sáng|tối>-<vai trò>-<trang>.png`): mọi trang ở hai giao diện, hai vai trò (Công nhân: 8 trang; Trưởng QC: 17 trang), thêm `landing`, `login`, hướng dẫn 3 bước, kết quả 2D/3D, và khổ điện thoại 390 px cho Trưởng QC (tối) và Công nhân (sáng). Chụp bằng Playwright ở 1366x768 trên bản chạy local với dữ liệu mẫu và **chưa có mô hình thật** (máy chụp không có tệp .pt).

## Đối chiếu mục 8, 9, 10
| Hạng mục | Kết quả |
|---|---|
| 9.A 3D: cắt cell khỏi nền, tấm mỏng, tab hai đầu ngắn, viền lỗi phát sáng | Đã làm. Thử trên 16 ảnh trong `test_samples/mau`: cả 16 cắt gọn và tìm đúng 2 tab. Ảnh nào phân tích hỏng thì lùi về cả ảnh, ảnh không có tab thì không vẽ tab. Nhãn "mô hình minh họa" giữ nguyên. Chưa thử ảnh ngang hoặc ảnh nền khác. |
| 9.B Trang chủ theo vai trò, menu 5 nhóm, nhóm nâng cao thu gọn và nhớ trạng thái | Đã làm. Công nhân thấy 3 nhóm, Trưởng QC thấy 5. |
| 9.B Hướng dẫn 3 bước theo vai trò, nút "?" mở lại, tắt rồi không hiện lại | Đã làm, lưu theo tên đăng nhập. Chưa có bẫy focus bàn phím trong hộp thoại. |
| 9.B Một câu mô tả dưới mọi trang | Đã làm (17 trang). |
| 9.B Mở dần chi tiết ("Xem chi tiết") | Làm một phần: thẻ kết quả (các bước xử lý, lý do), nhật ký kiểm toán, Về hệ thống. **Các trang phân tích nâng cao (SPC, FFT, truy vết, lập lịch) vẫn dày như cũ.** |
| 9.C Biến thời lượng/đường cong chung, chỉ transform/opacity, skeleton, trần stagger, reduced motion | Đã làm gần đủ, xem `reports/perf.md`. Còn transition màu nhỏ và hai animation một lần dùng thời lượng riêng (đường quét 900 ms). |
| 10.1 Landing | Đã làm: tiêu đề đúng câu yêu cầu, tên CellGuard QC, logo, favicon. Không chữ nào nói ảnh/mô hình thuộc Nissan. |
| 10.2 Gỡ chữ demo/seed/stub/giả lập/mô phỏng | Quét chữ hiển thị trên mọi trang hai vai trò: chỉ còn ở trang "Về hệ thống" và dòng chân trang. Đăng nhập không còn tài khoản mẫu. |
| 10.2 Trạng thái "chưa nạp mô hình" | Đã làm: thẻ cần thiết lập kèm nút tới Cài đặt, chip trên thanh trên, và **khóa nút kiểm tra** khi chưa có mô hình (không chạy kết quả giả). |
| 10.3 Báo cáo CSV/PDF, nhật ký kiểm toán, menu người dùng, trạng thái trống/lỗi | Đã nối giao diện; trang lỗi có nút "Thử lại". Đã thử tải CSV, PDF (đúng đầu tệp `%PDF-`) và CSV nhật ký bằng trình duyệt; chưa mở PDF để xem bố cục. |

## Vấn đề còn lại (nói thẳng)
1. **Chưa chạy được đường kiểm tra thật**: sandbox không có mô hình `.pt` và khóa Trợ lý AI CellGuard, nên kiểm tra ảnh mới, giải thích AI và chat với dữ liệu thật chưa kiểm. Các màn kết quả được chụp từ bản ghi có sẵn trong CSDL.
2. **PDF cần thư viện `reportlab`** (có trong `requirements.txt`); nếu máy chưa cài thì nút PDF báo lỗi tải, CSV vẫn chạy. Tôi chưa xem bố cục PDF.
3. **Trang nâng cao vẫn ngợp** với người mới: bảng cảnh báo SPC và cây truy vết nhiều số. Đã có câu mô tả, thuật ngữ kèm giải thích, và nằm trong nhóm thu gọn, nhưng chưa gọn thêm.
4. **Chữ lấy từ API** (lý do quyết định, tên cảnh báo, câu giải thích sinh sẵn) vẫn là câu kỹ thuật; tôi chỉ lọc mục "Mô phỏng/Giả lập" khỏi trang Thuật ngữ. Nếu backend còn chuỗi chứa chữ demo/seed thì sẽ hiện lên.
5. **Dòng chân trang** chữ 10,5 px, tương phản thấp theo yêu cầu; chưa đo tỉ lệ tương phản ở giao diện sáng.
6. **Khổ điện thoại** chỉ chụp 2 bộ và mới xem lướt: thanh trên ẩn tên người dùng và chip mô hình; bảng rộng cuộn ngang.
7. **Chat trợ lý** chưa duyệt lại trong đợt này (còn nút nổi và hiệu ứng gõ chữ cũ).
8. **3D** chỉ kiểm bằng WebGL phần mềm (khoảng 28 fps); vòng đánh dấu lỗi nhỏ khi khung lỗi nhỏ.
9. Tên dữ liệu mẫu (mã lô `PB2412-xx`, trạm `QC-0x`) do backend sinh; tôi không sửa. Một số chỗ vẫn có mã kỹ thuật như `M-QC02`, `AL-2412-03` (giữ vì là mã thật trong dữ liệu).
