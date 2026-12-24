# Quét và kiểm tra lại

## Các phần

- Tải nguồn chuẩn lên và quét kho theo nguồn đó.
- Xem các đoạn chưa được kiểm tra, kèm lý do.
- Tải bản đã sửa lên và kiểm tra lại cảnh báo đang mở.
- Nạp lại kho giả lập.

## Người dùng đến bằng cách nào

Trang **Kho tài liệu** (`/kho`), liên kết **Tải tài liệu lên và quét** (`/kho/quet`). Nút **Nạp lại kho giả lập** nằm cuối trang `/kho`.

## Cách thao tác bằng Playwright

1. Đặt file cho `input[type=file]`, chọn **Nguồn chuẩn đã được ban hành** hoặc **Bản đã sửa theo cảnh báo**, bấm **Tải tài liệu lên**.
2. Điền ô **Đối chiếu vào ngày**, bấm **Quét kho theo HR-02** hoặc **Kiểm tra lại cảnh báo của HB-04**.
3. Đạt khi có mục **Cần xem lại** sau lượt quét, và có câu "Đã xử lý 1 cảnh báo của HB-04, còn lại 0." sau lượt kiểm tra lại.

## Lưu ý

- File mẫu nằm ở `data/updates/dev/HR-02.md`.
- Khi API trả dữ liệu khác hợp đồng, giao diện hiện **Chưa quét được**, nhưng API vẫn có thể đã lưu cảnh báo. Vì vậy phải kiểm tra chính màn hình này, không suy ra từ hàng chờ.
