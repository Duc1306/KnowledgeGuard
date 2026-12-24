# Kết quả trên tập giữ kín

File này nói về nội dung tập giữ kín. Không đưa cho agent của sản phẩm hoặc agent viết code.

Chạy một lần lúc 19:46 ngày 24/12/2026 (giờ Việt Nam), sau khi người phụ trách duyệt đủ 25 cặp. Lệnh:

```bash
python scripts/eval_judge.py --judge rules --split holdout --final
```

Bộ phán đoán là bộ luật, không dùng LLM. SHA-256 của `cat src/knowledgeguard/*.py` lúc chạy là `4a4629cc0f8344f590b07bfa5a892eb8ba2c9178f20a7a7c137c22490dcdb2ab`.

| Chỉ số | Kết quả | Ngưỡng trong PRD |
|---|---|---|
| Recall | 2/4 | Ít nhất 8/10 trên bộ demo |
| Precision, chỉ tính các cặp có đáp án | 2/3 | Ít nhất 80% |
| Precision, tính cả cảnh báo ngoài đáp án | 2/4 | Ít nhất 80% |
| Trích dẫn đúng | 4/4 | 100% |
| Chuyển xác minh đúng | 1/2 | Không đặt ngưỡng |

PRD tính các ngưỡng này trên cả bộ demo, gồm tập dev và tập giữ kín. Bảng trên chỉ so riêng tập giữ kín để tham khảo.

## Các cặp sai

| Cặp | Đáp án | Bộ luật kết luận | Hậu quả |
|---|---|---|---|
| P17 | `CONFLICT` | `NEEDS_REVIEW` | Người duyệt vẫn thấy |
| P22 | `CONFLICT` | `NEEDS_REVIEW` | Người duyệt vẫn thấy |
| P18 | `COMPATIBLE` | `CONFLICT` | Báo nhầm: so chu kỳ thay laptop với chu kỳ thay màn hình |
| P20 | `NEEDS_REVIEW` | `COMPATIBLE` | Bỏ sót, không ai được báo |

## Cảnh báo ngoài đáp án

- `CONFLICT` giữa DT-02, Mục 3 và OB-DT, Trang 2. AI đánh giá là báo nhầm: một bên là ngưỡng 5 triệu đồng để phải cam kết làm việc, bên kia là mức hỗ trợ 10 triệu đồng. Người phụ trách chưa xác nhận.
- `NEEDS_REVIEW` giữa DT-02, Mục 2 và HB-11, Mục 11.2. Không tính vào Precision.

## Cách dùng kết quả này

- Tập chỉ có 10 cặp, nên mỗi cặp làm điểm thay đổi nhiều.
- Không sửa bộ luật theo các cặp trên rồi chấm lại trên chính tập này. Muốn đo sau khi sửa, cần một tập giữ kín mới.
