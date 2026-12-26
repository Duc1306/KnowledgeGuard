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

## Cách chấm

`scripts/scoring.py` tính điểm cho cả `eval_judge.py` và `eval_real.py`. Mỗi cặp có hai trục:

- **Xử lý:** chưa tìm thấy, đã tìm nhưng chưa xét (hết ngân sách, điều khoản nguồn không được quét), lỗi, đã xét.
- **Nghiệp vụ:** một trong bốn nhãn, chỉ có khi đã xét. Cặp chưa xét hoặc bị lỗi không được tính là đúng ở bất kỳ chỉ số mới nào.

| Dòng in ra | Tử số / mẫu số |
|---|---|
| Độ phủ | Cặp đã xét / mọi cặp trong đáp án |
| Đúng nhãn | Cặp đúng hệt nhãn / mọi cặp trong đáp án |
| Phát hiện | Cặp `STALE` hoặc `CONFLICT` được báo một trong hai nhãn / mọi cặp thuộc hai nhãn đó. Số nhầm giữa hai nhãn ghi riêng |
| Cảnh báo đúng nhóm | Cảnh báo trên cặp thật sự `STALE` hoặc `CONFLICT` / cảnh báo trên các cặp có đáp án |
| Chuyển xác minh đúng | Cặp `NEEDS_REVIEW` nhận đúng nhãn / mọi cặp `NEEDS_REVIEW`. Số chuyển thừa ghi riêng |
| Ngoài đáp án | Số cảnh báo chưa ai chấm, không tính vào điểm nào |

Các chỉ số chính kèm khoảng tin cậy Wilson 95%. Mẫu số 0 ghi "chưa tính được".

**Cách tính cũ** được in riêng để so với số đã công bố tới ngày 25/12/2026. Recall và Precision cũ đòi đúng hệt nhãn, nên không so được với "Phát hiện" và "Cảnh báo đúng nhóm". Đổi cách tính không phải là cải thiện. Kết quả bộ luật ngày 25/12/2026, cùng một lần chạy:

| Tập | Độ phủ | Đúng nhãn | Phát hiện (nhầm loại) | Cảnh báo đúng nhóm | Xác minh (thừa) | Recall cũ | Precision cũ |
|---|---|---|---|---|---|---|---|
| `dev` | 15/15 | 15/15 | 6/6 (0/6) | 6/6 | 3/3 (0/12) | 6/6 | 6/6 |
| 12 cặp thật | 12/12 | 3/12 | 2/5 (2/2) | 2/2 | 0/3 (1/9) | 0/5 | 0/2 |

Bộ luật được viết khi đã xem `dev`, nên điểm `dev` chỉ dùng để phát hiện suy giảm.

**Ngưỡng.** `--min-label`, `--min-recall`, `--min-precision` và `--min-review` nhận dạng `6/6`. Lệnh trả mã 1 khi tỷ lệ thấp hơn, khi mẫu số nhỏ hơn ngưỡng hoặc khi còn cặp chưa được xét. Không đặt ngưỡng thì trả mã 0. CI chạy `dev` bằng bộ luật với ngưỡng bằng kết quả hiện tại.

**So hai lần chạy.** `--json <file>` ghi model, mã băm prompt và dữ liệu, tham số, số lần gọi, chi phí và nhãn từng cặp. Với `holdout`, bắt buộc có `--json` và màn hình chỉ hiện điểm tổng.

## Kiểm tra

```bash
python scripts/check_dataset.py
python scripts/check_real_dataset.py
python scripts/eval_judge.py --judge rules --min-label 15/15 --min-recall 6/6 --min-precision 6/6 --min-review 3/3
python scripts/eval_retrieval.py --embeddings off
```

Hai script đầu đối chiếu số lượng, nhãn, phiên bản, vị trí và nguyên văn của từng trích dẫn.
