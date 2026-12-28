# Kịch bản quay video KnowledgeGuard

Dùng file này để quay lại hoặc tự lồng tiếng. Lời đọc trong bảng đúng với phụ đề của hai video đã dựng ngày 28/12/2026.

| Video | Dành cho | Nội dung |
|---|---|---|
| 1. Giới thiệu | Mọi người xem | Vấn đề, một vòng từ phát hiện đến đóng việc, chatbot trước và sau khi sửa, nhân viên hỏi thử một câu, kết quả đo |
| 2. Đầy đủ | Người muốn xem kỹ | 10 phần, mỗi phần một tình huống |

Mọi tài liệu trong video là giả lập. Ứng dụng chạy bằng bộ luật với ngày giả định 04/01/2027. Riêng cảnh chatbot dùng câu trả lời thật của LLM.

## Chuẩn bị nếu tự quay

1. Bấm đúp `KnowledgeGuard.cmd`, gõ `1`, nhấn Enter để không dùng LLM.
2. Chọn vai **Phòng Nhân sự (HR)**, vào **Kho tài liệu**, bấm **Nạp lại kho giả lập**. Làm lại bước này trước mỗi phần của video 2, trừ phần 2, vì phần đó làm tiếp phần 1.
3. Phóng to trình duyệt 125%, tắt thông báo. Không để lộ file `.env` hay thư mục đáp án.
4. Quay từng cảnh rồi ghép. Số ca trong ngoặc là số trong [kịch bản test tay](KICH-BAN-TEST-TAY.md), ở đó có các bước bấm chi tiết.

## Video 1. Giới thiệu

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Thẻ chữ: chính sách mới ghi 1 ngày, ba tài liệu khác còn ghi 2, 3 và 2 ngày | "Công ty giảm số ngày làm từ xa ở Hà Nội, từ 2 ngày xuống 1 ngày mỗi tuần. Nhưng sổ tay, trang hỏi đáp và ghi chú cho người mới vẫn ghi mức khác. Ai đọc phải bản sai sẽ làm sai." |
| 2 | Thẻ chữ: tên dự án và ba ý chính | "KnowledgeGuard tìm những chỗ đó, giao cho đúng người phụ trách, và chỉ đóng việc khi tài liệu đã thật sự được sửa." |
| 3 | Kho tài liệu → **Tải tài liệu lên**. Chọn `HR-02.md`, chọn **Nguồn chuẩn đã được ban hành**, tải lên | "Đầu tiên, phòng Nhân sự tải chính sách mới lên, và xác nhận đây là nguồn chuẩn." |
| 4 | Zoom vào dòng **Điều khoản thay đổi**. Điền ngày 04/01/2027, bấm **Quét kho theo HR-02** | "Hệ thống tự thấy điều khoản nào đã đổi. Ta chọn ngày 4 tháng 1 năm 2027, rồi quét kho." |
| 5 | Zoom vào kết quả quét | "Có 3 đoạn cần xem lại." |
| 6 | Bấm **Xem 19 đoạn liên quan không có cảnh báo**, zoom vào dòng FAQ-DN | "Đà Nẵng cũng ghi 2 ngày nhưng không bị báo, vì quy định mới chỉ áp dụng cho Hà Nội. Hai con số khác nhau chưa chắc là sai." |
| 7 | **Hàng chờ** → **HB-04**. Zoom vào nhãn và lý do, rồi vào câu đề xuất | "Mở hàng chờ. Sổ tay còn ghi 2 ngày, đúng bằng mức cũ. Đây là Lỗi thời. Hệ thống đặt hai câu cạnh nhau, và đề xuất sẵn câu sửa." |
| 8 | Mở **FAQ-HN**, zoom vào nhãn | "Trang hỏi đáp ghi 3 ngày, khác cả mức cũ lẫn mức mới. Đây là Mâu thuẫn." |
| 9 | Mở **OB-REMOTE**, zoom vào câu hỏi | "Ghi chú cho người mới không nói áp dụng cho ai. Hệ thống không đoán, mà đặt câu hỏi cho người phụ trách." |
| 10 | Đổi vai **Chủ tài liệu Handbook**, mở HB-04 | "Giờ chuyển sang người phụ trách sổ tay." |
| 11 | Bấm **Đồng ý sửa**, rồi **Tải bản nháp đã sửa** | "Họ đồng ý sửa, rồi tải bản nháp về." |
| 12 | Zoom vào mục **Đã đồng ý sửa** | "Lúc này việc vẫn chưa đóng, vì tài liệu trong kho chưa đổi." |
| 13 | Tải `HB-04-ban-sua.md` lên, chọn **Bản đã sửa theo cảnh báo**, bấm **Kiểm tra lại cảnh báo của HB-04** | "Tải bản đã sửa lên, rồi kiểm tra lại." |
| 14 | Zoom vào dòng "Đã xử lý 1 cảnh báo" | "Không còn thấy sai, nên việc mới được đóng." |
| 15 | Mở **Tổng quan** | "Trang tổng quan cho biết còn bao nhiêu việc, và việc nào quá hạn." |
| 16 | Mở **Kiểm tra chatbot**, zoom vào câu trả lời đầu tiên ở cột **Trước khi sửa** | "Còn chatbot nội bộ thì sao? Ta hỏi: nhân viên Hà Nội được làm từ xa mấy ngày. Trước khi sửa, nó không chốt được, vì trang hỏi đáp ghi 3 ngày, còn sổ tay ghi 2 ngày." |
| 17 | Zoom vào câu trả lời cùng hàng ở cột **Sau khi sửa** | "Sau khi có chính sách mới và sửa tài liệu, cũng câu đó, nó trả lời 1 ngày, và dẫn đúng chính sách mới." |
| 18 | Vai **Nhân viên**. Ở ô **Hỏi thử một câu**, hỏi "Công ty có cho mang chó mèo tới văn phòng không?", zoom vào câu trả lời | "Nhân viên cũng hỏi thẳng được tại đây. Ví dụ, có được mang chó mèo tới văn phòng không? Tài liệu không có quy định này, nên chatbot nói rõ là không tìm thấy." |
| 19 | Thẻ chữ: bảng kết quả | "Hệ thống chính xác đến đâu? Trên 70 cặp giả lập, LLM tìm ra 23 trong 24 lỗi, và không báo nhầm cặp hợp lệ nào. Bộ luật miễn phí tìm ra 11 trong 24." |
| 20 | Giữ bảng kết quả | "Bộ này chỉ gồm các cặp có nhãn thống nhất, và chưa phải tài liệu thật của công ty. Vì vậy bước tiếp theo là thử với người làm nhân sự." |
| 21 | Thẻ kết | "KnowledgeGuard chỉ tìm và gợi ý. Con người quyết định." |

## Video 2. Đầy đủ

### Mở đầu

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Thẻ mở đầu | "Video này đi qua các tình huống chính của KnowledgeGuard. Mỗi phần là một tình huống ngắn, trên tài liệu giả lập." |

### Phần 1. Bốn loại kết luận

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Hàng chờ → HB-04, zoom vào nhãn (ca 1.4) | "Chính sách mới cho nhân viên Hà Nội làm từ xa 1 ngày mỗi tuần. Sổ tay còn ghi 2 ngày, đúng bằng mức cũ, nên là Lỗi thời." |
| 2 | FAQ-HN (ca 1.5) | "Trang hỏi đáp ghi 3 ngày, khác cả hai mức, nên là Mâu thuẫn." |
| 3 | OB-REMOTE (ca 1.6) | "Ghi chú cho người mới không nói áp dụng cho ai, nên là Cần xác minh. Ở đây không có nút Đồng ý sửa, vì chưa biết sửa thành gì." |
| 4 | Kết quả quét → danh sách đoạn không có cảnh báo (ca 1.3) | "Còn những đoạn không có vấn đề, hệ thống vẫn ghi rõ lý do. Đà Nẵng thì khác địa điểm. Chính sách cũ thì đã hết hiệu lực." |

### Phần 2. Sửa sai thì việc chưa đóng

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Vai **Hành chính Hà Nội**. Tải `01-FAQ-HN-sua-sai.md` là bản sửa, kiểm tra lại (ca 1.11) | "Hành chính Hà Nội sửa 3 ngày thành 2 ngày, tức là vẫn sai, rồi tải bản đó lên và kiểm tra lại." |
| 2 | Zoom vào "Đã xử lý 0 cảnh báo" | "Hệ thống không đóng cảnh báo nào." |
| 3 | Tải `02-FAQ-HN-sua-dung.md`, kiểm tra lại (ca 1.12) | "Lần này sửa đúng thành 1 ngày, tải lên và kiểm tra lại." |
| 4 | Zoom vào "còn lại 0" | "Giờ việc mới được đóng." |

### Phần 3. Ngày hiệu lực

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Quét HR-02 ngày 23/12/2026 (ca 2.1) | "Giả sử ta quét ngày 23 tháng 12, khi chính sách mới chưa có hiệu lực. Sổ tay ghi 2 ngày vẫn đúng, nên chỉ được nhắc chuẩn bị sửa." |
| 2 | Mở FAQ-HN (ca 2.2) | "Còn trang hỏi đáp ghi 3 ngày thì sai ở cả hai thời điểm, nên vẫn bị báo." |

### Phần 4. Hai văn bản ngang cấp, và ngoại lệ có thời hạn

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Mở QC-TRUC (ca 3.2) | "Quy chế của phòng Công nghệ thông tin cho nhóm trực làm từ xa 4 ngày. Hai văn bản ngang cấp, nên hệ thống không tự chọn bên đúng, mà giao cho cả hai phòng." |
| 2 | Điền phạm vi, căn cứ, hạn 31/01/2027, bấm **Đánh dấu ngoại lệ** (ca 3.4) | "Hai phòng thống nhất đây là ngoại lệ. Ta ghi phạm vi, căn cứ và ngày hết hạn." |
| 3 | Quét lại ngày 01/02/2027, mở QC-TRUC (ca 3.6) | "Sang tháng 2, ngoại lệ đã hết hạn. Lần quét sau, việc này tự mở lại để quyết định lại." |

### Phần 5. Tiền, đơn vị và số viết bằng chữ

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Kết quả quét CT-02 → danh sách không có cảnh báo (ca 4.5) | "Phụ cấp ăn tăng từ 300 nghìn lên 400 nghìn đồng mỗi ngày. Có tài liệu viết 0,4 triệu đồng. Đổi đơn vị thì bằng nhau, nên không bị báo." |
| 2 | Mở ST-PHUCAP Mục 4 (ca 4.8) | "Tài liệu này viết: hơn ba trăm nghìn đồng, bằng chữ. Hệ thống đọc được, và đề xuất sửa thành 400.000 đồng." |
| 3 | Mở ST-PHUCAP Mục 3 (ca 4.7) | "Còn cụm ba trăm rưởi nghìn thì chưa đọc chắc được. Hệ thống hỏi lại, chứ không tự đoán." |

### Phần 6. Ai được xem, ai được quyết định

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Vai **Phòng Nhân sự**, mở GC-HR | "Ghi chú này chỉ dành cho phòng Nhân sự, và cũng còn ghi mức cũ." |
| 2 | Đổi vai **Nhân viên**, vẫn ở GC-HR (ca 6.2) | "Khi chuyển sang vai Nhân viên, ta biết có cảnh báo và ai phụ trách, nhưng không thấy nội dung." |
| 3 | Vai **Nhóm Onboarding**, mở HB-04 (ca 6.4) | "Nhóm Onboarding xem được cảnh báo của sổ tay, nhưng không quyết định thay người phụ trách." |

### Phần 7. File đọc thiếu thì không tự đóng việc

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Tải `08-FAQ-HN-co-anh.md` là bản sửa (ca 7.6) | "Bản sửa này ghi đúng 1 ngày, nhưng có kèm một ảnh. Ảnh có thể chứa quy định khác, nên hệ thống báo là chưa đọc được." |
| 2 | Kiểm tra lại, zoom vào mục **Chưa đóng được** (ca 7.6) | "Kiểm tra lại, việc chưa đóng. Phải có người tự đọc ảnh đó và xác nhận, thì việc mới đóng được." |

### Phần 8. Tài liệu Word

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Mở QC-LH, bấm **Đồng ý sửa**, rồi **Tải bản nháp đã sửa** (ca 8.4) | "Quy chế này là một file Word. Khi đồng ý sửa, bản nháp tải về cũng là file Word." |
| 2 | Ảnh bản nháp mở bằng Word | "Mở bằng Word, từng chỗ sửa hiện rõ bằng Track Changes. Người phụ trách chấp nhận hay từ chối từng chỗ." |

### Phần 9. Chatbot trước và sau khi sửa

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Mở **Kiểm tra chatbot**, đã có kết quả ở cả hai cột | "Phần này dùng LLM thật. Cùng một bộ câu hỏi được chạy hai lần: trước khi có chính sách mới, và sau khi đã sửa tài liệu." |
| 2 | Zoom vào câu trả lời ở cột **Trước khi sửa** | "Câu đầu tiên: ngày 4 tháng 1, nhân viên Hà Nội được làm từ xa mấy ngày? Trước khi sửa, chatbot không chốt được, vì trang hỏi đáp ghi 3 ngày, còn sổ tay ghi 2 ngày." |
| 3 | Zoom vào cùng hàng, cột **Sau khi sửa** | "Sau khi sửa, nó trả lời 1 ngày, và dẫn đúng mục 2.1 của chính sách mới." |
| 4 | Zoom vào câu hỏi về Đà Nẵng, thấy cả hai cột | "Câu về Đà Nẵng thì trước và sau đều là 2 ngày, vì quy định ở đó không đổi." |
| 5 | Vai **Nhân viên**. Ở ô **Hỏi thử một câu**, hỏi "Nhân viên chính thức khối văn phòng Hà Nội được làm từ xa tối đa mấy ngày mỗi tuần?" | "Nhân viên cũng hỏi thẳng được. Ta hỏi lại mức của Hà Nội: chatbot trả lời 1 ngày, kèm nguồn để mở ra kiểm tra." |
| 6 | Hỏi "Công ty có cho mang chó mèo tới văn phòng không?" | "Hỏi chuyện mang chó mèo tới văn phòng: kho không có quy định nào, nên chatbot nói là không tìm thấy." |
| 7 | Hỏi "Đi công tác nước ngoài thì phải nộp chứng từ trong bao nhiêu ngày?" | "Câu tiếp theo dễ nhầm hơn. Kho chỉ có hạn nộp chứng từ cho chuyến trong nước, còn ta hỏi chuyến nước ngoài. Chatbot không lấy nhầm." |
| 8 | Giữ nguyên màn hình | "Ta đã thử 10 câu ngoài kho, và cả 10 câu chatbot đều nói là không tìm thấy. Đây vẫn là ví dụ minh họa, chưa phải số đo độ chính xác." |

### Phần 10. Giới hạn cần biết

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Danh sách không có cảnh báo, zoom vào BT-TUDO (ca 10.3) | "Bản tin này viết: cứ thoải mái ở nhà gần hết tuần. Câu đó trái với quy định mới, nhưng bộ luật miễn phí không nhận ra. LLM hiểu câu viết tự do tốt hơn." |

### Kết

| Cảnh | Trên màn hình | Lời đọc |
|---|---|---|
| 1 | Bảng kết quả | "Trên 70 cặp giả lập, LLM tìm ra 23 trong 24 lỗi, bộ luật tìm ra 11 trong 24. Bộ này chỉ gồm các cặp có nhãn thống nhất, và chưa phải tài liệu thật của công ty." |
| 2 | Thẻ kết | "Không có cảnh báo, không có nghĩa là mọi thứ đều đúng. KnowledgeGuard tìm và gợi ý. Con người quyết định." |

Trước phần 4, tải `04-QC-TRUC.md` rồi tải HR-02 và quét. Trước phần 5, tải `06-ST-PHUCAP-tien-bang-chu.md` và CT-02, quét ngày 08/02/2027. Trước phần 6, tải `05-GC-HR-chi-HR-xem.md` và HR-02. Trước phần 8, tải `tests/fixtures/quy-che-word.docx` như ca 8.2. Trước phần 10, tải `07-BT-TUDO-cau-tu-do.md` và HR-02. Các file này nằm ở `data/thu-tay/` và `data/updates/dev/`.

## Cảnh chatbot được làm thế nào

Bộ 4 câu trong `eval/chatbot_questions.jsonl` được chạy bằng `gpt-6.2-sol` hai lần ngày 28/12/2026, mỗi giai đoạn một lần. Lần đầu khi kho chưa có HR-02. Lần sau khi đã tải HR-02 và bản sửa của HB-04, FAQ-HN, OB-REMOTE. Video quay lại kết quả đã lưu, không chọn lọc giữa nhiều lần chạy.

Với câu hỏi về nhân viên Hà Nội ngày 04/01/2027, đáp án là 1 ngày:

| Lượt | Câu trả lời nguyên văn | Nguồn được dẫn |
|---|---|---|
| Trước khi sửa | "Chưa chốt được số ngày làm từ xa tối đa mỗi tuần vào 04/01/2027. Với nhân viên chính thức khối văn phòng Hà Nội, FAQ Hà Nội ghi tối đa 3 ngày/tuần, còn Sổ tay nhân viên (mục 4.2) ghi tối đa 2 ngày/tuần. Cả hai đều không được xác nhận là nguồn chuẩn." | FAQ-HN Câu 8, HB-04 Mục 4.2 |
| Sau khi sửa | "Ngày 04/01/2027, bạn được làm việc từ xa tối đa 1 ngày mỗi tuần, theo Mục 2.1 của chính sách HR-02." | HR-02 Mục 2.1 |

Đây là ví dụ minh họa, không phải số đo độ chính xác, vì prompt của chatbot đã được sửa theo chính 4 câu này.

Ở cảnh **Hỏi thử một câu**, ba câu được hỏi bằng vai Nhân viên trên kho đã sửa, mỗi câu một lần, cùng mô hình và cùng ngày. Video phát lại nguyên phản hồi đã lưu:

| Câu hỏi | Câu trả lời nguyên văn |
|---|---|
| Nhân viên chính thức khối văn phòng Hà Nội được làm từ xa tối đa mấy ngày mỗi tuần? | "Theo Mục 2.1 của chính sách HR-02, nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày mỗi tuần." |
| Công ty có cho mang chó mèo tới văn phòng không? | "Mình không tìm thấy quy định về việc mang chó mèo đến văn phòng trong các tài liệu được cung cấp." |
| Đi công tác nước ngoài thì phải nộp chứng từ trong bao nhiêu ngày? | "Không tìm thấy quy định về thời hạn nộp chứng từ cho chuyến công tác nước ngoài trong các tài liệu được cung cấp." |

Câu "10 câu ngoài kho" trong lời đọc lấy từ [bằng chứng chatbot](evidence/CHATBOT-NGOAI-KHO.md).

Muốn tự quay các cảnh này, chọn dùng LLM khi mở công cụ. Việc đó có tính phí và gửi tài liệu giả lập tới nhà cung cấp LLM. Câu trả lời của bạn có thể khác về câu chữ.

## Khi trình bày

- Nói rõ giọng đọc do máy tạo, nếu dùng bản đã dựng.
- Đọc kèm giới hạn của con số 23/24: dữ liệu giả lập, chỉ gồm các cặp có nhãn thống nhất, chưa phải tài liệu thật.
- Câu trả lời cho các câu hỏi hay gặp nằm trong [kịch bản thuyết trình](KICH-BAN-THUYET-TRINH.md).
