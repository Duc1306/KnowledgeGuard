# Bộ dữ liệu đánh giá

30 tài liệu chính và đáp án là giả lập, do AI soạn. Người phụ trách đã duyệt 25 cặp đáp án ngày 24/12/2026. Ngoài ra có 12 cặp từ nguồn công khai, chấm riêng, được duyệt cùng ngày. Ở 10 trong 12 cặp này, người duyệt xem đáp án cũ và ý kiến của LLM trước khi chọn.

| Đường dẫn | Nội dung | Agent được đọc |
|---|---|---|
| `data/docs/` | 25 tài liệu có sẵn trong kho | Có |
| `data/updates/` | 5 chính sách mới, mỗi file là một sự kiện cập nhật | Có, sau khi tải lên |
| `data/fixes/` | 9 bản sửa để tải lên ở bước quét lại | Có, sau khi tải lên |
| `eval/answers/` | Đáp án | Không |
| `eval/chatbot_questions.jsonl` | 4 câu hỏi kiểm thử chatbot | Chỉ trường `question` |

## Dữ liệu thật

`data/real/` chứa 17 trích đoạn nguyên văn từ handbook của GitLab và từ vbpl.vn. Đáp án nằm trong `eval/answers/real.jsonl`. Với 5 cặp, nhãn dựa trên lần sửa của chính tổ chức hoặc quan hệ "Thay thế" của vbpl. Với 5 cặp, nhãn do AI suy luận. Với R02 và R05, nhãn do người duyệt chọn. Xem [ghi chép nguồn](../docs/evidence/REAL-DATA.md) và [giấy phép](../data/real/NOTICE.md).

Chạy `python scripts/eval_real.py` để chấm bộ luật trên bộ này. Chấm từng cặp với đúng hai tài liệu của nó. Không nạp cả thư mục vào một kho, vì một số trang có hai phiên bản.

## Chia tập

| Tập | Chủ đề | `CONFLICT` | `STALE` | `COMPATIBLE` | `NEEDS_REVIEW` |
|---|---|---|---|---|---|
| `dev` | Làm việc từ xa, nghỉ phép, công tác phí | 3 | 3 | 6 | 3 |
| `holdout` | Thiết bị, đào tạo | 3 | 1 | 4 | 2 |

Không dùng `holdout` để chỉnh prompt hoặc ngưỡng. Bộ luật đã chạy tập này một lần ngày 24/12/2026. Sau khi sửa bộ luật, cần một tập mới để đo lại.

`eval/answers/temporal.jsonl` có thêm 2 ca đổi ngày đối chiếu về 23/12/2026. Hai ca này không tính vào 25 cặp.

## Kiểm tra

```bash
python scripts/check_dataset.py
python scripts/check_real_dataset.py
```

Script đối chiếu số lượng, nhãn, phiên bản, vị trí và nguyên văn của từng trích dẫn.
