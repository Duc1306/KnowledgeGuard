# Quyền xem

## Các phần

- Vai không được duyệt thì không có nút quyết định.
- Chủ tài liệu của đơn vị khác đọc được cảnh báo, nhưng không quyết định và không xác nhận nguồn chuẩn được.
- Vai không được xem một tài liệu chỉ thấy mã tài liệu và người phụ trách.
- Chỉ HR và chủ tài liệu được tải bản sửa.
- Chỉ HR và người phụ trách thêm được phiên bản, đổi được người xem và kiểm tra lại cảnh báo của tài liệu.
- Khi đăng nhập, tài liệu chưa ghi ai được xem nằm trong danh sách chờ phân loại ở trang Kho tài liệu.

## Người dùng đến bằng cách nào

Ô **Xem thử với vai** ở đầu mọi trang.

## Cách thao tác bằng Playwright

1. Chọn `staff` trong ô **Xem thử với vai** rồi mở một cảnh báo.
2. Đạt khi trang có câu "Vai đang chọn chỉ được xem" và không có nút **Đồng ý sửa**.
3. Kiểm tra cả API, vì giao diện chỉ báo trước. Gọi `GET /api/alerts` với `X-KG-Role: staff` và xem phản hồi có lộ nội dung bị ẩn không.

## Lưu ý

Khi `KG_AUTH=demo`, vai được gửi qua header và ai cũng đổi được. Đăng nhập thật cần `KG_AUTH=password`. Script đi qua cả hai chế độ. Chặng cuối dùng kho mới, tạo tài khoản bằng lệnh rồi đăng nhập trên trình duyệt.
