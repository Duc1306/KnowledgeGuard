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
| `chatbot.py` | Trả lời câu hỏi kiểm thử và lưu nguồn | Có |
| `api.py` | Mở các chức năng qua HTTP và kiểm tra quyền xem | Không |
| `accounts.py` | Lưu tài khoản, băm mật khẩu, mở phiên và chạy lệnh tạo tài khoản | Không |
| `docx_fix.py` | Ghi nội dung đề xuất vào file Word gốc bằng Track Changes, rồi đọc lại để chắc chắn chỉ đúng một mục đổi. Chữ nằm trong công thức, trường tự tính hoặc cùng chú thích thì trả bản nháp Markdown | Không |
| `accounts_api.py` | Đăng nhập, quản lý tài khoản và chặn yêu cầu chưa có phiên | Không |

## Dữ liệu lưu trong SQLite

Lược đồ nằm trong `store.py`. Phiên bản cũ không bị ghi đè. Mã cảnh báo được tính từ hai đoạn và ngày đối chiếu, nên quét lại không tạo cảnh báo trùng và không xóa quyết định của người duyệt.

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

## Cần chốt

- LLM được dùng và ngân sách gọi API. Code hiện mặc định `claude-opus-5-6`.
- Giới hạn thời gian và chi phí cho mỗi lượt cập nhật.
