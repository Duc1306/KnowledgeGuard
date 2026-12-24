---
name: knowledgeguard-ui
description: Hướng thiết kế giao diện KnowledgeGuard. Dùng khi tạo, sửa hoặc xem lại bất kỳ trang, component, style hay câu chữ nào trong web/.
---

# Giao diện KnowledgeGuard

Người dùng là chuyên viên HR và chủ tài liệu. Họ làm một việc: đọc hai đoạn văn cạnh nhau và quyết định sửa hay giữ. Giao diện là bàn đối chiếu văn bản, không phải dashboard.

Đọc thêm `frontend-design:frontend-design` nếu có. Đọc `vercel-react-best-practices` khi viết React và `web-design-guidelines` khi xem lại.

## Màu

| Biến | Mã | Dùng cho |
|---|---|---|
| `--paper` | `#FFFFFF` | Mặt giấy chứa trích dẫn |
| `--desk` | `#E6EBEE` | Nền trang |
| `--ink` | `#1A2530` | Chữ chính |
| `--ink-soft` | `#52616D` | Chữ phụ, đạt tương phản 4.5:1 trên `--desk` |
| `--pen` | `#1B46A5` | Mực bút bi: liên kết, nút chính, ghi chú của người duyệt |
| `--stamp` | `#B01E2B` | Mực dấu đỏ: chỉ dùng cho `CONFLICT` và lỗi |
| `--marker` | `#FFE066` | Bút dạ quang: chỉ tô cụm từ khác nhau |

`STALE` dùng nâu `#7A5200`, `COMPATIBLE` dùng xanh `#22623F`, `NEEDS_REVIEW` dùng `--pen`. Nhãn luôn có chữ tiếng Việt, không chỉ phân biệt bằng màu.

## Chữ

- **Trích dẫn:** Tinos, cùng số đo với Times New Roman, phông của văn bản hành chính Việt Nam. Người đọc thấy đoạn trích giống hệt văn bản gốc.
- **Giao diện:** Archivo. Tiêu đề dùng cùng phông với độ đậm lớn hơn.
- Cả hai nạp qua `next/font` với subset `vietnamese`. Kiểm tra dấu ở chữ "Ngoại lệ", "Chữ ký", "Đề xuất".

## Điểm nhấn duy nhất: thước hiệu lực

Phía trên hai đoạn văn có một thước thời gian. Mỗi nguồn là một đoạn thẳng từ ngày bắt đầu đến ngày hết hiệu lực. Người dùng kéo con chạy, bấm phím mũi tên hoặc nhập ngày để đổi ngày đối chiếu, và kết luận đổi theo. Đây là chỗ duy nhất được phép nổi bật. Phần còn lại giữ yên tĩnh.

## Bố cục

```
+----------------+---------------------------------------------+
| Hàng chờ       | thước hiệu lực  |----HR-01----|--HR-02-->    |
| (danh sách     |---------------------------------------------|
|  dày, theo hạn)|  Nguồn chuẩn         |  Đang công bố        |
|                |  HR-02, Mục 2.1      |  HB-04, Mục 4.2      |
|                |  ...1 ngày/tuần...   |  ...2 ngày/tuần...   |
|                |---------------------------------------------|
|                |  Căn cứ, bản sửa đề xuất, nút quyết định    |
+----------------+---------------------------------------------+
```

Căn trái. Màn hình hẹp xếp hai đoạn chồng lên nhau, đoạn chuẩn ở trên.

## Không làm

- Lưới thẻ bo góc giống nhau, ô số liệu to, gradient, bóng xám mềm, nền kem.
- Nhãn viết hoa toàn bộ, nhãn nhỏ phía trên tiêu đề, chuỗi nối bằng dấu chấm giữa, mũi tên "→" trong nút.
- Biểu tượng lấp lánh, robot, emoji, chữ "AI" để quảng cáo.
- Phông monospace cho nhãn dữ liệu. Hiệu ứng trượt vào khi cuộn.
- Số liệu, tên người hoặc nội dung bịa để lấp chỗ trống.

## Câu chữ

| Mã | Hiển thị |
|---|---|
| `CONFLICT` | Mâu thuẫn |
| `STALE` | Lỗi thời |
| `COMPATIBLE` | Không mâu thuẫn |
| `NEEDS_REVIEW` | Cần xác minh |
| `approve` | Đồng ý sửa |
| `exception` | Đánh dấu ngoại lệ |
| `verify` | Yêu cầu xác minh |

Nút nói đúng việc sẽ xảy ra và giữ cùng tên ở thông báo sau đó. Lỗi nêu chuyện gì xảy ra và cách xử lý. Màn hình trống chỉ ra việc cần làm tiếp. Ngày hiển thị dạng 04/01/2027.

## Trước khi báo xong

1. Chụp màn hình ở 1440 px và 390 px rồi tự xem lại theo mục "Không làm".
2. Đi hết luồng duyệt chỉ bằng bàn phím.
3. Thử đoạn văn dài, thiếu quyền xem, cảnh báo bị khóa duyệt, API không chạy và danh sách trống.
