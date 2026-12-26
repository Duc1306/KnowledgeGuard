# Kết nối chatbot của công ty

Trang này dành cho đội phụ trách chatbot và người quản trị KnowledgeGuard. KnowledgeGuard gửi từng câu hỏi kiểm thử tới chatbot, nhận câu trả lời kèm nguồn, rồi so nguồn với phiên bản đang áp dụng trong kho. Nhờ vậy, bạn biết chatbot sai vì chỉ mục chưa cập nhật hay vì sinh câu trả lời.

KnowledgeGuard không sửa chỉ mục của chatbot. Tính năng này mặc định tắt.

## Đội chatbot: làm một đường dẫn HTTP

Đường dẫn nhận `POST` với JSON:

```json
{ "contract": "1", "question": "Ngày 04/01/2027 tôi được remote mấy ngày?", "as_of": "2027-01-04" }
```

- `as_of` là ngày được hỏi. Trả lời theo quy định áp dụng vào ngày đó.
- Mỗi yêu cầu là một hội thoại mới, không dùng lịch sử của câu trước.
- Thông tin cá nhân trong câu hỏi được thay bằng nhãn như `[EMAIL_1]`. Giữ nguyên nhãn nếu câu trả lời nhắc lại nó.
- Khóa, nếu có, nằm trong header `Authorization: Bearer <khóa>`.

Trả về mã 200 và JSON:

```json
{
	"answer": "Tối đa 1 ngày mỗi tuần.",
	"sources": [
		{ "doc_id": "HR-02", "version": "v2", "locator": "Mục 2.1", "quote": "Nguyên văn đoạn trong chỉ mục" }
	],
	"retrieved": [{ "doc_id": "HR-02", "version": "v2", "locator": "Mục 2.1" }],
	"model": "ten-model",
	"prompt_version": "2026-12-20",
	"retrieval": "hybrid, top_k=5",
	"index_version": "2026-12-26T01:00"
}
```

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `answer` | Có | Câu trả lời, tối đa 8.000 ký tự |
| `sources` | Có | Nguồn được dẫn, tối đa 50. Để `[]` khi hỏi lại hoặc không tìm thấy |
| `sources[].doc_id`, `sources[].version` | Có | Mã và phiên bản **đúng như trong kho KnowledgeGuard**, lấy từ chỉ mục đang dùng. Không ghi phiên bản mới nhất theo suy đoán |
| `sources[].locator` | Không | Vị trí đoạn, ví dụ `Mục 2.1`. Thiếu thì chỉ so được tới mức tài liệu |
| `sources[].quote` | Không | Nguyên văn trong chỉ mục. Nhờ nó, KnowledgeGuard phát hiện chỉ mục ghi phiên bản mới nhưng còn giữ chữ cũ. Không được lưu |
| `retrieved` | Không | **Mọi** đoạn chatbot đã đọc để trả lời, tối đa 200, cùng dạng với `sources` |
| `model`, `prompt_version`, `retrieval`, `index_version` | Không | Thiết lập lúc trả lời, tối đa 200 ký tự mỗi trường. Thiếu thì không chắc hai lượt chạy so được với nhau |

Nên gửi `retrieved`. Thiếu trường này, hoặc có tài liệu mà kho không biết, thì không rõ câu trả lời lấy từ đâu. Khi đó chỉ người đọc được mọi tài liệu trong kho mới xem được câu trả lời.

Giới hạn: 30 giây cho mỗi câu, 200 KB cho mỗi phản hồi, không nén, không chuyển hướng. Trường lạ được bỏ qua. Lỗi thì trả mã khác 200. KnowledgeGuard không lưu nội dung của phản hồi lỗi.

## Người quản trị: bật kết nối

Đặt các biến môi trường rồi khởi động lại API:

| Biến | Ví dụ | Ý nghĩa |
|---|---|---|
| `KG_OUTBOUND` | `on` | Cho phép gửi nội dung ra ngoài |
| `KG_OUTBOUND_PROVIDERS` | `chatbot` | Phải có `chatbot`. Chỉ ghi `chatbot` thì LLM vẫn bị chặn |
| `KG_CHAT_TARGET_URL` | `https://chatbot.congty.vn/kiem-thu` | Địa chỉ đường dẫn ở trên. Phải là `https`, trừ khi chatbot chạy trên chính máy này |
| `KG_CHAT_TARGET_HOSTS` | `chatbot.congty.vn` | Máy chủ được phép, cách nhau bằng dấu phẩy. Cổng khác mặc định thì ghi cả cổng, như `chatbot.congty.vn:8443` |
| `KG_CHAT_TARGET_KEY` | | Khóa. Chỉ đặt ở biến môi trường, không đưa lên GitHub |

API không khởi động khi địa chỉ nằm ngoài danh sách. Kết nối không dùng proxy của máy.

Chỉ câu hỏi và ngày được gửi đi, không kèm đáp án. Câu hỏi có nguồn mong đợi là tài liệu chờ phân loại hoặc được đánh dấu không gửi ra ngoài thì không được gửi.

## Đọc kết quả

Mở trang **Kiểm tra chatbot** và chọn chatbot của công ty. Chạy một lượt trước khi sửa tài liệu, một lượt sau khi sửa.

| Kết quả | Nghĩa là | Việc cần làm |
|---|---|---|
| Chỉ mục chatbot chưa đồng bộ | Dẫn bản cũ, tài liệu hết áp dụng hoặc đoạn đã thay, kể cả khi có dẫn thêm nguồn đúng | Cập nhật chỉ mục |
| Không dẫn nguồn cần có | Không dẫn đoạn mong đợi, và không có bản cũ nào | Xem đoạn đã có trong chỉ mục chưa, rồi xem cấu hình truy xuất |
| Chờ người xác nhận câu trả lời | Nguồn không có gì sai | HR hoặc người phụ trách nguồn đọc và chốt |
| Đúng nguồn nhưng trả lời sai | Người duyệt đã xác nhận câu trả lời sai | Xem prompt và model |
| Đúng nguồn và đúng câu trả lời | Code so nguồn đúng và người duyệt xác nhận câu trả lời | Không cần làm gì |
| Không lấy được câu trả lời | Lỗi kết nối, hết giờ hoặc sai hợp đồng | Xem thông báo của câu đó |
| Chưa kiểm tra | Câu hỏi chưa được gửi, do chính sách hoặc do chạm giới hạn của lượt | Xem thông báo của câu đó |

Khi chatbot còn dẫn bản cũ, trang có một **việc đồng bộ chatbot** cho mỗi tài liệu. Việc này không mở lại cảnh báo tài liệu đã đóng. Nó đóng khi ở lượt chạy mới nhất, mọi câu từng lộ bản cũ đều dẫn đúng nguồn và được xác nhận đúng.

Trang chỉ báo tốt lên hoặc giảm khi hai lượt cùng chatbot, ngày hỏi, model, prompt và cấu hình truy xuất.

## Giới hạn

- KnowledgeGuard tin phần nguồn do chatbot tự khai. Nếu bộ nối bỏ sót một tài liệu trong `retrieved`, người không được xem tài liệu đó vẫn có thể đọc được nội dung của nó qua câu trả lời.
- Bộ câu hỏi đang dùng là `eval/chatbot_questions.jsonl`, viết cho tài liệu giả lập. Dùng với kho thật thì cần bộ câu hỏi riêng.
- Đổi địa chỉ chatbot thì hệ thống coi đó là chatbot khác. Việc đồng bộ đang mở của địa chỉ cũ không tự đóng.
- Kết nối này mới được thử với chatbot giả trong `tests/chat_sandbox.py`, chưa thử với chatbot thật nào.
