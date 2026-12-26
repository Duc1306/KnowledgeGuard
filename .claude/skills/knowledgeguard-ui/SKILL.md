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

Thước cao khoảng 8rem trên màn hình rộng. Lời nhắc cách kéo nằm cùng hàng với con chạy, ở nửa không có con chạy, không chiếm dòng riêng.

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

### Tên trước, mã sau

- Tên tài liệu đứng trước, mã và vị trí đứng sau bằng chữ nhạt. Dùng `<PassageName>`. Tiêu đề trang nêu đoạn cần xem lại, dòng thứ hai là "so với" nguồn.
- Dòng trong hàng chờ có tên, rồi mã và nhãn, rồi người đang giữ việc. Trạng thái chỉ hiện khi bộ lọc gộp nhiều trạng thái. Nguồn chỉ hiện khi hai dòng nói về cùng một đoạn.
- Kết luận dùng con dấu `<Verdict stamp>`, mỗi màn hình một lần, theo thứ tự dấu, ngày, lý do. Các nhãn khác không có khung.

### Nút chính và báo cáo

- Mỗi màn hình có nhiều nhất một nút chính. Khi đã có kết quả, nút chính là việc tiếp theo, và nút vừa bấm thành nút phụ.
- Câu đầu của báo cáo là kết luận, và phải nói ngay nếu còn phần chưa kiểm tra. Sau đó là phạm vi, việc cần làm, phần chưa kiểm tra, rồi phần còn lại được gấp.
- Chỉ gấp danh sách dài sau một dòng ghi rõ có bao nhiêu mục và là mục gì.
- Tên biến cấu hình và thông số thô nằm trong mục "Chi tiết kỹ thuật", không bị xóa.

### Thanh quyết định

- Thanh là tờ giấy có một đường mực phía trên, bám đáy cột đọc. Ở 1440 x 900, người dùng thấy các nút mà không phải cuộn.
- Thanh luôn trả lời câu "bây giờ làm gì": quyết định, quay về ngày của cảnh báo, hoặc mở việc tiếp theo.
- Chỉ bám đáy khi gọn. Khi bị khóa duyệt, khi mở điều kiện ngoại lệ, khi mở ghi chú trên màn hình hẹp hoặc khi màn hình thấp hơn 34rem, thanh nằm yên trong dòng chảy để không che bằng chứng.
- Nơi nào có thanh bám đáy thì đặt `scroll-padding-bottom`, để phần tử đang có tiêu điểm không bị che.
- Màn hình hẹp: nút chính chiếm cả hàng, các nút khác đứng cạnh nhau, ghi chú nằm sau một nút mở. Ghi chú viết dở thì mở sẵn.
- Sau khi quyết định, lời báo ở lại trong thanh: đã lưu gì, còn bao nhiêu việc, nút mở việc tiếp theo. Không dùng thông báo tự tắt và không tự chuyển trang.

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
