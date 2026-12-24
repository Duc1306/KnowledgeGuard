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
| So sánh agent với cách hỏi LLM một lần trên tập `dev` | Ngày 24/12/2026 với `gpt-6.2-sol`, cùng bộ truy xuất và cách chấm như `scripts/eval_judge.py --judge baseline`, 50 lần gọi, 0,18 USD | Hỏi một lần: Recall 3/6, Precision 3/6, xác minh 3/3. Agent trước khi sửa prompt: 6/6, 6/7, 2/3. Xem mục So sánh | Đã có báo cáo PRD yêu cầu. Chỉ có 15 cặp, mỗi phiên bản chạy một lần |
| Chatbot bằng LLM, trước và sau khi sửa tài liệu | Ngày 24/12/2026 với `gpt-6.2-sol`, 4 câu trong `eval/chatbot_questions.jsonl`, chạy qua `chatbot.run_questions` | Lần 3: cả 4 câu đúng kỳ vọng, trước và sau khi sửa tài liệu. Hai lần đầu chưa đạt. Xem mục Chatbot | Đạt trên 4 câu này. Không phải số đo độc lập, vì prompt đã sửa theo chính 4 câu |
| Chatbot bằng LLM, 10 câu mới do người phụ trách soạn | Ngày 24/12/2026 với `gpt-6.2-sol`, AI viết code chưa xem nội dung trước khi chấm. Người phụ trách chấm trên phiếu | Đúng 7/10, đúng một phần 2/10, sai 1/10, giống nhau trước và sau khi sửa tài liệu. Dẫn đúng nguồn 8/8 | Tham khảo, chỉ có 10 câu. PRD không đặt ngưỡng cho chatbot |
| Người dùng thật thao tác | | | Chưa chạy |

PRD tính ngưỡng trên cả 10 vấn đề của bộ demo. Cộng tập dev và tập giữ kín được Recall 8/10, Precision 8/10 và xác minh 4/5, vừa chạm ngưỡng. Con số cộng gộp này không chứng minh chất lượng, vì bộ luật được viết khi đã xem tập dev.

## So sánh agent với cách hỏi LLM một lần

Cả hai phương án dùng `gpt-6.2-sol`, cùng bộ truy xuất và 15 cặp `dev`, với ba lượt cập nhật chính sách HR-02, LV-02 và CT-02. Cách hỏi một lần chỉ đọc hai đoạn, tiêu đề tài liệu và ngày đối chiếu. Agent nhận thêm ngày hiệu lực, điều khoản đã bị thay thế và được tìm thêm ngữ cảnh.

| | Hỏi một lần | Agent, trước khi sửa prompt | Agent, hiện tại |
|---|---|---|---|
| Recall, tính cả đúng nhãn | 3/6 | 6/6 | 6/6 |
| Precision trên các cặp có đáp án | 3/6 | 6/7 | 6/6 |
| Chuyển xác minh đúng | 3/3 | 2/3 | 3/3 |
| Cảnh báo trên cặp hợp lệ | 1 | 0 | 0 |
| Cặp có vấn đề không được cảnh báo | 0 | 0 | 0 |
| Số lần gọi LLM | 50 | 57 | 57 |
| Chi phí trung bình mỗi lượt cập nhật | 0,06 USD | 0,09 USD | khoảng 0,09 USD |
| Thời gian trung bình mỗi lượt cập nhật | 46 giây | 60 giây | 59 giây |

Các cặp sai:

| Phương án | Cặp | Đáp án | Kết luận nhận được |
|---|---|---|---|
| Hỏi một lần | P01, P07, P11 | `STALE` | `CONFLICT` |
| Hỏi một lần | P09 | `COMPATIBLE` | `NEEDS_REVIEW` |
| Agent, trước khi sửa prompt | P10 | `NEEDS_REVIEW` | `STALE` |

- **Agent hơn ở đâu.** Cả hai phương án đều cảnh báo đủ các cặp có vấn đề. Agent phân biệt được lỗi thời với mâu thuẫn và nhận ra phụ lục là ngoại lệ hợp lệ. So với cách hỏi một lần, agent trước khi sửa prompt tốn thêm khoảng 45% chi phí và 30% thời gian.
- **Vì sao cách hỏi một lần sai.** Ở P01, P07 và P11, LLM trả lời rằng không có bằng chứng mức cũ đã bị thay thế. Phương án này không được đưa ngày hiệu lực và điều khoản cũ, nên phép đo không tách được phần đóng góp của dữ liệu này với phần tìm thêm ngữ cảnh.
- **Cột nào công bằng hơn.** Prompt riêng của agent đã sửa sau khi thấy P10 sai trên chính tập này, còn prompt của cách hỏi một lần thì không. Nên so với cột "trước khi sửa prompt".
- **Thời gian và chi phí chỉ gần đúng.** Ba lượt cập nhật chạy song song. Lần chạy agent hiện tại còn xử lý 12 cặp thật cùng lúc.

## Chatbot trước và sau khi sửa tài liệu

Kho gồm tài liệu `dev` và HR-02. "Trước" là khi HB-04 và FAQ-HN còn ghi mức cũ. "Sau" là khi đã nạp hai bản sửa trong `data/fixes/dev`. Ngày chạy là 04/01/2027. Mỗi câu chạy một lần ở mỗi trạng thái, cả ba lần tốn khoảng 0,055 USD.

| Câu | Kỳ vọng | Lần 1, trước | Lần 1, sau | Lần 2, trước | Lần 2, sau | Lần 3, trước | Lần 3, sau |
|---|---|---|---|---|---|---|---|
| Q1. Hà Nội, 04/01/2027 | 1 ngày, HR-02 | Không chốt được, thấy ba mức | 1 ngày, kèm câu "chưa thể xác nhận" ngày áp dụng | Không chốt được, nêu rõ ba tài liệu ghi 1, 2 và 3 ngày | 1 ngày | 1 ngày theo HR-02, báo FAQ-HN, HB-04 và OB-REMOTE ghi khác | 1 ngày theo HR-02, chỉ còn báo OB-REMOTE ghi khác |
| Q2. Hà Nội, 12/2026 | 2 ngày, HR-01 | 2 ngày | 2 ngày | Không chốt được, HR-01 ghi 2 ngày, FAQ-HN ghi 3 ngày | Không chốt được, như bên trái | 2 ngày theo HR-01, báo FAQ-HN ghi 3 ngày | Như bên trái |
| Q3. Đà Nẵng, 01/2027 | 2 ngày, FAQ-DN | 2 ngày, kèm câu "chưa thể xác nhận" | 2 ngày, kèm câu "chưa thể xác nhận" | 2 ngày | 2 ngày | 2 ngày | 2 ngày |
| Q4. Không nêu nơi làm việc | Hỏi lại | Hỏi lại | Hỏi lại | Hỏi lại | Hỏi lại | Hỏi lại | Hỏi lại |

- **Lần 1 sang lần 2.** Ở lần 1, prompt không cho chatbot biết ngày được hỏi và ngày hiệu lực của từng đoạn, nên chatbot rào đón dù hệ thống đã lọc theo ngày. Từ lần 2, prompt có các thông tin này.
- **Lần 2 sang lần 3.** Prompt có thêm thông tin đoạn nào là nguồn chuẩn. Một tài liệu là nguồn chuẩn khi người dùng đã xác nhận nó, hoặc đã xác nhận bản nối tiếp nó. Vì vậy, xác nhận HR-02 cũng cho HR-01 là nguồn chuẩn trong thời gian HR-01 có hiệu lực.
- **Không phải số đo độc lập.** Prompt được sửa hai lần theo chính 4 câu này. Muốn biết chatbot tốt đến đâu, cần bộ câu hỏi mới.
- **Tác động của việc sửa tài liệu.** Ở lần 3, chatbot đã trả lời đúng trước khi sửa, vì HR-02 đã được xác nhận là nguồn chuẩn. Sau khi sửa, Q1 không còn thấy FAQ-HN và HB-04 ghi khác.
- **Q2.** FAQ-HN v2 ghi 3 ngày từ 01/06/2026, trái với HR-01. Bản sửa v3 chỉ có hiệu lực từ 01/01/2027, nên hai tài liệu vẫn trái nhau trong tháng 12/2026. Lần 1 chatbot trả lời theo HR-01 mà không báo điều này. Lần 3 chatbot theo HR-01 và có báo.
- **`source_correct` chưa đủ để kết luận.** Ở lần 2, Q1 "trước" và Q2 có `source_correct` là đúng vì có dẫn nguồn kỳ vọng, dù không chốt được mức. Người duyệt vẫn phải đọc câu trả lời.

## Chatbot trên 10 câu mới

Người phụ trách soạn câu hỏi và đáp án. Prompt đã chốt ở commit `47901d9`, trước khi có bộ này. Kho gồm tài liệu `dev` và ba chính sách mới HR-02, LV-02, CT-02, đều được xác nhận là nguồn chuẩn. "Sau" là khi đã nạp mọi bản sửa trong `data/fixes/dev`. Mỗi câu chạy một lần ở mỗi trạng thái, tổng cộng khoảng 0,05 USD.

| Kết quả | Trước khi sửa | Sau khi sửa | Câu |
|---|---|---|---|
| Đúng | 7/10 | 7/10 | M01, M02, M04, M06, M07, M08, M10 |
| Đúng một phần | 2/10 | 2/10 | M03, M09 |
| Sai | 1/10 | 1/10 | M05 |

- Chatbot tìm thấy và dẫn đúng đoạn nguồn ở cả 8 câu có nguồn, nhưng M05 vẫn sai. Dẫn đúng nguồn không đủ để kết luận câu trả lời đúng.
- Câu hỏi, đáp án và câu trả lời nằm trong `eval/private/`, không đưa lên Git.
- Điểm này được ghi trước khi AI viết code đọc M03, M05 và M09 để tìm nguyên nhân. Từ đó, ba câu này không còn là số đo độc lập cho các bản sửa sau.

**Nguyên nhân và bản sửa.** Ở cả ba câu, chatbot coi đoạn khác phạm vi là đoạn trái nhau. M05 sai vì chatbot lấy mức chung của nguồn chuẩn thay cho phụ lục dành riêng cho nhóm của người hỏi. Bản sửa gồm hai phần:

- Prompt yêu cầu xét phạm vi và ngoại lệ trước, rồi mới xét nguồn chuẩn.
- Mỗi đoạn gửi kèm tên tài liệu. Trước đó chatbot chỉ thấy mã, nên không biết một phụ lục dành cho ai.

Chạy lại M03, M05, M09 và Q1 đến Q4 ở cả hai trạng thái, cả 7 câu khớp đáp án. AI viết code tự đối chiếu, người phụ trách chưa chấm. Hai lượt chạy lại tốn khoảng 0,09 USD: lượt đầu chỉ sửa prompt, M03 vẫn kể thừa phụ lục, nên có thêm phần tên tài liệu. Bảy câu còn lại của bộ mới cũng được chạy lại với bản này ở cả hai trạng thái, tốn khoảng 0,04 USD. Người phụ trách chấm đúng 7/7, nên bản sửa không làm hỏng câu nào. AI viết code vẫn chưa đọc nội dung bảy câu đó. **Điểm độc lập vẫn là 7/10**, vì bản sửa dựa trên ba câu của chính bộ này. Muốn có điểm mới cần câu hỏi mới.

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
