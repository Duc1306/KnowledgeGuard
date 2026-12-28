# Hiểu KnowledgeGuard qua một câu chuyện

File này giải thích dự án làm gì, ai làm việc gì và chuyện gì xảy ra trong từng trường hợp. Bạn không cần biết code để đọc.

## 1. Dự án giải quyết việc gì

Công ty đổi quy định: nhân viên Hà Nội trước được làm từ xa 2 ngày mỗi tuần, nay còn 1 ngày. HR sửa văn bản chính sách, nhưng con số 2 ngày vẫn nằm trong sổ tay, trang hỏi đáp và ghi chú cho người mới. Nhân viên đọc phải bản cũ sẽ làm sai.

**KnowledgeGuard đi tìm những chỗ còn sót đó**, đặt câu cũ cạnh câu mới và giao cho đúng người xử lý. Công cụ chỉ tìm và gợi ý. Con người quyết định và tự tải bản sửa lên.

## 2. Các vai trò

| Vai | Họ là ai | Việc chính |
|---|---|---|
| **HR** | Phòng Nhân sự, nơi ban hành chính sách | Tải chính sách mới lên, xác nhận đó là nguồn chuẩn, quét kho, phân xử khi có tranh cãi |
| **Chủ tài liệu** | Người giữ một tài liệu, ví dụ sổ tay hoặc trang hỏi đáp | Đọc cảnh báo của tài liệu mình, quyết định và tải bản sửa lên |
| **Nhóm Dữ liệu & AI** | Người trông coi chatbot nội bộ | Quét kho, kiểm tra chatbot có trả lời theo quy định mới không |
| **Nhân viên** | Người đọc tài liệu | Chỉ xem |

**Nguồn chuẩn** là văn bản được HR hoặc chủ tài liệu xác nhận là đúng. Các tài liệu khác được so với nó.

### Ai được làm gì

| Việc | HR | Chủ tài liệu | Nhóm AI | Nhân viên |
|---|:-:|:-:|:-:|:-:|
| Xem cảnh báo và tổng quan | Có | Có | Có | Có |
| Tải tài liệu mới, quét kho, tải báo cáo | Có | Có | Có | Không |
| Tải phiên bản mới, kiểm tra lại cảnh báo | Có | Của đơn vị mình | Không | Không |
| Chạy bộ câu hỏi kiểm tra chatbot | Có | Có | Có | Không |
| Hỏi thử chatbot mẫu một câu, trong các tài liệu mình được xem | Có | Có | Có | Có |
| Xác nhận nguồn chuẩn | Có | Của đơn vị mình | Không | Không |
| Quyết định cảnh báo, tải bản nháp đã sửa | Có | Của đơn vị mình | Không | Không |
| Tạo tài khoản, đặt lại mật khẩu | Có | Không | Không | Không |

Mỗi tài liệu còn có danh sách vai được xem. Ai không có quyền thì không đọc được nội dung, dù thấy có cảnh báo.

## 3. Luồng hoạt động

```mermaid
flowchart TD
    A["1. HR tải chính sách mới và xác nhận nguồn chuẩn"] --> B["2. Hệ thống tìm điều khoản đã đổi"]
    B --> C["3. Hệ thống tìm các đoạn liên quan trong kho"]
    C --> D["4. Hệ thống so từng cặp và gắn nhãn"]
    D -->|Không mâu thuẫn| E["Giữ nguyên, ghi lý do"]
    D -->|Có vấn đề| F["5. Cảnh báo vào Hàng chờ của người phụ trách"]
    F --> G{"6. Người phụ trách quyết định"}
    G -->|Đồng ý sửa| H["7. Tải bản sửa lên, quét lại"]
    G -->|Đánh dấu ngoại lệ| I["Giữ nguyên, lưu căn cứ"]
    G -->|Yêu cầu xác minh| J["Hỏi lại, bổ sung thông tin"]
    J --> H
    H --> K["8. Hết sai thì cảnh báo tự đóng"]
    K --> L["9. Nhóm AI kiểm tra lại chatbot"]
```

Ở bước 4, hệ thống xét lần lượt: có cùng nhóm người không, có cùng địa điểm không, có cùng thời gian hiệu lực không, rồi mới so con số. Vì vậy hai con số khác nhau chưa chắc là mâu thuẫn.

| Nhãn | Hiểu đơn giản |
|---|---|
| **Lỗi thời** | Đoạn này còn chép quy định cũ |
| **Mâu thuẫn** | Hai đoạn nói về cùng một việc nhưng không thể cùng đúng |
| **Cần xác minh** | Thiếu thông tin, phải hỏi người |
| **Không mâu thuẫn** | Cả hai đều đúng, không cần làm gì |

## 4. Kịch bản: HR giảm số ngày làm từ xa

Chính sách mới **HR-02** có hiệu lực từ 01/01/2027, thay cho HR-01:

> Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa **1 ngày/tuần**.

HR quét kho với ngày kiểm tra là 04/01/2027.

### Tám trường hợp hệ thống gặp

| # | Tài liệu ghi gì | Kết luận | Vì sao | Ai xử lý |
|---|---|---|---|---|
| 1 | Sổ tay (HB-04): nhân viên Hà Nội được **2 ngày** | Lỗi thời | 2 ngày là mức của chính sách cũ | Chủ tài liệu Handbook |
| 2 | Hỏi đáp Hà Nội (FAQ-HN): nhân viên Hà Nội được **3 ngày** | Mâu thuẫn | Khác cả mức cũ lẫn mức mới | Hành chính Hà Nội |
| 3 | Ghi chú người mới (OB-REMOTE): "Mỗi tuần được làm tại nhà **2 ngày**" | Cần xác minh | Không ghi áp dụng cho ai, ở đâu | Nhóm Onboarding |
| 4 | Quy chế nhóm trực (QC-TRUC)\*: trong tuần trực được **4 ngày** | Mâu thuẫn | Hai văn bản cùng cấp nói khác nhau, máy không tự chọn bên đúng | Phòng Nhân sự và Phòng CNTT |
| 5 | Ghi chú nội bộ của HR (GC-HR)\*: **2 ngày**, chỉ HR được xem | Lỗi thời | Giống trường hợp 1, nhưng nội dung bị ẩn với vai khác | Phòng Nhân sự |
| 6 | Hỏi đáp Đà Nẵng (FAQ-DN): nhân viên Đà Nẵng được **2 ngày** | Không mâu thuẫn | Khác địa điểm | Không ai |
| 7 | Chính sách cũ HR-01: **2 ngày**, hết hiệu lực 31/12/2026 | Không mâu thuẫn | Đúng vào thời của nó, nay là bản lưu trữ | Không ai |
| 8 | Sổ tay, mục khác: được chọn **thứ Sáu** để làm tại nhà | Không mâu thuẫn | Một câu nói số ngày, một câu nói chọn ngày nào | Không ai |

\* Hai tài liệu này được thêm vào để minh họa. Kho dùng thử không có sẵn.

### Mỗi người làm gì

**Thứ Hai 04/01, HR bắt đầu.** HR tải HR-02 lên, xác nhận là nguồn chuẩn rồi quét. Năm cảnh báo vào Hàng chờ, hạn xử lý là 11/01, tức 5 ngày làm việc.

**Trường hợp 1, sửa theo đề xuất.** Chủ tài liệu Handbook mở cảnh báo, thấy câu "2 ngày" cạnh câu "1 ngày" và chọn **Đồng ý sửa**.
- Lúc này sổ tay vẫn chưa đổi, nên cảnh báo chưa đóng.
- Họ tải bản nháp đã đổi thành 1 ngày, đọc lại, rồi tải lên thành phiên bản v4.
- Quét lại không còn thấy sai, cảnh báo đóng.

**Trường hợp 2, cách làm tương tự.** Hành chính Hà Nội đồng ý sửa 3 ngày thành 1 ngày, tải bản sửa lên, cảnh báo đóng.

**Trường hợp 3, chưa đủ thông tin.** Hệ thống hỏi: mức 2 ngày này áp dụng cho nhóm nào, ở đâu? Nhóm Onboarding chọn **Yêu cầu xác minh** và đi hỏi HR.
- Giả sử câu trả lời là "chỉ cho chi nhánh Đà Nẵng". Họ viết rõ điều đó vào ghi chú, tải bản mới lên và quét lại. Cảnh báo đóng.
- Nếu đến 12/01 vẫn chưa xong, cảnh báo bị đánh dấu **quá hạn** và chuyển sang Phòng Nhân sự, nơi ban hành chính sách.

**Trường hợp 4, khác nhau nhưng hợp lệ.** Hệ thống không đề xuất câu sửa vì không biết bên nào đúng. HR trao đổi với Phòng CNTT và thống nhất nhóm trực được hưởng mức riêng. HR chọn **Đánh dấu ngoại lệ** và ghi căn cứ. Lần quét sau, hệ thống giữ quyết định này.

**Trường hợp 5, nội dung bị ẩn.** HR xử lý như trường hợp 1. Khi Nhân viên mở Hàng chờ, họ chỉ thấy có cảnh báo ở GC-HR và do Phòng Nhân sự phụ trách, không thấy câu chữ bên trong.

**Trường hợp 6, 7 và 8.** Không ai phải làm gì. Hệ thống vẫn ghi lý do để HR kiểm tra lại được.

**Nhóm AI kiểm tra chatbot.** Họ chạy cùng một bộ câu hỏi trước và sau khi sửa tài liệu. Trong lần đo ngày 24/12/2026, với câu "Tôi ở Hà Nội được remote mấy ngày?":
- Trước khi sửa: trả lời 1 ngày, kèm lưu ý rằng sổ tay, hỏi đáp Hà Nội và ghi chú người mới ghi khác.
- Sau khi sửa: trả lời 1 ngày, chỉ còn lưu ý về ghi chú người mới.

**Nhân viên** xem được danh sách cảnh báo, nhưng không quyết định, không tải tài liệu và không quét kho được. Hệ thống từ chối các việc này.

### Nếu quét sớm hơn thì sao

Giả sử HR quét với ngày kiểm tra 23/12/2026, khi HR-02 **chưa có hiệu lực**:

- **Sổ tay ghi 2 ngày** vẫn đúng ở thời điểm này. Hệ thống không báo lỗi, chỉ nhắc cần chuẩn bị cập nhật cho ngày 01/01/2027.
- **Hỏi đáp Hà Nội ghi 3 ngày** vẫn bị báo mâu thuẫn, vì chính sách cũ cũng chỉ cho 2 ngày.

Cùng một câu có thể đúng hôm nay và sai tuần sau. Vì vậy mỗi lần quét phải chọn ngày kiểm tra.

## 5. Vòng đời của một cảnh báo

```mermaid
flowchart LR
    P["Chờ duyệt"] --> A["Đã đồng ý sửa"]
    P --> V["Đã yêu cầu xác minh"]
    P --> X["Đã đánh dấu ngoại lệ"]
    V --> A
    A --> R["Đã xử lý"]
    V --> R
```

Cảnh báo chỉ thành **Đã xử lý** khi quét lại và không còn thấy sai. Bấm "Đồng ý sửa" thôi thì chưa đủ.

## 6. Những điều dễ hiểu nhầm

- **Không có cảnh báo không có nghĩa là mọi thứ đều đúng.** Hệ thống có thể bỏ sót và có thể báo nhầm.
- **Có hai bộ phán đoán.** Bộ luật chạy trên máy, miễn phí, nhưng chỉ hiểu câu tiếng Việt nêu rõ nhóm người và con số. LLM hiểu câu tự do tốt hơn, nhưng có tính phí và gửi nội dung ra ngoài. Kiểm tra chatbot luôn cần LLM.
- **Độ chính xác trên tài liệu thật chưa được chứng minh.** Trên 70 cặp giả lập giữ kín, bộ luật tìm ra 11/24 lỗi, còn LLM tìm ra 23/24. Cách đo và giới hạn nằm trong [kịch bản thuyết trình](KICH-BAN-THUYET-TRINH.md#4-các-chỉ-số-và-cách-kiểm-chứng).
- **Chủ tài liệu chỉ quyết định trong phần mình giữ.** Một cảnh báo so hai tài liệu, nên người giữ bên nào cũng quyết định được. HR quyết định được tất cả.
- **Khi trích dẫn không khớp tài liệu đang lưu**, nút đồng ý sửa bị khóa cho đến khi quét lại.

## 7. Tự làm theo kịch bản

1. Bấm đúp `KnowledgeGuard.cmd` và gõ `1`. Nếu được hỏi có dùng LLM không, nhấn Enter để chọn không. Như vậy không tốn tiền.
2. Ở đầu trang, chọn vai **Phòng Nhân sự**. Vào **Kho tài liệu** và bấm **Nạp lại kho giả lập**. Việc này xóa các thử nghiệm trước đó trong kho dùng thử.
3. Tải file `data/updates/dev/HR-02.md` lên, chọn là nguồn chuẩn, chọn ngày 04/01/2027 rồi quét. Bạn sẽ thấy ba cảnh báo, ứng với trường hợp 1, 2 và 3.
4. Đổi sang vai **Chủ tài liệu Handbook**, mở cảnh báo của HB-04, đồng ý sửa, tải bản nháp về rồi tải lên lại và quét lại.
5. Đổi sang vai **Nhân viên** để thấy vai này chỉ được xem.

Tám trường hợp ở mục 4 đã được chạy thử bằng bộ luật trên một kho tạm ngày 25/12/2026. Bảng quyền ở mục 2 đọc từ code, các quyền chính cũng đã chạy thử. Phần chatbot lấy từ [bằng chứng MVP](evidence/MVP.md).

Đọc tiếp: [hướng dẫn cho HR](HUONG-DAN-HR.md), [kế hoạch thử nghiệm](THU-NGHIEM.md) và [bàn giao](BAN-GIAO.md).
