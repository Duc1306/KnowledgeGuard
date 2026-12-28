# Bàn giao KnowledgeGuard, ngày 26/12/2026

File này cho bạn và phiên AI kế tiếp biết dự án đang ở đâu, đêm vừa rồi đã làm gì và còn gì phải làm trước hạn thứ Tư 30/12/2026. Yêu cầu gốc nằm trong [PRD](../PRD.md). Muốn hiểu dự án từ đầu, đọc [Hiểu KnowledgeGuard qua một câu chuyện](HIEU-DU-AN.md).

## 1. Tóm tắt

- **Dự án làm gì.** Khi HR đổi một chính sách, KnowledgeGuard tìm những tài liệu khác còn ghi quy định cũ hoặc ghi trái, giao cho đúng người và theo dõi tới khi sửa xong.
- **Mục tiêu ngày 30/12.** Cho 3 đến 5 người làm HR thử trên tài liệu giả lập.
- **Đang ở đâu.** Code cho buổi thử đã sẵn sàng. Các việc P0, P1 và P2 trong lộ trình nâng cấp đã có bản chạy được trên máy, trừ phần ghi ở mục 6. **Chưa có người dùng thật nào thử.**
- **Điểm yếu nhất.** Bộ luật bỏ sót nhiều lỗi, còn độ chính xác trên tài liệu HR thật chưa được chứng minh. Ngày 28/12, trên 70 cặp giả lập của bộ giữ kín V2, bộ luật tìm ra 11/24 lỗi, LLM tìm ra 23/24.
- **Việc gần nhất của bạn.** Bấm đúp `KnowledgeGuard.cmd`, gõ `1`, bấm **Nạp lại kho giả lập**, đi thử một vòng, rồi mời người thử theo [kế hoạch thử nghiệm](THU-NGHIEM.md).

## 2. Đêm 25 rạng 26/12 đã làm gì

Mỗi việc do một agent riêng làm. Sau đó tôi gộp lại, và một agent không viết phần nào soát lỗi các phần từ KG-01 tới KG-08, KG-10 tới KG-12 và KG-OBS. KG-09 gộp sau lượt soát đó nên chỉ có test và phần tôi tự đọc.

| Mã | Người dùng được gì | Mặc định |
|---|---|---|
| KG-01 | Chỉ người phụ trách hoặc HR đổi được tài liệu. Tài liệu chưa rõ ai được xem thì chờ phân loại | Bật khi có đăng nhập |
| KG-02 | Không nội dung nào rời máy khi chưa cho phép. Tài liệu không mở cho mọi vai thì không gửi cho LLM, trừ khi có người cho phép | Chặn |
| KG-03 | Biết phần nào của file chưa đọc được. Cảnh báo không tự đóng khi còn phần chưa đọc | Bật |
| KG-04 | Điểm số tách riêng "chưa xét" và "không có lỗi" | Bật trong script chấm |
| KG-05 | Chế độ máy chủ từ chối cấu hình không an toàn. Sao lưu, khôi phục và đối chiếu kho | Chạy trên máy cá nhân |
| KG-OBS | Theo dõi từng bước bằng Langfuse, không gửi nội dung tài liệu | Tắt |
| KG-06 | Quét nhiều ngày vẫn chỉ có một việc. Ngoại lệ có ngày hết hạn. Không ghi nhầm quyết định lên bản đã đổi | Bật |
| KG-07 | Quét chạy nền, tắt máy vẫn tiếp tục. Giới hạn 5 USD mỗi ngày. Nút dừng gửi ra ngoài | Bật |
| KG-08 | Tự nhận tài liệu thêm, sửa, xóa trong một thư mục, gồm thư mục Google Drive hoặc OneDrive đồng bộ về máy | Tắt |
| KG-09 | Chuyển việc cho người khác, khai báo ngày nghỉ, thông báo trong ứng dụng. Gửi email | Email tắt |
| KG-10 | Kiểm tra chatbot của công ty còn đọc bản cũ hay không | Tắt |
| KG-11 | Đọc phông TCVN3 và VNI, bảng trong PDF, trang ảnh bằng OCR. Quét kho lớn nhanh hơn | OCR tắt |
| KG-12 | Chia phòng ban, ghi bản nháp ra thư mục chung có hoàn tác | Tắt |

Cách bật các phần đang tắt nằm trong [README](../README.md) và [hướng dẫn vận hành](VAN-HANH.md).

### Chiều tối 26/12, sau lượt rà soát trước đợt thử

[Bản rà soát trước đợt thử](BAN-GIAO-CLAUDE-PILOT-2026-12-26.md) tìm ra năm việc. Cả năm đã làm và đều được một agent khác soát lỗi. Chưa thử với email, chatbot và LLM thật.

| Mã | Người dùng được gì | Trạng thái |
|---|---|---|
| KG-13 | Viết lại mức tiền sai bằng chữ không còn làm mất việc. Chỗ chưa đọc chắc thì hỏi người phụ trách | [Đã làm](evidence/KG-13.md) |
| KG-14 | Kết quả quét nói rõ đã đối chiếu bao nhiêu cặp, còn thiếu bao nhiêu và vì sao | [Đã làm](evidence/KG-14.md) |
| KG-15 | Mỗi lần một việc mất người nhận, HR được báo đúng một lần | [Đã làm](evidence/KG-15.md) |
| KG-16 | Việc chatbot chỉ đóng khi mọi câu từng lỗi đều được hỏi lại và xác nhận. Màn hình ghi còn thiếu câu nào | [Đã làm](evidence/KG-16.md) |
| KG-17 | Đổi mô hình hoặc luật thì tác vụ dở dừng lại, không trộn hai loại kết quả. Có nút tạo lượt mới | [Đã làm](evidence/KG-17.md) |

### Tình trạng kiểm tra

Bảng dưới là kết quả sáng 26/12. Kết quả sau KG-13 tới KG-17 nằm trong hồ sơ của từng mã.

| Kiểm tra | Kết quả |
|---|---|
| Test Python và test giao diện trên bản cuối | 1.711 và 79, đều đạt. 16 test Python bị bỏ qua vì máy chưa cài Langfuse hoặc không cho tạo liên kết |
| Luồng demo trên trình duyệt với API thật | Đạt |
| Mở bằng trình khởi động với bản chép kho demo cũ, rồi quét HR-02 | Đạt, ra đúng ba cảnh báo |
| Chấm bộ luật trên tập `dev` với ngưỡng như CI | Đạt, 15/15 |
| Soát lỗi độc lập | Tìm ra 6 lỗi, đã sửa. Test nằm ở `tests/test_soat_loi.py` |
| Bước kiểm tra trình duyệt mới trên GitHub | Đạt ngày 26/12 |
| Chatbot mẫu với LLM thật, ngày 26/12 | 28 lần gọi, 0,10 USD, không lỗi. Bạn chấm đúng 7/7 câu AI không được đọc |
| Langfuse thật, email thật, chatbot thật của công ty, OCR thật | Chưa chạy. Chỉ thử bằng bản giả |
| Người dùng thật thao tác | Chưa chạy |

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

- **Con người quyết định.** Hệ thống không ghi đè tài liệu gốc và không tự xuất bản.
- **Bộ phán đoán có hai loại.** `rules` là bộ luật viết bằng code, miễn phí, chạy mặc định. `llm` gọi OpenAI, Anthropic hoặc Bedrock và có tính phí. Mới chạy thật với OpenAI.
- **Hai chế độ khi bấm đúp.** Dùng thử có tài liệu giả lập, ngày giả định 04/01/2027 và tự chọn vai. Dùng thật bắt đăng nhập, dùng ngày thật và lưu ở `kho-that.db`.

Code xử lý và API nằm ở `src/knowledgeguard/`, giao diện ở `web/`. Mô tả từng file và lý do thiết kế nằm trong [Kiến trúc](delivery-plan/architecture.md).

## 4. Kết quả đo, đọc cho đúng

**Recall** cho biết tìm ra bao nhiêu lỗi trong số lỗi có thật. **Precision** cho biết bao nhiêu cảnh báo là đúng. Số trong bảng dùng cách tính cũ, phải đúng hệt nhãn.

| Bộ dữ liệu | Bộ luật | LLM `gpt-6.2-sol` | Đáng tin đến đâu |
|---|---|---|---|
| 15 cặp `dev` | Recall 6/6, Precision 6/6 | 6/6 và 6/7. Sau khi sửa prompt: 6/6 và 6/6 | Thấp. Luật và prompt đã sửa theo bộ này |
| 10 cặp giữ kín | Recall 2/4, Precision 2/4 | Recall 4/4, Precision 4/4, đúng nhãn 9/10. Chạy một lần ngày 25/12 | Vừa, vì chỉ có 10 cặp |
| 70 cặp giữ kín V2 | Recall 9/24, Precision 9/11, đúng nhãn 44/70, xác minh 0/11 | Recall 19/24, Precision 19/23, đúng nhãn 64/70, xác minh 10/11. Chạy một lần ngày 28/12, 0,34 USD | Cao nhất hiện có, nhưng là dữ liệu giả lập và chưa xác nhận nhãn được gán thủ công, độc lập |
| 12 cặp thật | Đúng nhãn 3/12, bỏ sót 6 trong 8 cặp có vấn đề | Đúng nhãn 10/12, bỏ sót 0 | Vừa. Với 10 cặp, bạn đã xem ý kiến LLM trước khi chốt đáp án |
| 10 câu hỏi chatbot bạn soạn | Không áp dụng | Đúng 7, đúng một phần 2, sai 1 | Vừa. Đã chạy lại ngày 26/12 sau khi đổi cách tìm đoạn. Bảy câu từng đúng vẫn đúng. Điểm độc lập vẫn là 7/10, vì ba câu còn lại đã được dùng để sửa chatbot |

- **Không nói rằng hệ thống đã đạt yêu cầu về độ chính xác.** Trên V2, LLM đạt Recall 19/24 khi đòi đúng cả loại, còn dưới mức 80% của PRD.
- **Đọc điểm V2.** Nếu gộp Lỗi thời và Mâu thuẫn, bộ luật phát hiện 11/24 lỗi, LLM phát hiện 23/24. Cả hai không báo nhầm cặp hợp lệ nào thành lỗi. Trong 13 lỗi bộ luật không phát hiện, 10 lỗi bị coi là "Không mâu thuẫn" nên người dùng không thấy cảnh báo, 3 lỗi được chuyển sang "Cần xác minh". Bộ này chỉ gồm các cặp mà bên soạn và bên chấm thứ hai chọn cùng một nhãn. Lần chấm bỏ qua bước tìm đoạn trong kho.
- **Giữ V2 kín.** Đề, đáp án và kết quả từng cặp nằm trong thư mục `KnowledgeGuard-bo-kin`, ngoài dự án và ngoài Git. Chấm bằng `scripts/eval_closed.py`, màn hình chỉ hiện điểm tổng.
- **Đổi cách tính không phải là cải thiện.** Script chấm giờ in cả cách cũ và cách mới. Trên 12 cặp thật, Precision của bộ luật đổi từ 0/2 thành 2/2 chỉ vì cách mới chấp nhận nhầm giữa Lỗi thời và Mâu thuẫn.
- **Đọc file.** Trên 30 file tự sinh, số file đọc sai mà không báo giảm từ 21 xuống 0. Chưa thử trên file HR thật.

Chi tiết nằm trong [MVP](evidence/MVP.md), [dữ liệu thật](evidence/REAL-DATA.md), [đọc tài liệu](evidence/KG-11-DOC-TAI-LIEU.md), [truy xuất](evidence/KG-11-TRUY-XUAT.md) và [khôi phục](evidence/KG-05.md).

## 5. Giới hạn đã biết

- **Bản demo chỉ mở được trên chính máy đang chạy.** Người thử ngày 30/12 phải ngồi ở máy đó.
- **Bộ luật** không hiểu câu tiếng Anh và câu diễn đạt tự do. Mức tiền viết bằng chữ như "năm trăm nghìn" đọc được từ KG-13. Cụm tiền chưa đọc chắc thì hệ thống hỏi người phụ trách và giữ việc mở. Còn vài cách viết chưa nhận ra, như mức viết không dấu hoặc "gấp đôi 400.000 đồng". Danh sách nằm trong [KG-13](evidence/KG-13.md).
- **File Word có chữ ở đầu trang, chân trang hoặc hộp chữ** cần người phụ trách xác nhận đã tự đọc, một lần cho mỗi phiên bản, thì cảnh báo mới đóng.
- **Mở kho cũ:** tài liệu hiện "Chưa rõ đã đọc đủ chưa" tới khi tải lại đúng file. Cảnh báo của chính sách đã hết hiệu lực có thể tự khép, lịch sử vẫn còn.
- **Rà soát toàn kho** chậm khi kho lớn: khoảng 1 phút với 800 đoạn.
- **Thư mục nguồn bỗng trống**, ví dụ ổ đĩa chưa gắn, thì tài liệu từ đó bị ẩn ngay cho tới khi file trở lại.
- **Khi chia phòng ban**, kết quả rà soát vẫn cho thấy tổng số tài liệu của cả kho.
- **Che thông tin cá nhân** không bắt được tên riêng, địa chỉ và ngày sinh.

## 6. Việc còn lại

| Thứ tự | Việc | Ai làm | Ghi chú |
|---|---|---|---|
| 1 | Bấm đúp `KnowledgeGuard.cmd`, gõ `1`, đi thử một vòng | Bạn | Ghi lại chỗ khó hiểu |
| 2 | Cho 3 đến 5 người thử, mỗi người khoảng 60 phút | Bạn mời người | [Kế hoạch thử nghiệm](THU-NGHIEM.md) đã thêm câu hỏi và cột ghi |
| 3 | Sửa những chỗ người thử bị vướng | AI | Chờ kết quả việc 2 |
| 4 | Quay video demo 3 phút | Bạn | Kịch bản ở mục 9 của PRD |
| 5 | Đăng nhập Google Drive trên máy và đưa tài liệu giả lập vào thư mục thử | Bạn | Để thử KG-08. Thư mục trên Drive đang trống |
| 6 | Nhờ người làm HR tự gán nhãn lại bộ V2, rồi mở rộng bộ và soạn câu hỏi chatbot mới | Người không viết code | V2 có 70 cặp. Lộ trình đề xuất 100 đến 150 cặp do hai người gán nhãn độc lập |

**Chưa làm trong lộ trình**, vì cần quyết định hoặc tài khoản của bạn: bộ nối trực tiếp SharePoint và Google Drive, đăng nhập bằng tài khoản công ty, chuyển sang PostgreSQL. Bộ xếp hạng lại kết quả tìm được đo rồi không thêm, vì chưa có bằng chứng là cần.

## 7. Việc cần bạn quyết định

1. **Có được gửi tài liệu thật cho OpenAI không?** Ngày 26/12 bạn đồng ý gửi tài liệu thử nghiệm. Với tài liệu thật, vẫn cần hỏi pháp chế về Luật Bảo vệ dữ liệu cá nhân 91/2025. Trong lúc chờ, chọn không dùng LLM khi mở chế độ dùng thật.
2. **Kho GitHub: đã chọn để công khai**, vì đây là dự án cá nhân. Ai cũng đọc được đáp án của bộ giữ kín cũ, nên bộ giữ kín mới phải để ngoài Git.
3. **Hạn xử lý 5 ngày làm việc và mục tiêu giảm 30% thời gian có hợp lý không?** Hỏi luôn người thử.
4. **Kho nào của công ty giữ bản đã xuất bản?** Chưa có. Trước mắt bạn thử bằng tài khoản cá nhân, qua một thư mục đồng bộ về máy (KG-08).
5. **Ai được xác nhận nguồn chuẩn khi chính sách tập đoàn trái với ngoại lệ địa phương?**
6. **Có dùng email thông báo không?** Nếu có, cần máy chủ thư của công ty và tên miền được phép nhận.

## 8. Mở phiên làm việc mới

Danh sách ngắn những việc đã làm và sắp làm nằm trong [Đã làm và sắp tới](DA-LAM-VA-SAP-TOI.md).

Gửi cho AI câu này:

> Đọc `docs/BAN-GIAO.md` và `docs/delivery-plan/AI-HANDOFF.md`, chạy `git status`, rồi làm tiếp việc: (ghi việc bạn chọn ở mục 6).

Quy tắc phiên sau phải giữ:

- Trả lời bằng tiếng Việt có dấu, ngắn và dễ hiểu.
- Đẩy thẳng `main`, không mở pull request. Vẫn cần bạn cho phép trước khi commit, push, gọi dịch vụ trả phí hoặc gửi email.
- Trước khi commit thay đổi code, chạy test và `verify.mjs`, rồi đọc kết quả. Cách chạy nằm trong [kỹ năng verify](../.claude/skills/verify/SKILL.md).
- AI viết code không đọc `data/*/holdout/`, `eval/answers/holdout.jsonl`, `LABEL-REVIEW.md`, `HOLDOUT-RESULT.md`, file CSV phiếu duyệt và thư mục `KnowledgeGuard-bo-kin`.
- Trong `eval/private/`, AI chỉ được đọc ba câu M03, M05 và M09. Thư mục này không đưa lên Git.
- Không in hoặc commit nội dung file `.env`, vì file này chứa khóa OpenAI thật.
- Không đưa `KnowledgeGuard-Ban-giao-Claude.md` lên Git, vì file có đáp án của ba câu hỏi chatbot.
- Không sửa luật hoặc prompt theo các cặp sai của bộ giữ kín và 12 cặp thật rồi chấm lại trên chính bộ đó.
- Quyền nằm ở `access.py`, việc gửi ra ngoài nằm ở `outbound.py`. Đường dẫn hoặc dịch vụ mới phải đi qua hai chỗ này.

## 9. Nên đọc gì tiếp

| Muốn biết | Mở file |
|---|---|
| Dự án là gì, ai làm gì, kể bằng một câu chuyện | [Hiểu KnowledgeGuard](HIEU-DU-AN.md) |
| Cách dùng, viết cho HR | [Hướng dẫn cho HR](HUONG-DAN-HR.md) |
| Cách tổ chức buổi thử | [Kế hoạch thử nghiệm](THU-NGHIEM.md) |
| Cài máy chủ, sao lưu, khôi phục | [Vận hành](VAN-HANH.md) |
| Nối chatbot của công ty | [Kết nối chatbot](KET-NOI-CHATBOT.md) |
| Yêu cầu và kịch bản demo | [PRD](../PRD.md) |
| Cài đặt, cấu hình, chạy tay | [README](../README.md) |
| Kết quả từng tiêu chí | [Bằng chứng nghiệm thu MVP](evidence/MVP.md) |
| Hợp đồng API | [API](delivery-plan/api.md) |
