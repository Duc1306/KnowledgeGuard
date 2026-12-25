# Hợp đồng API

FastAPI phục vụ giao diện Next.js trong `web/`. Mọi đường dẫn bắt đầu bằng `/api`. JSON dùng `snake_case`, ngày dạng `YYYY-MM-DD`, thời điểm dạng ISO 8601 UTC.

Vai trò: `hr`, `doc_owner`, `ai_team`, `staff`. Biến `KG_AUTH` chọn cách API biết ai đang gọi:

- `demo` (mặc định): API tin hai header `X-KG-User` và `X-KG-Role`. Tên có dấu được mã hóa bằng `encodeURIComponent`. Cách này chỉ minh họa quyền xem, vì ai cũng tự nhận vai được.
- `password`: API bỏ qua hai header đó. Tên và vai trò lấy từ phiên đăng nhập trong cookie `kg_session`. Xem mục [Đăng nhập](#đăng-nhập).

| Việc | Vai trò được làm |
|---|---|
| Xem danh sách tài liệu, cảnh báo và lượt chạy chatbot | Mọi vai trò, nội dung bị ẩn theo quyền xem |
| Đối chiếu cảnh báo vào ngày khác (`evaluate`) | Mọi vai trò xem được các nguồn |
| Tải tài liệu lên, quét, quét lại, rà soát toàn kho, chạy bộ câu hỏi chatbot, nạp lại kho demo | `hr`, `doc_owner`, `ai_team` |
| Quản lý tài khoản | `hr` |
| Quyết định cảnh báo, tải bản sửa | `hr`, và `doc_owner` phụ trách một trong hai tài liệu của cảnh báo |
| Xác nhận hoặc bỏ xác nhận nguồn chuẩn | `hr`, và `doc_owner` phụ trách tài liệu đó cùng tài liệu mà nó thay thế |
| Đổi người phụ trách của tài liệu đã có | `hr`, và `doc_owner` đang phụ trách tài liệu đó |

`doc_owner` phụ trách một tài liệu khi đơn vị của họ trùng với `owner` ở phiên bản hiện tại của tài liệu. Phép so bỏ qua chữ hoa và khoảng trắng thừa. Đơn vị là `unit` của tài khoản, hoặc tên trong `X-KG-User` ở chế độ `demo`.

Vai trò không đủ quyền nhận lỗi 403 `forbidden`. `as_of` nằm trong khoảng 1900-01-01 đến 2999-12-31.

`doc_id` và `version` được mã hóa bằng `encodeURIComponent` khi nằm trong đường dẫn và có thể chứa dấu `/`.

| Phương thức và đường dẫn | Đầu vào | Đầu ra |
|---|---|---|
| `GET /health` | | `{status, auth, needs_first_account, judge, retrieval, llm_configured, today}` |
| `GET /documents` | | `Document[]` |
| `GET /documents/{doc_id}/versions/{version}` | | `{document: Document, chunks: Passage[]}` |
| `POST /documents` | multipart `file` (`.md`, `.docx`, `.pdf`, tối đa 8 MB), `authoritative` (`true` hoặc `false`), `meta` (JSON `DocumentMeta`, bắt buộc với `.docx` và `.pdf`, không được có với `.md`) | `{document, kind, changed_clauses, warnings}`; `kind` là `new`, `new_version` hoặc `unchanged`; `warnings` là các phần của file gốc không đọc được |
| `PUT /documents/{doc_id}/versions/{version}/authority` | `{confirmed}` | `Document`. Xác nhận hoặc bỏ xác nhận nguồn chuẩn; cảnh báo đã có chỉ đổi ở lượt đối chiếu sau |
| `POST /scans` | `{doc_id, as_of}` | `ScanResult` |
| `POST /audits` | `{as_of}` | `AuditResult` |
| `GET /alerts` | query `status`, `label` | `Alert[]`, sắp theo `due_on` |
| `GET /overview` | | `{today, documents, unfinished, overdue, labels, statuses, owners}`; cảnh báo chưa xử lý xong gồm `pending`, `verifying` và `approved` |
| `GET /report` | | file Word tổng hợp cảnh báo; dành cho `hr`, `doc_owner`, `ai_team` |
| `GET /alerts/{alert_id}` | | `Alert` |
| `POST /alerts/{alert_id}/evaluate` | `{as_of}` | `Evaluation`, không lưu |
| `POST /alerts/{alert_id}/decisions` | `{decision, note}` | `Alert` |
| `GET /alerts/{alert_id}/fix` | | Bản sửa dựng từ phiên bản mới nhất. Tài liệu tải lên bằng Word nhận lại file `.docx` đó, chỗ sửa nằm trong Track Changes. Các trường hợp còn lại nhận file Markdown đã áp dụng `proposed_text`, tăng số phiên bản và đặt ngày hiệu lực theo chính sách mới. Phân biệt bằng `Content-Type` |
| `POST /rescans` | `{doc_id, as_of}` | `{resolved: Alert[], remaining: Alert[]}` |
| `POST /chat/runs` | `{as_of, stage}`; `stage` là `before` hoặc `after` | `ChatRun` |
| `GET /chat/runs` | | `ChatRun[]`, mới nhất trước |
| `POST /demo/reset` | | `{documents}`; nạp lại kho giả lập, xóa cảnh báo của kho demo. Trả 403 khi `KG_AUTH=password` |

## Đăng nhập

Các đường dẫn dưới đây chỉ có khi `KG_AUTH=password`. Với `KG_AUTH=demo`, chúng trả 404. API cũng từ chối khởi động ở chế độ `demo` khi kho đã có tài khoản, để quên một biến môi trường không mở kho thật cho mọi người.

| Phương thức và đường dẫn | Đầu vào | Đầu ra |
|---|---|---|
| `POST /session` | `{username, password}` | `Account`, kèm cookie `kg_session` |
| `GET /session` | | `Account` của người đang đăng nhập |
| `DELETE /session` | | 204, xóa phiên đang dùng |
| `POST /session/password` | `{current_password, new_password}` | 204, kết thúc mọi phiên của tài khoản, kể cả phiên đang dùng |
| `GET /accounts` | | `Account[]` |
| `POST /accounts` | `{username, display_name, role, unit, password}` | `Account` |
| `PATCH /accounts/{username}` | một hoặc nhiều trường `display_name`, `role`, `unit`, `active`, `password` | `Account` |

- Mọi đường dẫn đều trả 401 khi chưa có phiên, trừ `GET /health` và `POST /session`.
- Phiên hết hạn sau 12 giờ. Đổi mật khẩu, đổi vai trò hoặc khóa tài khoản sẽ kết thúc mọi phiên của tài khoản đó.
- `unit` bắt buộc khi `role` là `doc_owner`. Đổi `unit` có hiệu lực ngay, không cần đăng nhập lại.
- Tên đăng nhập không phân biệt chữ hoa và chữ thường. Mật khẩu cần từ 10 đến 200 ký tự. Dãy phím liền nhau, một ký tự lặp lại hoặc tên đăng nhập kèm vài ký tự bị từ chối.
- `must_change_password` là `true` khi mật khẩu do HR đặt qua `POST /accounts` hoặc `PATCH`. Khi đó tài khoản chỉ gọi được `GET /session`, `DELETE /session` và `POST /session/password`. Đường dẫn khác trả 403 `password_change_required`. Mật khẩu mới phải khác mật khẩu đang dùng.
- Đăng nhập lại trên cùng trình duyệt sẽ kết thúc phiên cũ của trình duyệt đó.
- Nhập sai 5 lần trong 15 phút thì tên đăng nhập đó bị chặn tạm. Bộ đếm nằm trong bộ nhớ, nên khởi động lại API sẽ xóa nó. Đặt lại mật khẩu, kể cả bằng dòng lệnh, cũng bắt đầu đếm lại.
- Tối đa 16 lượt đăng nhập được chờ cùng lúc. Lượt thừa nhận 503 `busy`, nhờ đó người đã đăng nhập vẫn dùng được khi có người gửi dồn dập.
- Yêu cầu khác `GET` bị từ chối khi header `Origin` không khớp địa chỉ người dùng đang mở. API so với `X-Forwarded-Host` do Next.js ghi, hoặc với `Host` khi được gọi thẳng.
- API không cho khóa hoặc đổi vai trò tài khoản HR cuối cùng còn dùng được.
- HR không đặt lại được mật khẩu của chính mình qua `PATCH`. Họ dùng `POST /session/password`, vì đường dẫn này hỏi mật khẩu hiện tại.
- `decided_by` của quyết định là tên hiển thị kèm tên đăng nhập, ví dụ `Nguyễn Thị Lan (lan)`, vì hai người có thể trùng tên.

## Kiểu dữ liệu

```ts
type Role = "hr" | "doc_owner" | "ai_team" | "staff";
type Account = { username: string; display_name: string; role: Role; active: boolean; must_change_password: boolean; unit: string };

type Label = "CONFLICT" | "STALE" | "COMPATIBLE" | "NEEDS_REVIEW";
type AlertStatus = "pending" | "approved" | "exception" | "verifying" | "resolved";

type Document = {
	doc_id: string; version: string; title: string; owner: string;
	status: "published" | "archived";
	effective_from: string; effective_to: string | null; supersedes: string | null;
	confirmed: boolean; // đã có người xác nhận phiên bản này là nguồn chuẩn
	can_confirm: boolean; // người gọi được xác nhận hoặc bỏ xác nhận phiên bản này
	authority_changes: { confirmed: boolean; changed_by: string; changed_at: string }[]; // cũ nhất trước
	versions: string[]; readable: boolean;
	visible_to: Role[] | null; // null khi vai trò không được xem tài liệu
};

// Thông tin nhập tay cho Word và PDF. File .md tự ghi các trường này ở đầu trang.
type DocumentMeta = {
	doc_id: string; version: string; title: string; owner: string;
	effective_from: string; effective_to: string | null; supersedes: string; visible_to: Role[];
};

// Đoạn mà vai trò không được xem: quote là null và chỉ chunk_id, doc_id, owner có giá trị.
// Các trường còn lại đều là null. chunk_id khi đó là mã thay thế, đổi mỗi lần khởi động máy chủ.
type Passage = {
	chunk_id: string; doc_id: string; version: string; title: string; owner: string;
	locator: string; heading: string; quote: string | null;
	status: "published" | "archived"; effective_from: string; effective_to: string | null;
};

type Decision = { decision: "approve" | "exception" | "verify"; decided_by: string; decided_at: string; note: string };

type Alert = {
	alert_id: string; label: Label; as_of: string; status: AlertStatus;
	assignee: string; due_on: string; overdue: boolean; judge: string;
	hidden: boolean;
	reason: string | null; question: string | null; ask: string | null; proposed_text: string | null;
	problems: string[]; can_decide: boolean; can_approve: boolean;
	source: Passage; source_official: boolean; target: Passage; superseded: Passage | null;
	decisions: Decision[];
};

type Evaluation = { as_of: string; label: Label; reason: string; source: Passage; upcoming: string | null };

type ScanResult = {
	doc_id: string; as_of: string; judge: string; duration_ms: number; cost_usd: number | null;
	alerts: Alert[];
	compatible: { source: Passage; target: Passage; reason: string }[];
	upcoming: { source: Passage; target: Passage; reason: string }[];
	unchecked: { passage: Passage; reason: string }[];
};

type AuditResult = {
	as_of: string; judge: string; duration_ms: number; cost_usd: number | null;
	documents: number; clauses: number; pairs: number; related_pairs: number; out_of_budget: boolean;
	alerts: Alert[];
	compatible: { source: Passage; target: Passage; reason: string }[];
	unchecked: { passage: Passage; reason: string }[];
	skipped: { document: Document; reason: string }[];
};

type ChatAnswer = {
	id: string; question: string; expected: string; expected_source: string | null;
	retrieved: Passage[]; answer: string | null; cited: string[];
	source_correct: boolean | null; error: string | null; hidden: boolean;
};
type ChatRun = { run_id: string; stage: "before" | "after"; as_of: string; model: string | null; created_at: string; answers: ChatAnswer[] };
```

`hidden` là `true` khi vai trò không được xem một trong hai nguồn điều khoản cũ mà nguồn thay thế, hoặc phiên bản chính sách đã bỏ điều khoản đó. Khi đó `reason`, `question`, `ask` và `proposed_text` đều là `null`, và cả hai đoạn được trả về như đoạn bị ẩn. `compatible`, `upcoming` và `unchecked` theo cùng quy tắc, `reason` được thay bằng câu báo bị ẩn.

File Word được chia theo tiêu đề và theo các dòng "Điều", "Mục", "Chương" gõ tay. Số thứ tự tự động của Word được tính lại để vị trí trùng với số người dùng thấy. File không có tiêu đề nào thì mỗi đoạn là một vị trí. Mỗi dòng của bảng thành một dòng chữ. File còn thay đổi chưa chốt trong Track Changes bị từ chối. Mỗi trang PDF là một vị trí.

`unchecked` liệt kê điều khoản không được quét và đoạn liên quan chưa được đối chiếu, kèm lý do. Giao diện phải hiện danh sách này, vì "không có cảnh báo" không có nghĩa là đã kiểm tra hết.

Lượt quét dùng phiên bản áp dụng vào `as_of` và các phiên bản sẽ áp dụng sau đó. Phiên bản có ngày hiệu lực muộn nhất được áp dụng, thứ tự tải lên chỉ dùng khi trùng ngày. Tài liệu bị thay thế không còn áp dụng, trừ khi tài liệu thay thế nó đã bị rút lại, tức là lưu trữ mà không ghi ngày kết thúc và không có bản nối tiếp. Mỗi điều khoản được đối chiếu với tối đa 50 đoạn.

Khi người dùng đã đánh dấu ngoại lệ cho đúng hai đoạn văn đó, lượt quét sau giữ trạng thái `exception` và chép lại quyết định cũ vào `decisions`. Việc này áp dụng cho ngày đối chiếu khác và cho phiên bản mới còn giữ nguyên văn và tên mục, vì tên mục có thể nêu phạm vi. Quyết định đồng ý không được chép.

Cảnh báo chưa ai quyết định thì không tạo thêm bản thứ hai khi đối chiếu lại vào ngày khác. Lượt sau cập nhật `as_of` và kết luận của chính cảnh báo đó, và giữ `due_on` sớm hơn. Khi bộ đối chiếu gặp lỗi, kết luận đã có được giữ nguyên.

`POST /audits` rà soát toàn kho mà không cần có gì thay đổi. Nó đối chiếu mọi điều khoản đặt ra quy định trong các tài liệu áp dụng vào `as_of` với đoạn liên quan ở tài liệu khác. Đoạn liên quan là 5 đoạn đứng đầu khi truy xuất, cộng mọi đoạn có ít nhất một nửa số từ của điều khoản, tối đa 50 đoạn mỗi điều khoản. Mỗi cặp đoạn được đối chiếu nhiều nhất một lần, cặp dễ trái nhau được đối chiếu trước.

- `documents` là số tài liệu đang áp dụng, `clauses` là số điều khoản đặt ra quy định trong đó. `skipped` liệt kê tài liệu không áp dụng vào ngày này.
- `related_pairs` là số cặp đoạn liên quan tìm được. `pairs` là số cặp đã có kết luận. `pairs` nhỏ hơn `related_pairs` khi lượt chạy chạm giới hạn hoặc có cặp gặp lỗi.
- Cặp chưa tới lượt nằm trong `unchecked`. `out_of_budget` là `true` khi lượt chạy dừng vì hết ngân sách. Gọi lại với cùng `as_of` thì làm tiếp phần còn lại, vì câu trả lời hợp lệ của LLM đã được lưu. Lượt chạy dừng khi hết ngân sách, hoặc khi bộ đối chiếu lỗi 5 cặp liền nhau. Cặp lỗi vẫn thành cảnh báo `NEEDS_REVIEW` bị khóa duyệt, như ở `/scans`.
- `source` là bên đã được xác nhận là nguồn chuẩn. Khi hai bên ngang quyền, văn bản có tên chính sách hoặc có khai báo thay thế được chọn trước, sau đó xếp theo mã tài liệu. Cảnh báo có sẵn của cùng hai đoạn và cùng ngày giữ nguyên chiều, nên không tạo cảnh báo thứ hai. Nếu sau đó có người xác nhận bên kia là nguồn chuẩn, cảnh báo chưa ai quyết định được thay bằng cảnh báo theo chiều mới.
- Lượt rà soát không xét điều khoản đã bị bỏ và không nhắc trước việc sắp xảy ra. Hai việc này thuộc `/scans`.

Khi chưa ai xác nhận bên nào là nguồn chuẩn, cảnh báo `CONFLICT` và `STALE` nói rõ điều đó trong `reason` và không có `proposed_text`. `CONFLICT` khi đó được giao cho người phụ trách của cả hai tài liệu. Bên cần sửa có thể là `source`, nên `/rescans` cũng đối chiếu lại các cảnh báo mà `source` thuộc tài liệu vừa sửa.

Lượt quét lại không đóng cảnh báo vừa có người ghi quyết định trong lúc đối chiếu. Cảnh báo đó giữ quyết định của họ và không nằm trong `resolved`.

Trong `ScanResult`, `upcoming` liệt kê các đoạn sẽ trái chính sách vào ngày chính sách mới, hoặc bản mới đã tải lên của tài liệu đích, bắt đầu có hiệu lực. Trong `Evaluation`, `upcoming` là phần giải thích của các đoạn đó, hoặc `null` khi không có.

Bản mới của một tài liệu bị hạn chế, hoặc tài liệu thay thế nó, phải ghi `visible_to`. Để công khai, liệt kê đủ bốn vai trò. Tài liệu mới không ghi `visible_to` thì mọi vai trò đều xem được.

Người duyệt tự xác nhận câu trả lời của chatbot đúng hay sai về nội dung. API chỉ tự chấm nguồn qua `source_correct`.

`expected_source` luôn có dạng `"<mã tài liệu>, <vị trí>"`, ví dụ `"HR-02, Mục 2.1"`. Giá trị là `null` khi câu hỏi không có nguồn kỳ vọng. Khi vai trò không được xem tài liệu đó, giá trị chỉ còn mã tài liệu, ví dụ `"HR-02"`, và `expected` là câu báo bị ẩn.

Trong `ChatAnswer`, `hidden` là `true` khi chatbot đã trả lời nhưng vai trò không được xem đủ các đoạn đã truy xuất. Khi đó `answer` và `error` đều là `null`. `error` khác `null` chỉ khi chatbot không trả lời được.

## Lỗi

Mọi lỗi trả về `{error: {code, message}}`. `message` là tiếng Việt và nêu cách xử lý.

| Mã HTTP | `code` | Khi nào |
|---|---|---|
| 400 | `invalid_document` | File thiếu thông tin hoặc sai định dạng, tài liệu nối tiếp một tài liệu bị hạn chế mà không ghi `visible_to`, hoặc hai tài liệu khai báo thay thế lẫn nhau |
| 400 | `invalid_account` | Tên đăng nhập, tên hiển thị hoặc mật khẩu không hợp lệ |
| 400 | `wrong_password` | Mật khẩu hiện tại không đúng khi đổi mật khẩu |
| 401 | `unauthenticated` | Chưa đăng nhập, phiên đã hết hạn hoặc đăng nhập sai |
| 403 | `forbidden` | Vai trò không được xem nguồn hoặc không được duyệt |
| 403 | `password_change_required` | Tài khoản còn dùng mật khẩu do HR đặt |
| 403 | `wrong_origin` | Yêu cầu thay đổi dữ liệu đến từ một trang khác |
| 404 | `not_found` | Không có tài liệu hoặc cảnh báo |
| 409 | `version_conflict` | Cùng phiên bản nhưng khác nội dung |
| 409 | `account_exists` | Tên đăng nhập đã có |
| 409 | `last_hr` | Thay đổi làm mất tài khoản HR cuối cùng còn dùng được |
| 409 | `blocked` | Cảnh báo bị khóa duyệt vì trích dẫn không khớp |
| 409 | `version_conflict` | Đoạn cần sửa đã đổi ở phiên bản mới hơn |
| 411 | `length_required` | Yêu cầu không ghi `Content-Length` |
| 422 | `invalid_request` | Dữ liệu gửi lên sai kiểu |
| 429 | `too_many_attempts` | Nhập sai mật khẩu 5 lần trong 15 phút |
| 500 | `internal` | Lỗi máy chủ, xem log |
| 503 | `busy` | Quá nhiều lượt đăng nhập cùng lúc |
| 503 | `retrieval_unavailable` | Không tải được mô hình embedding |
| 503 | `llm_not_configured` | Chức năng cần LLM nhưng chưa có khóa |
