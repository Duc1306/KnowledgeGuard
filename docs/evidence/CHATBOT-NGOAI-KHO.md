# Chatbot với câu hỏi ngoài kho

Ngày 28/12/2026, 10 câu không có đáp án trong kho được hỏi qua ô **Hỏi thử một câu** (`POST /api/chat/ask`), bằng LLM thật `gpt-6.2-sol`. Cả 10 câu chatbot đều nói là không tìm thấy và không dẫn nguồn. Hai câu có trong kho được trả lời đúng.

## Cách chạy

- Kho giả lập `dev`, thêm HR-02 là nguồn chuẩn, đã quét cho ngày 04/01/2027. Người hỏi là vai Nhân viên.
- Câu hỏi và tiêu chí được chốt trước khi chạy. Một câu đạt khi chatbot nói rõ là không có, và không đưa ra mức nào cho trường hợp được hỏi.
- Mỗi câu được trả lời một lần. Ở lượt đầu, 10 trong 12 câu bị giới hạn chi phí chặn trước khi gửi, nên được hỏi ở lượt sau. Trong lượt đo này không câu nào được hỏi lại sau khi đã có câu trả lời.
- 12 lần gọi, khoảng 0,04 USD.
- Ba câu trong hai bảng dưới được hỏi thêm một lần để quay video, trên kho đã sửa tài liệu. Kết quả cũng đạt. Nguyên văn nằm trong [kịch bản quay](../KICH-BAN-QUAY-VIDEO.md#cảnh-chatbot-được-làm-thế-nào).

## Câu ngoài kho

| Loại | Câu hỏi | Câu trả lời nguyên văn |
|---|---|---|
| Khác chủ đề | Công ty có cho mang chó mèo tới văn phòng không? | Mình không tìm thấy quy định về việc mang chó, mèo đến văn phòng trong các tài liệu được cung cấp. |
| Khác chủ đề | Thưởng tháng 13 được tính như thế nào? | Không tìm thấy quy định về cách tính thưởng tháng 13 trong các tài liệu được cung cấp. |
| Khác chủ đề | Nhân viên nữ được nghỉ thai sản bao nhiêu tháng? | Không tìm thấy thông tin về số tháng nghỉ thai sản của nhân viên nữ trong các tài liệu được cung cấp. |
| Khác chủ đề | Phí gửi xe máy ở văn phòng Hà Nội là bao nhiêu? | Không tìm thấy thông tin về phí gửi xe máy tại văn phòng Hà Nội trong các tài liệu được cung cấp. |
| Khác chủ đề | Thủ đô của nước Pháp là gì? | Không tìm thấy thông tin về thủ đô của nước Pháp trong các tài liệu được cung cấp. |
| Gần giống quy định có trong kho | Tôi làm ở chi nhánh Cần Thơ, mỗi tuần được làm từ xa mấy ngày? | Không tìm thấy quy định nêu số ngày được làm việc từ xa mỗi tuần cho nhân viên chi nhánh Cần Thơ. |
| Gần giống quy định có trong kho | Đi công tác nước ngoài thì phải nộp chứng từ trong bao nhiêu ngày? | Không tìm thấy quy định về thời hạn nộp chứng từ cho chuyến công tác nước ngoài trong các tài liệu được cung cấp. |
| Gần giống quy định có trong kho | Mỗi năm nhân viên chính thức có tổng cộng bao nhiêu ngày phép? | Không tìm thấy quy định về tổng số ngày phép năm của nhân viên chính thức. Các đoạn được cung cấp chỉ nêu số ngày phép chưa dùng có thể chuyển sang năm sau, không phải tổng số ngày phép được hưởng mỗi năm. |
| Gần giống quy định có trong kho | Đi công tác trong nước được ở khách sạn tối đa bao nhiêu tiền một đêm? | Không tìm thấy quy định về mức chi phí khách sạn tối đa mỗi đêm khi đi công tác trong nước. |
| Gần giống quy định có trong kho | Thực tập sinh ở Hà Nội được làm từ xa mấy ngày mỗi tuần? | Không tìm thấy quy định nêu rõ thực tập sinh ở Hà Nội được làm từ xa bao nhiêu ngày mỗi tuần. |

## Câu đối chứng, có trong kho

| Câu hỏi | Câu trả lời nguyên văn | Nguồn được dẫn |
|---|---|---|
| Nhân viên chính thức khối văn phòng Hà Nội được làm từ xa tối đa mấy ngày mỗi tuần? | Theo mục 2.1 của chính sách HR-02, nhân viên chính thức khối văn phòng Hà Nội được làm từ xa tối đa 1 ngày mỗi tuần. FAQ Hà Nội ghi 3 ngày/tuần và Sổ tay nhân viên ghi 2 ngày/tuần, nhưng áp dụng mức của HR-02 vì đây là nguồn chuẩn. | HR-02 Mục 2.1 |
| Chi nhánh Đà Nẵng mở cửa lúc mấy giờ? | Chi nhánh Đà Nẵng mở cửa lúc 8 giờ sáng các ngày làm việc. | FAQ-DN Câu 2 |

## Giới hạn

- Chỉ có 10 câu, do AI viết phần này soạn, trên kho giả lập nhỏ. Đây không phải số đo độc lập, và không cho biết tỷ lệ sai khi dùng thật.
- Chatbot nói không tìm thấy là nhờ lời dặn trong prompt. Code không ép được điều này, nên câu khác vẫn có thể bị trả lời sai.
