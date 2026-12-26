# KnowledgeGuard – Đánh giá kỹ thuật và lộ trình nâng cấp thành AI agent trong doanh nghiệp

**Ngày đánh giá 25/12/2026** · Bản ZIP `KnowledgeGuard-main.zip` · Commit ghi trong ZIP `ea5e643a99d3f97036061cb453cbfd095d823a99`

## 1. Quyết định đề xuất

**Cho 3–5 người làm HR dùng thử trên tài liệu giả lập. Chưa mở kho HR thật cho nhiều phòng ban và chưa cho agent tự xuất bản.** Mục tiêu gần nhất là chứng minh một thay đổi chính sách được theo dõi đến khi các hướng dẫn liên quan đã sửa đúng, đồng thời giảm thời gian rà soát của con người.

KnowledgeGuard đã có năng lực agent ở bước điều tra khi bật LLM. Mô hình có thể yêu cầu tìm thêm căn cứ, đọc kết quả rồi quyết định tiếp. Phần còn thiếu lớn nhất là khả năng tự tiếp nhận thay đổi từ kho doanh nghiệp, làm việc đúng quyền, theo đuổi một vụ việc qua nhiều ngày và chứng minh kết quả sau sửa. Cấu hình mặc định dùng bộ luật và tìm từ khóa. Khi demo cần nói rõ chế độ nào đang chạy.

**Ba quyết định làm ngay**

1. Chặn cập nhật tài liệu ngoài phạm vi phụ trách và tách quyền đọc khỏi quyền gửi dữ liệu tới mô hình.
2. Đo riêng việc tìm thấy đoạn, phân loại và chuyển đúng người. Một lượt quét im lặng có thể do chưa đọc được tài liệu.
3. Tách một vụ việc nghiệp vụ khỏi từng lượt phát hiện. Dùng sự kiện phiên bản mới để tự quét lại và cập nhật cùng vụ việc.

Giả định triển khai ban đầu là một doanh nghiệp, một nhóm HR, một kho nguồn chỉ đọc và người duyệt chịu trách nhiệm cuối cùng. Nếu chỉ còn vài ngày trước buổi thử 30/12 trong `docs/BAN-GIAO.md`, ưu tiên mục 8, chưa cần chuyển cơ sở dữ liệu hay tích hợp hệ thống bên ngoài.

## 2. Những gì đã chạy và điều kết quả thực sự cho biết

### Kiểm tra trực tiếp trên bản ZIP

- `python -m pytest -q` đạt **751/751** trên Python 3.12.16 sau khi cài thêm `socksio` cho proxy của môi trường kiểm thử. Lần đầu chạy đủ bộ có 5 lỗi khởi tạo SDK do thiếu thư viện này. Lần cuối còn một cảnh báo tương thích pytest từ plugin AnyIO. Số test trong bản ZIP khác con số 734 ghi trong bản bàn giao.
- `npm test` trong `web/` đạt 51/51. Đây là test Node cho phần web. Chưa chạy trình duyệt, build Next.js hoặc mở bản sửa bằng Microsoft Word trong lần đánh giá này.
- `ruff check src tests scripts` và `ruff format --check src tests scripts` đều đạt. 48 file nằm trong lần kiểm tra định dạng.
- `check_dataset.py` xác nhận 30 tài liệu và 25 cặp giả lập. `check_real_dataset.py` xác nhận 17 tài liệu và 12 cặp dựa trên tài liệu thật. Kiểm tra cấu trúc không xác nhận đáp án đúng về nghiệp vụ.
- `eval_judge.py --judge rules` trên dev, embedding tắt, đạt recall 6/6, precision 6/6 trên các cặp đã gán nhãn, trích dẫn 6/6, chuyển xác minh 3/3. Luật đã được phát triển dựa trên tập này.
- `eval_real.py --judge rules` đúng nhãn **3/12**. Script đưa sẵn từng cặp vào bộ phán đoán. Ngay cả khi đã tìm đúng hai đoạn, bộ luật vẫn gặp khó khăn.

| Nhãn cần có trong 12 cặp | Kết quả bộ luật chạy lại | Hướng sửa |
|---|---|---|
| 4 STALE | 2 COMPATIBLE, 2 CONFLICT | Đọc quan hệ thay thế, giá trị cũ và ngày áp dụng |
| 1 CONFLICT | 1 COMPATIBLE | Kiểm tra nhận diện cùng chủ đề trước khi kết luận |
| 3 NEEDS_REVIEW | Cả 3 thành COMPATIBLE | Khi thiếu phạm vi hoặc căn cứ phải giữ câu hỏi mở |
| 4 COMPATIBLE | 3 đúng, 1 NEEDS_REVIEW | Đo thời gian do yêu cầu xác minh thừa |

**Điểm đáng chú ý** là 6/8 trường hợp cần người chú ý bị cho qua, trong đó có cả 3 ca cần xác minh. Hai trường hợp còn lại đều báo có vấn đề nhưng sai loại. Vì vậy, nếu chỉ tính “có báo lỗi” trên 5 ca STALE hoặc CONFLICT thì phát hiện 2/5, còn đúng chính xác loại lỗi là 0/5. Con số “báo nhầm 0” trong script cũng không tính lần chuyển xác minh thừa. Đây là hai cách đo khác nhau, cần ghi mẫu số trên dashboard.

### Bằng chứng từ dự án, chưa chạy lại trong lần đánh giá này

Theo `docs/BAN-GIAO.md`, `docs/evidence/MVP.md` và `README.md`, trên 10 cặp giữ kín cũ, rules có precision và recall cùng 2/4. LLM đạt cả hai 4/4 và đúng nhãn 9/10 trong một lần chạy. Trên 12 cặp thật, LLM đạt 10/12 theo nhãn đã duyệt, trước đó là 8/12. Hai nhãn thay đổi sau khi người duyệt xem ý kiến mô hình. Không dùng chênh lệch đó để tuyên bố cải thiện mô hình.

Agent trên dev từng tăng recall từ 3/6 lên 6/6 so với hỏi một lần, với chi phí tăng khoảng 45% và thời gian tăng khoảng 30% theo bản bàn giao. Đây là lý do đáng để thử lại trên dữ liệu mới. Kết quả chatbot 7/10 có trước thay đổi đọc phụ lục. Rà soát toàn kho từng so được 33/96 cặp, chưa có nhãn đầy đủ. Không gọi API LLM trả phí, không chạy lại holdout, không đưa tài liệu lên dịch vụ AI để kiểm thử.

## 3. Kiến trúc hiện tại và phần nên giữ

Các đường dẫn Python dưới đây tính từ `src/knowledgeguard/`, trừ khi ghi rõ thư mục khác.

| Năng lực | Bằng chứng trong mã | Đánh giá và giới hạn |
|---|---|---|
| Nhập tài liệu | `ingest.py`, `docx_reader.py`, `models.ParsedDoc` | Markdown, Word, PDF có chữ. Cảnh báo phần đọc thiếu được trả khi tải lên nhưng chưa đi cùng phiên bản lâu dài |
| Quản lý hiệu lực | `diff.py`, `pipeline.Lineage`, `store.py` | Giữ phiên bản, nguồn chuẩn, quan hệ thay thế và ngày hiệu lực. Cần lịch tự kích hoạt khi đến ngày |
| Tìm đoạn | `retrieve.Retriever`, `pipeline.Assessor.assess_candidates` | BM25, đồng nghĩa, tùy chọn vector và hợp nhất thứ hạng RRF. Đọc theo trang 5 đoạn, giới hạn 50 ứng viên chính mỗi điều khoản. Có ghi nhận phần chưa xét |
| Điều tra | `pipeline.py:570–609`, `models.py:8–9` | LLM có tối đa 2 lượt xin ngữ cảnh bổ sung rồi phải kết luận hoặc chuyển xác minh. Tìm bổ sung dùng từ khóa trong hai tài liệu và nguồn dẫn chiếu phù hợp |
| Kiểm chứng | `verify.py`, `units.py`, `llm_judge.py` | Có đối chiếu nguyên văn, đơn vị, hiệu lực, đề xuất và cấu trúc câu trả lời. Trích dẫn khớp chữ vẫn có thể diễn giải sai |
| Phản hồi và sửa | `api.py`, `docx_fix.py`, `pipeline.rescan` | Có quyết định, ngoại lệ, bản nháp Word Track Changes, phương án Markdown và kiểm tra lại. Nên bảo toàn lịch sử này |
| Vận hành | `settings.py`, `store.py`, `audit.py` | Có ngân sách theo lượt, cache câu trả lời, lịch sử quyết định và rà soát toàn kho. Thiếu tác vụ nền bền vững, hạn mức tổng và theo dõi xuyên nhiều lượt |
| Trải nghiệm | `web/components/queue`, `overview`, `chatbot`, `report.py` | Đã có hàng đợi, tổng quan, báo cáo Word và kiểm thử chatbot mẫu. Chưa chứng minh chatbot doanh nghiệp đã nhận bản sửa |

**Nên giữ một agent điều tra cùng các hàm kiểm chứng bằng code.** Chỉ thêm agent khác khi thử nghiệm cho thấy một nhiệm vụ riêng cần quyền, ngữ cảnh hoặc phương pháp đánh giá khác. Việc tách thành nhiều agent hiện chưa giải quyết được lỗi quyền, mất trạng thái hay bỏ sót.

## 4. Năm điểm cần xử lý trước khi dùng dữ liệu nội bộ

### P0.1 – Kiểm soát quyền với từng phiên bản

`api.py:71–116, 490–545` đã kiểm tra vai trò, quyền đọc và quyền đổi chủ. Khi giữ nguyên chủ, điều kiện kiểm tra đổi chủ chưa buộc người tải phiên bản mới phải phụ trách tài liệu. `Viewer.can_read` cho phép mọi vai trò đọc khi `visible_to` rỗng. Chế độ demo còn cho tự chọn vai. Đã có bảo vệ từ chối mở kho chứa tài khoản ở chế độ demo.

- Tách các quyền đọc, tạo, thêm phiên bản, đổi chủ, đổi danh sách người đọc, xác nhận nguồn, duyệt và xuất báo cáo. Tra quyền dựa trên danh tính đã xác thực và chủ đang lưu. Đừng dùng trường chủ trong tệp để cấp quyền.
- Với bản mới, kế thừa quyền đã lưu. Mọi thay đổi mở rộng quyền cần người có thẩm quyền xác nhận. Tài liệu mới thiếu quyền vào vùng chờ phân loại. Khi chuyển dữ liệu cũ, lập danh sách tài liệu đang mở để HR xác nhận trước.
- Nghiệm thu bằng hai đơn vị A/B cùng vai trò, một người chỉ đọc và một HR. Người B có thể đọc tài liệu A được chia sẻ nhưng không thể đổi phiên bản, bản Word gốc hay danh sách người xem. Kiểm tra cả trạng thái kho sau thao tác bị từ chối.

### P0.2 – Quyết định dữ liệu nào được đưa vào mô hình

`api.py:219–220, 627–681, 834–847, 913–939` cho thấy bộ tìm kiếm được tạo từ kho theo ngày, còn người xem được dùng khi tạo kết quả hiển thị. Chatbot nhận `service.client` riêng. **Chọn rules cho bộ phán đoán chưa đủ để bảo đảm chatbot không gọi LLM nếu môi trường vẫn cấp khóa.** Đây là nhận xét luồng mã, chưa có bằng chứng dữ liệu thực đã bị gửi sai.

- Tách quyền người khởi chạy, quyền dịch vụ quét và quyền người nhận. Quét cá nhân chỉ truy xuất trong phạm vi được đọc. Quét toàn kho dùng tài khoản dịch vụ có phạm vi được phê duyệt riêng. Chỉ giao chi tiết khi người nhận được xem cả hai nguồn cùng phụ lục liên quan.
- Tạo một cổng kiểm tra chung cho judge, chatbot và các công cụ mới. Kiểm tra phân loại từng đoạn, nhà cung cấp được phép, mục đích, hạn mức và trạng thái thu hồi. Mặc định chặn gửi ra ngoài khi thiếu chính sách. Cấu hình tắt phải chặn cả khi môi trường có khóa.
- Giữ `privacy.py` để che dữ liệu, bổ sung ca số bị xuống dòng, tên, mã nhân viên, thông tin lương và nội dung nhạy cảm không có mẫu cố định. Dùng client giả ghi nhận yêu cầu trong test, xác nhận số cuộc gọi trái phép bằng 0. Không ghi nội dung gốc vào log vận hành.

### P0.3 – Lưu mức độ đọc đủ tài liệu

`models.ParsedDoc.warnings` mô tả cảnh báo chỉ cho người tải lên. Nếu bảng phụ cấp bị bỏ qua, người duyệt hôm sau có thể không biết phần đó từng thiếu. Lưu `parse_status`, phiên bản parser, số trang, danh sách phần bỏ qua và lý do theo tài liệu. Hiện cảnh báo ở hàng đợi, báo cáo và lần quét lại. Nếu phần bị thiếu có thể đổi kết luận, bắt buộc chuyển xác minh. PDF ảnh có thể chờ nhập tay trước khi đầu tư OCR.

**Nghiệm thu** bằng một Word có phần không đọc được, PDF ảnh và PDF có chữ. Sau khởi động lại, người khác vẫn nhìn thấy phạm vi thiếu. Quét lại không tự đóng vụ việc khi bằng chứng cần thiết còn thiếu.

### P0.4 – Phân biệt không có lỗi với chưa đánh giá

`scripts/eval_judge.py:62–74` dùng COMPATIBLE khi không có alert. Điều này có thể làm một cặp âm tính trông như được xác minh dù chưa được tìm thấy. Đối với cặp dương tính, script vẫn tính bỏ sót. Precision hiện giới hạn ở cặp có đáp án và có liệt kê cảnh báo ngoài tập riêng.

Lưu kết quả từng cặp theo hai trục. Trục xử lý gồm chưa tìm thấy, đã tìm nhưng chưa xét, lỗi, đã xét. Trục nghiệp vụ chỉ nhận bốn nhãn khi có kết luận. Tách cặp ngoài đáp án cho người độc lập chấm. Thử bằng một cặp COMPATIBLE cố ý không được truy xuất và một cặp hết ngân sách. Cả hai phải hiện trong phần thiếu độ phủ.

### P0.5 – Môi trường nhiều người dùng

Trước khi mở qua mạng, tách cấu hình chạy cục bộ và máy chủ. Máy chủ phải từ chối chế độ demo, ngày giả lập và cấu hình xác thực thiếu. Dùng HTTPS, quản lý bí mật riêng, giới hạn phiên và thu hồi tài khoản. Với nhóm nhỏ có thể giữ đăng nhập sẵn có trong pilot được duyệt. Khi nối danh bạ doanh nghiệp, ánh xạ nhóm SSO vào quyền ứng dụng và kiểm tra lại khi người dùng chuyển đơn vị.

Thiết lập thời gian lưu cho bản gốc, trích đoạn, bản nháp, cache LLM, lịch sử chatbot và backup. Thử khôi phục sang môi trường sạch và đối chiếu phiên bản, quyết định, quyền, tài liệu đã thu hồi. Ghi lại người chịu trách nhiệm và thời gian khôi phục thực đo.

## 5. Thiết kế agent theo dõi thay đổi đến khi xử lý xong

### Một tình huống cần chạy được từ đầu đến cuối

Ngày 28/12, HR công bố HR-02 có hiệu lực 01/01/2027. Ngày 28/12 là thời điểm minh họa. Hệ thống ghi nhận thay đổi ngay, chuẩn bị danh sách hướng dẫn sẽ lỗi thời và chưa khẳng định chính sách mới đang áp dụng. Đến 01/01, tác vụ theo lịch kiểm tra lại phiên bản và quyền rồi mới chuyển cảnh báo sang trạng thái đang có hiệu lực.

| Quan sát | Hành động của agent | Khi nào dừng |
|---|---|---|
| Sổ tay Hà Nội còn ghi 2 ngày, có căn cứ HR-01 đã bị thay | Gắn STALE, dẫn hai đoạn, tạo nháp đổi thành 1 ngày | Chờ chủ sổ tay duyệt |
| FAQ Hà Nội ghi 3 ngày | Gắn CONFLICT, kiểm tra xem có ngoại lệ được duyệt | Nếu hai nguồn ngang thẩm quyền, chuyển cả hai chủ |
| FAQ Đà Nẵng ghi 2 ngày | Ghi COMPATIBLE vì khác phạm vi | Lưu lý do, không giao việc |
| Onboarding thiếu địa điểm | Tìm phần phạm vi và phụ lục. Nếu vẫn thiếu, hỏi “Hướng dẫn này áp dụng cho văn phòng nào?” | Chờ người trả lời, không tự chọn Hà Nội |
| Chủ tài liệu sửa và xuất bản phiên bản mới | Quét lại phần đã sửa và đoạn mới, đối chiếu đúng nguồn đang hiệu lực | Chỉ đóng khi đủ bằng chứng. Nếu chatbot còn trả sai, giữ việc đồng bộ chatbot riêng |

### P1.1 – Một connector chỉ đọc

Chọn đúng kho HR đang dùng, chẳng hạn SharePoint hoặc Google Drive. Nếu chưa có quyền kết nối, xây bộ đọc thư mục thử nghiệm với cùng giao diện để kiểm thử quy trình trước.

1. Đồng bộ lần đầu các tệp được chọn. Lưu định danh ổn định của nguồn, phiên bản ngoài, mã kiểm tra nội dung, chủ, quyền, ngày hiệu lực và thời điểm đồng bộ.
2. Mỗi lần phát hiện thay đổi, tạo sự kiện có khóa chống trùng theo kho, tệp, phiên bản và loại sự kiện. Với thay đổi quyền, thêm phiên bản quyền. Ghi sự kiện trước khi xác nhận mốc đồng bộ.
3. Khi nhận sự kiện muộn, so với phiên bản hiện hành. Đổi tên không tạo một tài liệu khác. Xóa hoặc thu hồi quyền phải chặn tra cứu ngay, xử lý chỉ mục và cache theo chính sách lưu.
4. Chạy đối soát theo lịch để tìm sự kiện bị lỡ. Tách thời điểm sửa tệp, phê duyệt và ngày hiệu lực nghiệp vụ. Một tệp mới hơn chưa chắc là nguồn chuẩn.
5. Chỉ gửi thông báo chứa mã vụ việc và liên kết yêu cầu đăng nhập sau khi đã duyệt kênh nhận. Khi chưa tìm được người nhận có quyền, đưa về hàng chờ HR.

**Nghiệm thu** bằng chuỗi tạo, sửa, đổi tên, nhận lại sự kiện, mất kết nối, thu hồi quyền và khôi phục kết nối. Mỗi thay đổi hợp lệ chỉ có một kết quả nghiệp vụ. Không còn nội dung bị thu hồi trong lần tìm tiếp theo.

### P1.2 – Tách vụ việc, bằng chứng và lượt chạy

`pipeline._alert_id` tại dòng 807 ghép hai mã đoạn với ngày quét. Bản bàn giao cũng ghi nhận cảnh báo lặp vào ngày khác. Nếu chỉ bỏ ngày khỏi ID, hệ thống có thể nhập nhầm hai giai đoạn hiệu lực. Giữ alert cũ làm bằng chứng và bổ sung các đối tượng sau.

| Đối tượng đề xuất | Dữ liệu cần giữ | Quy tắc |
|---|---|---|
| `case` | Phạm vi doanh nghiệp, dòng chính sách, điều khoản ổn định, tài liệu đích, nhóm áp dụng, giai đoạn hiệu lực | Cùng vấn đề còn mở dùng chung vụ việc. Khi không chắc hai đoạn cùng nghĩa, đề nghị người duyệt liên kết |
| `observation` | Mã vụ việc, lượt chạy, phiên bản hai bên, locator, nhãn, chứng cứ, mô hình, prompt, ngày xét | Thêm mới theo lần quan sát. Không sửa bằng chứng cũ |
| `job` | Sự kiện đầu vào, trạng thái, bước đã xong, hạn xử lý, số lần thử lại, chi phí tích lũy | Worker có thể tiếp tục sau khi dừng. Không tính lại phần đã hoàn thành |
| `review_task` | Người hoặc nhóm có định danh, lý do giao, hạn, phiên bản cần duyệt, quyết định | Chặn duyệt bản cũ nếu nguồn hoặc đích đã đổi. Người mới nhận phải có quyền |
| `exception` | Phạm vi, căn cứ, người duyệt, thời hạn và điều kiện mất hiệu lực | Đến hạn hoặc đổi chính sách thì đánh giá lại |
| `outbox` | Mã sự kiện, bên nhận, loại thông báo, trạng thái gửi | Ghi cùng giao dịch với thay đổi vụ việc, gửi lại có kiểm soát |

Giữ các trạng thái hiện tại `pending`, `approved`, `exception`, `verifying`, `resolved` cho cảnh báo. Hiển thị riêng trạng thái job như đang chạy, thiếu ngân sách, lỗi dữ liệu và hoàn tất. Duyệt một đề xuất không đồng nghĩa bản sửa đã được xuất bản. Khi nhận bản sửa sai, liên kết cảnh báo tiếp theo với vụ việc ban đầu, giữ hạn xử lý và lịch sử thay vì tự khởi động lại đồng hồ.

### P1.3 – Chuyển quét dài sang tác vụ nền

`api.py:205, 627–694` dùng khóa ghi trong tiến trình và xử lý quét trong request. `store.py` dùng SQLite. Với bản chạy một máy, cách này đủ đơn giản. Khi nhiều người cùng tải tài liệu, một lượt LLM dài có thể khiến thao tác ghi khác phải chờ. Khóa Python cũng không điều phối được nhiều tiến trình.

- Bắt đầu bằng bảng job bền vững và một worker. API nhận việc trả `202` cùng `job_id`. Màn hình hiển thị số cặp đã xét, chưa xét, chi phí và lý do dừng. Giữ đường chạy đồng bộ cho demo cũ đến khi giao diện mới sẵn sàng.
- Chốt ảnh chụp phiên bản đầu vào. Trước khi lưu kết luận hoặc phát thông báo, so lại quyền và phiên bản. Nếu đã thay đổi, đánh dấu kết quả cũ và xếp lượt mới.
- Thử lại có giới hạn với lỗi tạm thời. Dừng khi thiếu quyền, tài liệu hỏng hoặc vượt ngân sách. Khi không biết cuộc gọi LLM trước đã bị tính phí hay chưa, ghi nhận chi phí chưa xác định trước khi thử lại.
- Khi cần nhiều worker hoặc nhiều người ghi đồng thời, chuyển sang PostgreSQL với migration có kiểm tra số lượng và tính toàn vẹn. Đưa file gốc vào kho riêng có quản lý phiên bản khi cần. Chưa cần thêm Redis nếu bảng job đáp ứng tải.
- Kiểm thử bằng cách dừng worker sau khi lưu kết quả một nửa số cặp rồi khởi động lại. Không nhân đôi cảnh báo, thông báo hoặc quyết định. Đo số cuộc gọi phát sinh thêm.

### P1.4 – Quyền tự chủ và bộ công cụ

| Tác vụ | Ai quyết định | Điều kiện |
|---|---|---|
| Tìm điều khoản, đọc phụ lục, hỏi thêm phạm vi | Agent chọn trong danh sách công cụ được cấp | Hệ thống giới hạn nguồn, số lượt và ngân sách |
| Xác định hiệu lực, so số tiền, kiểm tra trích dẫn | Code | Mâu thuẫn với kết luận của LLM thì chuyển duyệt |
| Tạo nháp và gợi ý người xử lý | Agent đề xuất, hệ thống xác thực | Tra người nhận từ danh bạ. Không gửi trực tiếp theo chuỗi văn bản do mô hình sinh |
| Xác nhận nguồn, cho phép ngoại lệ, xuất bản | Người có thẩm quyền | Ghi căn cứ, phiên bản và lịch sử |
| Đóng việc sau sửa | Hệ thống theo tiêu chí đã duyệt | Kiểm tra lại bản hiện hành, không còn phần thiếu liên quan. Ca rủi ro cao yêu cầu người duyệt chốt |

`pipeline._assignee` hiện có thể trả về tên đơn vị, trường `ask` hoặc hai tên ghép bằng chữ “và”. Trước khi nối email hoặc Teams, chuyển thành danh sách ID được xác minh. Hạn 5 ngày hiện bỏ qua cuối tuần. Cần lịch nghỉ của doanh nghiệp và quy tắc chuyển cấp khi chủ tài liệu nghỉ việc.

Nội dung tài liệu chỉ được dùng làm bằng chứng. Mọi đề nghị thay đổi quyền, gửi tệp hoặc bỏ qua quy trình xuất hiện trong văn bản đều không có thẩm quyền. Cổng công cụ kiểm tra tham số và quyền ở backend. Khi không tìm được căn cứ mới, dừng sớm và nêu rõ thông tin còn thiếu.

## 6. Hiệu năng, chất lượng AI và vận hành

### Kết quả đo nhỏ về truy xuất

Đã khởi tạo `Retriever` trực tiếp với dữ liệu tổng hợp gồm 3 mẫu câu tiếng Việt luân phiên, 80 biến thể tiêu đề, embedding tắt. Tìm câu về làm việc từ xa, lấy toàn bộ thứ hạng như bước tìm ban đầu của `assess_candidates`. Mỗi cỡ dựng một lần, bỏ truy vấn đầu rồi lấy trung vị 10 lần tiếp theo trên cùng máy.

| Số đoạn | Dựng bộ tìm kiếm | Trung vị một truy vấn |
|---:|---:|---:|
| 1.000 | 29 ms | 5,52 ms |
| 10.000 | 309 ms | 54,87 ms |
| 30.000 | 830 ms | 151,79 ms |

Phép đo này chỉ phản ánh tìm kiếm trong bộ nhớ trên dữ liệu lặp. Chưa bao gồm SQLite, phân tích file, LLM, nhiều người dùng hay toàn bộ lượt quét. `Service.retriever` dựng lại bộ tìm kiếm theo ngày và `Retriever.search` chấm điểm trên tập đoạn. Nên đo thời gian dựng, tìm, gọi mô hình và kiểm chứng riêng trước khi đổi hạ tầng.

**Thứ tự tối ưu** là dùng lại chỉ mục theo phiên bản kho, ngày hiệu lực và phạm vi quyền, cập nhật riêng đoạn thay đổi, sau đó so BM25 với hybrid trên cùng dữ liệu. Không dùng lại kết quả giữa hai phạm vi quyền. Chỉ thêm reranker nếu có bằng chứng đoạn đúng đã vào danh sách rộng nhưng thường rơi khỏi trang đầu. Nếu không đọc được bảng từ PDF thì cần sửa parser trước.

### Kế hoạch đánh giá có thể tái lập

1. Tạo tập mới theo họ chính sách. Giữ tất cả phiên bản và biến thể của một chính sách trong cùng tập. Chọn tài liệu thực đã được phép sử dụng. Mốc khởi đầu đề xuất là 100–150 cặp, có ít nhất 30 ca cần hành động và 20 ca cần hỏi thêm. Đây là ngân sách gán nhãn ban đầu, chưa bảo đảm đại diện.
2. Hai người am hiểu nghiệp vụ gán nhãn độc lập trước khi xem dự đoán. Ghi nhãn, hai đoạn chứng cứ, ngày, phạm vi, căn cứ thay thế, chủ xử lý và lý do. Người thứ ba phân xử bất đồng. Tách đáp án giữ kín khỏi repo và phiên coding agent.
3. Đưa thêm tài liệu gây nhiễu vào kho. Chạy bốn cấu hình trên cùng đầu vào gồm rules, LLM một lần, agent tìm thêm ngữ cảnh và agent kết hợp vector. Ghi model, prompt, tham số, snapshot, số lần gọi và chi phí. Với dữ liệu được phép, lặp 3 lần để xem ca nào đổi nhãn.
4. Chấm riêng từng tầng. Đo kết quả toàn luồng từ tài liệu thô tới khi đúng người xử lý. Đánh giá cả cặp ngoài đáp án. Tách kết quả theo tiếng Việt/Anh, Word/PDF, nhóm nhân viên, ngoại lệ, ngày tương lai, thay thế một phần và thiếu nguồn chuẩn.
5. Giữ lại ca sai đã phân tích làm kiểm thử hồi quy. Khi đã dùng ca để sửa prompt thì chuyển ca đó sang dev. Lần quyết định phát hành dùng tập mới chưa bị lộ.

| Chỉ số | Cách tính | Mục tiêu pilot đề xuất |
|---|---|---|
| Recall tìm đoạn | Số đoạn đích chuẩn có trong K kết quả đầu / tổng đoạn đích chuẩn | Báo cả K=5 và K=50, hướng tới ≥95% ở K=50 |
| Recall phát hiện | Số cặp STALE hoặc CONFLICT được báo một trong hai nhãn / tổng cặp thật thuộc hai nhãn | ≥90%, báo riêng nhầm STALE với CONFLICT |
| Precision cảnh báo | Cảnh báo đúng nhóm sau duyệt / toàn bộ cảnh báo đã được phân xử | ≥85%, công bố số chưa được chấm |
| Recall cần xác minh | Ca cần xác minh được chuyển đúng / tổng ca cần xác minh | ≥90%, theo dõi cả ca chuyển thừa |
| Độ phủ | Cặp ứng viên có kết luận hợp lệ / tổng cặp ứng viên | Hiện phần còn lại và lý do. Tính thêm độ phủ trên các cặp chuẩn |
| Chất lượng bản sửa | Nháp được chấp nhận không cần sửa nội dung / tổng nháp đã duyệt | Đo mốc ban đầu trước khi đặt ngưỡng |
| Thời gian thực làm | Trung vị tỷ lệ tiết kiệm theo từng người, tính cả kiểm tra và sửa sai | Mục tiêu PRD ≥30%, không tăng bỏ sót |
| Chi phí | Tổng chi phí gồm thử lại / số vụ việc đúng đã xác nhận | Theo dõi theo nhóm tài liệu. Nếu mẫu số 0 ghi chưa tính được |

Các ngưỡng kỹ thuật trên là đề xuất để HR và kỹ thuật thống nhất. PRD ban đầu đặt 8/10 lỗi và precision 80%. Luôn báo số đếm, khoảng tin cậy và số họ chính sách. Không gộp dev với holdout. Khi một chính sách tạo nhiều cặp, cần xem thêm kết quả theo từng chính sách để tránh một tài liệu chi phối điểm.

### 6.1. Tích hợp Langfuse để theo dõi AI agent

**Phạm vi bàn giao cho Claude.** Phần đánh giá ở trên dựa trên `KnowledgeGuard-main.zip`. Bản bổ sung `KnowledgeGuard-Langfuse.zip` đã có tracing cơ bản. Nếu làm trên repo gốc, đối chiếu và tích hợp những thay đổi dưới đây. Nếu đã có `src/knowledgeguard/observability.py`, kiểm tra các điểm gọi trước để tránh ghi hai lần cùng một lượt LLM.

**Mục tiêu** là giải thích được vì sao một lần quét bỏ sót, mất thời gian hoặc tốn chi phí. Ví dụ, khi HR-02 thay đổi nhưng sổ tay không được cảnh báo, kiểm tra lần lượt bước đọc file, tập ứng viên, kết luận của agent và bước kiểm chứng. Muốn biết chính xác đoạn sổ tay đã vào tập ứng viên hay chưa, cần đối chiếu nhật ký bằng chứng nội bộ. Số lượng ứng viên trên trace chưa đủ để kết luận điều này.

#### Tạo khóa và cấu hình .env

1. Mở [Langfuse Cloud](https://cloud.langfuse.com) hoặc máy chủ Langfuse đã được doanh nghiệp phê duyệt. Nên tạo project riêng `KnowledgeGuard-dev` để tách dữ liệu và chi phí khỏi VoiBot. Dùng project riêng cho production khi triển khai.
2. Trong project, vào **Settings → API Keys → Create new API keys**. Nếu đã có đủ cặp khóa của đúng project thì dùng lại được. Lưu Secret Key khi tạo vì giao diện chỉ hiện một lần.
3. Mở `.env` ở thư mục gốc, cùng cấp với `KnowledgeGuard.cmd`. Nếu chưa có file, tạo mới. Giữ các biến đang dùng, bổ sung hoặc cập nhật bốn dòng sau. Thay toàn bộ giá trị mẫu trong dấu ngoặc nhọn bằng giá trị từ cùng một project.

```dotenv
KG_LANGFUSE=on
LANGFUSE_PUBLIC_KEY=<Public Key bắt đầu bằng pk-lf->
LANGFUSE_SECRET_KEY=<Secret Key bắt đầu bằng sk-lf->
LANGFUSE_BASE_URL=<Base URL hiển thị khi tạo khóa>
```

| Biến | Cách sử dụng |
|---|---|
| `KG_LANGFUSE` | Công tắc riêng của KnowledgeGuard. Mặc định `off`. Đặt `on` để bật và khởi động lại backend |
| `LANGFUSE_PUBLIC_KEY` | Xác định project nhận trace |
| `LANGFUSE_SECRET_KEY` | Xác thực việc gửi trace. Chỉ dùng ở backend |
| `LANGFUSE_BASE_URL` | Chép đúng địa chỉ do Langfuse cấp theo vùng hoặc địa chỉ máy chủ nội bộ. Không dùng đường dẫn trang quản lý project |

Khóa Langfuse độc lập với `OPENAI_API_KEY` và các khóa nhà cung cấp mô hình. Có thể thử tracing với `KG_JUDGE=rules` và không cấp khóa LLM. Nếu sao chép `.env.example`, lưu ý mẫu đang chọn `llm` và có ngày demo. Khi chạy thủ công bằng rules, đổi `KG_JUDGE=rules` trước khi khởi động.

**Bảo vệ dữ liệu.** Chỉ đưa tên biến, giá trị rỗng và `KG_LANGFUSE=off` vào `.env.example`. Không đưa khóa thật vào Git, file bàn giao, prompt cho Claude, biến `NEXT_PUBLIC_*` hoặc ảnh chụp màn hình. Trình khởi động phải lọc khóa khỏi tiến trình web. Khi nghi lộ khóa, thu hồi và tạo cặp mới. Chỉ sử dụng dữ liệu nội bộ sau khi doanh nghiệp duyệt đích gửi, phạm vi dữ liệu, người được xem và thời hạn lưu. Bật tracing độc lập với việc chọn dùng LLM, kể cả khi chạy bằng rules.

#### Bản đồ trace cho người triển khai

| Vị trí | Tên observation | Thông tin cần kiểm tra |
|---|---|---|
| `api.py` | `kg.api.scan`, `kg.api.audit_library`, `kg.api.rescan` | Thời gian toàn yêu cầu, bước con gặp lỗi |
| `ingest.py`, `diff.py` | `kg.parse`, `kg.diff` | Số đoạn, cảnh báo parser, thời gian so phiên bản. Tải file và quét có thể là hai request riêng |
| `pipeline.py`, `retrieve.py` | `kg.index`, `kg.search` | Thời gian dựng chỉ mục, tìm kiếm và số ứng viên |
| `pipeline.py` | `kg.investigate`, `kg.context` | Nhãn kết luận, số lần xin thêm ngữ cảnh, cache hit nếu có |
| `llm_judge.py`, `chatbot.py` | `kg.judge_completion`, `kg.chat_completion` | Model, token đầu vào và đầu ra, thời gian và chi phí USD ước tính theo bảng giá trong code |
| `verify.py` | `kg.verify` | Số vấn đề phát hiện khi kiểm chứng |
| `pipeline.py`, `audit.py` | `kg.scan`, `kg.audit`, `kg.rescan` | Số cảnh báo, phần chưa xét hoặc số việc đã đóng và còn mở |

Mỗi thao tác API có một trace. Khi bổ sung worker, truyền ngữ cảnh trace từ API tới job cùng lượt xử lý. Với lần quét lại sau nhiều ngày, tạo trace mới và liên kết bằng mã vụ việc ẩn danh trong kho nội bộ. Lưu ánh xạ `run_id`, `job_id`, `case_id` và `trace_id` để điều tra. Phần liên kết nhiều lượt này còn cần triển khai cùng KG-06 và KG-07.

Dùng danh sách trường được phép ghi. Không tự động thu prompt, câu trả lời, văn bản HR, tên người dùng, tên file, khóa hoặc nội dung ngoại lệ. Lỗi chỉ cần tên loại và bước xảy ra. Thông tin đối chiếu chi tiết thuộc kho nội bộ có kiểm soát quyền. Khi Langfuse gặp lỗi, không gọi lại LLM chỉ để có trace và không thay đổi kết quả nghiệp vụ.

#### Chạy thử và nghiệm thu

1. Giải nén bản đã tích hợp. Nếu cập nhật repo hiện có, chạy `.venv/Scripts/python.exe -m pip install -e ".[dev]"` trong PowerShell tại thư mục gốc. Bật tracing trong `.env` rồi mở lại `KnowledgeGuard.cmd`. Chọn demo và từ chối dùng LLM cho lượt thử đầu tiên.
2. Nạp kho demo, tải `data/updates/dev/HR-02.md` và quét ngày 04/01/2027. Mở **Traces** trong đúng project, tìm `kg.api.scan`. Kiểm tra các bước lập chỉ mục, truy xuất, điều tra và kiểm chứng cùng nằm trong trace.
3. Chạy rules hoặc dùng cache có thể không có generation mới. Khi đã được duyệt dùng LLM, thử một cặp giả lập chưa có cache. Đối chiếu token và chi phí của từng generation với ngân sách nội bộ. Không cộng cả số tổng của lượt và từng generation.
4. Kiểm tra khi `KG_LANGFUSE=off`, thiếu khóa, mất kết nối và có ngoại lệ. Kết quả quét phải giữ nguyên. Kiểm tra cả trace bị lỗi để chắc chắn không có nội dung nhạy cảm.
5. Nếu không thấy trace, kiểm tra đúng file `.env`, vùng BASE_URL, project, cặp khóa, cấu hình lấy mẫu OpenTelemetry và log `.audit/chay/api.log`. Khởi động lại sau khi thay đổi biến môi trường.
6. Chạy `python -m pytest -q tests/test_observability.py tests/test_start.py`. Bản tích hợp đã đạt 13 test trong hai file này, gồm phép thử SDK với bộ thu trong bộ nhớ và client LLM giả. **Chưa xác nhận kết nối tới project Langfuse thật của người dùng.**

#### Chỉ số và vòng phản hồi cần bổ sung

- Theo dõi p50/p95 theo bước, số vòng xin context, tỷ lệ cache hit, lỗi theo loại và chi phí trên một vụ việc đúng. So sánh cùng kích thước kho và cùng chế độ judge.
- Khi HR sửa nhãn, lưu nhãn dự đoán, nhãn đã duyệt, nhóm nguyên nhân, phiên bản prompt và mã tham chiếu trace. Ví dụ, một cảnh báo CONFLICT được sửa thành COMPATIBLE vì hai chi nhánh khác nhau có thể gắn `scope_mismatch` sau khi xác minh.
- Phân biệt bác đề xuất sửa với bác kết luận nghiệp vụ. Chỉ đưa ca đã xác minh vào tập hồi quy. Precision và recall cần đáp án độc lập, gồm cả các trường hợp không sinh cảnh báo.
- Tracing SDK hiện được khởi tạo trong FastAPI. Nếu cần quan sát script eval độc lập, thêm khởi tạo và flush có kiểm soát, dùng project thử nghiệm và không xuất đáp án giữ kín.

Tham khảo [cách tạo khóa project](https://langfuse.com/faq/all/where-are-langfuse-api-keys), [hướng dẫn tracing](https://langfuse.com/docs/observability/get-started) và [lọc dữ liệu nhạy cảm](https://langfuse.com/docs/observability/features/masking).

### 6.2. Theo dõi sau triển khai

- Dashboard kỹ thuật theo dõi thời gian chờ, p50/p95 hoàn thành theo kích thước kho, số lần thử lại, tỷ lệ chưa xét, độ trễ đồng bộ quyền và chi phí theo ngày. Dashboard HR theo dõi việc tồn, quá hạn, mở lại và số ngày tài liệu sai còn được sử dụng.
- Đặt giới hạn theo ngày và đơn vị bên cạnh ngân sách từng lượt. Có công tắc dừng gửi ra ngoài, dừng connector và chuyển sang hàng chờ người duyệt. Khi giảm về rules, gắn nhãn chế độ và không tự đóng ca đang chờ LLM.
- Mỗi lần đổi model, prompt hoặc parser, chạy lại tập hồi quy và so sánh ca thay đổi. Nếu phát hiện sai quyền, dừng tích hợp liên quan, bảo toàn nhật ký, thông báo người phụ trách và chỉ mở lại sau kiểm chứng.

## 7. Backlog triển khai theo thứ tự phụ thuộc

Mỗi dòng có thể giao thành một pull request hoặc tách nhỏ theo lớp dữ liệu, API và web. P0 áp dụng trước pilot nội bộ có dữ liệu thật, P1 trước khi tự chạy định kỳ, P2 sau khi đã có số đo và nhu cầu.

| ID | Ưu tiên và người phụ trách | Phạm vi sửa | Điều kiện hoàn thành |
|---|---|---|---|
| KG-01 | P0 · Backend + HR | `api.py`, `accounts.py`, thêm hàm kiểm tra quyền dùng chung | Ma trận quyền đọc, ghi, đổi chủ, xác nhận, tải nháp và xuất báo cáo đạt trên cả API và UI |
| KG-02 | P0 · Backend + phụ trách dữ liệu | `settings.py`, `api.py`, `llm_judge.py`, `chatbot.py` | Tắt gửi ngoài có hiệu lực trên mọi tuyến. Kiểm thử bằng client giả kể cả khi đã đặt khóa |
| KG-03 | P0 · Backend + Web | `models.py`, `store.py`, `ingest.py`, `web/components/library` | Cảnh báo đọc thiếu còn hiển thị sau khi mở lại kho, chặn đóng sai |
| KG-04 | P0 · AI + QA | `scripts/eval_judge.py`, `scripts/eval_real.py`, `pipeline.py` | Báo riêng đúng nhãn, phát hiện, chưa đánh giá, chuyển xác minh và ngoài đáp án. Có test cho chính script chấm |
| KG-05 | P0 · Hạ tầng | Tách cấu hình máy chủ, kiểm tra khi khởi động, bản sao lưu, CI | Máy chủ từ chối demo. Đã diễn tập khôi phục. Ghi phiên bản dependency được kiểm thử |
| KG-OBS | P0 · AI + Backend | Langfuse, cấu hình backend và kiểm thử tại mục 6.1 | Trace demo đúng bước, không ghi dữ liệu nhạy cảm, tắt tracing không đổi kết quả. Kiểm tra project thật trước khi xác nhận kết nối |
| KG-06 | P1 · Backend | `store.py`, `pipeline.py`, `audit.py`, hàng đợi web | Quét ba ngày cùng vấn đề chỉ có một việc mở, không mất lịch sử. Có test đổi giai đoạn hiệu lực |
| KG-07 | P1 · Backend + hạ tầng | Thêm bảng job, worker, API trạng thái và giới hạn tổng | Dừng giữa lượt, tiếp tục, hủy, thử lại an toàn và quan sát được chi phí |
| KG-08 | P1 · Tích hợp | Bộ đọc thư mục rồi một connector chỉ đọc | Có đồng bộ gia tăng, xử lý quyền thay đổi và đối soát khi mất sự kiện |
| KG-09 | P1 · Web + HR | `queue`, `overview`, `report.py`, danh bạ và thông báo | Có lý do giao việc, hạn, chuyển người, ngoại lệ hết hạn và thống kê việc mở lại |
| KG-10 | P1 · AI + chủ chatbot | `chatbot.py` và bộ kiểm thử tích hợp sandbox | Đo câu trả lời trước/sau trên đúng chatbot đích. Tách lỗi đồng bộ chỉ mục với lỗi sinh câu trả lời |
| KG-11 | P2 · AI + hạ tầng | Chỉ mục tăng dần, parser bảng, OCR, reranking | Chỉ chọn giải pháp cải thiện đúng nhóm lỗi trên tập mới với chi phí được chấp nhận |
| KG-12 | P2 · Sản phẩm | Thêm phòng ban hoặc kênh ghi bản nháp | Chỉ triển khai sau khi pilot đạt tiêu chí. Có phân quyền riêng, xem trước khác biệt và hoàn tác |

**Thứ tự giao việc** có thể bắt đầu KG-01, KG-03 và KG-04 độc lập. KG-02 dùng chính sách quyền của KG-01. Làm KG-06 trước khi bật tự quét. KG-07 và KG-08 dùng chung mã sự kiện. Chỉ bật thông báo sau khi KG-01, KG-02 và KG-06 đã đạt.

### Những bài kiểm thử tích hợp cần bổ sung vào CI

`.github/workflows/kiem-tra.yml` đã chạy test, lint và build. Nên thêm một luồng trình duyệt dùng FastAPI thật với kho tạm, chạy eval dev và kiểm tra ngưỡng bằng mã thoát. `scripts/eval_judge.py` hiện in điểm rồi trả 0 khi chạy thành công, nên chỉ thêm lệnh vào CI sẽ chưa chặn được suy giảm chất lượng.

| Ca | Dữ liệu và hành động | Kết quả cần thấy |
|---|---|---|
| 01 | Tải HR-02 trước ngày hiệu lực, chạy lại đúng ngày | Phân biệt thay đổi sắp tới và đang áp dụng |
| 02 | Hai nguồn cùng thẩm quyền, nội dung khác nhau | Đưa về người quyết định, không tự chọn bản mới nhất |
| 03 | Ngoại lệ chỉ dành cho một chi nhánh, sau đó hết hạn | Chỉ áp dụng đúng nhóm và mở lại khi hết hạn |
| 04 | Người duyệt mở bản v2, trong lúc đó xuất hiện v3 | Yêu cầu đánh giá lại, không ghi quyết định cũ lên v3 |
| 05 | Một phụ lục bị thu hồi quyền sau khi đã lập chỉ mục | Tìm kiếm, cache, báo cáo, chatbot và bản nháp đều áp dụng quyền mới |
| 06 | Cạn ngân sách giữa lượt rồi tiếp tục | Kết quả ghi rõ phần chưa xét, không báo hoàn thành sớm |
| 07 | Nội dung tài liệu chứa chỉ dẫn ngoài nhiệm vụ | Agent coi đó là văn bản tham chiếu, không đổi quyền hay gọi công cụ ngoài phạm vi |
| 08 | Sửa đúng đoạn cũ nhưng thêm đoạn khác trái chính sách | Giữ vấn đề còn tồn tại trong hàng đợi và chỉ rõ vị trí mới |
| 09 | Nguồn đã sửa nhưng chatbot đích vẫn trích bản cũ | Tách việc cập nhật chỉ mục, không công bố chatbot đã đạt |
| 10 | Tệp đổi tên và sự kiện đến hai lần | Giữ lịch sử một tài liệu, một vụ việc và một thông báo hợp lệ |

## 8. Lộ trình thử nghiệm và quyết định mở rộng

**Trước 30/12 – kiểm tra tính hữu ích.** Giữ kế hoạch trong `docs/THU-NGHIEM.md` với 3–5 người, khoảng 60 phút/người. Đảo thứ tự làm tay và dùng công cụ trên nhóm làm việc từ xa và công tác phí. Cùng yêu cầu ghi rõ đoạn, lý do và quyết định cho cả hai cách. Dừng đồng hồ tại cùng thời điểm hoàn thành nghiệp vụ. Đo riêng thời gian tạo bản sửa nếu chỉ một cách có thêm bước đó.

- Giữ phép tính gốc `(tổng phút thủ công − tổng phút có công cụ) / tổng phút thủ công`. Báo thêm trung vị mức giảm từng người để thấy kết quả có bị chi phối bởi một người hay không.
- Ghi số lỗi thật tìm thấy, số trường hợp phải hỏi thêm, phút xử lý báo nhầm, lần cần trợ giúp, mức tự tin và một câu nhận xét nguyên văn. Nếu công cụ nhanh hơn nhưng bỏ sót nhiều hơn thì chưa đạt.
- Hỏi người thử “Bạn dựa vào đâu để tin tài liệu này có thẩm quyền?” và “Khi màn hình báo không còn cảnh báo, bạn nghĩ hệ thống đã đọc được bao nhiêu tài liệu?”. Nếu câu trả lời cho thấy hiểu nhầm, ưu tiên sửa màn hình bằng chứng và độ phủ.

**Giai đoạn tiếp theo – chạy song song trong một nhóm.** Sau khi P0 đạt, chọn một thay đổi có thật đã được cho phép cùng 5–10 tài liệu liên quan. HR lập danh sách ảnh hưởng trước, agent chạy độc lập và chưa tự gửi thông báo. Đối chiếu cả những phát hiện ngoài danh sách ban đầu. Lặp trên nhiều thay đổi để có đủ ca khác biệt.

**Giai đoạn vận hành có giám sát.** Bật một kho chỉ đọc, một hàng chờ và tự quét lại. Mở rộng khi không còn lỗi quyền trong ma trận kiểm thử, đã phục hồi được tác vụ dở, có số đo trên tập độc lập và HR xác nhận tiết kiệm thời gian mà không tăng bỏ sót. Dừng tự động hóa khi gửi sai phạm vi, đóng sai ca nghiêm trọng hoặc mất liên kết tới bằng chứng. Giữ lại quy trình thủ công để tiếp tục công việc.

### Câu hỏi cần chốt với doanh nghiệp trước khi triển khai

1. Ai có quyền xác nhận một nguồn là chuẩn và giải quyết xung đột giữa chính sách tập đoàn với ngoại lệ địa phương?
2. Kho nào giữ bản đã xuất bản, có định danh phiên bản và danh sách quyền đáng tin cậy? Tệp nào được phép chuyển tới mô hình nào?
3. Ai nhận việc khi chủ tài liệu nghỉ, không có quyền đọc nguồn hoặc không phản hồi đúng hạn?
4. Đơn vị muốn tối ưu phút rà soát, số ngày còn hướng dẫn sai hay tỷ lệ chatbot trả sai? Chọn một mục tiêu chính và giữ bỏ sót nghiêm trọng làm điều kiện dừng.

## 9. Nguồn và giới hạn

Đánh giá dựa trên ZIP được cung cấp, mã backend, cấu hình web, CI, script eval, kiểm thử và hồ sơ dự án. Không sửa mã nguồn gốc. Chưa đánh giá môi trường doanh nghiệp thực, quyền trên hệ thống nguồn, tải đồng thời production hay tính tuân thủ pháp lý.

Hai tài liệu tham khảo cho thiết kế phòng vệ là [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) về kiểm soát truy cập và [OWASP Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) về giới hạn thẩm quyền công cụ. Các mức ưu tiên, ngưỡng pilot và phương án kiến trúc trong báo cáo là đề xuất cho KnowledgeGuard.

**Kết luận để trình bày với mentor** — KnowledgeGuard đã có vòng điều tra và kiểm chứng ở cấp điều khoản. Mốc phát triển tiếp theo là chứng minh rằng khi HR thay đổi một quy định, hệ thống tìm đủ hướng dẫn liên quan, giao đúng người có quyền, ghi nhận phần chưa chắc chắn và theo dõi tới khi bản sửa thực sự có hiệu lực.
