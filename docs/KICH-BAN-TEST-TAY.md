# Kịch bản test tay KnowledgeGuard

Làm theo file này để tự tay đi qua mọi tình huống của bài toán và hiểu vì sao hệ thống kết luận như vậy. Có 11 bộ. Mỗi bộ bắt đầu từ kho sạch nên làm riêng từng bộ được, nhưng trong một bộ phải làm đúng thứ tự.

Nếu chỉ có ít thời gian, làm **bộ 1, 2 và 3**. Ba bộ này đủ để thấy trọn luồng chính.

## 1. Bài toán chạy như thế nào

Công ty đổi chính sách, nhưng quy định cũ vẫn nằm trong sổ tay, câu hỏi thường gặp và ghi chú. Hệ thống tìm các chỗ đó, giao cho đúng người, và chỉ đóng việc khi tài liệu đã thật sự được sửa.

```mermaid
flowchart LR
    A["Tải chính sách mới"] --> B["Chọn ngày, quét kho"]
    B --> C["Gắn nhãn từng cặp đoạn"]
    C --> D["Người phụ trách quyết định"]
    D --> E["Tải bản sửa lên"]
    E --> F["Kiểm tra lại"]
    F -->|Vẫn sai| D
    F -->|Hết sai| G["Đã xử lý"]
```

Với mỗi cặp đoạn, bộ luật hỏi lần lượt các câu dưới đây. Đây là bản rút gọn, đủ để đoán trước kết quả của các ca trong file này.

| Thứ tự | Câu hỏi | Nếu đúng thì |
|---|---|---|
| 1 | Một bên không có hiệu lực vào ngày đang xét? | Không mâu thuẫn |
| 2 | Hai đoạn nói hai việc khác nhau? | Không mâu thuẫn |
| 3 | Khác nhóm người, khác địa điểm, hoặc là ngoại lệ hợp lệ? | Không mâu thuẫn |
| 4 | Đoạn không ghi áp dụng cho ai, hoặc mức tiền chưa đọc chắc? | **Cần xác minh** |
| 5 | Cùng một mức sau khi đổi đơn vị? | Không mâu thuẫn |
| 6 | Mức đó đúng bằng mức của chính sách cũ? | **Lỗi thời** |
| 7 | Còn lại, tức là khác cả mức cũ lẫn mức mới | **Mâu thuẫn** |

## 2. Chuẩn bị

1. Bấm đúp `KnowledgeGuard.cmd`, gõ `1`. Nếu được hỏi có dùng LLM không, nhấn Enter để chọn không. Kết quả trong file này chỉ đúng khi dùng bộ luật.

	Cửa sổ đen chỉ để bật ứng dụng. Trình duyệt sẽ tự mở `http://127.0.0.1:3100`, và **mọi ca test đều làm trên trang web đó**. Giữ cửa sổ đen mở trong lúc test.
2. Bản dùng thử luôn coi hôm nay là **04/01/2027**.
3. Các thao tác lặp lại nhiều lần được viết tắt như sau:

| Viết tắt | Cách làm |
|---|---|
| **Nạp lại kho** | Chọn vai **Phòng Nhân sự (HR)**, mở **Kho tài liệu**, kéo xuống cuối, bấm **Nạp lại kho giả lập** rồi xác nhận. Việc này xóa mọi thứ bạn đã thử trong kho dùng thử |
| **Đổi vai** | Chọn ở ô **Xem thử với vai**, góc trên bên phải |
| **Tải … là nguồn chuẩn** | Bấm **Tải tài liệu lên**, chọn file, chọn **Nguồn chuẩn đã được ban hành**, bấm **Tải tài liệu lên** |
| **Tải … là tài liệu đang dùng** | Như trên, nhưng chọn **Tài liệu đang dùng** |
| **Tải … là bản sửa** | Như trên, nhưng chọn **Bản đã sửa theo cảnh báo** |
| **Quét ngày …** | Điền ô **Đối chiếu vào ngày**, bấm **Quét kho theo …** |
| **Quét lại theo HR-02** | Mở **Kho tài liệu**, bấm tên của HR-02, rồi bấm **Quét kho theo HR-02** ở cột bên |

File chính sách mới nằm ở `data/updates/dev/`. File dành riêng cho kịch bản này nằm ở `data/thu-tay/`. Mọi nội dung đều là giả lập.

Ghi **Đ** (đạt) hoặc **K** (không đạt) vào cột cuối. Nếu không đạt, chụp màn hình và ghi số ca.

## 3. Các bộ test

### Bộ 1. Luồng chính, từ phát hiện đến đóng việc

**Hiểu được:** bốn loại kết luận, và vì sao bấm "Đồng ý sửa" chưa phải là xong.

Chính sách mới HR-02 giảm số ngày làm từ xa ở Hà Nội từ 2 xuống 1 ngày mỗi tuần.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 1.1 | Nạp lại kho | "Đã nạp lại kho giả lập." | |
| 1.2 | Tải `data/updates/dev/HR-02.md` là nguồn chuẩn. Quét ngày 04/01/2027 | "Điều khoản thay đổi: Mục 1, Mục 2.1", rồi "có 3 đoạn cần xem lại" | |
| 1.3 | Bấm **Xem 19 đoạn liên quan không có cảnh báo** | FAQ-DN: khác địa điểm, Đà Nẵng. HR-01: đã hết hiệu lực. HB-04 Mục 4.3: nói về việc khác | |
| 1.4 | Mở **Hàng chờ**, bấm HB-04 | **Lỗi thời**. Đoạn ghi 2 ngày, đúng bằng mức cũ của HR-01. Có bản sửa đề xuất 1 ngày. Hạn xử lý 11/01/2027 | |
| 1.5 | Bấm FAQ-HN | **Mâu thuẫn**. Đoạn ghi 3 ngày, khác cả mức cũ lẫn mức mới. Giao cho Hành chính Hà Nội | |
| 1.6 | Bấm OB-REMOTE | **Cần xác minh**. Có câu hỏi cho Nhóm Onboarding. Không có nút **Đồng ý sửa** | |
| 1.7 | Mở HB-04, sửa ô **Ngày đối chiếu** thành 23/12/2026, nhấn Enter | Đổi thành **Không mâu thuẫn**, vì ngày đó mức 2 ngày vẫn đúng. Bấm **Về ngày 04/01/2027 để quyết định** | |
| 1.8 | Đổi vai **Chủ tài liệu Handbook**. Ở HB-04, bấm **Đồng ý sửa** | "Đã lưu: Đồng ý sửa." Xuất hiện nút **Tải bản nháp đã sửa** | |
| 1.9 | Chưa tải gì lên. Mở HB-04 trong kho, bấm **Kiểm tra lại cảnh báo của HB-04**, rồi bấm nút cùng tên | "Đã xử lý 0 cảnh báo của HB-04, còn lại 1." Tài liệu chưa đổi nên việc chưa đóng | |
| 1.10 | Quay lại HB-04 trong hàng chờ, chọn trạng thái **Tất cả**. Bấm **Tải bản nháp đã sửa**. Tải file `HB-04-ban-sua.md` vừa nhận là bản sửa, rồi kiểm tra lại ngày 04/01/2027 | "Đã xử lý 1 cảnh báo của HB-04, còn lại 0." | |
| 1.11 | Đổi vai **Hành chính Hà Nội**. Tải `data/thu-tay/01-FAQ-HN-sua-sai.md` là bản sửa, kiểm tra lại. File này sửa 3 ngày thành 2 ngày, tức là vẫn sai | "Đã xử lý 0 cảnh báo của FAQ-HN, còn lại 2." Trong hàng chờ vẫn chỉ có một dòng FAQ-HN, nhãn đổi thành **Lỗi thời** | |
| 1.12 | Tải `data/thu-tay/02-FAQ-HN-sua-dung.md` là bản sửa, kiểm tra lại | "Đã xử lý 2 cảnh báo của FAQ-HN, còn lại 0." | |
| 1.13 | Đổi vai **Nhóm Onboarding**. Ở OB-REMOTE, bấm **Yêu cầu xác minh**. Sau đó tải `data/thu-tay/03-OB-REMOTE-bo-sung.md` là bản sửa, kiểm tra lại. File này ghi rõ mức 2 ngày là của Đà Nẵng | "Đã xử lý 1 cảnh báo của OB-REMOTE, còn lại 0." | |
| 1.14 | Mở **Tổng quan** | "Không còn cảnh báo nào chưa xử lý xong." và "Đã xử lý: 3" | |

Ở ca 1.11, số 2 gồm cảnh báo trên bản cũ và cảnh báo trên bản vừa tải lên. Hàng chờ gộp chúng thành một việc.

### Bộ 2. Ngày hiệu lực và việc quá hạn

**Hiểu được:** cùng một câu có thể đúng hôm nay và sai tuần sau.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 2.1 | Nạp lại kho. Tải HR-02 là nguồn chuẩn. Quét ngày **23/12/2026** | "có 2 đoạn cần xem lại". HB-04 nằm riêng ở mục **Cần chuẩn bị sửa** | |
| 2.2 | Mở hàng chờ, bấm FAQ-HN | Vẫn **Mâu thuẫn**, vì chính sách cũ cũng chỉ cho 2 ngày. Chưa có câu sửa, vì chưa ai xác nhận HR-01 là nguồn chuẩn. Việc nằm trong nhóm **Đã quá hạn 30/12/2026** | |
| 2.3 | Chọn trạng thái **Sắp có hiệu lực**, bấm HB-04 | "Cần chuẩn bị sửa trước ngày 01/01/2027." Có lời nhắc rằng ngày đó đã tới mà chưa ai quét lại | |
| 2.4 | Mở **Tổng quan** | "2 cảnh báo đã quá hạn" và "Sắp có hiệu lực: 1" | |
| 2.5 | Quét lại theo HR-02, ngày 04/01/2027. Mở **Tổng quan** | 3 đoạn cần xem lại. Hai việc của giai đoạn cũ tự khép, không còn việc quá hạn | |
| 2.6 | Quét lại theo HR-02, ngày 05/01/2027. Mở hàng chờ | Vẫn 3 việc, không nhân đôi. Mỗi việc ghi "gần nhất cho ngày 05/01/2027" | |

### Bộ 3. Hai văn bản ngang cấp và ngoại lệ có thời hạn

**Hiểu được:** hệ thống không tự chọn bên đúng, và ngoại lệ không kéo dài mãi.

Quy chế của Phòng CNTT cho nhóm trực làm từ xa 4 ngày, trái với HR-02.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 3.1 | Nạp lại kho. Tải `data/thu-tay/04-QC-TRUC.md` là tài liệu đang dùng. Tải HR-02 là nguồn chuẩn, quét ngày 04/01/2027 | "có 4 đoạn cần xem lại" | |
| 3.2 | Mở QC-TRUC trong hàng chờ | **Mâu thuẫn**, "Hai văn bản cùng cấp, chủ chính sách cần phân xử". Không có câu sửa và không có nút **Đồng ý sửa**. Giao cho cả hai phòng | |
| 3.3 | Mở **Phạm vi, căn cứ và hạn của ngoại lệ**. Điền phạm vi, căn cứ, hạn **03/01/2027**. Bấm **Đánh dấu ngoại lệ** | Bị từ chối: "Ngày hết hạn của ngoại lệ đã qua." | |
| 3.4 | Đổi hạn thành **31/01/2027**, bấm lại | "Đã lưu: Đánh dấu ngoại lệ." Phạm vi, căn cứ và hạn hiện trong lịch sử | |
| 3.5 | Quét lại theo HR-02, ngày 05/01/2027 | Còn 3 đoạn cần xem lại, "Không tính 1 ngoại lệ đã duyệt". **Tổng quan** có mục **Ngoại lệ sắp hết hạn** | |
| 3.6 | Quét lại theo HR-02, ngày **01/02/2027**. Mở QC-TRUC | Lại có 4 đoạn. "Ngoại lệ trước đó không còn giá trị vì đã hết hạn, nên cần quyết định lại." | |

### Bộ 4. Tiền, đơn vị và số viết bằng chữ

**Hiểu được:** hệ thống so giá trị, không so mặt chữ.

CT-02 tăng phụ cấp ăn từ 300.000 lên 400.000 đồng mỗi ngày và rút hạn nộp chứng từ từ 7 xuống 5 ngày làm việc.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 4.1 | Nạp lại kho. Tải `data/thu-tay/06-ST-PHUCAP-tien-bang-chu.md` là tài liệu đang dùng. Đổi vai **Phòng Tài chính**. Tải `data/updates/dev/CT-02.md` là nguồn chuẩn. Sửa ngày thành **08/02/2027** rồi quét | "có 6 đoạn cần xem lại" | |
| 4.2 | Xem HB-07 | **Lỗi thời**: còn ghi 300.000 đồng | |
| 4.3 | Xem FAQ-CT Câu 2 | **Mâu thuẫn**: ghi 10 ngày, khác cả 7 lẫn 5 | |
| 4.4 | Xem OB-CT Trang 2 | **Cần xác minh**: "300 nghìn" nhưng không ghi loại chuyến đi và loại nhân viên | |
| 4.5 | Mở danh sách đoạn không có cảnh báo | KT-CT ghi "0,4 triệu đồng": cùng giá trị sau khi quy đổi. FAQ-CT Câu 6 ghi 40 USD: khác loại chuyến đi, là nước ngoài. ST-PHUCAP Mục 2 ghi "bốn trăm nghìn": cùng giá trị | |
| 4.6 | Xem ST-PHUCAP Mục 1, "ba trăm nghìn đồng" | **Lỗi thời**, đọc được số viết bằng chữ | |
| 4.7 | Xem ST-PHUCAP Mục 3, "ba trăm rưởi nghìn đồng" | **Cần xác minh**: hỏi cụm đó là bao nhiêu, không tự đoán | |
| 4.8 | Xem ST-PHUCAP Mục 4, "**hơn** ba trăm nghìn đồng" | **Lỗi thời**. Câu đề xuất là "400.000 đồng", đã bỏ chữ "hơn" | |

Ca 4.8 từng sai: câu đề xuất giữ lại chữ "hơn" và thành "hơn 400.000 đồng". Lỗi được phát hiện khi soạn kịch bản này và đã sửa ngày 27/12/2026. Nếu thấy chữ "hơn" trong câu đề xuất, bạn đang chạy bản cũ.

### Bộ 5. Phụ lục là ngoại lệ hợp lệ

**Hiểu được:** hai con số khác nhau chưa chắc là sai.

LV-02 giảm số ngày phép được chuyển sang năm sau từ 5 xuống 3. Phụ lục LV-02-A giữ 5 ngày cho nhân viên làm theo ca.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 5.1 | Nạp lại kho. Tải `data/updates/dev/LV-02.md` là nguồn chuẩn. Sửa ngày thành **08/03/2027** rồi quét | "có 3 đoạn cần xem lại" | |
| 5.2 | Mở HB-06 | **Lỗi thời**. Câu đề xuất đổi cả con số lẫn tên chính sách, từ LV-01 thành LV-02 | |
| 5.3 | Mở FAQ-LV | **Mâu thuẫn**: ghi 7 ngày, khác cả 5 lẫn 3 | |
| 5.4 | Mở BT-LV | **Cần xác minh**: cần hỏi Truyền thông nội bộ | |
| 5.5 | Trong kết quả quét, mở danh sách đoạn không có cảnh báo | LV-02-A: "Phụ lục của LV-02 quy định riêng cho theo ca." Không bị báo, dù ghi 5 ngày | |

### Bộ 6. Ai được xem và ai được quyết định

**Hiểu được:** mỗi vai chỉ làm được việc của mình, và nội dung hạn chế không bị lộ.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 6.1 | Nạp lại kho. Tải `data/thu-tay/05-GC-HR-chi-HR-xem.md` là tài liệu đang dùng. Tải HR-02 là nguồn chuẩn, quét ngày 04/01/2027 | "có 4 đoạn cần xem lại", gồm cả GC-HR | |
| 6.2 | Đổi vai **Nhân viên**. Mở GC-HR trong hàng chờ | Biết là có cảnh báo và ai phụ trách, nhưng không thấy câu chữ nào bên trong | |
| 6.3 | Vẫn vai **Nhân viên**. Mở HB-04, rồi thử **Rà soát toàn kho** và **Tải tài liệu lên** bằng địa chỉ `/kho/ra-soat` và `/kho/quet` | HB-04 xem được nhưng không có nút quyết định. Hai trang kia báo không được làm | |
| 6.4 | Đổi vai **Nhóm Onboarding**. Mở HB-04 | "Phần này do Phòng Nhân sự và Chủ tài liệu Handbook phụ trách." Không có nút quyết định | |
| 6.5 | Vẫn vai đó. Tải `data/fixes/dev/HB-04.md` là bản sửa | Bị từ chối: chỉ Chủ tài liệu Handbook hoặc HR được thêm phiên bản | |
| 6.6 | Vẫn vai đó. Tải CT-02 là nguồn chuẩn | Bị từ chối: nhờ Phòng Tài chính hoặc HR xác nhận | |
| 6.7 | Đổi vai **Nhóm Dữ liệu & AI**. Bấm **Tải tài liệu lên**, rồi mở HB-04 | Mục **Nguồn chuẩn đã được ban hành** bị khóa. HB-04 chỉ xem được | |
| 6.8 | Đổi vai **Phòng Nhân sự**. Mở FAQ-HN trong kho, bấm **Đổi ai được xem**, bỏ **Nhân viên**, lưu. Đổi vai **Nhân viên** và mở lại trang đó | HR thấy dòng ghi ai đổi quyền và lúc nào. Nhân viên thấy "Chưa mở được FAQ-HN" | |

Trong bản dùng thử, ai cũng tự đổi vai được. Bộ này chỉ minh họa quy tắc. Đăng nhập thật nằm ở bộ 11.

### Bộ 7. File lỗi, file đọc thiếu và quyết định trên bản cũ

**Hiểu được:** hệ thống báo rõ khi không chắc, thay vì im lặng cho qua.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 7.1 | Nạp lại kho. Tải HR-02 là nguồn chuẩn **hai lần** | Lần hai: "Kho đã có đúng phiên bản này, nên không có gì thay đổi." | |
| 7.2 | Tải `data/thu-tay/90-loi-HR-02-doi-noi-dung-giu-phien-ban.md` là nguồn chuẩn | Bị từ chối: phiên bản v2 đã có với nội dung khác, cần tăng số phiên bản | |
| 7.3 | Tải `data/thu-tay/91-loi-thieu-thong-tin-dau-trang.md` là tài liệu đang dùng | Bị từ chối: thiếu phần thông tin đầu trang | |
| 7.4 | Tải `data/thu-tay/92-loi-muc-trong.md` là tài liệu đang dùng | Bị từ chối: Mục 2 không có nội dung | |
| 7.5 | Mở trang tải lên, bấm **Tải tài liệu lên** khi chưa chọn file | "Chưa chọn file." | |
| 7.6 | Quét lại theo HR-02, ngày 04/01/2027. Tải `data/thu-tay/08-FAQ-HN-co-anh.md` là bản sửa, kiểm tra lại. File ghi đúng 1 ngày nhưng có thêm một ảnh | "Đã xử lý 0…, còn lại 1", mục **Chưa đóng được vì tài liệu đọc thiếu**. Ảnh có thể chứa quy định khác | |
| 7.7 | Mở FAQ-HN trong kho. Bấm **Xác nhận đã tự đọc, không ảnh hưởng** khi chưa ghi chú, rồi ghi chú và bấm lại. Kiểm tra lại FAQ-HN | Lần đầu bị nhắc ghi chú. Lần sau lưu tên người xác nhận, và cảnh báo đóng | |
| 7.8 | Mở HB-04 trong hàng chờ, bấm **Đồng ý sửa**, giữ nguyên tab. Ở **tab khác**, tải `data/fixes/dev/HB-04.md` là bản sửa nhưng chưa kiểm tra lại. Về tab đầu, tải lại trang | "HB-04 v4 đang áp dụng thay cho HB-04 v3… không quyết định ở đây được nữa." | |

### Bộ 8. File Word và Track Changes

**Hiểu được:** tài liệu gốc là Word thì bản sửa cũng là Word, và người phải duyệt từng chỗ sửa.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 8.1 | Nạp lại kho. Tải `tests/fixtures/quy-che-word.docx` là tài liệu đang dùng, để trống các ô | Các ô thiếu được đánh dấu, ví dụ "Nhập mã tài liệu" | |
| 8.2 | Điền mã `QC-LH`, tên `Quy chế làm việc linh hoạt`, người phụ trách `Hành chính Hà Nội`, hiệu lực từ `01/01/2026`, tích cả bốn vai. Tải lên | Tải được, kèm thông báo có phần của file chưa được đọc | |
| 8.3 | Tải HR-02 là nguồn chuẩn, quét ngày 04/01/2027. Mở QC-LH | **Lỗi thời** | |
| 8.4 | Bấm **Đồng ý sửa**, rồi **Tải bản nháp đã sửa**. Mở file bằng Word | File `QC-LH-ban-sua.docx`, chỗ sửa hiện bằng Track Changes | |
| 8.5 | **Chưa** chấp nhận thay đổi. Tải chính file đó là bản sửa, điền hiệu lực từ 01/01/2027 | Bị từ chối: phải chấp nhận hoặc từ chối mọi thay đổi trong Word trước | |

### Bộ 9. Rà soát kho khi chưa có chính sách mới

**Hiểu được:** không có nguồn chuẩn thì hệ thống chỉ ra điểm khác nhau, chứ không nói bên nào đúng.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 9.1 | Nạp lại kho. Mở **Kho tài liệu**, bấm **Rà soát toàn kho**, chọn ngày 04/01/2027 rồi chạy | "có 12 cặp đoạn cần xem lại", đã đối chiếu 96 cặp trong 12 tài liệu. 3 tài liệu không được xét vì chưa hoặc hết hiệu lực | |
| 9.2 | Trong hàng chờ, mở HB-04 Mục 4.2 | "Nguồn đối chiếu, chưa ai xác nhận". Không có câu sửa | |
| 9.3 | Mở HB-04 trong kho, bấm **Xác nhận là nguồn chuẩn**. Rà soát lại cùng ngày. Trong hàng chờ, mở **Câu hỏi thường gặp, văn phòng Hà Nội** | Giờ FAQ-HN là bên cần sửa, và có câu đề xuất 2 ngày theo HB-04 | |
| 9.4 | Ở trang rà soát, bấm **Chạy trong nền**. Chuyển sang trang khác rồi mở **Tác vụ nền** | Tác vụ vẫn chạy tiếp và thành **Đã xong**, "Đã xét 96 cặp đoạn" | |
| 9.5 | Mở **Tổng quan**, bấm **Tải báo cáo Word** | Nhận file `bao-cao-2027-01-04.docx` | |

### Bộ 10. Chatbot, và những gì bộ luật bỏ sót

**Hiểu được:** tài liệu sai dẫn đến chatbot sai, và "không có cảnh báo" không có nghĩa là mọi thứ đều đúng.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 10.1 | Nạp lại kho. Mở **Kiểm tra chatbot**, bấm **Chạy bộ câu hỏi trước khi sửa** | "4 câu chưa có câu trả lời", vì không dùng LLM. Ở câu đầu: "Nguồn mong đợi không có trong các đoạn đã đọc" | |
| 10.2 | Tải HR-02 là nguồn chuẩn, không cần quét. Bấm **Chạy bộ câu hỏi sau khi sửa** | "Kho đã đổi: thêm HR-02 v2". Ở câu đầu, nguồn mong đợi giờ có trong các đoạn đã đọc | |
| 10.3 | Nạp lại kho. Tải `data/thu-tay/07-BT-TUDO-cau-tu-do.md` là tài liệu đang dùng. Tải HR-02 là nguồn chuẩn, quét ngày 04/01/2027 | Chỉ có 3 đoạn cần xem lại. **BT-TUDO không bị báo**, dù một câu nói "ở nhà gần hết tuần" và một câu tiếng Anh ghi 3 ngày | |
| 10.4 | Mở **Kiểm tra chatbot**, chọn vai **Nhân viên**. Ở ô **Hỏi thử một câu**, gõ "Nhân viên Hà Nội được làm tại nhà mấy ngày mỗi tuần?", nhấn Enter | Lý do chưa có câu trả lời, vì không dùng LLM, và "Xem ... đoạn liên quan tìm được". Đổi vai thì kết quả vừa hỏi biến mất | |

Ca 10.3 là **giới hạn đã biết** của bộ luật. Ghi Đ nếu bạn thấy đúng như mô tả. Ngay trên kết quả quét cũng có dòng nhắc rằng câu diễn đạt tự do hoặc tiếng Anh có thể bị bỏ sót.

Muốn thấy chatbot trả lời thật, mở lại công cụ và chọn dùng LLM. Việc này tốn tiền và gửi nội dung tài liệu giả lập tới nhà cung cấp LLM. Khi đó số cảnh báo ở các bộ khác cũng có thể khác.

### Bộ 11. Đăng nhập thật, không bắt buộc

**Hiểu được:** khi dùng thật, không ai tự chọn được vai.

Bộ này dùng một kho riêng để không tạo kho thật của bạn. Đóng cửa sổ KnowledgeGuard đang chạy, mở PowerShell trong thư mục dự án rồi chạy:

```powershell
$env:KG_DB = "$PWD\kho-thu-dang-nhap.db"
.\KnowledgeGuard.cmd
```

Gõ `2`, rồi tạo tài khoản HR đầu tiên theo câu hỏi trên màn hình. Chế độ này dùng ngày thật, và kho trống lúc đầu.

| Ca | Làm gì | Phải thấy | Đ/K |
|---|---|---|---|
| 11.1 | Đăng nhập sai mật khẩu, rồi đăng nhập đúng | Lần đầu "Chưa đăng nhập được". Lần sau vào được, không còn ô chọn vai | |
| 11.2 | Mở **Tài khoản**. Thêm một tài khoản vai chủ tài liệu, để trống **Đơn vị phụ trách** | Bị nhắc: chủ tài liệu cần có đơn vị phụ trách | |
| 11.3 | Thêm một tài khoản vai chỉ xem. Đăng xuất, đăng nhập bằng tài khoản đó | Phải đổi mật khẩu trước khi làm việc khác | |
| 11.4 | Đổi mật khẩu, đăng nhập lại. Mở địa chỉ `/kho/ra-soat` | Không có trang **Tài khoản**. "Tài khoản của bạn không được rà soát kho" | |

## 4. Kịch bản này bao trùm những gì

| Tình huống | Ca |
|---|---|
| Lỗi thời, Mâu thuẫn, Cần xác minh | 1.4, 1.5, 1.6 |
| Khác địa điểm, khác loại chuyến đi, khác nội dung | 1.3, 4.5 |
| Chưa có hiệu lực, hết hiệu lực, quá hạn | 1.3, 1.7, bộ 2 |
| Ngoại lệ có sẵn trong phụ lục, ngoại lệ do người duyệt, ngoại lệ hết hạn | 5.5, 3.4, 3.6 |
| Hai văn bản ngang cấp, chưa có nguồn chuẩn | 3.2, 9.2 |
| Khác đơn vị, số bằng chữ, số không rõ | 4.5, 4.6, 4.7, 4.8 |
| Sửa đúng, sửa sai, chưa sửa | 1.10, 1.11, 1.9 |
| Quét nhiều lần không sinh việc trùng | 2.6 |
| Quyền xem, quyền quyết định | Bộ 6, bộ 11 |
| File lỗi, file đọc thiếu, bản cũ | Bộ 7, bộ 8 |
| Bỏ sót đã biết | 10.3 |

**Chưa có trong kịch bản**, vì cần tài khoản, dịch vụ ngoài hoặc cấu hình riêng: đối chiếu bằng LLM, chatbot thật của công ty, email, thư mục Google Drive hoặc OneDrive, chia phòng ban, bản nháp trong thư mục chung, OCR và Langfuse.

## 5. Kết quả đã được kiểm tra thế nào

Ngày 27/12/2026, AI đã chạy các bộ này bằng trình duyệt trên kho tạm, với bộ luật và ngày giả định 04/01/2027. Bộ 8 và 11 được kiểm bằng luồng của [kỹ năng verify](../.claude/skills/verify/SKILL.md), nên thứ tự bấm có thể hơi khác. Hai phần chưa thử là lệnh PowerShell mở kho riêng ở bộ 11 và việc mở file bằng Word ở ca 8.4.

Muốn hiểu thêm vì sao, đọc [Hiểu KnowledgeGuard qua một câu chuyện](HIEU-DU-AN.md).
