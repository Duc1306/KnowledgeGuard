# Kiểm tra chatbot

## Các phần

- Chạy bộ câu hỏi trước và sau khi sửa tài liệu.
- Xem các đoạn chatbot đã đọc và nguồn mong đợi.
- Hỏi thử một câu tự do. Mọi vai đều hỏi được, và chỉ tìm trong tài liệu vai đó được xem.

## Người dùng đến bằng cách nào

Trang **Kiểm tra chatbot** (`/chatbot`).

## Cách thao tác bằng Playwright

1. Bấm **Chạy bộ câu hỏi trước khi sửa** khi kho chưa có HR-02.
2. Tải HR-02 lên và sửa tài liệu, rồi bấm **Chạy bộ câu hỏi sau khi sửa**.
3. Đạt khi trang có hai dòng "Chạy lúc". Ở câu hỏi đầu tiên, nguồn mong đợi HR-02 chỉ có trong lượt sau.
4. Ở ô **Hỏi thử một câu**, hỏi bằng vai HR rồi vai nhân viên khi FAQ-HN chỉ dành cho HR. Đạt khi chỉ HR thấy FAQ-HN.

Chatbot của công ty (`KG_CHAT_TARGET_URL`) chưa có trong `verify.mjs`. Luồng đó được test qua HTTP thật bằng chatbot giả trong `tests/test_chat_target.py`.

## Lưu ý

Khi không có khóa LLM, trang chỉ cho biết các đoạn được tìm thấy. Chưa ai kiểm tra câu trả lời của LLM thật.
