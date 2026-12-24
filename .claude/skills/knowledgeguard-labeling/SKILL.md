---
name: knowledgeguard-labeling
description: Quy tắc gán nhãn và đánh giá của KnowledgeGuard. Dùng khi thêm, sửa hoặc duyệt cặp đáp án, thêm tài liệu mẫu, chạy đánh giá hoặc báo cáo Recall và Precision.
---

# Gán nhãn và đánh giá

`PRD.md` mục 4 là nguồn chuẩn về bốn nhãn, mục 8 là nguồn chuẩn về chỉ số.

## Chọn nhãn

Trả lời theo thứ tự và dừng ở câu đầu tiên khớp:

1. Vào ngày đối chiếu, hai đoạn có cùng hiệu lực không? Không thì `COMPATIBLE`.
2. Có đủ đối tượng, địa điểm, kỳ tính để so sánh không? Không thì đọc mục cha và phụ lục. Vẫn thiếu thì `NEEDS_REVIEW`.
3. Hai đoạn khác phạm vi, hoặc một đoạn là ngoại lệ hợp lệ? `COMPATIBLE`.
4. Hai đoạn có thể cùng đúng không? Có thì `COMPATIBLE`.
5. Đoạn đang công bố lặp lại đúng điều khoản cũ đã bị thay thế? `STALE`.
6. Còn lại là `CONFLICT`.

## Giữ kín tập đánh giá cuối

- Không đọc `data/*/holdout/` và `eval/answers/holdout.jsonl` khi viết code, chỉnh prompt hoặc chỉnh ngưỡng.
- Không đưa `eval/answers/` cho agent của sản phẩm.
- Không viết luật theo mã tài liệu hoặc theo câu chữ trong bộ dữ liệu.

## Báo cáo

- Ghi tử số và mẫu số, ví dụ 7/10. Tập quá nhỏ để chỉ ghi phần trăm.
- Ghi tên phương án và model. Kết quả của `rules` không phải kết quả của LLM.
- Báo cáo riêng `dev`, `holdout` và dữ liệu thật. Không cộng gộp.
- Liệt kê từng ca sai.

## Kiểm tra dữ liệu

```bash
.venv/Scripts/python scripts/check_dataset.py
.venv/Scripts/python scripts/check_real_dataset.py
```
