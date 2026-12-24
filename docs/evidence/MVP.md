# MVP: Quét, duyệt, sửa và quét lại

Trạng thái: Chờ review
Commit: `7201e57` đến `4e7ca0c`, đã đẩy lên nhánh `main` trên GitHub

## Bằng chứng nghiệm thu

| Tiêu chí | Cách kiểm tra | Kết quả thật | Đạt / không đạt / chưa chạy |
|---|---|---|---|
| Handbook 2 ngày/tuần bị báo lỗi thời vào 04/01/2027, còn đúng vào 23/12/2026 | `verify.mjs` với FastAPI thật | Hai kết luận đúng như mong đợi | Đạt |
| Duyệt, tải bản sửa, tải lên lại thì cảnh báo đóng | `verify.mjs` | Bản v4 ghi 1 ngày/tuần, hiệu lực từ 01/01/2027, cảnh báo đóng | Đạt |
| Tài liệu chỉ dành cho HR không lộ cho nhân viên | `verify.mjs` đọc phản hồi API và màn hình | Chỉ còn mã tài liệu và người phụ trách | Đạt |
| Kết quả nêu rõ phần chưa kiểm tra | `verify.mjs`, `tests/test_pipeline.py` | Có danh sách kèm lý do | Đạt |
| Recall, Precision trên tập dev | `scripts/eval_judge.py --judge rules` | 6/6 và 6/6, xác minh 3/3 | Đạt, nhưng bộ luật được viết khi đã xem tập này |
| Dữ liệu thật, bộ luật | `scripts/eval_real.py`, đáp án đã duyệt ngày 24/12/2026 | Đúng nhãn 3/12, bỏ sót 6 trong 8 cặp có vấn đề. Theo đáp án cũ: 2/12, bỏ sót 7 trong 9 | Không đạt |
| Dữ liệu thật, LLM | `scripts/eval_real.py --judge llm` với `gpt-6.2-sol`, chấm lại câu trả lời đã lưu theo đáp án đã duyệt | Đúng nhãn 10/12, Recall 3/5, Precision 3/5, bỏ sót 0. Theo đáp án cũ: 8/12, Recall 3/7, Precision 3/5, bỏ sót 1 | Dưới ngưỡng PRD. Mức tăng đến từ việc đổi đáp án, không phải từ LLM |
| Cặp câu tiếng Việt mới, chấm lần đầu | Agent viết code tự soạn 26 cặp và chốt nhãn trước khi chạy | Đúng nhãn 20/26. Trong 6 cặp sai, 5 cặp được chuyển người xác minh, 1 cặp bị coi là hợp lệ | Tham khảo, không phải đánh giá độc lập |
| Che thông tin cá nhân trước khi gọi LLM | `tests/test_privacy.py`, `tests/test_chatbot.py` | Các cách viết trong test đều được che | Đạt, còn giới hạn ở mục dưới |
| Tập giữ kín | `scripts/eval_judge.py --judge rules --split holdout --final`, chạy một lần ngày 24/12/2026 | Recall 2/4. Precision 2/3 trên các cặp có đáp án, 2/4 khi tính cả một cảnh báo ngoài đáp án. Trích dẫn 4/4, xác minh 1/2 | Dưới ngưỡng nếu xét riêng tập này |
| Đối chiếu bằng LLM trên tập `dev`, cả luồng quét | Ngày 24/12/2026 với `gpt-6.2-sol`, cùng cách chấm như `scripts/eval_judge.py`, mỗi lượt 57 lần gọi, khoảng 0,26 USD | Lượt 1: Recall 6/6, Precision 6/7, xác minh 2/3, sai P10. Lượt 2, sau khi sửa prompt vì P10: 6/6, 6/6, 3/3 | Đạt ngưỡng PRD trên `dev`. Lượt 2 không phải số đo độc lập, vì prompt đã sửa theo bộ này |
| Chatbot bằng LLM | | | Chưa chạy |
| Người dùng thật thao tác | | | Chưa chạy |

PRD tính ngưỡng trên cả 10 vấn đề của bộ demo. Cộng tập dev và tập giữ kín được Recall 8/10, Precision 8/10 và xác minh 4/5, vừa chạm ngưỡng. Con số cộng gộp này không chứng minh chất lượng, vì bộ luật được viết khi đã xem tập dev.

## Thay đổi và cách chạy lại

- Cài đặt và chạy: xem [README](../../README.md).
- Test: `python -m pytest -q`, `ruff check .`, và `npm run typecheck`, `npm run lint`, `npm test` trong `web/`.
- Đi hết demo trên trình duyệt: `npm --prefix web run build`, rồi `node .claude/skills/verify/scripts/verify.mjs <thư mục>`. Script dùng cơ sở dữ liệu tạm và lưu ảnh vào thư mục đó.
- Phần thật: FastAPI, SQLite, giao diện, bộ luật, tìm kiếm từ khóa. Phần giả lập: 30 tài liệu HR, vai người dùng gửi qua header, LLM trong test.

## Giới hạn đã biết

- Bộ luật không đọc được số hàng trăm viết bằng chữ ("năm trăm nghìn"), không quy đổi "8 giờ/ngày, 5 ngày/tuần" thành 40 giờ/tuần, và không coi "miễn phí" là trái với một mức phí. Phần lớn các ca này được chuyển người xác minh.
- Bộ luật có thể bỏ sót khi một bên nêu tần suất cụ thể còn bên kia chỉ viết "thường xuyên".
- Bộ luật đôi khi hỏi thừa khi hai câu chỉ khác cách diễn đạt.
- Số điện thoại hoặc giấy tờ bị ngắt giữa chừng bằng xuống dòng có thể không được che.

## Việc còn lại

- Soạn tập giữ kín mới trước lần cải tiến tiếp theo. Tập hiện tại đã được xem kết quả với bộ luật.
- Chọn LLM và ngân sách. Một lượt quét tập dev gọi bộ đối chiếu 13 đến 22 lần cho mỗi chính sách, giới hạn mặc định là 60 lần.
- Thay header vai người dùng bằng đăng nhập thật trước khi dùng với tài liệu nội bộ.
