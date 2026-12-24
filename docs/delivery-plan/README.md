# Tài liệu thiết kế KnowledgeGuard

KnowledgeGuard là một AI agent phát hiện mâu thuẫn và hướng dẫn lỗi thời trong tài liệu doanh nghiệp. Agent nhận phiên bản chính sách mới và trả về các cảnh báo kèm hai trích dẫn gốc để chủ tài liệu duyệt.

Các tài liệu sau quy định cách xây KnowledgeGuard:

- [PRD](../../PRD.md): nguồn chuẩn về phạm vi, quy tắc ra quyết định và tiêu chí nghiệm thu.
- [Kiến trúc MVP](architecture.md): module, bảng dữ liệu và quyết định kiến trúc.
- [Bộ dữ liệu đánh giá](../../eval/README.md): 30 tài liệu, đáp án và cách chia tập.
- [Quy tắc làm việc cho AI assistant](AI-HANDOFF.md): cách nhận việc, kiểm chứng và bàn giao.
- [AI20K Technical Guidebook](../guide/README.md): chuẩn thiết kế agent.

Khi guide khác PRD, làm theo PRD.

## Chương cần đọc theo từng phần việc

| Phần việc | Mục trong PRD | Chuẩn áp dụng |
|---|---|---|
| Kiến trúc và quyết định kiến trúc (ADR) | Mục 6 | [Chương 3](../guide/chapter-03.md) |
| State, node, tool và xử lý lỗi | Mục 3 và 4 | [Chương 4](../guide/chapter-04.md) |
| Điều kiện dừng khi tìm thêm ngữ cảnh | Mục 3, bước 3 | [Chương 4, mục 4.8C](../guide/chapter-04.md) |
| Đọc tài liệu, chia đoạn và tìm kiếm kết hợp | Mục 3 và 6 | [Chương 6, mục 6.3 và 6.4](../guide/chapter-06.md) |
| Edge case, fallback và bước cần người duyệt | Mục 3, 4 và 5 | [Chương 7](../guide/chapter-07.md) |
| API cho giao diện | Mục 6 | [Chương 8](../guide/chapter-08.md), [hợp đồng API](api.md) |
| Giao diện Next.js | Mục 6 | [Chương 9, từ mục 9.1](../guide/chapter-09.md), skill `knowledgeguard-ui` |
| Test và đánh giá agent | Mục 8 | [Chương 10, mục 10.5](../guide/chapter-10.md) |
| Kiểm tra chatbot trước và sau khi sửa | Mục 7 | [Chương 6, mục 6.9](../guide/chapter-06.md) |
| Che dữ liệu cá nhân, prompt injection và giới hạn chi phí | Mục 6 và 10 | [Chương 11](../guide/chapter-11.md) |
| Đóng gói và hướng dẫn cài đặt | Mục 9 | [Chương 12](../guide/chapter-12.md) |
| Demo, tiêu chí chấm và sản phẩm phải nộp | Mục 9 | [Chương 13](../guide/chapter-13.md) |

## Điểm khác giữa guide và PRD

- **Dữ liệu đánh giá.** Guide yêu cầu dữ liệu thật. MVP dùng 30 tài liệu giả lập, nên báo cáo phải ghi rõ dữ liệu là giả lập và không suy rộng kết quả ra toàn doanh nghiệp.
- **Thời gian.** Guide đi theo lộ trình 6 tuần. MVP đi theo kế hoạch 7 ngày ở mục 9 của PRD.
