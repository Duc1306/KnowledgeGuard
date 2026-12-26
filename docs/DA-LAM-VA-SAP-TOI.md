# Đã làm đêm qua và việc sắp tới

Viết sáng thứ Bảy 26/12/2026. Hạn buổi thử là thứ Tư 30/12/2026.

**Tóm tắt.** Đêm qua đã làm gần hết lộ trình nâng cấp. Code chạy được trên máy của bạn và đã qua kiểm tra, và đã đẩy lên `main` ngày 26/12. Việc quan trọng nhất còn lại là cho người thật dùng thử.

## Phần 1. Đã làm đêm qua

### Dùng được ngay

| Việc | Bạn thấy gì khi dùng |
|---|---|
| Quyền chặt hơn | Chỉ người phụ trách hoặc HR đổi được tài liệu. Khi dùng thật, tài liệu chưa rõ ai được xem phải chờ phân loại |
| Chặn gửi nội dung ra ngoài | Mặc định không gửi gì cho LLM. Khi bật, tài liệu không mở cho mọi vai vẫn được giữ lại, trừ khi có người cho phép. HR có nút dừng ngay |
| Báo phần chưa đọc được | File có ảnh, hộp chữ hoặc chữ ở đầu trang thì hệ thống nói rõ. Cảnh báo không tự đóng cho tới khi có người đọc phần đó |
| Mỗi vấn đề một việc | Quét nhiều ngày không sinh việc trùng, hạn xử lý giữ nguyên |
| Ngoại lệ có thời hạn | Đặt ngày hết hạn, đến ngày thì việc tự mở lại |
| Không duyệt nhầm bản cũ | Tài liệu đổi trong lúc bạn đang xem thì hệ thống yêu cầu xem lại |
| Quét chạy nền | Tắt máy giữa chừng, mở lại vẫn chạy tiếp. LLM tối đa 5 USD mỗi ngày |
| Giao việc | Chuyển việc cho người khác kèm lý do, khai báo ngày nghỉ, xem thông báo trong ứng dụng |
| Đọc file tốt hơn | Đọc được phông cũ TCVN3 và VNI, bảng có khung trong PDF. Câu bị gạch ngang không còn bị coi là đang có hiệu lực |
| Quét kho lớn nhanh hơn | Kho 10.000 đoạn: từ khoảng 7,5 xuống 2,5 giây, đo trước khi gộp các phần khác |
| Sao lưu và khôi phục | Có lệnh khôi phục sang file mới và đối chiếu hai kho |
| Chấm điểm trung thực | Cặp chưa được xét không còn bị tính là đúng |

### Làm thêm trong ngày 26/12

| Việc | Bạn thấy gì khi dùng |
|---|---|
| Đọc mức tiền viết bằng chữ | Đổi "500.000" thành "năm trăm nghìn" mà mức vẫn sai thì việc vẫn mở. Chỗ chưa đọc chắc thì hệ thống hỏi lại |
| Nói rõ đã kiểm tra những gì | Kết quả quét ghi đã đối chiếu bao nhiêu cặp, còn thiếu bao nhiêu. Kho chưa có gì để so thì không còn báo là không có điểm trái |
| Báo lại khi việc mất người nhận | Mỗi lần người giữ việc bị khóa, đổi đơn vị hoặc mất quyền, HR nhận một thông báo mới |
| Đóng việc chatbot chặt hơn | Việc chỉ đóng khi mọi câu từng lỗi được hỏi lại và xác nhận. Màn hình ghi còn thiếu câu nào và vì sao |
| Không trộn kết quả của hai mô hình | Đổi mô hình giữa chừng thì tác vụ dừng, có nút **Tạo lượt mới** |

**Giao diện** cũng được chỉnh trong ngày 26/12, giữ nguyên màu và phông chữ:

- Nút quyết định luôn nằm trong tầm mắt. Quyết định xong có nút mở việc tiếp theo.
- Tên tài liệu đứng trước mã. Nút **Tải tài liệu lên** có ở đầu trang.
- Kết quả quét nêu kết luận trước, rồi việc cần làm. Trang chatbot ghi trạng thái từng câu, phần kỹ thuật được gấp lại.
- Kho tài liệu có ô tìm, gõ không dấu cũng được.

### Đã làm nhưng đang tắt

Những phần này mới được thử với dịch vụ giả. Cần thử thật trước khi tin dùng.

| Việc | Cần gì để bật |
|---|---|
| Tự nhận tài liệu từ một thư mục, gồm thư mục Google Drive hoặc OneDrive đồng bộ về máy | Đường dẫn thư mục và chế độ đăng nhập |
| Email thông báo | Cài trên máy chủ, máy chủ thư của công ty, tên miền được phép nhận |
| Kiểm tra chatbot của công ty còn đọc bản cũ hay không | Đội chatbot làm bộ nối theo [hướng dẫn](KET-NOI-CHATBOT.md) |
| Chia phòng ban | Danh sách phòng ban và chế độ đăng nhập |
| Ghi bản nháp ra thư mục chung, có hoàn tác | Đường dẫn thư mục và chế độ đăng nhập |
| Đọc trang ảnh bằng OCR | Cài Tesseract kèm gói tiếng Việt. Máy bạn chưa có |
| Theo dõi từng bước bằng Langfuse | Tạo project và khóa Langfuse |

### Đã kiểm tra thế nào

- 1.711 test Python và 79 test giao diện đều đạt.
- Luồng demo trên trình duyệt đạt.
- Mở bằng trình khởi động với bản chép kho demo cũ của bạn: chạy được, quét HR-02 ra đúng ba cảnh báo.
- Một AI không viết phần nào đã soát lỗi, tìm ra 6 lỗi thật. Cả 6 đã sửa. Phần giao việc và thông báo chưa được soát theo cách này, vì gộp sau.

### Đêm qua không chứng minh được gì

- **Độ chính xác không tăng.** Bộ luật vẫn tìm ra 2/4 lỗi trên 10 cặp giữ kín, còn LLM 4/4. Bộ này quá nhỏ để kết luận.
- **Chưa có người dùng thật nào thử.**
- **Chatbot chưa có điểm mới.** Sáng 26/12 đã chạy lại bằng LLM, hết 0,10 USD. Bảy câu AI được đọc đều khớp đáp án, bảy câu còn lại bạn chấm đúng cả. Muốn có điểm mới cần câu hỏi mới.

## Phần 2. Việc sắp tới

### Trước 30/12

| Khi nào | Việc | Ai làm |
|---|---|---|
| Hôm nay | Bấm đúp `KnowledgeGuard.cmd`, gõ `1`, bấm **Nạp lại kho giả lập**, đi thử một vòng. Ghi lại chỗ khó hiểu | Bạn |
| 26 đến 27/12 | Hẹn 3 đến 5 người làm HR, mỗi người khoảng 60 phút | Bạn |
| 28 đến 29/12 | Cho họ thử theo [kế hoạch thử nghiệm](THU-NGHIEM.md) | Bạn |
| Ngay sau mỗi buổi | Sửa chỗ người thử bị vướng | AI |
| Trước 30/12 | Quay video demo 3 phút theo mục 9 của [PRD](../PRD.md) | Bạn |

Người thử phải ngồi trên chính máy đang chạy công cụ, vì bản demo từ chối máy khác. Nạp lại kho giả lập trước mỗi người.

### Sau buổi thử

| Việc | Ai làm | Vì sao cần |
|---|---|---|
| Soạn bộ cặp giữ kín mới, lộ trình đề xuất 100 đến 150 cặp | Hai người am hiểu nghiệp vụ, không viết code | Không có bộ này thì không nói được hệ thống chính xác đến đâu |
| Soạn câu hỏi chatbot mới | Người không viết code | Bộ cũ đã được dùng để sửa chatbot |
| Thử đọc file HR thật đã được phép dùng | Bạn đưa file, AI chạy trên máy | Mới thử trên file tự sinh |
| Thử thật từng phần đang tắt mà bạn định dùng | Bạn cấp tài khoản, AI làm | Mới thử với bản giả |
| Soát lỗi độc lập phần giao việc và thông báo | AI khác | Phần này gộp sau lượt soát |

### Chưa làm, vì cần bạn chọn hoặc cấp tài khoản

- Nối thẳng SharePoint hoặc Google Drive, không qua thư mục đồng bộ.
- Đăng nhập bằng tài khoản công ty.
- Chuyển sang cơ sở dữ liệu PostgreSQL. Chỉ cần khi có nhiều người dùng cùng lúc.

### Đã cân nhắc và không làm

- **Bộ xếp hạng lại kết quả tìm.** Trên dữ liệu thử, tìm theo từ khóa đã đưa đủ 14/14 đoạn đúng lên trang đầu, nên chưa có gì để cải thiện.

## Phần 3. Bạn đã quyết định, ngày 26/12

- Đẩy toàn bộ thay đổi lên `main`, trừ `KnowledgeGuard-Ban-giao-Claude.md` vì file này có đáp án câu hỏi chatbot.
- Đo lại chatbot bằng LLM, tối đa 0,40 USD. Đã làm.
- Kho GitHub để công khai, vì đây là dự án cá nhân.
- Được gửi tài liệu thử nghiệm tới OpenAI. Tài liệu thật vẫn cần hỏi pháp chế.
- Nơi giữ tài liệu: trước mắt thử bằng tài khoản cá nhân.

**Còn chờ bạn trả lời**

1. Thử tự nhận tài liệu: bạn đã chọn một thư mục Google Drive. Cần đăng nhập Google Drive trên máy và đưa tài liệu giả lập vào đó.
2. Trong bảy phần đang tắt, bạn muốn dùng phần nào trước?

Chi tiết kỹ thuật và quy tắc cho phiên AI sau nằm trong [bản bàn giao](BAN-GIAO.md).
