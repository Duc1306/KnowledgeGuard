# Kế hoạch cho người dùng thật thử

Buổi thử trả lời hai câu hỏi trong PRD: dùng KnowledgeGuard có bớt được ít nhất 30% số phút rà soát không, và có bỏ sót nhiều hơn cách đọc thủ công không.

Mỗi người cần khoảng 60 phút. Nên có từ 3 đến 5 người làm HR hoặc từng quản lý sổ tay nhân viên.

## Chuẩn bị

1. Chạy `KnowledgeGuard.cmd`, chọn `1` để dùng tài liệu giả lập, rồi nạp lại kho giả lập trước mỗi người.
2. In hoặc mở sẵn các tài liệu của hai nhóm dưới đây.
3. Không cho người tham gia xem bảng đáp án ở cuối trang.

| | Nhóm A: làm việc từ xa | Nhóm B: công tác phí |
|---|---|---|
| Chính sách mới | `data/updates/dev/HR-02.md` | `data/updates/dev/CT-02.md` |
| Ngày kiểm tra | 04/01/2027 | 08/02/2027 |
| Tài liệu cần rà soát | HR-01, HB-04, FAQ-HN, FAQ-DN, OB-REMOTE | CT-01, HB-07, FAQ-CT, KT-CT, OB-CT |
| Số chỗ cần báo | 3 | 3 |

Các tài liệu cần rà soát nằm trong `data/docs/dev/`.

## Cách chia lượt

Mỗi người làm cả hai cách, mỗi cách một nhóm tài liệu. Đổi thứ tự giữa các người để việc quen tay không làm lệch kết quả.

| Người | Lượt đầu | Lượt sau |
|---|---|---|
| 1 | Nhóm A, thủ công | Nhóm B, KnowledgeGuard |
| 2 | Nhóm B, KnowledgeGuard | Nhóm A, thủ công |
| 3 | Nhóm B, thủ công | Nhóm A, KnowledgeGuard |
| 4 | Nhóm A, KnowledgeGuard | Nhóm B, thủ công |

## Các bước với mỗi người

1. Nói: "Chúng tôi thử công cụ, không kiểm tra bạn. Hãy nói ra điều bạn đang nghĩ."
2. Cho người tham gia 5 phút xem [hướng dẫn cho HR](HUONG-DAN-HR.md).
3. Lượt thủ công: đưa chính sách mới và các tài liệu của nhóm. Yêu cầu ghi ra mọi chỗ cần sửa hoặc cần hỏi lại. Với mỗi chỗ, họ ghi ba thứ: đoạn nào, vì sao, và quyết định (sửa, hỏi lại hoặc giữ). Bấm giờ từ lúc bắt đầu đọc đến khi ghi xong quyết định cuối.
4. Lượt dùng công cụ: yêu cầu tải chính sách mới lên, quét và quyết định từng cảnh báo. Họ cũng phải nêu đoạn, lý do và quyết định cho từng chỗ. Bấm giờ từ lúc mở trang tải lên đến khi quyết định xong cảnh báo cuối.
   Cả hai cách dừng đồng hồ ở cùng một mốc: đã quyết định xong, chưa sửa tài liệu. Nếu họ tải bản nháp hoặc sửa file, bấm giờ riêng phần đó.
5. Không chỉ cách làm. Chỉ giúp khi họ đứng yên quá 2 phút, và ghi lại lần giúp đó.
6. Hỏi năm câu và ghi nguyên văn câu trả lời:
   - "Chỗ nào làm bạn khó hiểu?"
   - "Bạn có tin kết luận của công cụ không, vì sao?"
   - "Bạn dựa vào đâu để tin tài liệu này có thẩm quyền?"
   - "Khi màn hình báo không còn cảnh báo, bạn nghĩ hệ thống đã đọc được bao nhiêu tài liệu?"
   - "Tuần sau bạn có dùng lại không?"
7. Hỏi mức tự tin sau mỗi lượt: "Từ 1 đến 5, bạn chắc đến đâu là đã tìm hết?"

## Phiếu ghi

| Người | Cách làm | Nhóm | Số phút | Số chỗ tìm đúng (trên 3) | Số chỗ phải hỏi thêm | Số chỗ báo nhầm | Số phút xử lý báo nhầm | Số lần phải giúp | Tự tin (1 đến 5) | Phút tạo bản sửa, nếu có |
|---|---|---|---|---|---|---|---|---|---|---|
| | Thủ công | | | | | | | | | |
| | KnowledgeGuard | | | | | | | | | |

Ghi nguyên văn câu trả lời của người tham gia ở một trang riêng. Dùng "Người 1", "Người 2" thay cho tên thật.

## Đọc kết quả

- Tính tổng số phút của mỗi cách trên tất cả mọi người. Mức giảm bằng `(thủ công - KnowledgeGuard) / thủ công`.
- Tính thêm mức giảm của từng người rồi lấy trung vị. Nếu con số này khác xa mức giảm chung, một người đang chi phối kết quả.
- Báo số chỗ tìm đúng dạng tử số và mẫu số, ví dụ 8/9, riêng cho từng cách.
- Nếu công cụ nhanh hơn nhưng bỏ sót nhiều hơn, mục tiêu chưa đạt.
- Nếu ai đó nghĩ "không còn cảnh báo" nghĩa là mọi tài liệu đã được đọc, hoặc không biết vì sao một tài liệu là nguồn chuẩn, hãy ưu tiên sửa màn hình đó trước.
- Nêu rõ số người tham gia. Với 3 đến 5 người, kết quả chỉ là gợi ý, chưa phải bằng chứng chắc chắn.

Hai nhóm tài liệu này rất ngắn và bộ luật đã được viết khi xem chúng. Vì vậy số chỗ tìm đúng của công cụ ở đây sẽ đẹp hơn thực tế. Buổi thử này chủ yếu đo thời gian và xem người dùng vướng ở đâu.

Nếu công ty cho phép, làm thêm một lượt với tài liệu thật. Chọn một chính sách vừa đổi và 5 đến 10 tài liệu liên quan. Người phụ trách ghi ra các chỗ sai trước khi chạy công cụ.

## Đáp án cho người điều phối

| Nhóm | Chỗ cần báo | Vì sao |
|---|---|---|
| A | HB-04, Mục 4.2 | Còn ghi mức cũ |
| A | FAQ-HN, Câu 8 | Ghi 3 ngày, khác cả mức cũ lẫn mức mới |
| A | OB-REMOTE, Trang 2 | Không ghi áp dụng cho ai, ở đâu |
| B | HB-07, Mục 7.1 | Còn ghi 300.000 đồng mỗi ngày |
| B | FAQ-CT, Câu 2 | Ghi hạn 10 ngày, khác cả mức cũ lẫn mức mới |
| B | OB-CT, Trang 2 | Không ghi loại chuyến đi và nhóm nhân viên |

Chỗ khác được báo là báo nhầm, trừ khi người điều phối đọc lại và thấy đúng.
