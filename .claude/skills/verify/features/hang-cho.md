# Hàng chờ và quyết định

## Các phần

- Lọc hàng chờ theo trạng thái, kết luận và **Việc của tôi**.
- Mục **Người xử lý**: ai đang giữ việc, vì sao, và chuyển cho người khác. Bản demo không có tài khoản nên không có nút chuyển.
- Đối chiếu hai trích dẫn và đổi ngày đối chiếu.
- Đồng ý sửa, yêu cầu xác minh hoặc đánh dấu ngoại lệ, có thể kèm phạm vi, căn cứ và ngày hết hạn.
- Mỗi vấn đề một dòng, dù quét nhiều ngày. Lịch sử đối chiếu nằm ở cuối trang.
- Trạng thái **Sắp có hiệu lực** liệt kê đoạn sẽ trái khi chính sách mới bắt đầu.
- Khi tài liệu đã có bản mới, trang chặn quyết định và chỉ tới bước kiểm tra lại.
- Tải bản nháp đã sửa.

## Người dùng đến bằng cách nào

Trang **Hàng chờ** (`/`), rồi bấm một cảnh báo.

## Cách thao tác bằng Playwright

1. Quét HR-02 trước, vì kho vừa nạp lại chưa có cảnh báo.
2. Bấm liên kết có `HB-04`. Trang phải có câu "Lỗi thời vào ngày 04/01/2027".
3. Điền `23/12/2026` vào ô **Ngày đối chiếu** và bấm Enter. Kết luận phải đổi thành "Không mâu thuẫn vào ngày 23/12/2026".
4. Điền **Ghi chú cho người sửa**, bấm **Đồng ý sửa**, rồi **Tải bản nháp đã sửa**.
5. Đạt khi file tải về ghi "tối đa 1 ngày/tuần" và có số phiên bản mới.

## Lưu ý

- Có hai điều khiển tên **Ngày đối chiếu**: ô nhập (`textbox`) và con chạy (`slider`).
- `web/scripts/keyboard.mjs` đi cùng luồng này chỉ bằng bàn phím, với API giả lập.
