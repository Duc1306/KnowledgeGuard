# Kiến trúc MVP

Code nằm trong `src/knowledgeguard/` và `web/`. Phạm vi và quy tắc lấy từ [PRD](../../PRD.md).

## Các thành phần

```mermaid
flowchart LR
    UI["Next.js: kho, cảnh báo, đối chiếu, chatbot"] --> API["FastAPI"]
    API --> ING["ingest: đọc và chia đoạn"]
    ING --> DB[("SQLite")]
    ING --> DIFF["diff: tìm điều khoản thay đổi"]
    DIFF --> RET["retrieve: từ khóa và embedding"]
    RET --> AG["agent: trích xuất và đối chiếu"]
    AG -->|"thiếu phạm vi, tối đa 2 lượt"| RET
    API -->|"rà soát toàn kho"| AUD["audit: ghép cặp đoạn liên quan"]
    RET --> AUD
    AUD --> AG
    AG --> VER["verify: ngày, đơn vị, trích dẫn"]
    VER --> DB
    DB --> API
    DB --> BOT["chatbot mẫu"]
```

| Module | Việc làm | Dùng LLM |
|---|---|---|
| `ingest.py` | Đọc Markdown, Word và PDF có lớp văn bản, giữ nguyên văn từng đoạn. Word và PDF được chuyển sang dạng Markdown của kho | Không |
| `report.py` | Tổng hợp cảnh báo theo người phụ trách và tạo báo cáo Word từ dữ liệu đã che theo quyền | Không |
| `docx_reader.py` | Đọc file Word: tiêu đề, số thứ tự tự động, bảng, và báo phần không đọc được | Không |
| `store.py` | Lưu phiên bản, cảnh báo, quyết định và lượt chạy trong SQLite | Không |
| `case_store.py` | Bảng vụ việc, lần quan sát và liên kết, `Store` kế thừa | Không |
| `cases.py` | Gom cảnh báo của một vấn đề vào một vụ việc, mở lại ngoại lệ hết giá trị, chặn quyết định trên bằng chứng cũ | Không |
| `diff.py` | Tìm điều khoản đổi, thêm và bỏ | Không |
| `retrieve.py` | Xếp hạng các đoạn liên quan cho mỗi điều khoản | Embedding tùy chọn, chạy trên máy |
| `rules_judge.py` | Kết luận bằng luật, dùng cho demo ngoại tuyến | Không |
| `rule_reader.py` | Đọc phạm vi, giá trị và thời hạn từ câu cho bộ luật | Không |
| `stance.py` | Nhận ra bắt buộc trái với miễn, và "trước khi" trái với "sau khi" | Không |
| `llm_judge.py` | Kết luận bằng LLM và phương án cơ sở, có giới hạn chi phí | Có |
| `privacy.py` | Che dữ liệu cá nhân trước khi gửi cho LLM | Không |
| `verify.py` | Kiểm tra trích dẫn, hiệu lực, nhãn và bản sửa đề xuất | Không |
| `pipeline.py` | Đọc ứng viên theo từng trang 5 đoạn, tối đa 50 đoạn mỗi điều khoản, và liệt kê phần chưa kiểm tra | Theo bộ phán đoán |
| `audit.py` | Rà soát toàn kho: ghép cặp đoạn liên quan giữa các tài liệu đang áp dụng, chọn bên làm nguồn, đối chiếu theo thứ tự ưu tiên và liệt kê phần chưa kiểm tra | Theo bộ phán đoán |
| `chatbot.py` | Chatbot mẫu, chạy bộ câu hỏi trên một chatbot và lưu kết quả kèm thiết lập | Có |
| `chat_target.py` | Giao diện `ChatTarget` và bộ nối HTTP tới chatbot của công ty, theo [KET-NOI-CHATBOT.md](../KET-NOI-CHATBOT.md) | Gửi câu hỏi tới chatbot đích |
| `chat_sources.py` | So nguồn chatbot dẫn với bản đang áp dụng để tách chỉ mục cũ và truy xuất thiếu | Không |
| `chat_sync.py` | Mở và đóng việc đồng bộ chatbot, tách khỏi cảnh báo tài liệu | Không |
| `sync_questions.py` | Bảng các câu hỏi mỗi việc đồng bộ còn phải chứng minh, dấu nhận diện nội dung và bổ sung cho kho cũ | Không |
| `api.py` | Mở các chức năng qua HTTP và kiểm tra quyền xem | Không |
| `accounts.py` | Lưu tài khoản, băm mật khẩu, mở phiên và chạy lệnh tạo tài khoản | Không |
| `docx_fix.py` | Ghi nội dung đề xuất vào file Word gốc bằng Track Changes, rồi đọc lại để chắc chắn chỉ đúng một mục đổi. Chữ nằm trong công thức, trường tự tính hoặc cùng chú thích thì trả bản nháp Markdown | Không |
| `jobs.py`, `job_runner.py`, `job_results.py`, `judge_config.py` | Lưu và chạy tác vụ nền, giữ kết quả từng cặp để chạy tiếp | Theo bộ phán đoán |
| `outbound_control.py` | Sổ chi phí LLM theo ngày và công tắc dừng gửi ra ngoài | Không |
| `sources.py`, `source_sync.py` | Đọc một thư mục, nhận ra thay đổi và đưa vào kho đúng một lần | Không |
| `jobs_api.py`, `sources_api.py` | Đường dẫn HTTP và luồng nền của hai phần trên | Không |
| `departments.py` | Bật, giữ hoặc tắt việc chia kho theo phòng ban lúc khởi động, từ chối cấu hình lệch với kho | Không |
| `drafts.py` | Giao diện `Channel` và kênh thư mục: ghi bản nháp đã duyệt, gỡ lại khi file còn nguyên | Không |
| `drafts_api.py` | Xem trước, xác nhận và hoàn tác bản nháp. Nơi duy nhất gọi `drafts.py` | Không |
| `accounts_api.py` | Đăng nhập, quản lý tài khoản và chặn yêu cầu chưa có phiên | Không |

## Dữ liệu lưu trong SQLite

Lược đồ nằm trong `store.py`. Phiên bản cũ không bị ghi đè. Mã cảnh báo được tính từ hai đoạn và ngày đối chiếu, nên quét lại không tạo cảnh báo trùng và không xóa quyết định của người duyệt. Quét vào ngày khác dùng lại cảnh báo còn giá trị của cùng hai đoạn. Mỗi kết luận được thêm thành một lần quan sát của vụ việc, kèm lượt chạy, phiên bản hai bên, bộ đối chiếu, model và mã băm prompt. SQLite chặn mọi lệnh sửa lần quan sát.

Bảng `originals` giữ nguyên file Word gốc của mỗi phiên bản, kể cả chú thích và chữ ẩn trong file. Người tải bản sửa phải được xem tài liệu đó. Tải lại cùng phiên bản với chữ y hệt thì HR và chủ tài liệu thay được file gốc, ví dụ khi đổi logo. Tài khoản và phiên đăng nhập nằm cùng file, trong hai bảng do `accounts.py` tạo. Bảng `sessions` chỉ giữ SHA-256 của mã phiên.

## Quyết định kiến trúc

### ADR-001: Dùng Python thuần cho luồng xử lý

- **Bối cảnh.** Luồng cố định, chỉ có một vòng lặp tìm thêm ngữ cảnh, tối đa hai lượt.
- **Lựa chọn khác.** LangGraph phù hợp khi có nhiều nhánh hoặc cần dừng và chạy tiếp giữa chừng.
- **Đề xuất.** Viết vòng lặp có giới hạn bằng Python. Việc duyệt diễn ra sau khi quét xong và trạng thái nằm trong SQLite, nên không cần checkpointer.
- **Hệ quả.** Ít thư viện và dễ test. Xem lại quyết định này nếu số nhánh tăng.

### ADR-002: Code kiểm tra trước khi lưu cảnh báo

- **Bối cảnh.** LLM có thể bịa trích dẫn hoặc so sai ngày.
- **Quyết định.** `verify` so hai đoạn với `chunks.quote`, so khoảng hiệu lực với `as_of` và quy đổi đơn vị. Cảnh báo có vấn đề bị khóa duyệt. Ngoài ra:
  - LLM phải chép câu làm căn cứ ở mỗi bên. Câu không có trong đoạn thì bị khóa duyệt.
  - Nhãn `CONFLICT` hoặc `STALE` bị khóa duyệt khi hai đoạn ghi giống nhau sau khi quy đổi đơn vị.
  - Nhãn `COMPATIBLE` chuyển thành `NEEDS_REVIEW` khi hai đoạn cùng có con số và bộ luật thấy chúng trái nhau.
  - Nhãn `STALE` mà kho chưa ghi tài liệu bị thay thế thì không bị khóa. Lý do có thêm lời nhắc để người duyệt tự kiểm tra.
- **Hệ quả.** LLM không tự quyết định cảnh báo có hợp lệ hay không. Phép so nhãn có cùng giới hạn với bộ luật, nên không bắt được lỗi trong câu tiếng Anh hoặc câu diễn đạt tự do. Câu trích đúng nguyên văn vẫn có thể không chứng minh được kết luận.

### ADR-003: Next.js gọi API FastAPI

- **Bối cảnh.** Người dùng yêu cầu giao diện Next.js. Màn hình đối chiếu cần thước thời gian kéo được và tô khác biệt trong câu, khó làm bằng Streamlit.
- **Quyết định.** Phần xử lý giữ bằng Python và mở ra qua FastAPI theo [hợp đồng API](api.md). Giao diện nằm trong `web/`.
- **Hệ quả.** Phải chạy hai tiến trình khi demo. Hướng thiết kế nằm trong skill `knowledgeguard-ui`.

### ADR-004: Mặc định tìm bằng từ khóa, embedding là tùy chọn

- **Bối cảnh.** PRD đề xuất kết hợp từ khóa và embedding. Trên tập `dev`, chỉ từ khóa đưa 14/14 đoạn cần tìm vào 5 kết quả đầu, kết hợp đạt 13/14 và chỉ embedding đạt 11/14.
- **Quyết định.** Mặc định `KG_EMBEDDINGS=off`. Bật `on` khi cần tìm kết hợp, mô hình chiếm khoảng 1,1 GB.
- **Hệ quả.** Từ khóa chỉ nhận ra cách nói khác khi có trong danh sách đồng nghĩa. Tập `dev` chỉ có 4 truy vấn và đã được xem khi viết luật, nên phải đo lại trên dữ liệu lớn hơn.
- **Đo lại.** `python scripts/eval_retrieval.py`

### ADR-005: Rà soát toàn kho dùng lại bước đối chiếu của lượt quét

- **Bối cảnh.** Lượt quét chỉ tìm đoạn trái với điều khoản vừa thay đổi. Kho mới nhập thường đã có sẵn đoạn trái nhau, và chưa ai xác nhận nguồn chuẩn.
- **Quyết định.** `audit.py` tự chọn cặp và chọn chiều. Việc gọi bộ phán đoán, kiểm tra bằng mã và lưu cảnh báo dùng chung `Assessor` và `save_alerts` trong `pipeline.py`. Mã cảnh báo vẫn tính từ hai đoạn và ngày, nên chiều của mỗi cặp phải ổn định giữa các lượt.
- **Thứ tự.** Cặp cùng chủ đề đứng trước, rồi đến cặp ghi hai mức khác nhau, rồi đến cặp có nhiều chữ chung. Khi hết ngân sách, phần bị bỏ lại là phần ít khả năng trái nhau nhất.
- **Chạy tiếp.** Câu trả lời hợp lệ của LLM được lưu trong bảng `llm_replies`. Khóa là mã băm của model, prompt và schema, nên đổi nội dung, ngày đối chiếu hoặc model đều thành câu hỏi mới. Bản lưu vẫn che thông tin cá nhân. Nhờ đó một kho lớn được rà soát qua nhiều lượt mà không trả tiền hai lần cho một cặp.
- **Hệ quả.** Rà soát lại vào ngày khác phải trả tiền từ đầu, vì kết luận phụ thuộc vào ngày.

### ADR-006: Đăng nhập bằng mật khẩu và phiên lưu trong SQLite

- **Bối cảnh.** Người dùng HR thật sẽ thử sản phẩm. Trước đó, trình duyệt tự gửi vai trò, nên ai cũng nhận mình là HR được.
- **Lựa chọn khác.** Đăng nhập qua tài khoản công ty (SSO) cần thông tin từ hệ thống của VSF mà dự án chưa có. JWT không thu hồi được ngay khi HR khóa tài khoản.
- **Quyết định.** `KG_AUTH=password` dùng tài khoản trong SQLite và mã phiên ngẫu nhiên trong cookie. Bản demo vẫn là mặc định. Giá trị `KG_AUTH` lạ hoặc trống làm API dừng khi khởi động.
  - Mật khẩu được băm bằng `hashlib.scrypt` với `n=2^14, r=8, p=5` và salt riêng. Mỗi lần băm dùng 16 MB. API chỉ băm tối đa hai mật khẩu cùng lúc để không hết bộ nhớ.
  - Một lớp chặn chung từ chối mọi yêu cầu chưa có phiên, kể cả đường dẫn được thêm sau này. Chỉ hai đường dẫn được mở là kiểm tra tình trạng và đăng nhập.
  - `SameSite=Strict` không chặn được trang ở cùng máy nhưng khác cổng, nên API còn so `Origin` với địa chỉ đang mở.
  - Kho đã có tài khoản không mở được ở chế độ `demo`. Nếu không, chỉ cần khởi động lại mà quên `KG_AUTH` là ai cũng thành HR.
  - Mật khẩu do HR đặt chỉ dùng được cho lần đăng nhập đầu. Người dùng phải đổi trước khi xem kho, nên HR không biết mật khẩu đang dùng của ai.
- **Hệ quả.** Không cần thêm thư viện. Biện pháp chặn tạm có thể bị lợi dụng để khóa một người trong 15 phút. HR gỡ được bằng cách đặt lại mật khẩu. Việc đang chạy của một tài khoản vẫn chạy nốt sau khi tài khoản đó bị khóa. Khi đặt thêm máy chủ trung gian trước Next.js, máy chủ đó phải giữ nguyên header `Host`, nếu không mọi thay đổi bị từ chối. Đăng nhập qua `http` gửi mật khẩu không mã hóa trên mạng nội bộ, nên cần `https` khi dùng ngoài một máy.

### ADR-007: Một module quyền và một cổng gửi ra ngoài

- **Bối cảnh.** Phép kiểm tra quyền nằm rải trong `api.py`, và chủ tài liệu của đơn vị khác thêm được phiên bản mới. Chatbot gọi LLM mỗi khi môi trường có khóa, kể cả khi `KG_JUDGE=rules`.
- **Quyết định.** `access.py` giữ mọi quyền và luôn tra người phụ trách đang lưu. `outbound.py` là cổng duy nhất để nội dung rời máy, mặc định chặn.
  - `client_from_env` từ chối tạo bộ nối khi chính sách chưa cho phép, nên script cũng bị chặn. Trong API, `OutboundGate` kiểm tra thêm từng tài liệu ở mỗi yêu cầu.
  - `LLMRequest.sources` ghi các tài liệu có nội dung trong prompt. Yêu cầu không ghi trường này bị chặn. Đường gọi LLM mới phải điền nó.
  - Cặp bị chặn nằm trong `unchecked`, không thành cảnh báo và không đóng cảnh báo cũ. Cổng được hỏi trước khi đọc `llm_replies`, nên câu trả lời đã lưu cũng không được dùng lại.
  - Quét vẫn đọc toàn kho rồi che kết quả theo người nhận. Quét theo quyền của người chạy sẽ báo thiếu mà họ không biết.
- **Hệ quả.** Khi cổng bật, tài liệu mở cho mọi vai được gửi đi, trừ khi có người đánh dấu `local_only`. Tài liệu giới hạn người xem thì ngược lại: giữ trong máy cho tới khi có người cho phép. Kho thật có từ trước mà không ghi `visible_to` sẽ vào vùng chờ khi mở lại. Cảnh báo LLM lưu trước thay đổi này không ghi tài liệu đã đọc thêm, nên cần quét lại để quyền của phụ lục có hiệu lực.

### ADR-008: Tác vụ nền trong SQLite, một luồng

- **Bối cảnh.** Lượt quét bằng LLM dài vài phút giữ khóa ghi, nên người khác không tải tài liệu lên được. Tắt máy giữa chừng thì phải bấm lại từ đầu.
- **Lựa chọn khác.** Redis hoặc hàng đợi riêng cần thêm một dịch vụ, trong khi SQLite chỉ phục vụ một máy.
- **Quyết định.** Bảng `jobs` và một luồng trong tiến trình API. Các đường dẫn đồng bộ giữ nguyên.
  - Tác vụ đối chiếu trên một bản chép của kho trong bộ nhớ, không giữ khóa nào. Kết quả từng cặp nằm trong `job_steps`.
  - Khi đủ kết quả, worker giữ khóa ghi, so mã của phiên bản và quyền với lúc bắt đầu, rồi chạy lại đúng `scan`, `audit` hoặc `rescan` trên kho thật với các kết quả đã có. Nhờ đó `pipeline.py` và `audit.py` không cần biết tới tác vụ.
  - Phiên bản hoặc quyền đã đổi thì tác vụ thành `outdated` và một tác vụ mới được xếp. Chỉ có quyết định mới thì làm lại phần bị ảnh hưởng.
  - Mỗi tác vụ lưu cấu hình đối chiếu lúc xếp việc. Cấu hình đã đổi thì tác vụ dừng, và người có quyền tạo lượt mới thay cho nó. Phiên bản luật là mã băm mã nguồn của các module trong `judge_config.JUDGING`, nên không ai phải nhớ tăng số.
  - Quyền của người yêu cầu được đọc lại trước mỗi cặp. Kết quả lưu bằng mã đoạn và được che theo người đang xem.
- **Chi phí.** Mỗi lần gọi LLM ghi trước một dòng ở mức tối đa trong `llm_spend`, rồi sửa thành số thật. Tắt máy lúc đang chờ thì dòng đó ở lại mức tối đa. SDK không tự gọi lại nữa, vì sổ sẽ không thấy lần gọi đó. `complete_within` gọi lại một lần và giữ thêm một khoản.
- **Hệ quả.** Phần lưu chạy lại việc ghép cặp nên tốn thêm CPU và giữ khóa ghi trong lúc đó. Bản chép tốn bộ nhớ theo cỡ kho, không gồm file gốc. Hai tiến trình API trên một kho sẽ cùng nhận một tác vụ, nên chỉ chạy một tiến trình.

### ADR-009: Thu hồi là chặn phiên bản, không xóa

- **Bối cảnh.** Tệp bị xóa ở kho nguồn phải biến mất khỏi tìm kiếm ngay, nhưng quyết định cũ vẫn cần bằng chứng.
- **Quyết định.** Bảng `withdrawals` ghi phiên bản bị chặn. `versions_in_force` bỏ các bản này sau khi đã chọn bản áp dụng, nên bản cũ hơn không tự áp dụng trở lại. `Viewer.can_read` chỉ cho HR và người phụ trách đọc.
- **Nguồn khác.** `Source` trong `sources.py` có hai hàm là liệt kê và đọc. SharePoint hoặc Google Drive chỉ cần một lớp mới có hai hàm đó. Nguồn chỉ được đọc.
- **Hệ quả.** Chỉ mục tìm kiếm được lưu lại phải lấy tài liệu qua `pipeline._corpus` hoặc `versions_in_force`, nếu không nội dung bị thu hồi vẫn tìm thấy.

### ADR-011: Phòng ban là ranh giới đọc, nằm trên vai và đơn vị

- **Bối cảnh.** Vai `hr` vừa phân xử mọi tài liệu, vừa quản lý tài khoản. Thêm Tài chính hay CNTT vào cùng kho thì HR đọc được hết, còn `unit` không ngăn được ai vì nó chỉ quyết định người được sửa.
- **Lựa chọn khác.**
  - Mỗi phòng ban một kho riêng: ranh giới chắc nhất, nhưng không phát hiện được mâu thuẫn giữa hai phòng ban.
  - Thêm vai như `finance_hr` hay `admin`: `visible_to` của tài liệu cũ liệt kê đủ bốn vai, nên thêm một vai làm mọi tài liệu đang mở thành tài liệu hạn chế.
- **Quyết định.** `KG_DEPARTMENTS` ghi tên các phòng ban, mặc định trống là tắt và chỉ bật được khi có đăng nhập.
  - Mỗi tài liệu, tính cả mọi phiên bản, và mỗi tài khoản thuộc đúng một phòng ban. Một phòng ban có nhiều đơn vị. Hai phòng ban có đơn vị trùng tên thì vẫn là hai đơn vị khác nhau.
  - Đọc được một tài liệu khi phòng ban của mình giữ hoặc được chia sẻ tài liệu đó, **và** vai của mình nằm trong `visible_to`. Chia sẻ chỉ cho đọc.
  - Tài liệu mới thuộc phòng ban của người tải lên. Người phụ trách chia sẻ được. Chỉ người phân xử của phòng ban đang giữ mới chuyển hẳn sang nơi khác. Cả hai việc đều có lịch sử. Tài liệu thay thế không thừa hưởng chia sẻ của tài liệu cũ.
  - Vai `hr` giữ nguyên tên trong dữ liệu, nhưng là người phân xử của một phòng ban. Giao diện gọi là "Người phân xử".
  - Quản lý tài khoản là quyền riêng, cột `is_admin`. Quyền này không cho đọc thêm gì. Quản trị không tự đổi vai trò, phòng ban hay quyền của mình, và quản trị cuối cùng không bị khóa.
- **Mâu thuẫn giữa hai phòng ban.** Lượt quét vẫn đọc cả kho, theo ADR-007. Nội dung cảnh báo chỉ hiện cho người đọc được cả hai bên. Người chỉ đọc được một bên thấy mã tài liệu và người phụ trách. Cảnh báo giữa hai tài liệu cùng thuộc nơi khác được trả lời như không tồn tại. Người phụ trách tài liệu đích, tức là bên có đoạn cần sửa, quyết định, vì mọi quyết định ở đây là sửa hoặc giữ đoạn đó. Không chọn cách cần cả hai bên đồng ý, vì mỗi tài khoản chỉ thuộc một phòng ban nên không ai làm được một mình. Khi bên nguồn chưa chia sẻ, chưa ai quyết định được. Bên đích vẫn sửa được tài liệu của mình, và lượt kiểm tra lại đóng cảnh báo nếu đã khớp.
- **Bật trên kho cũ.** Tên phòng ban đầu tiên được ghi vào kho làm mặc định. Tài liệu và tài khoản không có phòng ban được hiểu là thuộc nơi đó, nên không cần chuyển đổi. HR cũ thành người phân xử của phòng ban mặc định kiêm quản trị. Không ai mất hay được thêm quyền.
- **Dừng khi cấu hình lệch.** API không khởi động khi `KG_DEPARTMENTS` trống, đổi phòng ban mặc định hoặc thiếu một phòng ban đang có dữ liệu. Nếu vẫn mở, mọi HR sẽ đọc được mọi phòng ban. `Viewer` không có phòng ban thì không đọc được gì, để đường gọi mới quên truyền phòng ban sẽ hỏng thay vì lộ.
- **Hệ quả.**
  - Quản trị vẫn tạo được một tài khoản khác ở phòng ban bất kỳ, hoặc đặt lại mật khẩu của người khác. Code không chặn được việc này, và chưa có nhật ký thay đổi tài khoản.
  - Câu trả lời của chatbot đích không cho biết đủ nguồn thì chỉ người đọc được cả kho mới xem được, nên khi chia phòng ban thường không ai xem được.
  - Quyền gửi ra LLM vẫn theo `local_only` của từng tài liệu, không theo phòng ban.
  - Chưa đổi tên phòng ban được, và một người chưa thuộc hai phòng ban được.
- **Còn lộ số lượng.** Kết quả rà soát toàn kho và tác vụ nền vẫn ghi tổng số tài liệu, điều khoản và cặp đoạn của cả kho, kể cả của phòng ban khác. Nội dung, tên và mã tài liệu thì không lộ.

### ADR-012: Bản nháp ra một thư mục, có xem trước và hoàn tác

- **Bối cảnh.** Người duyệt phải tải từng bản nháp về máy. Lộ trình cho phép thêm kênh ghi bản nháp, với điều kiện hệ thống không tự xuất bản.
- **Quyết định.** `KG_DRAFT_DIR` chỉ một thư mục nhận bản nháp, mặc định tắt và chỉ bật được khi có đăng nhập. Thư mục này có thể được Google Drive hoặc OneDrive đồng bộ, nên chưa cần API của hãng nào. Kênh khác viết thêm một lớp theo `Channel`.
  - Chỉ cảnh báo đã được đồng ý sửa mới có bản nháp để đưa ra. Người bấm phải có quyền quyết định cảnh báo.
  - Xem trước trả về một mã tính từ cảnh báo, quyết định, các phiên bản, người được xem và tên file. Xác nhận phải gửi lại mã đó. Có gì đổi thì mã khác đi và API từ chối. Gửi lại cùng mã thì nhận lại file đã ghi.
  - Kho ghi ý định trước, rồi ghi file tạm và đổi tên mà không ghi đè. Nếu máy dừng giữa chừng, lần sau hệ thống so file thật với mã băm để biết việc ghi đã xong chưa.
  - Hoàn tác đổi file sang tên riêng, băm lại, rồi mới xóa. File đã bị sửa thì được trả về chỗ cũ.
  - Tài liệu không mở cho mọi vai, không mở cho mọi phòng ban hoặc được đánh dấu không gửi ra ngoài thì bị từ chối. Người phụ trách mọi tài liệu đó phải xác nhận rõ.
- **Không tự xuất bản.** Bản nháp trong thư mục không đổi tài liệu, cảnh báo hay hạn xử lý. Cảnh báo chỉ đóng khi bản sửa được tải lên và quét lại. Một test chặn các module khác nạp `drafts.py`, nên bộ đối chiếu, LLM và tác vụ nền không gọi được.
- **Hệ quả.** Thư viện SharePoint có thể tự ghi thêm thông tin vào file Word sau khi đồng bộ. Khi đó mã băm đổi, và người dùng phải tự xóa file. Bản nháp giữa hai phòng ban thường không đưa ra thư mục được, vì không ai phụ trách cả hai bên. Người quyết định vẫn tải được bản nháp về máy.

## Cần chốt

- LLM được dùng và ngân sách gọi API. Code hiện mặc định `claude-opus-5-6`.
- Giới hạn thời gian và chi phí cho mỗi lượt cập nhật.
