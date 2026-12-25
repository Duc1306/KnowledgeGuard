# Bàn giao KnowledgeGuard, ngày 25/12/2026

File này cho bạn và phiên AI kế tiếp biết dự án đang ở đâu, phiên vừa rồi đã làm gì và còn gì phải làm trước hạn thứ Tư 30/12/2026. Yêu cầu gốc nằm trong [PRD](../PRD.md).

## 1. Tóm tắt

- **Dự án làm gì.** Khi HR đổi một chính sách, KnowledgeGuard tìm những tài liệu khác còn ghi quy định cũ hoặc ghi trái, rồi đưa cho người phụ trách duyệt và sửa.
- **Mục tiêu ngày 30/12.** Cho người dùng thật thử.
- **Đang ở đâu.** Phần code cho buổi thử đã xong và nằm trên `main`. Chưa có người dùng thật nào thử.
- **Điểm yếu nhất.** Độ chính xác. Trên bộ giữ kín, bộ luật chỉ tìm ra 2/4 lỗi. LLM tìm ra 4/4 trên cùng bộ, nhưng bộ này chỉ có 10 cặp và mới chạy một lần.
- **Việc gần nhất của bạn.** Bấm đúp `KnowledgeGuard.cmd`, gõ `1`, đi thử một vòng, rồi mời 3 đến 5 người thử theo [kế hoạch thử nghiệm](THU-NGHIEM.md).

## 2. Phiên này đã làm gì

Phiên chạy trong ngày 24/12 và đêm rạng sáng 25/12/2026.

### Đo và sửa phần dùng LLM

- Nối OpenAI và chạy thật với `gpt-6.2-sol`.
- Bạn duyệt 12 cặp dữ liệu thật và đổi nhãn R02, R05.
- Sửa chatbot để biết ngày được hỏi, ưu tiên nguồn chuẩn và xét phạm vi trước. Bạn soạn và chấm 10 câu hỏi mới, được 7/10.
- So sánh agent với cách hỏi LLM một lần. Kết quả nằm ở mục 4.

### Bốn nâng cấp bạn chọn

| Nâng cấp | Người dùng làm được gì |
|---|---|
| Đọc Word và PDF | Tải file Word (.docx) và PDF có chữ, chọn nhiều file một lần. Chưa đọc được ảnh scan |
| Tổng quan và báo cáo | Xem ai còn bao nhiêu việc, việc nào quá hạn, và tải báo cáo Word gửi quản lý |
| Rà soát toàn kho | Tìm các đoạn trái nhau trong tài liệu có sẵn. Khi hết ngân sách LLM, bấm lại để làm tiếp mà không trả tiền lại cho phần đã xong |
| Đăng nhập thật | HR tạo tài khoản và đặt lại mật khẩu. Người mới phải đổi mật khẩu ở lần đăng nhập đầu |

### Làm thêm để người dùng thử được

- **Mở bằng cách bấm đúp.** `KnowledgeGuard.cmd` tự cài thư viện, hỏi dùng thử hay dùng thật rồi mở trình duyệt.
- **Bản sửa là chính file Word gốc.** Chỗ sửa hiện bằng Track Changes. Khi không chắc sửa đúng chỗ, hệ thống trả bản nháp Markdown.
- **Xác nhận nguồn chuẩn sau.** Mở một tài liệu trong kho để xác nhận hoặc bỏ xác nhận.
- **Tài liệu.** [Hướng dẫn cho HR](HUONG-DAN-HR.md), [kế hoạch thử nghiệm](THU-NGHIEM.md) và [nguồn tham khảo](evidence/THAM-KHAO.md).
- **Kiểm tra tự động.** GitHub chạy test Python, test giao diện, lint và build sau mỗi lần đẩy `main`.

### Tình trạng kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| Test Python và test giao diện, chạy lại khi viết file này | 734 và 51, đều đạt |
| Kiểm tra tự động trên GitHub ở commit `ffa2f80` | Đạt |
| Đi hết luồng demo trên trình duyệt với API thật | Đạt |
| Cài mới từ đầu bằng `KnowledgeGuard.cmd` | Đạt trên máy của bạn |
| Mở bản sửa bằng Word thật | Đạt. Từ chối mọi thay đổi thì file trở về nguyên bản |
| Soi lỗi do AI không viết phần đó thực hiện | Đã sửa các lỗi nặng và vừa. Giới hạn còn lại nằm ở mục 5 |
| Người dùng thật thao tác | Chưa chạy |

Commit `482b5a1` được đẩy lên khi lượt chạy thử trên trình duyệt chưa đạt, vì AI đọc sót kết quả. Lỗi đó đã sửa ở `f6411b5`.

Riêng đêm 24/12, rà soát thử bằng LLM tốn 0,26 USD trong mức 2 USD bạn cho phép. Mức này đã hết hiệu lực. Phiên sau phải xin phép lại trước khi gọi LLM.

## 3. Hệ thống chạy như thế nào

Ví dụ dùng trong demo: từ 01/01/2027, chính sách HR-02 giảm số ngày làm từ xa ở Hà Nội từ 2 xuống 1 ngày mỗi tuần. HR tải HR-02 lên và hệ thống gắn nhãn cho từng đoạn liên quan:

| Đoạn | Nhãn | Lý do |
|---|---|---|
| Sổ tay ghi 2 ngày | Lỗi thời (`STALE`) | Đây là mức của chính sách cũ đã bị thay |
| FAQ Hà Nội ghi 3 ngày | Mâu thuẫn (`CONFLICT`) | Cùng nhóm người nhưng khác cả mức cũ lẫn mức mới |
| FAQ Đà Nẵng ghi 2 ngày | Không mâu thuẫn (`COMPATIBLE`) | Khác địa điểm |
| Ghi chú onboarding "mỗi tuần được làm tại nhà 2 ngày" | Cần xác minh (`NEEDS_REVIEW`) | Không ghi áp dụng cho ai, ở đâu |

```mermaid
flowchart LR
    A["Tải chính sách mới"] --> B["Tìm điều khoản đã đổi"]
    B --> C["Tìm các đoạn liên quan trong kho"]
    C --> D["Bộ phán đoán gắn nhãn"]
    D --> E["Code kiểm tra trích dẫn và ngày hiệu lực"]
    E --> F["Người phụ trách duyệt"]
    F --> G["Tải bản sửa lên và quét lại"]
```

- **Con người quyết định.** Hệ thống không ghi đè tài liệu gốc. Nếu trích dẫn không khớp tài liệu lưu trữ, nút duyệt bị khóa.
- **Bộ phán đoán có hai loại.** `rules` là bộ luật viết bằng code, miễn phí, chạy mặc định. `llm` gọi OpenAI, Anthropic hoặc Bedrock và có tính phí. Mới chạy thật với OpenAI.
- **Hai chế độ khi bấm đúp.** Dùng thử có tài liệu giả lập, ngày giả định 04/01/2027 và tự chọn vai. Dùng thật bắt đăng nhập, dùng ngày thật, lưu ở `kho-that.db` và sao lưu vào `sao-luu/` mỗi lần mở.
- **Che thông tin cá nhân.** Email, số điện thoại, số giấy tờ và số tài khoản được che trước khi gửi cho LLM.

Code xử lý và API nằm ở `src/knowledgeguard/`, giao diện ở `web/`. Mô tả từng file nằm trong [Kiến trúc MVP](delivery-plan/architecture.md).

## 4. Kết quả đo, đọc cho đúng

**Recall** cho biết tìm ra bao nhiêu lỗi trong số lỗi có thật. **Precision** cho biết bao nhiêu cảnh báo là đúng.

| Bộ dữ liệu | Bộ luật | LLM `gpt-6.2-sol` | Đáng tin đến đâu |
|---|---|---|---|
| 15 cặp `dev` | Recall 6/6, Precision 6/6 | Recall 6/6, Precision 6/7. Sau khi sửa prompt: 6/6 và 6/6 | Thấp. Luật và prompt đã sửa theo bộ này |
| 10 cặp giữ kín | Recall 2/4, Precision 2/4 | Recall 4/4, Precision 4/4, đúng nhãn 9/10. Chạy một lần ngày 25/12 | Cao nhất hiện có, nhưng chỉ có 10 cặp |
| 12 cặp thật | Đúng nhãn 3/12, bỏ sót 6 trong 8 cặp có vấn đề | Đúng nhãn 10/12, bỏ sót 0. Theo đáp án cũ: 8/12, bỏ sót 1 | Vừa. Với 10 cặp, bạn đã xem ý kiến LLM trước khi chốt đáp án |
| 10 câu hỏi chatbot bạn soạn | Không áp dụng | Đúng 7, đúng một phần 2, sai 1 | Vừa. Chỉ có 10 câu |

- **Không nói rằng hệ thống đã đạt yêu cầu về độ chính xác.** PRD đặt mục tiêu 8/10 lỗi và Precision 80%. Cộng `dev` với bộ giữ kín thì vừa chạm ngưỡng, nhưng 6 trong 8 kết quả đúng đến từ bộ đã xem khi viết luật. Hãy báo riêng từng bộ.
- **Agent so với hỏi LLM một lần.** Trên 15 cặp `dev`, cách hỏi một lần đạt Recall 3/6 và Precision 3/6. Agent trước khi sửa prompt đạt 6/6 và 6/7, đổi lại tốn thêm khoảng 45% chi phí và 30% thời gian.
- **Rà soát toàn kho bằng LLM.** Hai lượt so được 33/96 cặp. Chưa có đáp án nên chưa tính được độ chính xác.

Chi tiết và các cặp sai nằm trong [MVP](evidence/MVP.md) và [ghi chép dữ liệu thật](evidence/REAL-DATA.md).

## 5. Giới hạn đã biết

- **Bộ luật** không hiểu câu tiếng Anh, câu diễn đạt tự do và số viết bằng chữ như "năm trăm nghìn". Đôi khi nó hỏi thừa khi hai câu chỉ khác cách viết.
- **Chế độ dùng thật chỉ mở được trên máy đang chạy.** Muốn người khác vào từ máy của họ thì cần `https`.
- **Rà soát vào ngày khác** tạo cảnh báo mới cho cặp đã được đồng ý mà tài liệu chưa sửa. Với LLM, lượt này phải trả tiền lại.
- **Chatbot vừa đổi cách tìm đoạn (25/12).** Nó đọc thêm phụ lục được dẫn chiếu. Câu trả lời bằng LLM sau thay đổi này chưa được đo.
- **Tải phiên bản mới chưa giới hạn theo đơn vị.** Quyết định và xác nhận nguồn chuẩn thì đã giới hạn: chủ tài liệu chỉ làm được với tài liệu của đơn vị mình.
- **Che thông tin cá nhân** có thể sót số điện thoại hoặc số giấy tờ bị xuống dòng giữa chừng.

## 6. Việc còn lại

| Thứ tự | Việc | Ai làm | Ghi chú |
|---|---|---|---|
| 1 | Bấm đúp `KnowledgeGuard.cmd`, gõ `1` và đi thử một vòng | Bạn | Ghi lại chỗ nào khó hiểu |
| 2 | Cho 3 đến 5 người thử, mỗi người khoảng 60 phút | Bạn mời người | [Kế hoạch thử nghiệm](THU-NGHIEM.md) có cách chia lượt, phiếu ghi và đáp án. Buổi thử cũng đo mục tiêu giảm 30% thời gian của PRD |
| 3 | Sửa những chỗ người thử bị vướng | AI | Chờ kết quả việc 2 |
| 4 | Quay video demo 3 phút | Bạn | Kịch bản ở mục 9 của PRD |
| 5 | Soạn bộ giữ kín mới và câu hỏi chatbot mới | Người không viết code | Không đưa đáp án lên kho công khai hoặc cho AI viết code xem. Cần trước lần đo tiếp theo |
| 6 | Chạy qua `https` | AI, sau khi bạn chọn nơi cài đặt | Chỉ cần khi người dùng mở từ máy khác |

Google Drive, SharePoint, đọc ảnh scan và gửi email nằm ngoài phạm vi MVP.

## 7. Việc cần bạn quyết định

1. **Có được gửi tài liệu thật cho OpenAI không?** Hỏi pháp chế về Luật Bảo vệ dữ liệu cá nhân 91/2025. Trong lúc chờ, chọn không dùng LLM khi mở chế độ dùng thật.
2. **Kho GitHub công khai hay riêng tư?** Kho đang công khai, nên ai cũng đọc được đáp án của bộ giữ kín cũ.
3. **Tài liệu không ghi ai được xem thì hiện hay ẩn?** Hiện mặc định ai cũng xem được.
4. **Hạn xử lý 5 ngày làm việc và mục tiêu giảm 30% thời gian có hợp lý không?** Đây là số đề xuất, cần người bên doanh nghiệp xác nhận.
5. **File `KnowledgeGuard-Phieu-duyet-25-cap.csv`** ở thư mục gốc chứa đáp án của bộ giữ kín. Kết quả duyệt đã được lưu trong dự án, nên bạn có thể chuyển file này ra ngoài. AI không đọc, không sửa và không commit file này.
6. **Có còn cần Amazon Bedrock không?** Tài khoản AWS bị chặn gọi mọi model với lỗi `Operation not allowed`. Muốn dùng tiếp thì tạo case hỗ trợ loại **Account and billing**. Dự án đang chạy được bằng OpenAI nên việc này không gấp.

## 8. Mở phiên làm việc mới

Gửi cho AI câu này:

> Đọc `docs/BAN-GIAO.md` và `docs/delivery-plan/AI-HANDOFF.md`, chạy `git status`, rồi làm tiếp việc: (ghi việc bạn chọn ở mục 6).

Quy tắc phiên sau phải giữ:

- Trả lời bằng tiếng Việt có dấu, ngắn và dễ hiểu.
- Đẩy thẳng `main`, không mở pull request. Vẫn cần bạn cho phép trước khi commit, push hoặc gọi dịch vụ trả phí.
- Trước khi commit thay đổi code, chạy test và `verify.mjs`, rồi đọc kết quả. Cách chạy nằm trong [kỹ năng verify](../.claude/skills/verify/SKILL.md).
- AI viết code không đọc `data/*/holdout/`, `eval/answers/holdout.jsonl`, `LABEL-REVIEW.md`, `HOLDOUT-RESULT.md` và file CSV ở mục 7.
- Trong `eval/private/`, AI chỉ được đọc ba câu M03, M05 và M09. Thư mục này không đưa lên Git.
- Không in hoặc commit nội dung file `.env`, vì file này chứa khóa OpenAI thật.
- Không sửa luật hoặc prompt theo các cặp sai của bộ giữ kín và 12 cặp thật rồi chấm lại trên chính bộ đó.

Khi phiên này kết thúc, `main` trên máy và trên GitHub giống nhau, mọi nhánh khác đã được gộp. Thư mục `.claude/worktrees/agent-a9e8da2c4d50aa06d` là bản làm việc tạm đã gộp hết, có thể xóa.

## 9. Nên đọc gì tiếp

| Muốn biết | Mở file |
|---|---|
| Cách dùng, viết cho HR | [Hướng dẫn cho HR](HUONG-DAN-HR.md) |
| Cách tổ chức buổi thử | [Kế hoạch thử nghiệm](THU-NGHIEM.md) |
| Yêu cầu và kịch bản demo | [PRD](../PRD.md) |
| Cài đặt, cấu hình, chạy tay, bật đăng nhập | [README](../README.md) |
| Kết quả từng tiêu chí | [Bằng chứng nghiệm thu MVP](evidence/MVP.md) |
| Dữ liệu thật và kết quả duyệt 12 cặp | [Ghi chép dữ liệu thật](evidence/REAL-DATA.md) |
| Cách code được tổ chức | [Kiến trúc MVP](delivery-plan/architecture.md) |
| Hợp đồng API | [API](delivery-plan/api.md) |
| Các dự án và bài báo đã tham khảo | [Nguồn tham khảo](evidence/THAM-KHAO.md) |
