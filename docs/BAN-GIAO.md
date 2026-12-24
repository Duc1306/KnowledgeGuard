# Bàn giao KnowledgeGuard, ngày 25/12/2026

File này giúp bạn đọc lại và nắm được ba điều: dự án làm gì, đã làm đến đâu, còn thiếu gì. Muốn xem yêu cầu gốc, mở [PRD](../PRD.md).

## 1. Tóm tắt

- **Dự án làm gì.** Khi HR đổi một chính sách, KnowledgeGuard tìm những tài liệu khác vẫn ghi quy định cũ hoặc ghi trái với chính sách mới, rồi đưa cho người phụ trách duyệt và sửa.
- **Đã có gì.** Một bản chạy được trên máy của bạn, có giao diện web, đi hết luồng tải chính sách, quét, duyệt, sửa và quét lại.
- **Điểm yếu nhất.** Phần kết luận "có mâu thuẫn hay không" hiện là bộ luật viết bằng code. Nó làm tốt với câu tiếng Việt rõ ràng, nhưng chưa đủ tin cậy với tài liệu mới.
- **Đang vướng gì.** Phần dùng AI (LLM) đã chạy thật bằng OpenAI, đúng 10/12 nhãn trên bộ thật theo đáp án đã duyệt (8/12 theo đáp án cũ), và đạt Recall 6/6, Precision 6/6 trên `dev` sau một lần sửa prompt theo bộ này. Chưa đo trên bộ giữ kín mới. Tài khoản AWS của bạn đang bị chặn dùng Bedrock.
- **Đã lưu ở đâu.** Nhánh `main` đã được đẩy lên GitHub `Duc1306/KnowledgeGuard` ngày 25/12/2026.

## 2. Dự án giải quyết việc gì

Ví dụ dùng trong demo:

1. Từ 01/01/2027, chính sách mới HR-02 giảm số ngày làm từ xa ở Hà Nội từ 2 xuống 1 ngày mỗi tuần.
2. Sổ tay nhân viên vẫn ghi 2 ngày. FAQ Hà Nội ghi 3 ngày. FAQ Đà Nẵng ghi 2 ngày.
3. HR tải HR-02 lên. Hệ thống đọc các tài liệu còn lại và gắn nhãn cho từng đoạn:

| Đoạn | Nhãn | Lý do |
|---|---|---|
| Sổ tay ghi 2 ngày | Lỗi thời (`STALE`) | Đây là mức của chính sách cũ đã bị thay |
| FAQ Hà Nội ghi 3 ngày | Mâu thuẫn (`CONFLICT`) | Cùng nhóm người nhưng khác cả mức cũ lẫn mức mới |
| FAQ Đà Nẵng ghi 2 ngày | Không mâu thuẫn (`COMPATIBLE`) | Khác địa điểm |
| Ghi chú onboarding "mỗi tuần được làm tại nhà 2 ngày" | Cần xác minh (`NEEDS_REVIEW`) | Không ghi áp dụng cho ai, ở đâu |

4. Chủ sổ tay xem hai đoạn đặt cạnh nhau, duyệt, tải bản sửa về rồi tải lên lại. Hệ thống quét lại và đóng cảnh báo.

Hệ thống không tự sửa tài liệu gốc. Con người luôn là người quyết định.

## 3. Hệ thống chạy như thế nào

```mermaid
flowchart LR
    A["Tải chính sách mới"] --> B["Tìm điều khoản đã đổi"]
    B --> C["Tìm các đoạn liên quan trong kho"]
    C --> D["Bộ phán đoán gắn nhãn"]
    D --> E["Code kiểm tra trích dẫn và ngày hiệu lực"]
    E --> F["Người phụ trách duyệt"]
    F --> G["Tải bản sửa lên và quét lại"]
```

| Phần | Công nghệ | Vị trí |
|---|---|---|
| Xử lý và API | Python, FastAPI | `src/knowledgeguard/` |
| Giao diện | Next.js | `web/` |
| Lưu trữ | SQLite, một file trên máy | `knowledgeguard.db` |

**Bộ phán đoán** có hai loại, chọn bằng biến `KG_JUDGE`:

- `rules`: bộ luật viết bằng code, miễn phí, không cần mạng. Đây là mặc định và là loại duy nhất đã chạy thật.
- `llm`: gọi OpenAI, Anthropic hoặc Amazon Bedrock. Có tính phí. Mới chạy thật với OpenAI.

Bảng mô tả từng file code nằm trong [Kiến trúc MVP](delivery-plan/architecture.md).

## 4. Những việc đã làm

### 4.1. Chức năng

- **Kho tài liệu.** Đọc file Word (.docx), PDF có chữ và Markdown (không đọc ảnh scan). Với Word và PDF, người tải lên nhập mã, phiên bản, ngày hiệu lực và ai được xem. Giữ mọi phiên bản cũ, không ghi đè. Chọn được nhiều file một lần rồi điền thông tin lần lượt từng file.
- **Quét khi chính sách đổi.** Tìm điều khoản được sửa, thêm hoặc bỏ, rồi tìm đoạn liên quan trong kho.
- **Rà soát toàn kho.** Tìm các đoạn đang trái nhau giữa những tài liệu có sẵn mà không cần tải file mới. Khi chưa ai xác nhận bên nào là nguồn chuẩn, cảnh báo nói rõ điều đó và giao cho cả hai người phụ trách. Với LLM, lượt rà soát dừng khi hết ngân sách. Bấm lại thì hệ thống làm tiếp phần còn lại mà không trả tiền lần nữa cho phần đã xong.
- **Xác nhận nguồn chuẩn sau.** Mở một tài liệu trong kho để xác nhận hoặc bỏ xác nhận nó là nguồn chuẩn. Lượt đối chiếu sau sẽ dùng thông tin này.
- **Xét ngày hiệu lực.** Sổ tay ghi 2 ngày vẫn đúng vào 23/12/2026 và chỉ lỗi thời từ 01/01/2027. Bạn đổi được ngày kiểm tra trên màn hình.
- **Trích dẫn hai bên.** Mỗi cảnh báo có hai đoạn nguyên văn. Nếu trích dẫn không khớp tài liệu lưu trữ, hệ thống khóa nút duyệt.
- **Duyệt và sửa.** Lưu quyết định của người duyệt, tạo bản nháp sửa. Với tài liệu Word, bản nháp là chính file đó và chỗ sửa nằm trong Track Changes. Sau đó hệ thống nhận bản đã sửa và đóng cảnh báo sau khi quét lại. Quét lại không làm mất quyết định cũ.
- **Tổng quan và báo cáo.** Màn hình Tổng quan cho biết ai còn bao nhiêu việc và việc nào quá hạn. HR, chủ tài liệu và nhóm AI tải được báo cáo Word để gửi quản lý. Báo cáo không chứa nội dung mà người tải không được xem.
- **Báo phần chưa kiểm tra.** Đoạn nào hệ thống chưa so được sẽ được liệt kê kèm lý do, thay vì im lặng.
- **Quyền xem.** Có bốn vai: HR, chủ tài liệu, nhóm AI và nhân viên. Tài liệu chỉ dành cho HR sẽ bị ẩn nội dung với nhân viên. Bản demo cho tự chọn vai. Khi đặt `KG_AUTH=password`, mỗi người đăng nhập bằng tài khoản riêng và HR quản lý tài khoản. Mật khẩu do HR đặt phải được đổi ở lần đăng nhập đầu. Cách bật nằm trong [README](../README.md#chạy-với-đăng-nhập).
- **Che thông tin cá nhân.** Email, số điện thoại, số giấy tờ và số tài khoản được che trước khi gửi cho LLM.
- **Kiểm tra chatbot.** Có 4 câu hỏi mẫu để chạy trước và sau khi sửa tài liệu. Đã chạy bằng OpenAI ngày 24/12/2026. Khi hai tài liệu trái nhau, chatbot trả lời theo nguồn chuẩn đã được xác nhận và báo tài liệu nào ghi khác. Phụ lục dành riêng cho nhóm của người hỏi được ưu tiên hơn quy định chung. Nếu không có khóa LLM, màn hình chỉ hiện các đoạn tìm thấy.

### 4.2. Giao diện

Các màn hình gồm tổng quan, kho tài liệu, tải lên và quét, rà soát toàn kho, đối chiếu cảnh báo, và kiểm tra chatbot. Giao diện dùng được trên máy tính và điện thoại. Ảnh chụp mới nhất nằm trong `.audit/verify/`.

### 4.3. Dữ liệu và đáp án

| Bộ dữ liệu | Nội dung | Ai duyệt đáp án |
|---|---|---|
| 30 tài liệu giả lập, 25 cặp | Chia 15 cặp `dev` để phát triển và 10 cặp giữ kín để chấm cuối | Bạn đã duyệt đủ 25 cặp ngày 24/12/2026, không đổi nhãn nào |
| 17 trích đoạn thật, 12 cặp | Handbook của GitLab và văn bản pháp luật Việt Nam | Bạn đã duyệt đủ 12 cặp ngày 24/12/2026, đổi nhãn R02 và R05. Ở 10 cặp, bạn xem đáp án cũ và ý kiến LLM trước khi chọn |

### 4.4. Kiểm tra chất lượng code

- Hai lượt soi lỗi do AI không viết phần code đó thực hiện, tìm ra 12 rồi 11 lỗi. 21 lỗi đã sửa. Hai lỗi còn lại, thuộc phần bộ luật và phần che thông tin, đã sửa các ca được nêu nhưng vẫn còn giới hạn ở mục 5.
- 734 test Python và 51 test giao diện đều đạt.
- Bản sửa Word và file bấm đúp được một AI khác soi lại, tìm ra 5 lỗi nặng, 3 lỗi vừa và vài lỗi nhẹ. Các lỗi này đã sửa.
- Phần đăng nhập được soi bảo mật riêng. Không tìm được cách vào khi chưa đăng nhập. Các lỗi khác đã sửa, trừ những giới hạn ghi trong [ADR-006](delivery-plan/architecture.md).
- Một script tự mở trình duyệt, đi hết luồng demo với API thật và báo đạt.

### 4.5. Tài liệu

PRD, README, kiến trúc, hợp đồng API, quy tắc cho AI, bằng chứng nghiệm thu, ghi chép dữ liệu thật và file bàn giao này.

## 5. Kết quả đo, đọc cho đúng

Hai chỉ số chính:

- **Recall**: trong các lỗi có thật, tìm ra được bao nhiêu.
- **Precision**: trong các cảnh báo đưa ra, bao nhiêu cái đúng.

Các số dưới đây là của bộ luật, trừ đoạn so sánh hai cách dùng LLM ở cuối mục.

| Bộ dữ liệu | Recall | Precision | Đáng tin đến đâu |
|---|---|---|---|
| 15 cặp `dev` | 6/6 | 6/6 | Thấp. Bộ luật được viết khi đã xem bộ này |
| 10 cặp giữ kín | 2/4 | 2/4 | Cao nhất hiện có, nhưng chỉ có 10 cặp |

Trên 12 cặp thật, bộ luật gắn đúng nhãn 3 cặp và bỏ sót 6 trong 8 cặp có vấn đề, tính theo đáp án đã duyệt. Cả 6 cặp đều là tiếng Anh, còn bộ luật chỉ có từ khóa tiếng Việt. Theo đáp án cũ, bộ luật đúng 2 cặp và bỏ sót 7 trong 9.

**So với ngưỡng trong PRD.** PRD đặt mục tiêu tìm được ít nhất 8/10 lỗi và Precision ít nhất 80%, tính trên cả 10 lỗi của bộ demo. Cộng hai bộ lại thì được đúng 8/10 lỗi và 8/10 cảnh báo đúng, vừa chạm ngưỡng. Nhưng 6 trong 8 kết quả đúng đến từ bộ đã xem khi viết luật. Riêng bộ giữ kín chỉ đạt một nửa. Vì vậy **không nên nói với người khác rằng hệ thống đã đạt yêu cầu về độ chính xác**. Khi báo cáo, hãy nêu riêng từng bộ.

**Bộ luật hay sai ở đâu:**

- Câu tiếng Anh hoặc câu diễn đạt tự do.
- Số viết bằng chữ như "năm trăm nghìn", hoặc cần quy đổi như "8 giờ/ngày, 5 ngày/tuần" thành 40 giờ/tuần.
- Hai con số gần nhau nhưng nói về hai việc khác nhau.
- Đôi khi hỏi thừa khi hai câu chỉ khác cách viết.

Số điện thoại hoặc số giấy tờ bị ngắt giữa chừng bằng xuống dòng có thể không được che.

**Agent so với cách hỏi LLM một lần.** Trên 15 cặp `dev` với `gpt-6.2-sol`, agent trước khi sửa prompt đạt Recall 6/6 và Precision 6/7, cách hỏi một lần đạt 3/6 và 3/6. Cả hai đều cảnh báo đủ các cặp có vấn đề. Agent hơn ở chỗ gọi đúng tên lỗi và nhận ra ngoại lệ, đổi lại tốn thêm khoảng 45% chi phí và 30% thời gian. Bộ này nhỏ và mỗi phiên bản chỉ chạy một lần. Chi tiết nằm trong [MVP](evidence/MVP.md#so-sánh-agent-với-cách-hỏi-llm-một-lần).

## 6. Những việc chưa làm

Xếp theo thứ tự nên làm.

| Việc | Vì sao cần | Đang chờ gì |
|---|---|---|
| Đo lại chatbot bằng câu hỏi mới | Trên 10 câu bạn soạn, chatbot đúng 7, đúng một phần 2, sai 1. Ba câu chưa đạt đã được sửa, nên không dùng để đo lại được nữa. Chi tiết nằm trong [MVP](evidence/MVP.md) | Bạn hoặc người khác soạn thêm câu hỏi |
| Soạn bộ giữ kín mới | Bộ cũ đã chấm một lần, không dùng lại được để đo bản đã cải tiến | Làm trước lần chấm cuối tiếp theo |
| Đo thời gian rà soát thủ công so với khi dùng hệ thống | PRD đặt mục tiêu giảm ít nhất 30%. [Kế hoạch thử nghiệm](THU-NGHIEM.md) có sẵn cách chia lượt, phiếu ghi và đáp án | Bạn mời 3 đến 5 người |
| Quay video hoặc tập demo 3 phút | Kịch bản có ở mục 9 của PRD | Bạn |
| Chạy qua `https` | Mật khẩu đi qua mạng không mã hóa khi người dùng mở từ máy khác bằng `http` | Bạn chọn máy chủ hoặc nơi cài đặt |

Google Drive, SharePoint, đọc ảnh scan và gửi email nằm ngoài phạm vi MVP.

## 7. Những việc cần bạn quyết định

1. **Kho công khai hay riêng tư.** Kho `Duc1306/KnowledgeGuard` đang công khai (kiểm tra ngày 24/12/2026). Ai cũng đọc được đáp án của bộ giữ kín trong đó. Bạn có muốn chuyển kho sang riêng tư không? Dù thế nào, lần chấm cuối tiếp theo cần bộ giữ kín mới và không đưa đáp án lên kho công khai.
2. **File `KnowledgeGuard-Phieu-duyet-25-cap.csv`** ở thư mục gốc chứa đáp án của bộ giữ kín. Kết quả duyệt đã được ghi vào `eval/answers/LABEL-REVIEW.md`, nên có thể chuyển file này ra ngoài dự án. File không nằm trong commit. Tôi chưa động vào vì đó là file của bạn.
3. **LLM.** Code đã nối sẵn OpenAI, Anthropic và Bedrock. Cách điền khóa OpenAI nằm trong [README](../README.md#dùng-llm-với-khóa-openai).
4. **Tài liệu không ghi ai được xem** hiện mặc định ai cũng xem được. Bạn có muốn đổi thành mặc định ẩn không?
5. **Hạn xử lý 5 ngày làm việc** và mục tiêu giảm 30% thời gian là số đề xuất. Cần người bên doanh nghiệp xác nhận.
6. **Pháp lý.** Cần hỏi pháp chế về Luật Bảo vệ dữ liệu cá nhân 91/2025 trước khi gửi tài liệu thật cho LLM ở nước ngoài. Cần xem lại giấy phép nội dung GitLab nếu dùng cho mục đích thương mại.

## 8. Tình trạng AWS Bedrock

- Mọi model đều báo `ValidationException: Operation not allowed`, kể cả Amazon Nova. Nhiều khả năng AWS chặn ở mức tài khoản, vì CloudShell cũng báo tài khoản đang được xác minh.
- Tài khoản ở gói Free, chỉ dùng được vùng Sydney (`ap-southeast-2`). Đừng nâng cấp gói chỉ để sửa lỗi này.
- Bước tiếp theo là tạo case hỗ trợ loại **Account and billing**. Tính đến lúc viết file này, chưa rõ bạn đã gửi case hay chưa.
- Khi AWS mở, thử lại trong playground trước. Sau đó tạo khóa Bedrock ở vùng Sydney và đặt bốn biến `KG_LLM=bedrock`, `KG_LLM_MODEL=claude-opus-5-5`, `AWS_REGION=ap-southeast-2` và `AWS_BEARER_TOKEN_BEDROCK`. Không gửi khóa vào khung chat.
- Code gọi tuyến toàn cầu của Bedrock. Nếu tài khoản chỉ cho dùng tuyến Úc, cần sửa một dòng trong `llm_judge.py`.

## 9. Tự chạy thử

Cách nhanh nhất là bấm đúp `KnowledgeGuard.cmd` rồi gõ `1`. Cách chạy tay ở dưới dùng khi bạn muốn đổi cấu hình.

Mở PowerShell tại thư mục dự án.

Cửa sổ thứ nhất chạy API:

```powershell
$env:KG_TODAY = "2027-01-04"
.venv\Scripts\python -m uvicorn knowledgeguard.api:app --port 8000
```

Cửa sổ thứ hai chạy giao diện:

```powershell
npm --prefix web run build
npm --prefix web run start
```

Mở địa chỉ mà cửa sổ thứ hai in ra, rồi làm theo thứ tự:

1. Nạp lại kho demo.
2. Tải `data/updates/dev/HR-02.md` lên, chọn ngày 04/01/2027 và quét.
3. Mở cảnh báo của sổ tay và đọc hai đoạn đặt cạnh nhau.
4. Đổi ngày về 23/12/2026 để thấy cảnh báo thay đổi.
5. Duyệt, tải bản sửa về, tải lên lại rồi quét lại.

Lệnh chạy test và chấm điểm nằm trong [README](../README.md).

## 10. Mở phiên làm việc mới

Gửi cho AI câu này:

> Đọc `docs/BAN-GIAO.md` và `docs/delivery-plan/AI-HANDOFF.md`, chạy `git status`, rồi làm tiếp việc: (ghi việc bạn chọn ở mục 6).

Những quy tắc phiên sau phải giữ:

- Không commit, push hoặc gọi dịch vụ trả phí khi bạn chưa cho phép.
- AI viết code không đọc `data/*/holdout/`, `eval/answers/holdout.jsonl`, `LABEL-REVIEW.md`, `HOLDOUT-RESULT.md` và file CSV ở mục 7.
- Không sửa bộ luật theo các cặp sai của bộ giữ kín rồi chấm lại trên chính bộ đó.
- Trả lời bạn bằng tiếng Việt.

## 11. Nên đọc gì tiếp

| Muốn biết | Mở file |
|---|---|
| Cách dùng, viết cho HR | [Hướng dẫn cho HR](HUONG-DAN-HR.md) |
| Yêu cầu và kịch bản demo | [PRD](../PRD.md) |
| Cài đặt, cấu hình | [README](../README.md) |
| Kết quả từng tiêu chí | [Bằng chứng nghiệm thu MVP](evidence/MVP.md) |
| Dữ liệu thật và kết quả duyệt 12 cặp | [Ghi chép dữ liệu thật](evidence/REAL-DATA.md) |
| Các dự án và bài báo đã tham khảo | [Nguồn tham khảo](evidence/THAM-KHAO.md) |
| Cách code được tổ chức | [Kiến trúc MVP](delivery-plan/architecture.md) |
| Chi tiết các cặp sai của bộ giữ kín | [Kết quả tập giữ kín](../eval/answers/HOLDOUT-RESULT.md) |
