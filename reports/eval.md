# Đánh giá model (best.pt thật)

Nguồn: notebook Kaggle (GPU Tesla T4) chạy ngày 07/12/2026. Số chép nguyên từ log, **không** chạy lại bằng `scripts/evaluate.py`.
Model trên Kaggle: `minhbodoi/battery-yolo-model` (best.pt, best.onnx, bảng theo lớp).

## Huấn luyện
- YOLOv8n-seg (3,26 triệu tham số), imgsz 640, batch 16, 40/40 epoch, best epoch 34, 30 phút trên T4.
- BatterySurAD 4 lớp (`pouch_scratch`, `pouch_contamination`, `pouch_fold`, `pouch_dent`).
- **Bỏ ảnh trùng md5 giữa các split trước khi train**: 5.759 ảnh → 5.533 ảnh (bỏ 226; 91 nhóm trùng nằm ở hơn 1 split). Không có nhóm trùng nào mang nhãn khác nhau.
- Sau khi bỏ trùng: train 3.902, val 816, test 815 ảnh.

## Tập TEST (815 ảnh, 836 vùng lỗi)
| Lớp | Box P | Box R | Box mAP50 | Box mAP50-95 | Mask mAP50 | Mask mAP50-95 |
|---|---:|---:|---:|---:|---:|---:|
| pouch_scratch | 0,948 | 0,932 | 0,942 | 0,747 | 0,717 | 0,300 |
| pouch_contamination | 0,948 | 0,931 | 0,945 | 0,749 | 0,789 | 0,506 |
| pouch_fold | 0,982 | 0,972 | 0,986 | 0,738 | 0,968 | 0,514 |
| pouch_dent | 0,840 | 0,748 | 0,760 | 0,301 | 0,496 | 0,153 |
| **Tất cả** | **0,929** | **0,896** | **0,908** | **0,634** | **0,743** | **0,368** |

## Recall mức ảnh (góc nhìn QC: có lọt lỗi không?)
Một ảnh được tính là bắt được nếu model đưa ra ít nhất 1 vùng lỗi với conf ≥ 0,25 (sẽ FAIL hoặc chuyển người kiểm).
- Bắt được: **98,0%** ảnh có lỗi; đúng lớp: 97,4%.
- Theo lớp (bắt được / đúng lớp): contamination 98,0 / 98,0%; dent 97,2 / 95,3%; fold 99,5 / 99,1%; scratch 97,3 / 97,3%.

## Độ trễ CPU (4 nhân Intel Xeon 2.00GHz, batch 1, gồm tiền + hậu xử lý)
| Định dạng | Trung bình | p95 |
|---|---:|---:|
| PyTorch best.pt | 91,4 ms | 94,9 ms |
| ONNX best.onnx | 100,9 ms | 106,6 ms |

ONNX không nhanh hơn PyTorch trên máy này.

## Giới hạn
1. **Chưa đo false reject**: BatterySurAD không có ảnh cell tốt, mọi ảnh test đều có lỗi.
2. Lớp gán theo thư mục gốc của BatterySurAD nên một số nhãn có thể sai.
3. `pouch_dent` yếu nhất (box mAP50 0,760, mask mAP50 0,496): nên ưu tiên chuyển người kiểm với lớp này.
4. Mask mAP50-95 chỉ 0,368: khoanh vùng theo pixel chưa chính xác, chỉ dùng khung bao cho quyết định.
5. Chưa quét ngưỡng `CONF_HIGH` bằng `scripts/evaluate.py` với best.pt này.
