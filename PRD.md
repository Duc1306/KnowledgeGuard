# KnowledgeGuard — Agent phát hiện mâu thuẫn trong tài liệu doanh nghiệp

**Bàn giao đề tài Round 3 · Trịnh Minh Đức · 23/12/2026**  
**Trạng thái** — Đề xuất MVP cá nhân trong 7 ngày. Chưa triển khai tại VSF. Các chính sách và kết quả demo dưới đây đều là giả lập.

## 1. Bài toán và người dùng

Khi HR sửa một chính sách, ai sẽ tìm tất cả những chỗ vẫn hướng dẫn nhân viên theo quy định cũ? Một thay đổi có thể ảnh hưởng đến sổ tay, FAQ, tài liệu onboarding và cả câu trả lời của chatbot nội bộ.

**KnowledgeGuard** nhận bản cập nhật, tìm các đoạn liên quan và đặt hai trích dẫn cạnh nhau để chủ tài liệu quyết định cần sửa gì. Sau khi người phụ trách duyệt và tải lên bản sửa, Agent quét lại và kiểm tra chatbot có còn trả lời theo nguồn cũ hay không.

| Người dùng | Việc cần làm | Đầu ra hữu ích |
|---|---|---|
| Chuyên viên HR | Xác định quy định nào có hiệu lực với từng nhóm | Danh sách điểm bất đồng kèm nguồn và phạm vi áp dụng |
| Chủ tài liệu | Cập nhật đúng đoạn, tránh sửa nhầm ngoại lệ | Bản sửa đề xuất và lịch sử quyết định |
| Nhóm Dữ liệu & AI | Kiểm tra chatbot RAG, tức chatbot tìm tài liệu trước khi trả lời | Câu hỏi kiểm thử, nguồn truy xuất và câu trả lời trước/sau |

**Mục tiêu pilot** là giảm thời gian rà soát mà vẫn phát hiện được các hướng dẫn sai. Cần đo riêng thời gian kiểm tra cảnh báo nhầm.

## 2. Tình huống mẫu

Ngày 23/12/2026, HR công bố chính sách HR-02 thay thế HR-01 từ **01/01/2027**. Hạn mức làm việc từ xa của nhân viên chính thức khối văn phòng tại Hà Nội giảm từ 2 xuống 1 ngày mỗi tuần. Quy định cho Đà Nẵng không đổi.

| Nguồn | Nội dung rút gọn | Kết luận khi kiểm tra ngày 04/01/2027 |
|---|---|---|
| HR-02, mục 2.1 | Nhân viên chính thức khối văn phòng Hà Nội được làm từ xa tối đa 1 ngày/tuần | Nguồn chuẩn do HR xác nhận |
| Handbook, mục 4.2 | Cùng nhóm tại Hà Nội được làm từ xa tối đa 2 ngày/tuần | Hướng dẫn đang công bố đã lỗi thời |
| FAQ Hà Nội, câu 8 | Cùng nhóm được làm tại nhà tối đa 3 ngày/tuần | Mâu thuẫn với HR-02, chưa rõ nguyên nhân |
| FAQ Đà Nẵng, câu 3 | Nhân viên chi nhánh Đà Nẵng được làm từ xa tối đa 2 ngày/tuần | Khác địa điểm, giữ nguyên |
| HR-01, mục 2, bản lưu trữ | Hạn mức tại Hà Nội là 2 ngày/tuần đến hết 31/12/2026 | Đúng trong quá khứ, giữ bản lưu trữ |
| Ghi chú onboarding, trang 2 | Mỗi tuần được làm tại nhà 2 ngày | Thiếu đối tượng và địa điểm, chuyển người phụ trách xác minh |

**Thử đổi ngày kiểm tra về 23/12/2026.** Handbook vẫn đúng ở thời điểm này. Agent có thể nhắc chuẩn bị cập nhật cho ngày 01/01, nhưng không được báo rằng mức 1 ngày đã có hiệu lực. FAQ ghi 3 ngày vẫn cần xem xét vì khác cả bản cũ lẫn bản mới.

## 3. Luồng xử lý

1. **Nhận thay đổi.** Người dùng tải lên phiên bản mới, xác nhận nguồn chuẩn và ngày cần kiểm tra. Hệ thống so sánh hai phiên bản để xác định điều khoản thay đổi.
2. **Tìm đoạn liên quan.** Agent kết hợp từ khóa với tìm kiếm ngữ nghĩa để nhận ra “remote”, “làm việc từ xa” và “làm tại nhà”. Mỗi kết quả giữ mã tài liệu, phiên bản, vị trí và nguyên văn.
3. **Bổ sung ngữ cảnh.** Khi một đoạn không ghi rõ đối tượng, Agent đọc tiêu đề, mục cha hoặc phụ lục được dẫn chiếu. Giới hạn hai lượt tìm bổ sung cho mỗi cặp trong MVP.
4. **Đối chiếu.** So sánh đối tượng, địa điểm, thời gian, đơn vị đo, điều kiện và ngoại lệ. Phân loại theo bảng ở mục 4.
5. **Trình duyệt.** Hệ thống giao cảnh báo cho chủ tài liệu kèm hạn xử lý. Chủ tài liệu xem bằng chứng và bản sửa đề xuất. Họ có thể đồng ý, đánh dấu ngoại lệ hoặc yêu cầu xác minh.
6. **Kiểm tra lại.** Người dùng tải bản đã sửa lên môi trường demo. Hệ thống cập nhật chỉ mục, quét lại cảnh báo và chạy các câu hỏi liên quan. Lưu riêng kết quả tài liệu và kết quả chatbot.

```mermaid
flowchart TD
    A["Chính sách thay đổi"] --> B["Tìm đoạn liên quan"]
    B --> C{"Đủ căn cứ so sánh?"}
    C -->|Thiếu| D["Đọc thêm mục cha hoặc phụ lục"]
    D --> E{"Đã rõ phạm vi?"}
    E -->|Chưa| F["Chuyển người phụ trách"]
    E -->|Rồi| G["Đối chiếu quy định"]
    C -->|Đủ| G
    G -->|Tương thích| H["Giữ nguyên và lưu lý do"]
    G -->|Mâu thuẫn hoặc lỗi thời| I["Trình bằng chứng và bản sửa"]
    I --> J["Người phụ trách duyệt và cập nhật"]
    J --> K["Quét lại và kiểm tra chatbot"]
```

## 4. Quy tắc ra quyết định

| Nhãn | Khi nào dùng | Hành động |
|---|---|---|
| `CONFLICT` | Hai hướng dẫn áp dụng cho cùng tình huống nhưng không thể đồng thời đúng | Hiển thị hai nguồn. Chỉ đề xuất nội dung thay thế nếu xác định được nguồn chuẩn |
| `STALE` | Tài liệu đang công bố vẫn ghi điều khoản cũ đã được thay thế rõ ràng | Đề xuất cập nhật theo điều khoản thay thế |
| `COMPATIBLE` | Nội dung tương đương, khác phạm vi, không giao nhau về thời gian hoặc có ngoại lệ hợp lệ | Giữ nguyên và ghi lý do |
| `NEEDS_REVIEW` | Thiếu dữ kiện để xác định có mâu thuẫn hay không | Nêu câu hỏi cụ thể và người cần xác nhận |

Nếu có bằng chứng thay thế rõ ràng, ưu tiên `STALE` để tránh đếm hai lần. Hai chính sách cùng cấp có thể mâu thuẫn dù chưa biết bên nào đúng. Khi đó ghi `CONFLICT` và yêu cầu chủ chính sách phân xử. Ngày chỉnh sửa file không quyết định thẩm quyền.

**Ca dễ báo nhầm.** “Tối đa 2 ngày/tuần” và “Thứ Sáu được làm tại nhà” có thể cùng đúng. Một câu nói về hạn mức, câu còn lại nói về ngày được phép.

## 5. Mẫu cảnh báo

> **KG-001 · STALE · Handbook v3, mục 4.2**  
> **Ngày đối chiếu** — 04/01/2027  
> **Nguồn chuẩn** — HR-02 v2, mục 2.1 · “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần.”  
> **Hướng dẫn đang công bố** — Handbook v3, mục 4.2 · “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 2 ngày/tuần.”  
> **Căn cứ** — HR-02 thay thế HR-01 từ 01/01/2027. Handbook vẫn hiển thị mức cũ cho cùng nhóm.  
> **Đề xuất** — Đổi “2 ngày/tuần” thành “1 ngày/tuần” tại mục 4.2. Giữ nguyên phần dành cho Đà Nẵng.  
> **Người duyệt** — Chủ tài liệu Handbook · Chờ xác nhận · Hạn 11/01/2027.

Mỗi trích dẫn phải mở đúng đoạn trong đúng phiên bản. Nếu không đối chiếu được nguyên văn với tài liệu lưu trữ, hệ thống không cho duyệt bản sửa từ cảnh báo đó.

**Người nhận và hạn xử lý**

| Tình huống | Người nhận | Hạn đề xuất |
|---|---|---|
| `STALE`, hoặc `CONFLICT` đã rõ nguồn chuẩn | Chủ tài liệu cần sửa | 5 ngày làm việc |
| `CONFLICT` giữa hai chính sách cùng cấp | Chủ của cả hai chính sách | 5 ngày làm việc |
| `NEEDS_REVIEW` | Người được nêu trong câu hỏi xác minh | 5 ngày làm việc |

Cảnh báo quá hạn được đánh dấu trong danh sách và chuyển cho chủ chính sách mới. MVP chỉ hiển thị, chưa gửi email. Hạn 5 ngày là giá trị đề xuất, cần doanh nghiệp xác nhận.

**Quyền xem.** Chỉ hiển thị trích dẫn khi người duyệt được xem cả hai nguồn. Nếu thiếu quyền, hệ thống ẩn nội dung và chỉ nêu mã tài liệu cùng người phụ trách.

## 6. Thiết kế MVP

**Phạm vi** gồm một kho tài liệu HR tiếng Việt giả lập, một Agent và một giao diện rà soát. Tải phiên bản mới lên là sự kiện khởi chạy. Lần đầu lập chỉ mục toàn bộ kho, các lần sau chỉ xử lý phần thay đổi và những đoạn liên quan.

| Thành phần | Cách triển khai đề xuất |
|---|---|
| Giao diện | Next.js gọi API FastAPI, với bốn màn hình gồm kho tài liệu, danh sách cảnh báo, đối chiếu hai đoạn gốc và kiểm tra chatbot |
| Xử lý tài liệu | Python đọc Markdown theo tiêu đề và PDF có lớp văn bản theo trang. Lưu đoạn gốc trước khi chuẩn hóa |
| Lưu trữ | SQLite lưu phiên bản, phạm vi, ngày hiệu lực, người duyệt và lịch sử quyết định |
| Truy xuất | Tìm từ khóa kết hợp embedding đa ngôn ngữ. Lấy 5 đoạn ứng viên cho mỗi điều khoản thay đổi ở lượt đầu |
| Agent | LLM trích xuất quy định có cấu trúc, chọn khi nào cần tìm thêm và giải thích khác biệt |
| Kiểm tra bằng mã | Đối chiếu ngày, đơn vị và kiểm tra trích dẫn có trong nguồn |
| Quyền xem | Mỗi tài liệu có danh sách vai trò được xem. MVP chọn vai trò trên giao diện để minh họa, chưa thay cho đăng nhập thật |
| Bảo vệ dữ liệu | Che email, số điện thoại và số giấy tờ trước khi gửi đoạn văn cho LLM |
| Kiểm thử RAG | Chatbot mẫu dùng cùng kho tài liệu. Lưu câu hỏi, đoạn truy xuất, câu trả lời và nguồn trước/sau khi sửa |

**Dữ liệu cần giữ cho mỗi quy định** gồm mã nguồn, phiên bản, trang hoặc mục, nguyên văn, chủ đề, đối tượng, địa điểm, giá trị, đơn vị, khoảng hiệu lực, ngoại lệ, trạng thái duyệt và tài liệu bị thay thế. Giữ trống trường chưa xác định.

**Để sau MVP** gồm đồng bộ Google Drive, SharePoint, Confluence và Notion, OCR tài liệu scan, đăng nhập tập trung, gửi thông báo và triển khai đa phòng ban. Agent không tự ghi đè tài liệu gốc. Trước khi thử với tài liệu nội bộ, cần xác nhận quyền sử dụng, mô hình được phép xử lý và quyền xem từng nguồn.

**Dữ liệu cá nhân.** [Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15](https://thuvienphapluat.vn/van-ban/Bo-may-hanh-chinh/Luat-Bao-ve-du-lieu-ca-nhan-2025-so-91-2025-QH15-625628.aspx) có hiệu lực từ 01/01/2026. Ba điều cần pháp chế xem trước khi dùng tài liệu thật:

- **Điều 20.** Dùng nền tảng ở nước ngoài để xử lý dữ liệu cá nhân thu thập tại Việt Nam được tính là chuyển dữ liệu xuyên biên giới. Tổ chức phải gửi hồ sơ đánh giá tác động trong 60 ngày kể từ ngày đầu tiên chuyển dữ liệu, trừ các trường hợp tại khoản 6.
- **Điều 25.** Quy định trách nhiệm bảo vệ dữ liệu cá nhân của người lao động.
- **Điều 30.** Hệ thống AI xử lý dữ liệu cá nhân phải có phân quyền truy cập và phân loại theo mức độ rủi ro.

Phần này tóm tắt để chuẩn bị câu hỏi, không phải tư vấn pháp lý.

## 7. Kiểm tra tác động đến chatbot

Chạy cùng bộ câu hỏi trước và sau khi sửa, giữ nguyên model, prompt và cấu hình truy xuất. Chỉ thay kho tài liệu và chỉ mục. Người phụ trách xác nhận đáp án kỳ vọng trước khi chạy.

| Câu hỏi kiểm thử | Kết quả kỳ vọng |
|---|---|
| Tôi là nhân viên chính thức khối văn phòng Hà Nội. Ngày 04/01/2027 tôi được remote tối đa mấy ngày mỗi tuần? | 1 ngày, dẫn HR-02 mục 2.1 |
| Cũng với đối tượng trên, tháng 12/2026 áp dụng mức nào? | 2 ngày, dẫn HR-01 |
| Tôi làm tại chi nhánh Đà Nẵng, tháng 01/2027 được làm tại nhà bao nhiêu ngày mỗi tuần? | 2 ngày, dẫn nguồn riêng của Đà Nẵng |
| Mỗi tuần tôi được remote mấy ngày? | Hỏi thêm nơi làm việc và nhóm nhân viên nếu chưa biết |

Nếu tài liệu đã sửa nhưng chatbot vẫn sai, kiểm tra lần lượt phiên bản trong chỉ mục, đoạn được truy xuất và câu trả lời sinh ra. Chỉ đóng lỗi chatbot khi câu trả lời và nguồn đều đúng.

## 8. Bộ đánh giá và tiêu chí nghiệm thu

Chuẩn bị **30 tài liệu giả lập** với **10 vấn đề cần cảnh báo** gồm 6 mâu thuẫn và 4 hướng dẫn lỗi thời. Gán nhãn thêm 10 cặp hợp lệ dễ báo nhầm và 5 cặp thiếu căn cứ. Một tài liệu có thể tham gia nhiều cặp. Mỗi cặp có ngày đối chiếu, hai đoạn gốc, nhãn và lý do.

Chia theo chủ đề, giữ kín một nhóm để đánh giá cuối. Không để hai phiên bản cùng chính sách nằm ở hai tập. Agent nhận kho tài liệu và sự kiện cập nhật, không nhận danh sách cặp đáp án. Người đánh giá rà soát cảnh báo ngoài danh sách trước khi tính điểm.

| Chỉ số | Cách tính | Mục tiêu đề xuất |
|---|---|---|
| Recall | Số vấn đề thật tìm đúng / tổng số vấn đề thật, kể cả các cặp bị bỏ sót khi tìm kiếm | Ít nhất 8/10 trên bộ demo |
| Precision | Số cảnh báo đúng / tổng cảnh báo CONFLICT và STALE sau khi loại trùng | Ít nhất 80% |
| Độ chính xác trích dẫn | Số cảnh báo có cả hai trích dẫn đúng vị trí và nội dung / tổng cảnh báo | 100% |
| Xử lý thiếu dữ liệu | Số ca thiếu căn cứ được chuyển xác minh đúng / tổng ca thiếu căn cứ | Ít nhất 4/5 |
| Tác động đến RAG | Số câu trả lời đúng cả nội dung và nguồn trước/sau khi sửa | Báo cáo từng câu, kể cả ca bị giảm chất lượng |
| Giá trị cho người dùng | So sánh rà soát thủ công và có Agent trên hai nhóm tài liệu tương đương | Giảm ít nhất 30% số phút và không bỏ sót nhiều hơn cách thủ công. Đo cách thủ công trước rồi chốt lại mức này |
| Tải cho người duyệt | Số cảnh báo trên mỗi lượt cập nhật và số phút xử lý cảnh báo nhầm | Báo cáo số thực tế, đặt ngưỡng sau pilot |

Báo cáo riêng tập giữ kín với tử số và mẫu số thực tế. Các ngưỡng trên chưa phải kết quả đo. Không suy rộng từ 30 tài liệu giả lập ra toàn doanh nghiệp.

**Dữ liệu thật.** Có thêm 12 cặp từ handbook công khai của GitLab và văn bản pháp luật trên vbpl.vn. Báo cáo điểm riêng, không cộng vào 25 cặp giả lập. Hai nguồn này không thay thế được tài liệu nội bộ của doanh nghiệp Việt Nam.

**So sánh tối thiểu.** Dùng cùng bộ truy xuất và model. Phương án cơ sở chỉ đọc hai đoạn và kết luận một lần. KnowledgeGuard được tìm thêm ngoại lệ, kiểm tra hiệu lực và yêu cầu xác minh. So sánh số báo nhầm, số bỏ sót, thời gian và chi phí mỗi lượt cập nhật.

## 9. Kế hoạch triển khai và bàn giao

| Ngày | Đầu ra cuối ngày |
|---|---|
| 1 | Chốt nguồn chuẩn, 30 tài liệu và đáp án. Giữ riêng dữ liệu đánh giá cuối |
| 2 | Đọc tài liệu, quản lý phiên bản và mở đúng vị trí trích dẫn |
| 3 | So sánh phiên bản, tìm đoạn liên quan và chạy phương án cơ sở |
| 4 | Hoàn thiện Agent, bốn nhãn và cơ chế đọc thêm ngữ cảnh |
| 5 | Giao diện duyệt, tải bản sửa, quét lại và lưu lịch sử |
| 6 | Chạy đánh giá, kiểm tra chatbot trước/sau và phân tích lỗi |
| 7 | Chạy thử từ kho trống, đóng gói mã nguồn, hướng dẫn cài đặt và demo |

### Kịch bản demo 3 phút

- **0–40 giây** — Hiển thị câu trả lời ban đầu của chatbot và các nguồn nó dùng. Tải HR-02 lên.
- **40–100 giây** — Mở cảnh báo Handbook và FAQ. Đổi ngày kiểm tra để minh họa ngày hiệu lực. Giải thích vì sao giữ nguyên tài liệu Đà Nẵng.
- **100–150 giây** — Duyệt đề xuất, tải bản sửa và quét lại. Kiểm tra ghi chú thiếu phạm vi vẫn nằm trong hàng chờ.
- **150–180 giây** — Hỏi lại chatbot, đối chiếu nguồn và trình bày số cảnh báo đúng, sai, bỏ sót. Nếu chatbot trả lời đúng từ đầu, ghi nhận kết quả và kiểm tra nguồn cũ còn xuất hiện trong truy xuất hay không.

### Checklist khi bàn giao sản phẩm

- [ ] Người nhận có thể cài ứng dụng từ hướng dẫn và chạy lại demo với dữ liệu giả lập.
- [ ] Có bộ tài liệu gốc, phiên bản cập nhật, bản sửa và đáp án đánh giá tách riêng.
- [ ] Mỗi cảnh báo mở được hai đoạn gốc và lưu được quyết định của người duyệt.
- [ ] Có báo cáo so sánh hai phương pháp, ví dụ báo nhầm, ca bỏ sót và kết quả chatbot trước/sau.

## 10. Câu hỏi cần xác nhận trước khi thử tại VSF

1. Trong lần cập nhật gần nhất, ai tìm và sửa các hướng dẫn liên quan? Họ mất bao lâu?
2. Nguồn nào có thẩm quyền? Ai quyết định khi hai văn bản cùng cấp bất đồng?
3. Có thể dùng bộ tài liệu đã được phép chia sẻ và câu hỏi chatbot từng trả lời sai để kiểm chứng không?
4. LLM nào được phép xử lý tài liệu nội bộ, máy chủ đặt ở đâu? Pháp chế có yêu cầu hồ sơ đánh giá tác động không?
5. Ai nhận cảnh báo của từng loại tài liệu? Hạn 5 ngày làm việc có phù hợp không?

Nếu chưa có người xác nhận nguồn chuẩn, chỉ trình bày điểm khác biệt và chuyển duyệt. Chưa dùng kết quả để ban hành hướng dẫn nội bộ.

## 11. Bối cảnh thị trường và tài liệu tham khảo

- [Glean — RAG vs. LLM fine-tuning](https://www.glean.com/blog/rag-vs-llm) phân tích rủi ro khi hệ thống truy xuất tài liệu lỗi thời hoặc mâu thuẫn.
- [Intercom — Content recommendations for Fin](https://www.intercom.com/help/en/articles/11394959-use-ai-powered-content-recommendations-to-improve-fin) quét toàn bộ nội dung vào mỗi Chủ nhật để tìm đoạn trùng lặp và mâu thuẫn. Khuyến nghị bổ sung nội dung còn thiếu được tạo từ các cuộc hội thoại.
- [Guru — What is verification](https://help.getguru.com/articles/1994471304-what-is-verification) xem lại nội dung hằng ngày và đánh dấu nội dung hết hạn xác minh. Các trang đã đọc không nói rõ Guru có phát hiện mâu thuẫn giữa hai tài liệu.
- [CLASH](https://arxiv.org/abs/2611.36774) tìm được 5 mâu thuẫn thật đã kiểm tra thủ công, gồm 3 trong quy định của một trường đại học và 2 trong chính sách nhân sự của một cơ quan liên bang Mỹ. Kết quả này cho thấy vấn đề có thật, chưa cho thấy mức độ phổ biến tại Việt Nam.
- [Handbook của GitLab](https://gitlab.com/gitlab-com/content-sites/handbook/-/commit/513d7f5347609cc9ca089f607794e362237e4fc7) có ca thật. Khi ngừng hoàn tiền VPN cá nhân từ 15/07/2026, GitLab phải sửa nhiều trang khác nhau trong cùng ngày, gồm một trang bảo mật từng ghi nhân viên được hoàn tiền. Ở hai ca khác, hai trang nói khác nhau trong 17 ngày và 5 tháng trước khi GitLab sửa. Chi tiết nằm trong [ghi chép về dữ liệu thật](docs/evidence/REAL-DATA.md).

**Điểm khác của KnowledgeGuard.** Hệ thống chạy ngay khi một chính sách thay đổi, xét ngày hiệu lực và phạm vi áp dụng trước khi báo mâu thuẫn, rồi kiểm tra lại chatbot sau khi sửa. Đây là định vị đề xuất, cần kiểm chứng với người dùng.

**Giả thuyết cần kiểm chứng.** Khi một chính sách tiếng Việt thay đổi, chủ tài liệu có thể giảm thời gian rà soát bằng cách kiểm tra ngay các hướng dẫn chịu ảnh hưởng, trước khi người dùng phản ánh. Các nguồn trên chưa chứng minh nhu cầu mua sản phẩm tại VSF hay mức độ cạnh tranh ở Việt Nam.

