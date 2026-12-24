# Nguồn tham khảo cho thiết kế

Đọc ngày 25/12/2026. Bảng này ghi mỗi nguồn làm gì, KnowledgeGuard đã theo điểm nào và chưa theo điểm nào. Không có code nào được chép từ các nguồn này.

| Nguồn | Làm gì | KnowledgeGuard |
|---|---|---|
| [CLASH](https://arxiv.org/abs/2611.36774), bài báo nhận đăng tại ICAART 2027 | Tìm mâu thuẫn giữa nhiều tài liệu chính sách theo hai bước: chọn cặp, rồi LLM xác minh. Một trong các bộ dữ liệu là 100 chính sách nhân sự của chính quyền địa phương | Cùng cách chia hai bước. Chưa gửi kèm các điều khoản liền kề |
| [COHERA](https://github.com/MedSahbiBenKalia/document-incoherence-detection), bản thử nghiệm | Dùng đồ thị phụ thuộc để chọn cặp điều khoản đáng so. Mỗi kết luận phải có hai trích dẫn nguyên văn | Đã theo hai điểm: chọn cặp trước khi gọi model, và khóa duyệt khi trích dẫn không khớp. Chưa có đồ thị |
| [jev-lint](https://github.com/vayungodara/jev-lint) | Tìm mâu thuẫn và nội dung cũ trong kho Markdown, có trần ngân sách và báo cáo kèm bằng chứng | Đã theo: trần ngân sách cho mỗi lượt, và lưu câu trả lời để không trả tiền hai lần. Chưa báo trước chi phí ước tính |
| [schism](https://github.com/ChrisJDiMarco/schism) | Ghép các câu có từ khóa chung, chấm độ giống, rồi mới đưa cho LLM | Rà soát toàn kho cũng ghép theo chủ đề và từ chung trước |
| [CLAIRE](https://github.com/stanford-oval/inconsistency-detection), EMNLP 2025 | Agent tìm nội dung trái nhau trong Wikipedia, tự tìm thêm bằng chứng rồi viết báo cáo cho người đọc | Bộ đối chiếu LLM cũng được tìm thêm ngữ cảnh, và con người quyết định cuối cùng |

## Việc đáng thử tiếp

**Gửi kèm điều khoản liền kề.** CLASH đưa cho bước xác minh năm điều khoản trước và năm điều khoản sau mỗi đoạn. Nhóm tác giả cho biết phần cải thiện đến từ ngữ cảnh này, chủ yếu nhờ bớt báo nhầm. KnowledgeGuard chưa làm vì tập `dev` đã đạt 6/6 nên không đo được lợi ích, và không được chỉnh theo 12 cặp thật. Cần bộ đánh giá mới trước khi thử.

Các con số trong nguồn đo trên dữ liệu của họ. Không dùng chúng để nói về độ chính xác của KnowledgeGuard.
