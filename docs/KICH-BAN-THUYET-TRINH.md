# Kịch bản thuyết trình KnowledgeGuard

Dùng file này để giới thiệu dự án với người chưa biết gì về nó. Kịch bản trả lời bốn câu: dự án để làm gì, chạy thế nào, có tính năng gì, và các chỉ số lấy từ đâu.

Đoạn trong khung trích dẫn là **lời nói**, đọc gần như nguyên văn được. Phần còn lại là việc cần làm trên màn hình.

| Phần | Nội dung | Video 3 phút |
|---|---|---|
| 1 | Dự án để làm gì | Giữ |
| 2 | Luồng chạy, làm trực tiếp trên web | Giữ các bước có dấu ★ |
| 3 | Các tính năng | Bỏ, hoặc chiếu bảng vài giây |
| 4 | Các chỉ số và cách kiểm chứng | Giữ phần 4.3 |
| 5 | Câu hỏi hay gặp | Không quay, chỉ để chuẩn bị |

**Chuẩn bị:** bấm đúp `KnowledgeGuard.cmd`, gõ `1`, nhấn Enter để không dùng LLM. Trên web, chọn vai **Phòng Nhân sự (HR)**, vào **Kho tài liệu**, kéo xuống cuối và bấm **Nạp lại kho giả lập**. Mở sẵn thư mục `data/updates/dev/`.

## 1. Dự án để làm gì

> Công ty giảm số ngày làm từ xa ở Hà Nội từ 2 xuống 1 ngày mỗi tuần. HR sửa văn bản chính sách, nhưng con số 2 ngày vẫn còn trong sổ tay, trang hỏi đáp và ghi chú cho người mới. Nhân viên đọc phải bản cũ sẽ làm sai. Chatbot nội bộ đọc phải bản cũ cũng trả lời sai.
>
> KnowledgeGuard đi tìm những chỗ còn sót đó. Nó đặt câu cũ cạnh câu mới, giải thích vì sao có vấn đề và giao cho đúng người phụ trách. Việc chỉ đóng khi tài liệu đã thật sự được sửa.
>
> Công cụ chỉ tìm và gợi ý. Con người quyết định.

## 2. Luồng chạy

```mermaid
flowchart LR
    A["1. Tải chính sách mới"] --> B["2. Tìm đoạn liên quan"]
    B --> C["3. So từng cặp, gắn nhãn"]
    C --> D["4. Người phụ trách quyết định"]
    D --> E["5. Tải bản sửa lên"]
    E --> F["6. Kiểm tra lại"]
    F -->|Vẫn sai| D
    F -->|Hết sai| G["Đóng việc"]
```

| Bước | Làm trên màn hình | Lời nói |
|---|---|---|
| ★ 1 | Bấm **Tải tài liệu lên**, chọn `HR-02.md`, chọn **Nguồn chuẩn đã được ban hành**, tải lên | "HR đưa chính sách mới vào và xác nhận đây là nguồn chuẩn. Hệ thống tự thấy điều khoản nào đã đổi." |
| ★ 2 | Chọn ngày **04/01/2027**, bấm quét | "Hệ thống tìm trong kho các đoạn nói về cùng việc này. Có 3 đoạn cần xem lại." |
| ★ 3 | Bấm **Xem 19 đoạn liên quan không có cảnh báo**, chỉ vào **FAQ-DN** | "Đà Nẵng cũng ghi 2 ngày nhưng không bị báo, vì quy định mới chỉ áp dụng cho Hà Nội. Hai con số khác nhau chưa chắc là sai." |
| ★ 4 | Mở **Hàng chờ**, bấm **HB-04** | "Sổ tay còn ghi 2 ngày, đúng bằng mức cũ. Đây là **Lỗi thời**. Hệ thống đề xuất sẵn câu sửa." |
| 5 | Bấm **FAQ-HN** | "Trang hỏi đáp ghi 3 ngày, khác cả mức cũ lẫn mức mới. Đây là **Mâu thuẫn**." |
| 6 | Bấm **OB-REMOTE** | "Ghi chú này không nói áp dụng cho ai. Hệ thống không đoán mà đặt câu hỏi. Đây là **Cần xác minh**." |
| 7 | Mở HB-04, đổi **Ngày đối chiếu** thành 23/12/2026, rồi bấm về ngày 04/01/2027 | "Trước khi chính sách có hiệu lực, mức 2 ngày vẫn đúng. Cùng một câu có thể đúng hôm nay và sai tuần sau." |
| ★ 8 | Đổi vai **Chủ tài liệu Handbook**, ở HB-04 bấm **Đồng ý sửa**, rồi **Tải bản nháp đã sửa** | "Người phụ trách sổ tay đồng ý. Lúc này việc vẫn chưa đóng, vì tài liệu chưa đổi." |
| ★ 9 | Tải file `HB-04-ban-sua.md` vừa nhận, chọn **Bản đã sửa theo cảnh báo**, rồi kiểm tra lại | "Hệ thống đọc lại bản mới, không còn thấy sai, nên việc mới được đóng." |
| 10 | Mở **Tổng quan** | "HR thấy còn bao nhiêu việc, việc nào quá hạn, ai đang giữ." |

**Bốn nhãn, nói trong một câu:** *Lỗi thời* là còn chép quy định cũ. *Mâu thuẫn* là không thể cùng đúng. *Cần xác minh* là thiếu thông tin, phải hỏi người. *Không mâu thuẫn* là cả hai đều đúng.

## 3. Các tính năng

> Phần lõi là tìm và đóng việc. Quanh nó là những thứ giúp dùng được trong công ty: phân quyền, theo dõi hạn, và báo rõ khi hệ thống không chắc.

**Dùng được ngay**

| Nhóm | Có gì |
|---|---|
| Tìm vấn đề | Quét theo chính sách mới. Rà soát cả kho khi chưa có chính sách mới. Hiểu ngày hiệu lực, địa điểm, nhóm người, đổi đơn vị và số tiền viết bằng chữ |
| Xử lý việc | Giao theo người phụ trách, hạn xử lý, chuyển việc, thông báo trong ứng dụng, ngoại lệ có ngày hết hạn, lịch sử quyết định |
| Sửa tài liệu | Đề xuất câu sửa, tải bản nháp. File Word có Track Changes. Kiểm tra lại rồi mới đóng việc |
| Quyền và an toàn | Mỗi vai chỉ làm được việc của mình. Nội dung hạn chế không bị lộ. Mặc định không gửi gì ra ngoài |
| Báo khi không chắc | Nói rõ phần nào của file chưa đọc được, đã đối chiếu bao nhiêu cặp và còn thiếu bao nhiêu |
| Vận hành | Quét chạy nền, báo cáo Word, sao lưu và khôi phục |

**Cần bật LLM, có tính phí:** đối chiếu bằng LLM và để chatbot mẫu trả lời trước, sau khi sửa tài liệu.

**Đã viết nhưng đang tắt, mới thử với dịch vụ giả:** tự nhận tài liệu từ một thư mục, email, kiểm tra chatbot thật của công ty, chia phòng ban, đọc ảnh bằng OCR. Đừng giới thiệu các phần này như đã chạy thật.

## 4. Các chỉ số và cách kiểm chứng

### 4.1. Đo bằng cách nào

> Muốn biết hệ thống đúng hay sai thì phải có đáp án trước. Chúng tôi có sẵn các cặp đoạn văn, mỗi cặp đã ghi nhãn đúng. Hệ thống tự gắn nhãn mà không thấy đáp án. Sau đó một script so hai bên và đếm.

| Chỉ số | Trả lời câu hỏi | Cách tính |
|---|---|---|
| **Phát hiện** | Trong các lỗi có thật, tìm ra bao nhiêu? | Số lỗi được báo / tổng số lỗi có thật |
| **Cảnh báo đúng** | Trong các lần báo lỗi, bao nhiêu lần là lỗi thật? | Số lần báo trúng / tổng số lần báo |
| **Đúng nhãn** | Gọi đúng tên loại bao nhiêu cặp? | Số cặp đúng hệt nhãn / tổng số cặp |
| **Chuyển xác minh** | Khi thiếu thông tin, có biết hỏi lại không? | Số ca được chuyển đúng / tổng số ca thiếu thông tin |

Phải xem **Phát hiện** cùng với **Cảnh báo đúng**. Báo lỗi mọi thứ thì phát hiện đủ nhưng toàn báo nhầm. Không báo gì thì không nhầm nhưng bỏ sót hết.

### 4.2. Hai cách chấm

Hệ thống có hai bộ phán đoán. **Bộ luật** viết bằng code, chạy trên máy, miễn phí và là mặc định. **LLM** hiểu câu viết tự do tốt hơn, nhưng tính phí và gửi nội dung ra ngoài.

### 4.3. Kết quả chính

Bộ giữ kín V2 có 70 cặp giả lập, trong đó 24 cặp là lỗi thật. Chấm một lần ngày 28/12/2026.

| Chỉ số | Bộ luật | LLM `gpt-6.2-sol` |
|---|---|---|
| Phát hiện lỗi | 11/24 | **23/24** |
| Cảnh báo đúng | 11/11 | 23/23 |
| Đúng nhãn | 44/70 | **64/70** |
| Chuyển xác minh | 0/11 | **10/11** |

> Trên 70 cặp giả lập mà hệ thống chưa từng thấy, LLM tìm ra 23 trong 24 lỗi và không báo nhầm cặp hợp lệ nào. Bộ luật miễn phí chỉ tìm ra 11 trong 24, nhưng lỗi nào nó báo cũng là lỗi thật.
>
> Đây là dữ liệu giả lập và đã lọc lấy những cặp có nhãn thống nhất, nên tài liệu thật có thể khó hơn. Vì vậy bước tiếp theo là thử với người dùng thật.

Ở bảng này, báo Lỗi thời thành Mâu thuẫn hoặc ngược lại vẫn tính là phát hiện được. Nếu đòi đúng cả loại, LLM đạt 19/24 và bộ luật đạt 9/24.

### 4.4. Làm sao biết các số này đáng tin

| Cách kiểm chứng | Làm thế nào |
|---|---|
| **Tự chạy lại trước mặt người xem** | Hai lệnh bên dưới, miễn phí. Kết quả phải là 15/15 và 3/12 |
| **Giữ kín đáp án** | Đáp án V2 nằm ngoài dự án. Không sửa luật hoặc prompt theo các cặp sai rồi chấm lại trên chính bộ đó |
| **Ghi cả tử số và mẫu số** | Nói "23/24", không chỉ nói "96%", để người nghe thấy bộ đo lớn hay nhỏ |
| **Ghi khoảng tin cậy** | Script in sẵn. Với 23/24, tỷ lệ thật có thể từ 80% đến 99%. Với 11/24 là từ 28% đến 65% |
| **Báo cả kết quả xấu** | Trên 12 cặp thật từ nguồn công khai, bộ luật chỉ đúng 3/12 và LLM đúng 10/12 |
| **CI chặn việc làm kém đi** | Mỗi lần đẩy code, GitHub chấm lại bộ `dev`. Điểm giảm thì báo đỏ |

Mở PowerShell trong thư mục dự án:

```powershell
.venv\Scripts\python scripts\eval_judge.py --judge rules
.venv\Scripts\python scripts\eval_real.py --judge rules
```

Lệnh đầu chấm 15 cặp `dev`. Bộ luật được viết khi đã xem bộ này, nên 15/15 **chỉ chứng minh hệ thống không bị hỏng**, không phải độ chính xác thực tế. Lệnh sau chấm 12 cặp thật và liệt kê từng cặp sai.

### 4.5. Những điều các số này chưa chứng minh

- **Chưa phải tài liệu thật của công ty.** V2 là dữ liệu giả lập.
- **Nhãn chưa được xác nhận là gán thủ công và độc lập.** V2 chỉ gồm các cặp mà bên soạn và bên chấm thứ hai chọn cùng một nhãn.
- **Chưa đo bước tìm đoạn trong kho.** Lần chấm V2 đưa thẳng từng cặp cho hệ thống.
- **Chưa đo tiết kiệm được bao nhiêu thời gian.** Việc này cần [buổi thử với người dùng](THU-NGHIEM.md).

## 5. Câu hỏi hay gặp

| Câu hỏi | Trả lời |
|---|---|
| Sao không hỏi thẳng ChatGPT? | ChatGPT không biết kho có tài liệu nào, ai phụ trách, và không theo dõi đến khi sửa xong. KnowledgeGuard dùng LLM ở một bước, phần còn lại là quy trình |
| Nó có tự sửa tài liệu không? | Không. Nó đề xuất câu sửa, người phụ trách duyệt và tự tải bản mới lên |
| Không có cảnh báo là mọi thứ đều đúng? | Không. Nó có thể bỏ sót. Kết quả quét ghi rõ đã đối chiếu bao nhiêu cặp |
| Sao bộ luật yếu mà vẫn để mặc định? | Vì nó miễn phí và không gửi gì ra ngoài. Công ty cho phép thì bật LLM |
| Dữ liệu có bị gửi ra ngoài không? | Mặc định là không. Khi bật LLM, tài liệu không mở cho mọi vai vẫn được giữ lại, trừ khi có người cho phép |
| Chi phí LLM bao nhiêu? | Chấm 70 cặp hết khoảng 0,34 USD, tức chừng nửa xu mỗi cặp |
| Đạt mục tiêu chính xác chưa? | Chưa kết luận. Mục tiêu là tìm đúng ít nhất 80%. LLM đạt 23/24 nếu tính phát hiện, nhưng 19/24 nếu đòi đúng cả loại |
| Đã có người dùng thật chưa? | Chưa. Buổi thử với 3 đến 5 người làm HR là bước tiếp theo |

**Không nên nói:** "chính xác 100%", "đã chạy thật tại công ty", hoặc "15/15" mà không kèm lời giải thích ở mục 4.4.

Muốn tự tay thử hết các trường hợp, dùng [kịch bản test tay](KICH-BAN-TEST-TAY.md). Muốn đọc kỹ hơn về từng vai và từng trường hợp, đọc [Hiểu KnowledgeGuard qua một câu chuyện](HIEU-DU-AN.md).
