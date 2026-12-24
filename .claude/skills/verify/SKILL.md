---
name: verify
description: Chạy KnowledgeGuard thật (FastAPI và giao diện Next.js) và đi hết luồng demo trên trình duyệt để lấy bằng chứng. Dùng sau khi sửa src/ hoặc web/, trước khi báo một thay đổi đã xong.
---

# Kiểm chứng KnowledgeGuard

Người dùng thao tác qua giao diện trong `web/`. Giao diện chuyển mọi yêu cầu `/api` sang FastAPI trong `src/knowledgeguard/api.py`. Chạy mọi lệnh dưới đây từ thư mục gốc.

## Mở ứng dụng

Script tự mở cả hai server, chờ `/api/health` trả lời rồi mới thao tác. Chuẩn bị một lần:

```bash
.venv/Scripts/python -m pip install -e ".[dev]"
npm --prefix web ci
```

Build lại sau mỗi lần sửa `web/`, vì script chạy bản build:

```bash
npm --prefix web run build
```

Script dùng cổng 8201 và 3201, cơ sở dữ liệu tạm và `KG_TODAY=2027-01-04`. Nó không đụng tới `knowledgeguard.db` hay server ở cổng 8000 và 3100. Hai lượt chạy cùng lúc sẽ tranh cổng, lượt sau dừng và báo cổng nào đang bận.

## Đi hết luồng

```bash
node .claude/skills/verify/scripts/verify.mjs <thư mục bằng chứng>
```

Lượt chạy dài khoảng 15 giây và cần Chrome hoặc Edge. Mã thoát khác 0 là không đạt. Script không đạt khi:

- một bước không ra kết quả mong đợi
- phản hồi API hoặc màn hình để lộ nội dung bị hạn chế
- một màn hình đang hiện thông báo lỗi
- trang có lỗi JavaScript
- trang tràn ngang ở 1440 hoặc 390 px

Các phần có thể kiểm tra riêng nằm trong [danh sách tính năng](features/README.md).

## Bằng chứng

Thư mục bằng chứng giữ `walk.txt` (các bước đã qua), ảnh từng màn hình ở hai bề rộng, file bản sửa đã tải, `api.log` và `web.log`. Khi không đạt còn có `loi.png`. Nếu không truyền thư mục, script ghi vào `.audit/verify/`.

Mở ảnh ra xem trước khi báo xong. Script chỉ kiểm tra chữ và thông báo lỗi, không biết bố cục có xấu hay không.

## Khi có trục trặc

1. Đọc `walk.txt` để biết bước cuối cùng đã qua.
2. Đọc `api.log` và `web.log`.
3. Nếu cổng bận, tìm chương trình đang giữ cổng. Chỉ dừng nó khi bạn là người đã mở.

## Dọn dẹp

Script dừng hai server theo mã tiến trình và xóa cơ sở dữ liệu tạm, kể cả khi không đạt. Bằng chứng được giữ lại.

## Giới hạn

Script bỏ khóa LLM khỏi môi trường để không gọi dịch vụ trả phí. Vì vậy nó không kiểm tra câu trả lời của chatbot và bộ đối chiếu `KG_JUDGE=llm`.
