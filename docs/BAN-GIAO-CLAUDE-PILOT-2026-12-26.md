# KnowledgeGuard | Bàn giao cho Claude trước đợt thử nghiệm với HR

**Ngày 26/12/2026 · Bản đã xem `d5c041b` · Phạm vi đề xuất cho lần đầu là một nhóm HR, một kho và một máy chủ.**

## Quyết định cho chủ dự án

**Có thể cho 3–5 người thử trên dữ liệu giả lập. Chưa nên dùng kết quả tự đóng việc để xác nhận tài liệu thật đã đúng.** Trong lần kiểm tra này, một hướng dẫn sai vẫn giữ nguyên số tiền, chỉ đổi từ chữ số sang chữ viết, nhưng KnowledgeGuard lại đóng vụ việc. Đây là rủi ro lớn nhất cho HR vì sai sót biến mất khỏi hàng chờ.

Giữ FastAPI, Next.js, SQLite, bộ luật và hàng đợi hiện có. Dành đợt phát triển kế tiếp cho hai việc đầu trong bảng. Trong lúc đó vẫn có thể thử giao diện theo [kế hoạch với HR](THU-NGHIEM.md) và ghi lại chỗ người dùng hiểu nhầm. Sau khi sửa, thử lại bằng một nhóm tài liệu khác.

| Thứ tự | Điều vừa quan sát | Khi nào cần xử lý |
|---|---|---|
| KG-13 | Viết lại 500.000 thành “năm trăm nghìn” làm vụ việc chuyển sang đã giải quyết | Làm đầu tiên, trước khi tin kết quả quét lại |
| KG-14 | Không có cặp nào để đối chiếu nhưng màn hình báo không có đoạn trái chính sách | Cùng đợt đầu, trước khi dùng kết quả để báo cáo |
| KG-15 | Việc trở lại HR lần thứ hai nhưng số thông báo chưa đọc vẫn bằng 0 | Trước khi giao việc cho nhiều tài khoản |
| KG-16 | Việc đồng bộ chatbot đóng khi mới kiểm tra lại 1 trong 2 câu từng sai nguồn | Trước khi dùng chatbot của công ty để nghiệm thu |
| KG-17 | Một tác vụ hoàn thành với 4 cặp từ mô hình A và 6 cặp từ mô hình B | Trước khi dùng LLM cho tác vụ có thể chạy tiếp qua lần đổi cấu hình |

Năm mã trên là các việc mới đề xuất, **chưa sửa trong mã nguồn**. Phần cuối có bốn kiểm thử Python và một kiểm thử JavaScript đã tái hiện vấn đề. Chỉ KG-13 và KG-14 thuộc đợt đầu. Các mốc còn lại phụ thuộc tính năng thực sự bật.

### Nội dung có thể gửi ngay cho Claude

> Đọc `docs/BAN-GIAO-CLAUDE-PILOT-2026-12-26.md`, `docs/BAN-GIAO.md`, `docs/delivery-plan/AI-HANDOFF.md` và mục 4, 7, 8 của `PRD.md`. Xem `git status` và đối chiếu với HEAD hiện tại. Làm KG-13 trước rồi KG-14 trong hai thay đổi tách biệt. Với mỗi việc, đưa đúng ca tái hiện vào bộ test, chứng minh lỗi trên bản hiện tại, sửa tối thiểu, kiểm tra cả trường hợp phải giữ mở và được phép đóng. Thử quét trực tiếp, chạy nền và mở lại kết quả đã lưu. Ghi bằng chứng riêng cho từng mã trong `docs/evidence/`. Đọc `web/AGENTS.md` khi sửa giao diện. Báo bằng tiếng Việt các file đã đổi, lệnh và kết quả, phần chưa kiểm tra. Giữ nguyên thay đổi của người dùng. Chưa triển khai KG-15 đến KG-17 hoặc đổi hạ tầng trong đợt này.

Giữ cam kết bảo mật của dự án. Không đọc `.env`, kho thật, bộ giữ kín, phiếu chấm riêng hay tệp bàn giao cũ chứa đáp án. Dùng kho tạm và dữ liệu tổng hợp. Không đưa dữ liệu riêng lên Git. Không commit, push, triển khai, gửi thư hoặc gọi dịch vụ trả phí khi chưa được chủ dự án cho phép. Không sửa luật theo đáp án bộ giữ kín hoặc 12 cặp công khai rồi dùng chính các cặp đó để tuyên bố độ chính xác tăng.

## 1. Đánh giá lại hệ thống đang có

[Lộ trình ngày 25/12](../KnowledgeGuard-Danh-gia-va-lo-trinh-Enterprise-Agent.md) được viết trước nhiều thay đổi. Đã đối chiếu [bản bàn giao hiện hành](BAN-GIAO.md), [kiến trúc](delivery-plan/architecture.md), [vận hành](VAN-HANH.md), [tài liệu HR](HUONG-DAN-HR.md), mã nguồn, kiểm thử và [CI](../.github/workflows/kiem-tra.yml). Các điểm dưới đây đáng giữ.

| Năng lực | Phần đã có | Giới hạn ảnh hưởng tới quyết định |
|---|---|---|
| Tìm nơi bị ảnh hưởng | Đối chiếu theo ngày, truy xuất từ khóa và từ đồng nghĩa, đọc thêm ngữ cảnh, kiểm tra trích dẫn | Trích đúng nguyên văn vẫn có thể hiểu sai một mức tiền hoặc ngoại lệ |
| Xử lý đến khi sửa xong | Vụ việc nối nhiều lần quét, bằng chứng theo phiên bản, người duyệt, ngoại lệ có hạn, bản sửa Word, quét lại | Cần kiểm tra riêng quyết định đóng việc và lần việc quay lại HR |
| Chạy trong một đơn vị | Có chế độ máy chủ, tài khoản, quyền theo tài liệu, kiểm soát gửi ra ngoài, sao lưu và khôi phục | Chưa có bằng chứng vận hành thật tại doanh nghiệp. Tính năng nhiều phòng ban nên để tắt trong lần đầu |
| Tích hợp | Có thư mục đồng bộ, thông báo, bộ nối chatbot, theo dõi kỹ thuật và tác vụ nền | Chỉ bật từng kênh khi có người vận hành, ca thử và cách quay về thủ công |

### Kết quả đo tại máy lần này

| Phép đo | Kết quả | Hiểu đúng phạm vi |
|---|---|---|
| Bộ luật trên `dev`, tắt embedding | Đúng nhãn 15/15, phát hiện 6/6, chuyển xác minh 3/3, trích dẫn 6/6 | Dùng để phát hiện suy giảm trên dữ liệu đã biết |
| Truy xuất `dev` | 42 đoạn, 4 truy vấn khác nhau. Trong 5 kết quả đầu tìm thấy 14/14 cặp còn hiệu lực khi bật đồng nghĩa, 12/14 khi tắt | Chưa đủ bằng chứng để đầu tư bộ xếp hạng khác |
| Bộ luật trên 12 cặp công khai | Xét 12/12, đúng nhãn 3/12, tìm ra 2/5 lỗi nhưng nhầm loại cả 2, chuyển xác minh đúng 0/3 | [Script](../scripts/eval_real.py#L51) đưa sẵn hai đoạn cho bộ phán đoán. Phép đo này bỏ qua tìm kiếm. Chỉ nâng cấp tìm kiếm sẽ không giải quyết các lỗi đã thấy ở đây |
| Khôi phục trên một máy | Đạt. Kho giả lập 0,4 MB, 18 phiên bản, 5 cảnh báo, 3 quyết định. Khôi phục và đối chiếu 7,1 giây, API trả lời sau 22,5 giây | Một lượt đo khi máy còn chạy kiểm thử khác. Kho không có tác vụ nền dở. Chưa đo thời gian khắc phục sự cố thực tế |
| Kiểm thử sẵn có | Python chọn 15 file, 783 đạt, 1 bỏ qua do máy không cho tạo liên kết tượng trưng. Web 79/79 đạt. Ruff đạt cả kiểm tra lỗi và định dạng | Không chạy lại toàn bộ CI, bản dựng web hoặc luồng trình duyệt |
| Kiểm thử mới trong phụ lục | 4 ca Python và 1 ca JavaScript đều thất bại đúng tại điều kiện muốn bảo vệ | Các ca được chạy riêng. Chưa thêm vào bộ test chính |

**Bằng chứng lịch sử.** [Báo cáo MVP](evidence/MVP.md) ghi nhận trên 10 cặp giữ kín cũ, bộ luật phát hiện 2/4 lỗi, LLM 4/4 ở một lần chạy. Chỉ có bốn lỗi thật. Lần rà soát này không gọi LLM thật và không chạy lại tập đó.

**Đính chính nguồn điểm chatbot.** *Cập nhật tối 26/12: chủ dự án xác nhận đã tự chấm bảy câu này. Nhận định bên dưới rằng AI đã chấm là không đúng.* Phiếu ngày 26/12 gồm 7 câu, mỗi câu có hai trạng thái kho. Trong phiên này AI đã đọc và chấm 7/7 ở mỗi trạng thái theo đáp án có sẵn. Các câu đều đã đúng trước khi sửa nên không đo được mức cải thiện. Cả 14 dòng chỉ đại diện cho 7 câu hỏi khác nhau. [Bàn giao](BAN-GIAO.md), [Đã làm và sắp tới](DA-LAM-VA-SAP-TOI.md) và [MVP](evidence/MVP.md) có chỗ ghi người dùng chấm và AI chưa đọc. Khi cập nhật hồ sơ, ghi riêng kết quả AI chấm và chỉ ghi lượt người duyệt nếu có bằng chứng riêng. Giữ nguyên điểm lịch sử 7 đúng, 2 một phần, 1 sai trên 10 câu. Dùng bộ câu mới ngoài Git cho lần đánh giá độc lập tiếp theo.

## 2. Hai việc cần làm đầu tiên

### KG-13 · Giữ việc mở khi chưa xác minh được mức tiền

**Tái hiện qua API với tài liệu Markdown tự tạo, bộ luật và ngày đối chiếu 04/01/2027.** Câu mẫu là “Nhân viên chính thức được hưởng phụ cấp ăn 400.000 đồng mỗi ngày khi công tác trong nước.” Nạp POL v1 làm nguồn chuẩn và TGT v1 có cùng câu với mức 500.000 đồng. Cả hai có hiệu lực từ 01/01/2026. Quét POL tạo một cảnh báo. Thay TGT bằng v2 hiệu lực từ 02/01/2027 rồi quét lại TGT.

| Mức ở TGT v2 | Hệ thống hiện tại | Cần đạt |
|---|---|---|
| 500.000 hoặc 500 nghìn | Vẫn mở | Vẫn mở, giữ lịch sử |
| năm trăm nghìn | API trả `resolved=1`, không có mục chờ. Quét POL lần nữa trả một cặp `COMPATIBLE` | Báo `CONFLICT` nếu đọc chắc mức. Nếu chưa hiểu thì `NEEDS_REVIEW` với câu hỏi cụ thể, giữ việc mở |
| 400.000 | Đóng | Cho đóng nếu các điều kiện khác đã thỏa |
| bốn trăm nghìn | Đóng nhưng chưa có bằng chứng máy đã hiểu số | Chỉ đóng khi đã nhận ra cùng giá trị, đơn vị, kỳ tính và phạm vi |

Các biến thể trong bảng đã được thử bằng kho trong bộ nhớ. Riêng lỗi “năm trăm nghìn” còn được xác nhận qua `/api/documents`, `/api/scans`, `/api/rescans` và `/api/cases`.

**Vì sao xảy ra.** [units.py](../src/knowledgeguard/units.py#L281) trả về tập rỗng cho mức tiền viết bằng chữ trong ca trên. [rules_judge.py](../src/knowledgeguard/rules_judge.py#L171) có nhánh coi hai câu là hai khía cạnh khác nhau khi không so được mức. [verify.py](../src/knowledgeguard/verify.py#L73) chỉ kiểm tra chéo nhãn tương thích theo số khi cả hai phía đều tách ra số. [pipeline.rescan](../src/knowledgeguard/pipeline.py#L360) thấy không còn cảnh báo hoặc phần đọc thiếu nên cho đóng. File đọc đủ ký tự, vấn đề nằm ở hiểu giá trị.

**Cách sửa nhỏ nhất có ích**

1. Bổ sung ca kiểm thử cuối file vào nhóm `test_pipeline.py`. Thêm biến thể qua API và tác vụ nền. Đo trước khi sửa.
2. Với hai câu cùng quyền lợi, cùng phạm vi, có dấu hiệu nêu mức tiền nhưng một bên chưa phân tích được, yêu cầu xác minh. Hiển thị cụm gốc và hỏi “Mức phụ cấp trong bản sửa là bao nhiêu đồng mỗi ngày?”. Không đề xuất thay thế khi chưa chắc.
3. Bổ sung cách đọc số tiếng Việt có “trăm”, “linh/lẻ”, “nghìn/ngàn” theo từng nhóm có kiểm thử. Giữ dấu vết vị trí trong nguyên văn. Không đổi tất cả trường hợp thiếu số thành cảnh báo, vì nơi nộp đơn và hạn nộp có thể cùng đúng.
4. Kiểm tra riêng số và chữ trong cùng câu khác nhau, đồng/ngày so với đồng/chuyến, khác đối tượng, đổi vị trí câu, khoản phụ cấp bị bỏ hẳn và tài liệu đã thu hồi. Không chặn đóng những trường hợp hợp lệ đã có căn cứ.

**Nghiệm thu.** Cả hai đường quét cho cùng kết quả. Thay đổi hình thức viết mà giữ mức sai không làm mất việc. Sửa đúng mới đóng được. Không nhân đôi vụ việc hoặc thông báo khi quét lại. Chủ tài liệu vẫn thấy hai đoạn và đúng phiên bản. Chạy lại `test_units`, `test_rules_judge`, `test_verify`, `test_pipeline`, `test_cases`, `test_jobs` và ngưỡng `dev`.

### KG-14 · Cho HR biết máy thực sự đã kiểm tra những gì

**Đã tái hiện.** Với kho chỉ có POL v1 một điều khoản, [quét chính sách](../src/knowledgeguard/pipeline.py#L476) trả 0 cặp đánh giá. Các danh sách cảnh báo, tương thích, sắp áp dụng, chưa kiểm tra và đọc thiếu đều rỗng. [Hàm tóm tắt trên web](../web/lib/scan-summary.ts) hiện “Vào ngày 04/01/2027, không có đoạn nào trái với POL.” [Kiểm thử web hiện tại](../web/tests/scan-summary.test.ts) còn yêu cầu câu khẳng định này khi thiếu thông tin về số cặp.

**Đề xuất trải nghiệm**

| Trạng thái | Lời hiển thị và hành động |
|---|---|
| 0 cặp có thể so | “Chưa có đoạn khác để đối chiếu với POL.” Mời thêm sổ tay, FAQ hoặc chọn lại ngày |
| Có phần chưa kiểm tra | “Đã đối chiếu 8 trong 12 cặp tìm thấy. Còn 4 cặp cần kiểm tra.” Cho xem lý do và cách xử lý. Các số này chỉ minh họa |
| Cặp đã xét không có cảnh báo | “Trong 8 cặp đã đối chiếu, chưa thấy điểm trái với POL.” Tách riêng số ngoại lệ đã duyệt |
| Chỉ có thay đổi tương lai | Nêu ngày áp dụng và nút xem việc cần chuẩn bị. Đến ngày thì hiện yêu cầu quét lại |
| Kết quả cũ thiếu thống kê | “Chưa có số liệu về phạm vi quét.” Cho phép chạy lại |

**Hợp đồng cần thống nhất.** Đếm cặp đoạn duy nhất đã so thành công trong phạm vi hợp lệ, tách đối chiếu bản cũ với nguồn mới khỏi đối chiếu tài liệu khác. Tách lý do bỏ qua theo thiết kế, như câu chỉ nêu hiệu lực, khỏi lỗi mô hình, bị chặn, vượt hạn mức và chưa có ứng viên. Không dùng độ dài `unchecked` làm số cặp còn thiếu. Nếu chưa biết tổng số cặp liên quan thì chỉ ghi số đã kiểm tra. Mọi con số phải đúng với phạm vi người xem được phép biết.

Đi qua [ScanResult](../src/knowledgeguard/pipeline.py#L154), [scan_view và audit_view](../src/knowledgeguard/api.py#L1299), [lưu và mở lại kết quả nền](../src/knowledgeguard/job_results.py#L24), [hợp đồng web](../web/lib/contract.ts), [giải mã](../web/lib/decode.ts), [màn hình kết quả](../web/components/library/scan-report.tsx) và [mô tả API](delivery-plan/api.md). Cập nhật dữ liệu giả cho web. Dùng giá trị chưa biết cho kết quả cũ. Không cộng dồn số của lần chạy lại cùng cặp.

**Nghiệm thu.** Kiểm tra kho một tài liệu, hai tài liệu tương thích, chỉ có phiên bản cũ, một cặp bị chặn, quét dở, ngoại lệ, chỉ có thay đổi tương lai, kho có hai phòng ban. Kết quả trực tiếp và kết quả mở lại từ tác vụ phải nhất quán. Kiểm tra riêng phần tổng quan và Word. [Báo cáo hiện có](../src/knowledgeguard/report.py#L121) tổng hợp hàng chờ và có giải thích ở cuối. Đưa giới hạn phạm vi lên gần số tổng, tránh gán kết quả của một lần quét cho cả kho.

## 3. Ba việc cần làm trước khi bật tính năng tương ứng

### KG-15 · Báo lại khi cùng một việc mất người nhận lần nữa

**Đã tái hiện với tài khoản giả.** Chuyển việc cho Bình, khóa Bình, HR nhận một thông báo và đánh dấu đã đọc. Mở lại tài khoản, việc rời hàng HR. Khóa lần hai, việc quay về hàng HR nhưng số chưa đọc là 0. Bảng sự kiện chỉ có một lần `unattended`. HR vẫn tìm thấy việc nếu mở hàng chờ.

[Task.revision](../src/knowledgeguard/tasks.py#L70) chỉ đổi khi chuyển việc. [Desk._watch](../src/knowledgeguard/tasks.py#L412) chống trùng theo vụ việc, lần mở và lần chuyển. Khi người nhận mất rồi lấy lại khả năng xử lý, cả ba thành phần có thể không thay đổi. [Thông báo](../src/knowledgeguard/tasks_api.py#L184) dùng lại trạng thái đã đọc trước đó.

**Cách sửa.** Ghi nhận chuyển trạng thái có người xử lý → thiếu người → có người trở lại. Mỗi đợt thiếu người mới có một mã sự kiện mới, lưu cùng giao dịch với thông báo. Giữ `Task.revision` cho việc chống ghi đè khi hai người cùng chuyển. Tận dụng [outbox](../src/knowledgeguard/outbox.py#L59) đã có. Không đặt lại trạng thái đọc của thông báo cũ hoặc phát thêm thư sau mỗi lần kiểm tra. Cách chống lặp theo sự kiện phù hợp với [hướng dẫn về transactional outbox của AWS](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html).

**Nghiệm thu.** Hai đợt mất người đã được hệ thống quan sát tạo đúng hai sự kiện. Kiểm tra lặp và khởi động lại giữa cùng một đợt không làm tăng số thông báo. Thử cả đổi đơn vị, mất quyền xem và chuyển người. Giữ nguyên hạn. Xét lại quyền trước khi gửi. Dùng SMTP giả. Khi nâng cấp kho cũ, tránh gửi dồn lịch sử.

### KG-16 · Chỉ đóng việc chatbot khi mọi câu từng lỗi đều được xác nhận lại

**Đã tái hiện với chatbot HTTP giả trên máy.** A và B cùng dẫn phiên bản cũ. Kho ghi cả hai mã vào một việc. Đồng bộ nguồn, bỏ B khỏi bộ câu hỏi, chạy lại A và xác nhận A đúng. Việc có `closed_at` dù B chưa được kiểm tra lại.

[chat_sync._is_done](../src/knowledgeguard/chat_sync.py#L33) chỉ đòi phần giao giữa câu đã chạy và câu cần kiểm tra có ít nhất một phần tử, rồi kiểm tra các phần tử đó. [Kho](../src/knowledgeguard/store.py#L885) đã lưu hợp của các mã từng gặp lỗi. [Quy ước kết nối](KET-NOI-CHATBOT.md) yêu cầu mọi câu từng lỗi đều đạt.

**Cách sửa.** Kiểm tra bộ mã bắt buộc là tập con của các câu có mặt trong lượt mới nhất, không chấp nhận mã trùng. Giữ kiểm tra đúng đích, ngày, phiên bản nguồn hiện tại và người duyệt. Câu khác ngoài danh sách không được làm hỏng việc. Tiếp đó lưu phiên bản bộ câu hỏi hoặc dấu nhận diện nội dung để phát hiện mã cũ bị dùng cho câu mới. Câu đã loại phải có quyết định thay thế có lý do. Giao diện liệt kê “Còn thiếu B”.

**Nghiệm thu.** Chỉ A đúng, B vắng, B lỗi, B chưa chấm, B sai nguồn, ngày cũ hoặc thay câu dưới cùng mã đều giữ việc mở. Khi cả A và B được xác nhận đúng trong lượt phù hợp, đóng một lần. Không đổi trạng thái vụ việc tài liệu.

### KG-17 · Giữ nhất quán mô hình khi chạy tiếp tác vụ

**Đã tái hiện bằng hai máy khách LLM giả.** Tạo 5 tài liệu sinh 10 cặp. Giới hạn 4 lần gọi làm tác vụ tạm dừng. Mở lại cùng kho với tên mô hình khác, bấm chạy tiếp. Mô hình thứ hai chỉ nhận 6 cặp chưa làm. Tác vụ báo `done` với 10 cặp, không có cặp trùng giữa hai mô hình.

[Runner._run](../src/knowledgeguard/job_runner.py#L378) so tên bộ phán đoán, [LLMJudge](../src/knowledgeguard/llm_judge.py#L250) luôn có tên `llm`. [Khóa từng bước](../src/knowledgeguard/job_runner.py#L120) chưa phân biệt mô hình. Bộ nhớ đệm câu trả lời ở [llm_judge.py](../src/knowledgeguard/llm_judge.py#L368) đã phân biệt câu hỏi và mô hình, nhưng việc phát lại bước cũ diễn ra ở lớp khác.

**Cách sửa.** Lưu cấu hình tạo kết luận ngay khi xếp việc, gồm loại bộ phán đoán, nhà cung cấp, model, [mã băm prompt và schema hiện có](../src/knowledgeguard/llm_judge.py#L292), phiên bản luật và cấu hình truy xuất ảnh hưởng kết quả. Tránh lưu khóa và nội dung nhạy cảm. Tách ngân sách mỗi lượt ra khỏi cấu hình này. So trước khi dùng lại bước và trước khi ghi kết quả. Khi khác, tạm dừng trước lần gọi mới và cho người có quyền chọn tạo lượt mới. Giữ chi phí đã phát sinh cùng lịch sử phần cũ. Với tác vụ cũ dở dang thiếu thông tin, yêu cầu tạo lượt mới nếu không xác định được cấu hình.

**Nghiệm thu.** Đổi model hoặc prompt thì không gọi thêm và không gộp kết quả. Giữ model, chỉ tăng ngân sách thì tiếp tục đúng 6 cặp. Thử thay quyền hoặc phiên bản tài liệu trong lúc chờ để bảo toàn cơ chế hiện hữu. Kiểm tra cả `jobs.py`, `background_schema.py`, `job_runner.py`, `jobs_api.py`, web và nâng cấp kho cũ.

## 4. Bổ sung gì để dùng được trong một doanh nghiệp nhỏ?

Các mục dưới đây là đề xuất từ việc đọc mã và tài liệu vận hành. Chưa có sự cố sản xuất nào được quan sát. Có thể thực hiện thủ công nhiều bước trong những tuần đầu.

| Mốc | Việc tối thiểu và người phụ trách | Điều kiện qua mốc |
|---|---|---|
| Trước khi nhập tài liệu nội bộ | HR chọn một chính sách, 5–10 tài liệu liên quan đã được phép dùng, một người phân xử và người thay thế. IT tạo kho riêng, tài khoản cá nhân, xác nhận ai được đọc, hạn lưu và nơi để bản sao. Người phụ trách dữ liệu xác nhận nhà cung cấp được phép nếu muốn gửi ra ngoài | Danh sách tài liệu, nhóm được xem, thời gian giữ và người chịu trách nhiệm đã rõ. Không nhập hồ sơ cá nhân, bảng lương hay thông tin sức khỏe vào lần thử đầu |
| Trước khi nhiều người truy cập | Dùng chế độ máy chủ, HTTPS và đăng nhập theo [hướng dẫn vận hành](VAN-HANH.md). Đặt tệp SQLite trên đĩa cục bộ của máy chủ. Mặc định giữ `KG_JUDGE=rules`, `KG_OUTBOUND=off`, `KG_LANGFUSE=off`, `KG_EMBEDDINGS=off`. Để trống thư mục nguồn và thư mục ghi nháp. Kiểm tra cấu hình thực sự sau khởi động | HR và chủ tài liệu thử bằng tài khoản riêng. Kiểm tra cấp rồi thu hồi quyền xuyên suốt màn hình, tác vụ đã lưu, bản nháp và báo cáo. Cấu hình thử không phát sinh yêu cầu đến dịch vụ ngoài |
| Trước khi dựa vào hàng chờ hằng ngày | Sửa KG-15. Có người xem việc quá hạn, không người nhận và chính sách vừa tới ngày hiệu lực. Giao một người thay khi nghỉ | Mỗi việc mở có người xử lý hoặc HR chịu trách nhiệm điều phối. Mọi chính sách tới ngày đều có lượt đối chiếu hoặc lý do còn chờ |
| Trước khi bật LLM hoặc chatbot | Làm KG-17 hoặc KG-16 theo kênh dùng. Chọn dữ liệu, đích, ngân sách và người được phép dừng. Thử bằng dữ liệu giả trước | Chạy tình huống dừng gửi, lỗi mạng và hết ngân sách. Không gửi lại khi chưa cho phép. Biết chi phí theo lần cập nhật và số cặp còn thiếu |
| Trước khi vận hành thường xuyên | IT đặt lịch sao lưu, giữ bản sao ngoài máy có bảo vệ, kiểm tra tuổi bản sao, thử khôi phục và phân công người xử lý lỗi | Có biên bản phục hồi, đối chiếu quyền, công việc dở và thông báo. Đơn vị chấp nhận mức dữ liệu có thể mất và thời gian gián đoạn đã đo |

### Ba thay đổi vận hành đáng làm sớm

**Nhật ký quản trị tài khoản.** [accounts.py](../src/knowledgeguard/accounts.py#L353) và [accounts_api.py](../src/knowledgeguard/accounts_api.py#L140) đã có tạo, cập nhật, khóa và thu hồi phiên. Tài liệu vận hành xác nhận chưa có lịch sử thay đổi tài khoản. Ghi sự kiện cho cả API và lệnh quản trị, gồm người thực hiện, tài khoản bị tác động, giờ, hành động, vai/đơn vị/trạng thái trước và sau, kết quả. Không ghi mật khẩu, mã phiên, khóa, nội dung tài liệu. Giới hạn người xem và kiểm tra một lần thay đổi bị hủy giao dịch. Xem [OWASP về ghi nhật ký](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) và [kiểm tra quyền theo từng yêu cầu](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).

**Khôi phục có kiểm soát.** [Lệnh sao lưu](../src/knowledgeguard/maintenance.py#L211) dùng [SQLite Backup API](https://www.sqlite.org/backup.html) và loại phiên đăng nhập. [Diễn tập](../scripts/restore_drill.py#L146) cho thấy tài khoản khóa sau giờ sao lưu có thể trở lại trạng thái hoạt động. [Lúc khởi động](../src/knowledgeguard/api.py#L1843), tác vụ, thông báo và thư mục có thể chạy ngay. Đưa bước cô lập lên trước khi mở API cho người dùng. Đối chiếu tài khoản, quyền, công tắc dừng, ngân sách đã dùng sau thời điểm sao lưu và việc chờ. Nếu mất máy cũ, dùng danh sách quyền được chủ kho xác nhận lại. Chỉ sau đó mới mở truy cập và cho phép từng kênh.

Thử trên kho tạm có một tác vụ dở và thư đang chờ. Đề xuất thêm chế độ phục hồi tạm ngưng các luồng nền từ trước lúc khởi tạo dịch vụ. [Tắt mail](../src/knowledgeguard/tasks_api.py#L58) hiện có thể chuyển thư đang chờ sang trạng thái đã bỏ, vì vậy cần kiểm tra riêng việc bảo toàn hàng đợi. Nghiệm thu bằng 0 lần gửi ngoài khi còn cô lập, không chạy trùng sau mở lại, mọi thư cũ đều có kết quả xử lý. Thử bản sao trên máy khác trước khi hứa hẹn thời gian khôi phục.

**Theo dõi những việc có thể dừng âm thầm.** [Health](../src/knowledgeguard/api.py#L994) chủ yếu báo cấu hình. [Worker](../src/knowledgeguard/job_runner.py#L523) ghi lỗi rồi thử lại. Trong pilot, dùng một bảng nhỏ chỉ cho quản trị hiển thị lần thành công gần nhất, tuổi tác vụ chờ lâu nhất, số lỗi liên tiếp, trạng thái thư mục, tuổi bản sao và ngân sách. Phân biệt chức năng đang tắt, đang rảnh và đang lỗi. Thử cho một luồng gặp lỗi liên tục trong môi trường giả và xác nhận người trực biết phải làm gì. Chưa cần dựng hệ thống giám sát riêng.

### Một tính năng mới có giá trị trực tiếp cho HR

**Danh sách chính sách đến ngày phải quét lại.** [API đã tính `needs_check`](../src/knowledgeguard/api.py#L697) và [giao diện từng vụ việc](../web/components/queue/upcoming-case.tsx#L30) đã có đường dẫn quét. [Cập nhật trạng thái theo ngày](../src/knowledgeguard/pipeline.py#L977) không tự đưa ra phán đoán mới. [Tự quét thư mục](../src/knowledgeguard/sources_api.py#L81) gắn với sự kiện tệp. Đến ngày hiệu lực có thể không có tệp mới.

1. Trước mắt, đưa một danh sách lên Tổng quan, gộp theo nguồn, phiên bản và ngày hiệu lực. Gồm cả chính sách đã hẹn kiểm tra nhưng chưa phát hiện vụ việc. Nếu chưa lưu được danh sách này, dùng sổ theo dõi của HR.
2. Cho HR bấm quét một lần, xem lại lượt đã chạy và biết còn cặp nào chưa xử lý. Mất quyền, đổi phiên bản hoặc rút tài liệu thì xác minh lại. Không tự chọn nguồn chuẩn.
3. Chỉ thêm lịch tự động nếu có nhiều lần quên. Dùng lại hàng đợi. Kiểm tra qua ngày, nghỉ cuối tuần, tắt máy đúng ngày hiệu lực, khởi động hai lần, thay phiên bản trước hạn và chạy dở. Mỗi thay đổi đến hạn chỉ tạo một lượt hợp lệ. Không tự phát sinh phí khi chưa bật.

### Khi định dùng thư mục đồng bộ

[SourceSync.poll](../src/knowledgeguard/source_sync.py#L129) phân biệt lỗi đọc thư mục và một lần liệt kê thành công. Danh sách thành công nhưng rỗng có thể dẫn tới thu hồi hàng loạt [ở bước so thay đổi](../src/knowledgeguard/source_sync.py#L175). Trường hợp mất ổ đĩa và thư mục gắn tạm rỗng cần thử riêng.

**Thay đổi song song trong thư mục làm việc.** Sau lượt kiểm thử chính, có bản sửa chưa commit ở `source_sync.py`, `tests/test_source_sync.py` và `docs/VAN-HANH.md`. Bản sửa chờ đọc xong tệp trở lại mới mở phiên bản và xử lý trường hợp đưa bản cũ về thay bản mới. Đã chạy riêng 4 ca mới của bản sửa này, cả 4 đạt. Giữ thay đổi đó khi làm tiếp. Kiểm tra thư mục đột ngột rỗng vẫn là một tình huống riêng.

Giữ tài liệu nghi mất quyền ngoài kết quả trong lúc xác minh. Khi nguồn đang có dữ liệu đột ngột về 0, cảnh báo người quản trị, ghi thời điểm đồng bộ tốt cuối cùng, tạm dừng kết luận dựa vào phần thiếu và yêu cầu đối soát. Đối chiếu quyền hiện tại trước khi cho người dùng đọc lại tệp. Thử mất nguồn, xóa thật, đổi tên, tệp trở lại với quyền hẹp hơn và xử lý lặp. Trong lần thử ít tài liệu, tải tay dễ kiểm soát hơn.

## 5. Dùng thử thế nào để biết có nên đầu tư tiếp?

**Vòng 1, dữ liệu giả lập.** Theo [THU-NGHIEM.md](THU-NGHIEM.md) trước 30/12 nếu còn phù hợp lịch. Đảo thứ tự thủ công và công cụ giữa 3–5 người. Cùng dừng khi đã ghi xong quyết định, tính thời gian sửa file riêng. Đề nghị người thử chỉ ra bằng chứng, giải thích ý nghĩa của “không còn cảnh báo” và quyết định làm gì khi có khoản tiền chưa đọc chắc. Không cho xem đáp án trước. Ghi phiên bản phần mềm theo từng buổi để không gộp hai phiên bản.

**Vòng 2, một thay đổi thật được phép.** Chọn thay đổi đã khép lại để thử hồi cứu nếu chưa muốn tác động tới công việc đang diễn ra. HR ghi trước các chỗ cần sửa, phạm vi và ngoại lệ. Giữ kín danh sách, cho hệ thống nhận kho và chính sách. Đối chiếu cả tài liệu không bị cảnh báo và các cảnh báo nằm ngoài danh sách ban đầu. Người nghiệp vụ xác nhận mọi quyết định. Vẫn dùng quy trình hiện hành để xuất bản. Lặp lại trên vài thay đổi khác nhau trước khi mở rộng.

**Mẫu ghi cho một lượt.** Lưu tại nơi nội bộ được cho phép, dùng mã thay tên. Các mốc thời gian đều dùng cùng múi giờ.

| Mã thay đổi | Cách làm | Phút đến quyết định | Lỗi tìm đúng / tổng lỗi | Lỗi nghiêm trọng bỏ sót | Phút báo nhầm | Cặp chưa xét | Đóng sai / số vụ đã đóng |
|---|---|---|---|---|---|---|---|
| … | Thủ công | … | … | … | … | Không áp dụng | … |
| … | KnowledgeGuard | … | … | … | … | … | … |

Ghi thêm loại file, số trang, tài liệu đọc thiếu, phiên bản chính sách, ngày đối chiếu, bộ phán đoán, người xét bất đồng, số lần cần giúp và chi phí nếu phát sinh. Nếu chưa có vụ nào đóng, ghi “chưa tính được”. Với trường hợp đóng sai, ghi cả lý do và phiên bản chứng minh.

**Tiêu chí ra quyết định đề xuất**

- **Tiếp tục thử trong nhóm** nếu mức giảm tổng phút `1 − tổng phút có công cụ / tổng phút làm tay` đạt mục tiêu tạm thời 30% của [PRD](../PRD.md), số bỏ sót không tăng trên khối lượng tương đương, không bỏ sót nghiêm trọng và không đóng nhầm ca kiểm soát. Báo thêm trung vị mức giảm của từng người. Nếu mẫu quá nhỏ, ghi rõ kết quả chỉ là tín hiệu.
- **Giữ phạm vi và sửa tiếp** nếu HR thường phải đọc lại toàn bộ, không hiểu nguồn chuẩn, phần chưa xét hoặc mất nhiều thời gian gỡ báo nhầm. Xác định lỗi ở bước đọc file, tìm đoạn, phán đoán, kiểm chứng, hiển thị hay lưu trạng thái trước khi đổi mô hình.
- **Dừng tự động hóa liên quan** nếu gửi sai nơi, thấy dữ liệu ngoài phạm vi, tự đóng sai vụ nghiêm trọng hoặc không mở lại được bằng chứng. Tạm ngưng kênh, giữ mốc thời gian và mã phiên bản, giao HR rà lại các vụ tương tự bằng tay, chỉ bật lại sau kiểm thử và xác nhận.
- **Trước khi công bố độ chính xác**, dùng tập mới do người ngoài nhóm phát triển lập và duyệt độc lập. Bắt đầu bằng một số thay đổi thật nhỏ. Tích lũy dần tới 100–150 cặp như lộ trình cũ nếu có nguồn lực. Chia theo họ chính sách để các phiên bản không lọt sang cả hai tập. Hai người chấm riêng rồi giải quyết bất đồng. Báo mẫu số, khoảng tin cậy và số thay đổi chính sách độc lập. Dùng [cách tính hiện hành](../eval/README.md), tách tỷ lệ tìm ra lỗi, đúng loại, chuyển xác minh, kiểm tra đủ hai trích dẫn và đóng sai. Chấm riêng chatbot ở cả nội dung và nguồn. [NIST AI 600-1, MEASURE 4.2](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf#page=43) nhấn mạnh kiểm tra trong bối cảnh sử dụng và học từ các lần người dùng sửa quyết định của AI.

## 6. Giữ hệ thống nhỏ và chừa đường mở rộng

| Giữ hiện tại | Khi nào mới thay | Bước chuyển nhỏ nhất |
|---|---|---|
| Một tiến trình API với các luồng nền hiện có, SQLite trên ổ cục bộ | Nhiều tác vụ ghi đồng thời gây lỗi chờ khóa hoặc chậm duyệt lặp lại, hoặc doanh nghiệp cần dự phòng nhiều máy | Đo thời gian chờ ghi và độ trễ của thao tác duyệt khi có quét nền. Rút ngắn giao dịch trước. Nếu còn nghẽn, chuyển lớp lưu trữ sang PostgreSQL, kiểm tra giao dịch, di chuyển và quay lui. [SQLite chỉ cho một bên ghi mỗi lúc](https://www.sqlite.org/whentouse.html). Số tài khoản đơn thuần không quyết định việc đổi |
| Một bộ xử lý tác vụ | Hàng đợi tồn lâu hơn thời hạn nghiệp vụ ngay cả sau khi ưu tiên quét theo thay đổi | Tách bộ xử lý khỏi API, có cơ chế nhận việc độc quyền và lấy lại việc treo. Kiểm tra khởi động đồng thời trước khi tăng bản sao. Mỗi tiến trình API hiện tự khởi động các luồng riêng |
| Tải tay, sau đó một thư mục chỉ đọc | HR mất thời gian vì nhập lại, bỏ lỡ phiên bản, hoặc quyền phải theo kho gốc | Chọn đúng một nguồn. [Drive Changes](https://developers.google.com/workspace/drive/api/guides/manage-changes) có mốc tiếp tục theo trang. [Microsoft Graph delta](https://learn.microsoft.com/en-us/graph/api/driveitem-delta?view=graph-rest-1.0) có trường hợp phải đồng bộ lại khi mốc hết dùng được. Lưu định danh bền, phiên bản và mốc sau khi ghi thành công. Kiểm tra quyền riêng, không suy ra quyền người dùng từ tài khoản đồng bộ |
| Tài khoản nội bộ do quản trị tạo | IT yêu cầu SSO/MFA, hoặc không thể bảo đảm khóa tài khoản kịp lúc | Tích hợp nhà cung cấp danh tính của công ty. Ánh xạ nhóm sang quyền hiện hữu. Nếu đây là điều kiện của công ty, làm trước khi nhận dữ liệu nội bộ |
| Từ khóa và đồng nghĩa, quét theo thay đổi | Đo trên kho mới thấy tìm đúng trong 50 đoạn đầu nhưng thường rơi khỏi 5 đoạn đầu | Thử xếp hạng lại trên cùng truy vấn. Nếu không lọt 50, kiểm tra đọc file, tách đoạn, phạm vi và truy xuất trước. Nếu đã tìm đúng đoạn mà phán đoán sai, tập trung vào KG-13 và nhóm lỗi tương tự |
| Một nhóm HR và quy trình người duyệt | Các phòng ban cần chia sẻ một số tài liệu nhưng giữ riêng phần còn lại | Thử hai phòng ban giả, tài liệu dùng chung và thu hồi quyền. Xử lý số tổng toàn kho trong [audit_view](../src/knowledgeguard/api.py#L1327) trước khi chia kho thật. Không coi phân phòng ban là cơ chế cách ly nhiều công ty |

**Chưa cần** Kubernetes, tách thành nhiều dịch vụ, kho vector riêng hay agent tự xuất bản. [Số đo trước đây](evidence/KG-11-TRUY-XUAT.md) cho thấy rà toàn kho 800 đoạn mất khoảng 63 giây, trong đó tìm kiếm chiếm 11 giây. Đây là phép đo khác với quét một chính sách trên kho 10.000 đoạn. Giữ rà toàn kho ở tác vụ nền và đo lại từng bước trên hồ sơ đại diện trước khi mua thêm hạ tầng.

## 7. Lệnh kiểm chứng và các ca tái hiện

Các lệnh sau dùng PowerShell từ thư mục gốc, Python 3.12.10 và Node 22.15.1 tại lần kiểm tra. Dùng môi trường phát triển không có thông tin kết nối thật. Tắt đọc tự động từ dotenv trong tiến trình thử. Không chạy lệnh chấm tập giữ kín.

```powershell
$env:PYTHONUTF8 = "1"
$env:PYTHON_DOTENV_DISABLED = "1"
$python = ".\.venv\Scripts\python.exe"
$files = @(
    "tasks", "outbox", "work_calendar", "jobs", "cases", "source_sync",
    "maintenance", "deployment", "soat_loi", "coverage", "pipeline",
    "scoring", "access", "outbound", "departments"
) | ForEach-Object { "tests/test_${_}.py" }
& $python -m pytest -q -rs --durations=5 $files
.\.venv\Scripts\ruff.exe check src tests scripts
.\.venv\Scripts\ruff.exe format --check src tests scripts
& $python scripts/eval_judge.py --judge rules --embeddings off --min-label 15/15 --min-recall 6/6 --min-precision 6/6 --min-review 3/3
& $python scripts/eval_real.py --judge rules
& $python scripts/eval_retrieval.py --embeddings off
& $python scripts/restore_drill.py
npm.cmd --prefix web test
```

### Phụ lục có thể chạy lại

Hai khối bên dưới cố ý kiểm tra hành vi **mong muốn**. Trên `d5c041b` cả năm phép kiểm tra đều thất bại. Đây là điều kiện để tái hiện, không được sửa kỳ vọng chỉ để test đạt. Khi làm một mã việc, chỉ đưa test tương ứng vào bộ kiểm thử chính, dùng lại fixture của dự án. Giữ nguyên các test khác. Mã bên dưới đã thử riêng trong thư mục tạm, không ghi vào kho đang dùng.

<details>
<summary>Python · KG-13, KG-15, KG-16, KG-17</summary>

Để chạy cả bốn trong bản làm việc riêng, đặt khối dưới ở `tests/test_pilot_regression.py`, rồi chạy `.\.venv\Scripts\python.exe -m pytest -q tests/test_pilot_regression.py`. Máy khách mô hình là bản giả, chatbot chỉ lắng nghe trên máy cục bộ. Khi tích hợp, chuyển từng hàm sang file kiểm thử tương ứng và rút gọn import.

```python
"""Các trường hợp cần kiểm tra trước đợt dùng thử."""

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import test_chat_target as chat
import test_jobs as jobs
import test_pipeline as pipe
from fastapi.testclient import TestClient
from test_chat_target import sandbox as sandbox
from test_chat_target import settings as settings
from test_tasks import site as site

from knowledgeguard.api import create_app
from knowledgeguard.ingest import parse_file


def test_amount_spelled_out_still_conflicts():
    def doc(code, amount, v="v1", start=date(2026, 1, 1)):
        rule = f"Nhân viên chính thức được hưởng phụ cấp ăn {amount} đồng mỗi ngày khi công tác trong nước."
        return pipe.document(code, {"Mục 1": rule}, version=v, effective_from=start)

    store = pipe.Store(":memory:")
    try:
        store.add_document(doc("POL", "400.000"))
        store.set_authority("POL", "v1", True, "HR")
        store.add_document(doc("TGT", "500.000"))
        [old] = pipe.run(store, doc_id="POL").alerts
        assert old.verdict.label == pipe.Label.CONFLICT
        store.add_document(doc("TGT", "năm trăm nghìn", "v2", date(2027, 1, 2)))
        result = pipe.rescan(store, pipe.RulesJudge(), "TGT", pipe.AFTER)
        assert not result.resolved and (result.remaining or result.held)
        assert pipe.run(store, doc_id="POL").alerts
    finally:
        store.close()


def test_second_loss_of_assignee_notifies_again(site):
    assert site.transfer("an", "binh").status_code == 200
    for active in (False, True, False):
        site.account("binh", active=active)
        for _ in range(2):
            site.app.state.notifier.recheck()
            site.app.state.notifier.step()
        box = site["lan"].get("/api/notifications").json()
        assert site.mine("lan") == ([] if active else ["FAQ"])
        assert box["unread"] == int(not active)
        ids = [item["id"] for item in box["items"] if item["current"]]
        if ids:
            site["lan"].post("/api/notifications/read", json={"ids": ids}).raise_for_status()


def test_partial_chat_run_keeps_sync_open(settings, sandbox, tmp_path: Path):
    file = tmp_path / "sample.jsonl"
    a = {
        "id": "A",
        "question": "Ngày 04/01/2027, nhân viên chính thức văn phòng Hà Nội được remote mấy ngày?",
        "expected": "1 ngày",
        "citation": {"doc": "HR-02", "locator": "Mục 2.1"},
    }
    b = {**a, "id": "B", "question": a["question"] + " Xin nêu mức tối đa."}
    file.write_text(json.dumps(a) + "\n" + json.dumps(b), encoding="utf-8")
    with TestClient(create_app(replace(settings, questions=file)), headers=chat.HR) as client:
        client.post("/api/demo/reset").raise_for_status()
        chat.publish(client)
        chat.run(client)
        assert chat.tasks(client)[0]["questions"] == ["A", "B"]
        sandbox.sync([parse_file(chat.POLICY)])
        file.write_text(json.dumps(a), encoding="utf-8")
        run = chat.run(client)
        checked = chat.review(client, run, answer_id="A")
        assert chat.outcomes(checked.json())["A"] == "correct"
        assert chat.tasks(client)[0]["closed_at"] is None


def test_changed_model_does_not_mix_results(tmp_path: Path):
    cfg = jobs.Settings(db=str(tmp_path / "job.db"), today=date(2027, 1, 5), judge="llm", outbound=jobs.ON)
    first, second = jobs.Caller(), jobs.Caller()
    second.model = "claude-haiku-5-5"
    assert first.model != second.model
    a = jobs.open_app(replace(cfg, max_calls=4), first)
    try:
        jobs.add(a, *jobs.library())
        key = jobs.create(a)
        jobs.work(a)
        assert jobs.get(a, key)["judged"] == 4
    finally:
        a.app.state.service.store.close()
    b = jobs.open_app(cfg, second)
    try:
        b.post(f"/api/jobs/{key}/resume")
        jobs.work(b)
        assert jobs.get(b, key)["status"] == "paused"
        assert not second.asked()
    finally:
        b.app.state.service.store.close()
```

</details>

<details>
<summary>JavaScript · KG-14</summary>

Từ thư mục gốc, dùng Node với `--experimental-strip-types --input-type=module` để chạy nội dung sau qua đầu vào chuẩn. `compared_pairs` là tên trường đề xuất. Hàm hiện hành bỏ qua trường này. Khi sửa, cập nhật cả test cũ trong `web/tests/scan-summary.test.ts` và kiểm tra nhánh có cặp thực sự đã xét. Bổ sung kiểm thử API xác nhận số 0 khi chỉ nạp POL như KG-13, trước khi nạp TGT.

```javascript
import assert from "node:assert/strict";
import {summaryOf} from "./web/lib/scan-summary.ts";
const scan = {doc_id:"POL", as_of:"2027-01-04", unchecked:[], unread:[], compared_pairs:0};
assert.match(summaryOf(scan, 0), /chưa (?:có|tìm|đối chiếu|thể kết luận)/i);
```

</details>

Sau khi sửa, chạy thêm các bộ liên quan, kiểm tra kiểu, lint, build web và luồng trình duyệt theo [CI](../.github/workflows/kiem-tra.yml). Ghi phiên bản, kết quả trước/sau và giới hạn vào từng hồ sơ nghiệm thu. Người phụ trách xem lại trước khi mở tính năng tiếp theo.
