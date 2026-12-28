# Hợp đồng API

FastAPI phục vụ giao diện Next.js trong `web/`. Mọi đường dẫn bắt đầu bằng `/api`. JSON dùng `snake_case`, ngày dạng `YYYY-MM-DD`, thời điểm dạng ISO 8601 UTC.

Vai trò: `hr`, `doc_owner`, `ai_team`, `staff`. Biến `KG_AUTH` chọn cách API biết ai đang gọi:

- `demo` (mặc định): API tin hai header `X-KG-User` và `X-KG-Role`. Tên có dấu được mã hóa bằng `encodeURIComponent`. Cách này chỉ minh họa quyền xem, vì ai cũng tự nhận vai được.
- `password`: API bỏ qua hai header đó. Tên và vai trò lấy từ phiên đăng nhập trong cookie `kg_session`. Xem mục [Đăng nhập](#đăng-nhập).

| Việc | Vai trò được làm |
|---|---|
| Xem danh sách tài liệu, cảnh báo và lượt chạy chatbot | Mọi vai trò, nội dung bị ẩn theo quyền xem |
| Đối chiếu cảnh báo vào ngày khác (`evaluate`) | Mọi vai trò xem được các nguồn. Khi `KG_JUDGE=llm` thì chỉ `hr`, `doc_owner`, `ai_team`, vì mỗi lần là một lần gọi có tính phí |
| Tải tài liệu mới lên, quét, rà soát toàn kho, chạy bộ câu hỏi chatbot, tải báo cáo, nạp lại kho demo | `hr`, `doc_owner`, `ai_team` |
| Thêm phiên bản, thay bản Word gốc, đổi người phụ trách | `hr`, và `doc_owner` đang phụ trách tài liệu đó |
| Khai báo tài liệu khác thay thế một tài liệu (`supersedes`) | `hr`, và `doc_owner` đang phụ trách tài liệu bị thay thế |
| Đổi người được xem, đánh dấu không gửi ra ngoài (`access`) | `hr`, và `doc_owner` đang phụ trách và còn xem được tài liệu đó |
| Quét lại (`rescans`), vì việc này có thể đóng cảnh báo | `hr`, và `doc_owner` đang phụ trách tài liệu đó |
| Xem và tạo tác vụ nền (`jobs`), xem chi phí trong ngày | `hr`, `doc_owner`, `ai_team`. Tác vụ quét lại cần đúng quyền của `rescans` |
| Hủy và chạy tiếp tác vụ nền | `hr`, và người đã tạo tác vụ |
| Tạo lượt mới thay cho tác vụ dừng vì cách đối chiếu đã đổi | Như chạy tiếp, và cần đúng quyền như lúc tạo tác vụ |
| Dừng hoặc mở lại việc gửi ra ngoài, đồng bộ thư mục ngay | `hr` |
| Xem và nhập tệp trong thư mục được theo dõi | `hr`, và `doc_owner` với tệp của tài liệu họ phụ trách |
| Quản lý tài khoản | `hr` |
| Chuyển việc cho người khác | `hr`, và `doc_owner` được quyết định cảnh báo đó. Người nhận cũng phải quyết định được và đọc được mọi tài liệu làm bằng chứng |
| Khai báo ngày nghỉ, xem tình trạng gửi email | `hr`. Khi chia phòng ban thì là quản trị |
| Xác nhận câu trả lời của chatbot đúng hay sai | `hr`, và `doc_owner` phụ trách nguồn mong đợi của câu hỏi. Câu không có nguồn mong đợi chỉ `hr` xác nhận |
| Quyết định cảnh báo, gộp hoặc tách vụ việc, tải bản sửa | `hr`, và `doc_owner` phụ trách một trong hai tài liệu của cảnh báo |
| Xác nhận hoặc bỏ xác nhận nguồn chuẩn | `hr`, và `doc_owner` phụ trách tài liệu đó cùng tài liệu mà nó thay thế |
| Xác nhận đã tự đọc phần file mà hệ thống không đọc được | `hr`, và `doc_owner` phụ trách tài liệu đó |

Quyền luôn tính theo người phụ trách đang lưu trong kho. Trường `owner` trong file tải lên không cho thêm quyền nào. Tải lại đúng file đã có thì ai cũng làm được, vì không có gì thay đổi. Mọi quyền nằm trong `src/knowledgeguard/access.py`.

Khi kho chia phòng ban (`KG_DEPARTMENTS`), mọi quyền ở bảng trên chỉ áp dụng trong phòng ban của người gọi. `hr` là người phân xử của phòng ban đó, còn quản lý tài khoản thuộc về tài khoản có `is_admin`. Xem [Phòng ban](#phòng-ban).

`doc_owner` phụ trách một tài liệu khi đơn vị của họ trùng với `owner` ở phiên bản hiện tại của tài liệu. Phép so bỏ qua chữ hoa và khoảng trắng thừa. Đơn vị là `unit` của tài khoản, hoặc tên trong `X-KG-User` ở chế độ `demo`.

Vai trò không đủ quyền nhận lỗi 403 `forbidden`. `as_of` nằm trong khoảng 1900-01-01 đến 2999-12-31.

`doc_id` và `version` được mã hóa bằng `encodeURIComponent` khi nằm trong đường dẫn và có thể chứa dấu `/`.

| Phương thức và đường dẫn | Đầu vào | Đầu ra |
|---|---|---|
| `GET /health` | | `{status, auth, needs_first_account, judge, retrieval, llm_configured, outbound, today, draft_folder}`; `draft_folder` là `true` khi máy chủ có thư mục nhận bản nháp; `outbound` là `true` khi được phép gửi nội dung tới LLM, không tính chatbot đích |
| `GET /documents` | | `Document[]` |
| `GET /documents/unclassified` | | `Document[]`; mọi phiên bản chưa ghi ai được xem mà người gọi phụ trách, gồm cả dữ liệu có từ trước. Dành cho `hr`, `doc_owner` |
| `GET /documents/{doc_id}/versions/{version}` | | `{document: Document, chunks: Passage[]}` |
| `POST /documents` | multipart `file` (`.md`, `.docx`, `.pdf`, tối đa 8 MB), `authoritative` (`true` hoặc `false`), `meta` (JSON `DocumentMeta`, bắt buộc với `.docx` và `.pdf`, không được có với `.md`) | `{document, kind, changed_clauses, warnings}`; `kind` là `new`, `new_version` hoặc `unchanged`; `warnings` là các phần của file gốc không đọc được, viết thành câu. Bản có cấu trúc nằm trong `document.reading` |
| `PUT /documents/{doc_id}/versions/{version}/authority` | `{confirmed}` | `Document`. Xác nhận hoặc bỏ xác nhận nguồn chuẩn; cảnh báo đã có chỉ đổi ở lượt đối chiếu sau |
| `PUT /documents/{doc_id}/versions/{version}/access` | `{visible_to, local_only}`; `visible_to` phải có `hr`, bỏ `local_only` khi không chọn gì về việc gửi ra ngoài | `Document`. Có hiệu lực ngay. Vai không được chọn mất quyền ở mọi phiên bản của tài liệu. Phiên bản khác không được mở rộng thêm, trừ bản chưa phân loại nhận cùng danh sách. `local_only` áp dụng cho cả tài liệu |
| `POST /documents/{doc_id}/versions/{version}/reading-confirmations` | `{note, confirmed}`; `note` bắt buộc, `confirmed` mặc định `true`, `false` để rút lại | `Document`. Ghi người đã tự đọc phần còn thiếu, cảnh báo chỉ đóng ở lượt quét lại sau đó. Rút lại thì các cảnh báo đã đóng nhờ xác nhận được mở lại với trạng thái trước khi đóng. Trả 409 `blocked` khi không có gì để xác nhận hoặc rút lại |
| `POST /scans` | `{doc_id, as_of}` | `ScanResult` |
| `POST /audits` | `{as_of}` | `AuditResult` |
| `GET /alerts` | query `status`, `label` | `Alert[]`, sắp theo `due_on` |
| `GET /cases` | query `status` (thêm `upcoming`), `label`, `mine` | `Case[]`, mỗi vấn đề một dòng, sắp theo `due_on`. Hàng chờ dùng đường dẫn này |
| `GET /cases/{case_id}` | | `Case & {history: CaseHistory}`. Vụ việc đã gộp trả về vụ việc nhận nó |
| `POST /cases/{case_id}/links` | `{other_id, same}`, lấy từ `Case.links` | `Case`. `same: true` để gộp vào vụ việc có trước và giữ hạn sớm hơn, `false` để giữ riêng hoặc tách ra. Trả 404 khi giữa hai vụ việc không có gợi ý |
| `GET /cases/{case_id}/assignees` | | `{username, name}[]`, tài khoản nhận được việc này, trừ người đang giữ |
| `POST /cases/{case_id}/transfers` | `{to, reason, revision}`; `to` là tên đăng nhập, `revision` lấy từ `Task` | `Case`. Hạn giữ nguyên |
| `GET /notifications` | | `{unread, items: Notice[]}` của người đang đăng nhập, mới nhất trước. Bản demo luôn trống |
| `POST /notifications/read` | `{ids}` | Như `GET /notifications` |
| `GET /outbox` | | `Outbox`, tình trạng gửi email |
| `POST /outbox/{id}/retry` | | `Outbox`. Chỉ gửi lại email đang `failed` |
| `GET /calendar` | | `Calendar` |
| `PUT /calendar` | `{days, kind, note}`; `days` tối đa 400 ngày; `kind` là `off`, `work`, hoặc `null` để bỏ khai báo | `Calendar` |
| `GET /overview` | | `{today, documents, unfinished, overdue, labels, statuses, owners, upcoming, follow_up, expiring}`, đếm theo vụ việc; việc chưa xong gồm `pending`, `verifying` và `approved`; `upcoming` đếm riêng |
| `GET /report` | | file Word tổng hợp cảnh báo; dành cho `hr`, `doc_owner`, `ai_team` |
| `GET /alerts/{alert_id}` | | `Alert` |
| `POST /alerts/{alert_id}/evaluate` | `{as_of}` | `Evaluation`, không lưu |
| `POST /alerts/{alert_id}/decisions` | `{decision, note, evidence, scope, basis, expires_on}`; `evidence` lấy từ `Alert.evidence`; ba trường cuối không bắt buộc và chỉ dùng với `exception` | `Alert`. Trả 409 `evidence_changed` khi bằng chứng đã đổi, xem [Duyệt đúng bản](#duyệt-đúng-bản) |
| `GET /alerts/{alert_id}/fix` | | Bản sửa dựng từ phiên bản mới nhất. Tài liệu tải lên bằng Word nhận lại file `.docx` đó, chỗ sửa nằm trong Track Changes. Các trường hợp còn lại nhận file Markdown đã áp dụng `proposed_text`, tăng số phiên bản và đặt ngày hiệu lực theo chính sách mới. Phân biệt bằng `Content-Type` |
| `GET /alerts/{alert_id}/draft-preview` | | `DraftPreview`, không ghi gì. Xem [Bản nháp trong thư mục](#bản-nháp-trong-thư-mục) |
| `GET /alerts/{alert_id}/drafts` | | `Draft[]`, cũ nhất trước, gồm cả bản đã hoàn tác. Rỗng khi máy chủ chưa khai báo thư mục |
| `POST /alerts/{alert_id}/drafts` | `{fingerprint, acknowledge_restricted}` | `Draft` |
| `POST /alerts/{alert_id}/drafts/{id}/undo` | | `Draft` |
| `GET /departments` | | `string[]`, phòng ban mặc định đứng đầu. Rỗng khi kho không chia phòng ban |
| `PUT /documents/{doc_id}/department` | `{department, shared_with}` | 204. Áp dụng cho mọi phiên bản, có hiệu lực ngay |
| `POST /rescans` | `{doc_id, as_of}` | `{resolved: Alert[], remaining: Alert[], held: Alert[], unread: UnreadDocument[], unchecked: {passage: Passage, reason: string}[]}`; `held` chưa đóng vì tài liệu còn đọc thiếu, `unchecked` là đoạn không được gửi cho LLM nên cảnh báo của nó cũng chưa đóng được |
| `POST /jobs` | `{kind, doc_id, as_of}`; `kind` là `scan`, `audit` hoặc `rescan`; bỏ `doc_id` khi `audit` | 202 và `Job`. Gửi lại khi đúng việc đó chưa xong thì nhận lại tác vụ cũ |
| `GET /jobs` | | `Job[]`, mới nhất trước, gồm mọi tác vụ chưa xong và 50 tác vụ gần nhất |
| `GET /jobs/{job_id}` | | `Job` kèm `result`: `ScanResult`, `AuditResult`, kết quả của `/rescans`, hoặc `null` |
| `POST /jobs/{job_id}/cancel` | | `Job`. Tác vụ đang chạy dừng trước cặp tiếp theo. 409 `blocked` khi đã dừng |
| `POST /jobs/{job_id}/resume` | | `Job`. Chạy tiếp tác vụ `paused` hoặc `failed` với ngân sách mới. 409 `blocked` với trạng thái khác, hoặc khi `stop.code` là `judge_unknown` |
| `POST /jobs/{job_id}/replace` | | 202 và `Job` là lượt mới cho cùng việc, cùng tài liệu và cùng ngày. Gửi lại thì nhận lại đúng lượt đó. 409 `blocked` khi tác vụ không dừng vì `judge_changed` hoặc `judge_unknown` |
| `GET /outbound` | | `Outbound` |
| `PUT /outbound/stop` | `{stopped, note}`; `note` bắt buộc | `Outbound`. Có hiệu lực từ yêu cầu tiếp theo tới LLM, ở mọi tuyến |
| `GET /source` | | `Source`; `enabled` là `false` khi không đặt `KG_SOURCE_DIR` |
| `POST /source/sync` | | 202 và `Source`. Xem lại thư mục ngay và đọc lại nội dung mọi tệp |
| `POST /source/files/{file_key}/import` | `{checksum, meta}`; `meta` là `DocumentMeta`, bắt buộc với Word và PDF, không có với `.md` | `Document`. 409 `version_conflict` khi tệp đã đổi so với `checksum` |
| `POST /chat/runs` | `{as_of, stage, target}`; `stage` là `before` hoặc `after`; `target` là `sample` (mặc định) hoặc `http` | `ChatRun`. Trả 409 `chat_target_off` khi chưa khai báo chatbot đích, `outbound_blocked` khi chính sách chưa cho gửi |
| `POST /chat/ask` | `{question}`, từ 1 đến 500 ký tự | `ChatReply`. Mọi vai đều hỏi được chatbot mẫu. Chỉ tìm trong tài liệu người hỏi được xem. Không lưu gì. Trả 400 `invalid_request` khi ngày trong câu hỏi không có thật |
| `GET /chat/runs` | | `ChatRun[]`, mới nhất trước |
| `POST /chat/runs/{run_id}/answers/{answer_id}/reviews` | `{correct, note}` | `ChatRun`. Ghi thêm một lần xác nhận câu trả lời, có thể đóng việc đồng bộ. Trả 409 `blocked` khi câu đó sai nguồn hoặc chưa có câu trả lời |
| `GET /chat/targets` | | `{kind, name, problem}[]`; `problem` khác `null` khi chưa hỏi được chatbot đó |
| `GET /chat/sync-tasks` | | `SyncTask[]`, việc đang mở đứng trước |
| `POST /chat/sync-tasks/{id}/questions/{key}/waiver` | `{note, close_task}`; `note` bắt buộc, `close_task` mặc định là `false` | `SyncTask`. Bỏ một câu có lý do. Lỗi ghi ở phần `SyncTask` |
| `POST /demo/reset` | | `{documents}`; nạp lại kho giả lập, xóa cảnh báo của kho demo. Trả 403 khi `KG_AUTH=password` |

## Phòng ban

Chỉ có khi đặt `KG_DEPARTMENTS`. Lý do thiết kế nằm ở ADR-011 trong [kiến trúc](architecture.md).

- Người gọi đọc được tài liệu khi phòng ban của họ giữ hoặc được chia sẻ tài liệu đó, và vai của họ nằm trong `visible_to`.
- `GET /documents`, `/overview`, `/report`, lịch sử chatbot và việc đồng bộ bỏ hẳn tài liệu của phòng ban khác chưa được chia sẻ. Câu hỏi chatbot về tài liệu đó cũng không được nêu.
- Cảnh báo có một bên đọc được và một bên không thì `hidden` là `true`, chỉ còn mã tài liệu và người phụ trách. Cảnh báo có cả hai bên thuộc phòng ban khác không có trong danh sách, và mở thẳng thì nhận 404.
- `unchecked` của lượt quét có thêm tài liệu của phòng ban khác còn phần chưa đọc được, chỉ gồm mã và người phụ trách.
- Cảnh báo giữa hai phòng ban do người phụ trách tài liệu đích quyết định, khi họ đọc được cả hai bên.
- Vụ việc theo cùng quy tắc với cảnh báo. `period_from` và `period_to` là `null` khi người gọi không đọc được phòng ban giữ tài liệu nguồn. Bản mới của tài liệu ở phòng ban khác được gọi là "bản mới" thay cho số phiên bản.
- Tác vụ nền về tài liệu của phòng ban khác không có trong danh sách, và mở thẳng thì nhận 404. Tài khoản `is_admin` vẫn thấy tác vụ đó để hủy, nhưng `doc_id` và `result` là `null`. Lý do dừng của lượt rà soát toàn kho chỉ hiện cho người tạo.
- Người tạo, người phân xử của phòng ban giữ tài liệu và `is_admin` hủy được tác vụ. Chạy tiếp còn cần đúng quyền như lúc tạo.
- Người phân xử của phòng ban nào cũng dừng được việc gửi ra ngoài. Chỉ `is_admin` mở lại được.
- `is_admin` xem tình trạng thư mục nguồn và chạy đồng bộ, dù vai của họ là gì. Nhập một tệp cần phụ trách tài liệu của tệp đó. Tệp chưa rõ thuộc tài liệu nào do người phân xử của phòng ban mặc định nhập. Tài liệu mới từ thư mục thuộc phòng ban mặc định và chờ phân loại.
- `PUT /documents/{doc_id}/department` cần quyền như đổi người được xem. Đổi `department` cần vai `hr` của phòng ban đang giữ. Tên lạ nhận 400 `invalid_department`.
- Trong phần Đăng nhập dưới đây, "HR" quản lý tài khoản được thay bằng tài khoản có `is_admin`. `POST /accounts` cần thêm `department`, và nhận `is_admin`. Khóa hoặc rút quyền quản trị cuối cùng nhận 409 `last_admin`. Quản trị không đổi được vai trò, đơn vị, phòng ban hay quyền quản trị của chính mình.

## Bản nháp trong thư mục

Chỉ có khi đặt `KG_DRAFT_DIR`. Nếu chưa đặt, xem trước và ghi nhận 404. Lý do thiết kế nằm ở ADR-012. Bản nháp không phải là phiên bản của tài liệu, nên cảnh báo vẫn `approved` cho tới khi bản sửa được tải lên và quét lại.

Người gọi phải quyết định được cảnh báo, và cảnh báo phải `approved`. Lỗi có thể gặp:

| Mã | Khi nào |
|---|---|
| 409 `blocked` | Chưa ai đồng ý sửa, cảnh báo bị khóa duyệt, hoặc một bên đã bị thu hồi khỏi kho nguồn |
| 409 `evidence_changed` | Có bản khác đang áp dụng thay cho bản mà cảnh báo trích, xem [Duyệt đúng bản](#duyệt-đúng-bản) |
| 409 `preview_outdated` | Tài liệu, quyết định, người được xem hoặc thư mục đã đổi sau lần xem trước. Chưa ghi gì |
| 409 `acknowledgement_required` | `restricted` có tài liệu mà `acknowledge_restricted` chưa là `true` |
| 403 `forbidden` | Người gọi không phụ trách mọi tài liệu trong `restricted` |
| 409 `draft_exists` | Cảnh báo đang có một bản nháp còn nguyên trong thư mục |
| 409 `draft_not_removed` | Hoàn tác không xóa gì, vì file đã bị sửa, không còn hoặc đang được mở |
| 503 `draft_folder_unavailable` | Không mở hoặc không ghi được vào thư mục |

Gửi lại `POST` với cùng `fingerprint` trả về đúng bản nháp đã ghi. Hoàn tác hai lần cũng vậy.

## Đăng nhập

Các đường dẫn dưới đây chỉ có khi `KG_AUTH=password`. Với `KG_AUTH=demo`, chúng trả 404. API cũng từ chối khởi động ở chế độ `demo` khi kho đã có tài khoản, để quên một biến môi trường không mở kho thật cho mọi người.

| Phương thức và đường dẫn | Đầu vào | Đầu ra |
|---|---|---|
| `POST /session` | `{username, password}` | `Account`, kèm cookie `kg_session` |
| `GET /session` | | `Account` của người đang đăng nhập |
| `DELETE /session` | | 204, xóa phiên đang dùng |
| `POST /session/password` | `{current_password, new_password}` | 204, kết thúc mọi phiên của tài khoản, kể cả phiên đang dùng |
| `GET /accounts` | | `Account[]` |
| `POST /accounts` | `{username, display_name, role, unit, email, password}` | `Account` |
| `GET /accounts/{username}/sessions` | | `{started_at, last_seen, expires_at}[]`, các phiên còn hạn, phiên vừa hoạt động đứng đầu |
| `DELETE /accounts/{username}/sessions` | | 204, kết thúc mọi phiên của tài khoản, không khóa tài khoản |
| `PATCH /accounts/{username}` | một hoặc nhiều trường `display_name`, `role`, `unit`, `email`, `active`, `password` | `Account` |

- Mọi đường dẫn đều trả 401 khi chưa có phiên, trừ `GET /health` và `POST /session`.
- Phiên hết hạn sau 12 giờ, hoặc sớm hơn khi không hoạt động quá `KG_SESSION_IDLE_MINUTES` phút. Mặc định là 60 phút ở `KG_MODE=server` và không giới hạn ở `local`. Đổi mật khẩu, đổi vai trò hoặc khóa tài khoản sẽ kết thúc mọi phiên của tài khoản đó.
- `email` là nơi nhận thông báo và có thể trống. Chỉ nhận một địa chỉ dạng `ten@tenmien`.
- `unit` bắt buộc khi `role` là `doc_owner`. Đổi `unit` có hiệu lực ngay, không cần đăng nhập lại.
- Tên đăng nhập không phân biệt chữ hoa và chữ thường. Mật khẩu cần từ 10 đến 200 ký tự. Dãy phím liền nhau, một ký tự lặp lại hoặc tên đăng nhập kèm vài ký tự bị từ chối.
- `must_change_password` là `true` khi mật khẩu do HR đặt qua `POST /accounts` hoặc `PATCH`. Khi đó tài khoản chỉ gọi được `GET /session`, `DELETE /session` và `POST /session/password`. Đường dẫn khác trả 403 `password_change_required`. Mật khẩu mới phải khác mật khẩu đang dùng.
- Đăng nhập lại trên cùng trình duyệt sẽ kết thúc phiên cũ của trình duyệt đó.
- Nhập sai 5 lần trong 15 phút thì tên đăng nhập đó bị chặn tạm. Bộ đếm nằm trong bộ nhớ, nên khởi động lại API sẽ xóa nó. Đặt lại mật khẩu, kể cả bằng dòng lệnh, cũng bắt đầu đếm lại.
- Tối đa 16 lượt đăng nhập được chờ cùng lúc. Lượt thừa nhận 503 `busy`, nhờ đó người đã đăng nhập vẫn dùng được khi có người gửi dồn dập.
- Yêu cầu khác `GET` bị từ chối khi header `Origin` không khớp địa chỉ người dùng đang mở. API so với `X-Forwarded-Host` do Next.js ghi, hoặc với `Host` khi được gọi thẳng. Ở `KG_MODE=server`, API chỉ so với `KG_PUBLIC_URL`, bỏ qua mọi header `X-Forwarded-*`, và cookie luôn có `Secure`.
- API không cho khóa hoặc đổi vai trò tài khoản HR cuối cùng còn dùng được.
- HR không đặt lại được mật khẩu của chính mình qua `PATCH`. Họ dùng `POST /session/password`, vì đường dẫn này hỏi mật khẩu hiện tại.
- `decided_by` của quyết định là tên hiển thị kèm tên đăng nhập, ví dụ `Nguyễn Thị Lan (lan)`, vì hai người có thể trùng tên.

## Kiểu dữ liệu

```ts
type Role = "hr" | "doc_owner" | "ai_team" | "staff";
type Account = { username: string; display_name: string; role: Role; active: boolean; must_change_password: boolean; unit: string; email: string;
	department: string; // trống khi kho không chia phòng ban
	is_admin: boolean }; // quản lý tài khoản. Khi không chia phòng ban thì đúng bằng role === "hr"

type Label = "CONFLICT" | "STALE" | "COMPATIBLE" | "NEEDS_REVIEW";
type AlertStatus = "pending" | "approved" | "exception" | "verifying" | "resolved";

type Document = {
	doc_id: string; version: string; title: string; owner: string;
	status: "published" | "archived";
	effective_from: string; effective_to: string | null; supersedes: string | null;
	confirmed: boolean; // đã có người xác nhận phiên bản này là nguồn chuẩn
	can_confirm: boolean; // người gọi được xác nhận hoặc bỏ xác nhận phiên bản này
	authority_changes: { confirmed: boolean; changed_by: string; changed_at: string }[]; // cũ nhất trước
	can_update: boolean; // người gọi phụ trách tài liệu: thêm phiên bản, đổi người xem, quét lại được
	withdrawn: boolean; // tệp của phiên bản này đã bị xóa hoặc thu hồi khỏi kho nguồn, chỉ HR và người phụ trách còn xem được
	awaiting_classification: boolean; // chưa ghi ai được xem, chỉ có ở KG_AUTH=password
	local_only: boolean; // không được gửi ra dịch vụ bên ngoài
	access_changes: { visible_to: Role[]; local_only: boolean; changed_by: string; changed_at: string }[]; // cũ nhất trước
	reading: Reading | null; // null khi vai trò không được xem tài liệu
	can_confirm_reading: boolean; // người gọi được xác nhận đã tự đọc phần còn thiếu, hoặc rút lại xác nhận
	versions: string[]; readable: boolean;
	visible_to: Role[] | null; // null khi vai trò không được xem tài liệu, [] khi còn chờ phân loại
	department: { // null khi kho không chia phòng ban, hoặc khi không được xem tài liệu
		name: string; shared_with: string[]; can_share: boolean; can_move: boolean;
		changes: { department: string; shared_with: string[]; changed_by: string; changed_at: string }[]; // cũ nhất trước
	} | null;
};

type DraftPreview = {
	fingerprint: string; file_name: string; destination: string; is_word: boolean;
	doc_id: string; base_version: string; locator: string; before: string; after: string;
	meta_changes: { field: string; before: string; after: string }[]; // dòng đầu file đã đổi, trống với file Word
	restricted: { doc_id: string; owner: string }[]; // tài liệu không mở cho mọi người mà bản nháp dựa vào
	can_acknowledge: boolean; // người gọi phụ trách mọi tài liệu trong restricted
};
type Draft = {
	id: number; file_name: string; destination: string | null; // null khi không được quyết định cảnh báo
	base_version: string; sha256: string; published_by: string; published_at: string;
	undone_by: string | null; undone_at: string | null; can_undo: boolean;
	file: "intact" | "changed" | "missing" | "unavailable" | null; // so với lúc ghi, null khi đã hoàn tác
};

// Kết quả đọc file gốc của một phiên bản.
type Reading = {
	status: "full" | "partial" | "unknown"; // unknown: tài liệu có từ trước khi kho ghi mức đọc
	needs_review: boolean; // còn phần thiếu có thể đổi kết luận mà chưa ai xác nhận, hoặc chưa rõ mức đọc
	parser: string | null; pages: number | null; blocks: number | null;
	outdated: boolean; // được đọc bằng bộ đọc cũ, tải lại đúng file để đọc lại
	gaps: {
		kind: "page" | "image" | "text_box" | "note" | "embedded" | "chart" | "hidden_text"
			| "margin" | "comment" | "symbol" | "equation" | "annotation" | "table"
			| "font" | "struck" | "markup" | "ocr" | "other";
		reason: string; matters: boolean; place: string | null; excerpt: string | null;
	}[];
	confirmed: boolean; // đã có người xác nhận tự đọc đúng các phần trong `gaps`
	// Cũ nhất trước, gồm cả lần rút lại. is_current là false khi `gaps` đã đổi sau lần đó.
	history: { confirmed: boolean; changed_by: string; note: string; changed_at: string; is_current: boolean }[];
};
type UnreadDocument = { document: Document; reason: string }; // reason không có chi tiết khi không được xem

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

type Decision = {
	decision: "approve" | "exception" | "verify"; decided_by: string; decided_at: string; note: string;
	scope: string; basis: string; expires_on: string | null; // chỉ có ở ngoại lệ, expires_on là ngày cuối còn giá trị
};

type Alert = {
	case_id: string;
	evidence: string | null; // dấu nhận dạng của bằng chứng, null khi bị ẩn
	outdated: { side: "source" | "target"; doc_id: string; version: string }[]; // bản khác đang áp dụng
	alert_id: string; label: Label; as_of: string; status: AlertStatus;
	assignee: string; task: Task; due_on: string; overdue: boolean; judge: string;
	hidden: boolean;
	reason: string | null; question: string | null; ask: string | null; proposed_text: string | null;
	problems: string[]; can_decide: boolean; can_approve: boolean;
	source: Passage; source_official: boolean; target: Passage; superseded: Passage | null;
	unread: UnreadDocument[]; decisions: Decision[];
};

type Case = {
	case_id: string; status: AlertStatus | "upcoming"; label: Label; as_of: string;
	applies_from: string | null; // ngày bắt đầu trái chính sách, chỉ có khi status là upcoming
	needs_check: boolean; // đã tới applies_from nhưng chưa ai quét lại
	assignee: string; task: Task; due_on: string | null; overdue: boolean; hidden: boolean; reason: string | null;
	policy: string; // mã tài liệu đầu tiên của dòng chính sách
	scope: string | null; period_from: string; period_to: string | null;
	source: Passage; target: Passage;
	alert: Alert | null; // cảnh báo đại diện, null khi status là upcoming
	observations: number; first_as_of: string; last_as_of: string;
	links: CaseLink[]; continued_in: string | null; // vụ việc của giai đoạn hiệu lực tiếp theo
};
type CaseLink = {
	case_id: string; other_id: string; state: "suggested" | "linked"; decided_by: string | null;
	passage: Passage; alert_id: string | null; due_on: string | null; can_decide: boolean;
};
// Cũ nhất trước. Chỉ thêm, không sửa. Mỗi dòng được che theo tài liệu của chính nó.
type CaseHistory = {
	observations: {
		observed_at: string | null; // null khi cảnh báo có từ trước lúc kho có vụ việc
		as_of: string; applies_from: string | null; run_id: number | null; alert_id: string | null;
		label: Label; reason: string | null; problems: string[]; hidden: boolean; source: Passage; target: Passage;
		judge: string; model: string | null; prompt_hash: string | null;
	}[];
	decisions: (Decision & { alert_id: string; hidden: boolean; target: Passage })[];
};

type Evaluation = { as_of: string; label: Label; reason: string; source: Passage; upcoming: string | null };

type ScanResult = {
	doc_id: string; as_of: string; judge: string; duration_ms: number; cost_usd: number | null;
	compared_pairs: number | null; // null khi kết quả được lưu từ trước lúc có số này
	missing_pairs: { failed: number; blocked: number; unreached: number } | null;
	alerts: Alert[];
	compatible: { source: Passage; target: Passage; reason: string }[];
	// applies_from là ngày đoạn bắt đầu trái. null khi cặp bị ẩn hoặc kết quả được lưu từ trước.
	upcoming: { source: Passage; target: Passage; reason: string; applies_from: string | null }[];
	unchecked: { passage: Passage; reason: string }[];
	unread: UnreadDocument[];
};

type AuditResult = {
	as_of: string; judge: string; duration_ms: number; cost_usd: number | null;
	documents: number; clauses: number; pairs: number; related_pairs: number; out_of_budget: boolean;
	alerts: Alert[];
	compatible: { source: Passage; target: Passage; reason: string }[];
	unchecked: { passage: Passage; reason: string }[];
	unread: UnreadDocument[];
	skipped: { document: Document; reason: string }[];
};

type Job = {
	job_id: string; kind: "scan" | "audit" | "rescan"; doc_id: string | null; as_of: string; judge: string;
	status: "queued" | "running" | "paused" | "failed" | "canceled" | "outdated" | "done";
	stop: {
		code: "budget" | "daily_budget" | "outbound_stopped" | "judge_changed" | "judge_unknown"
			| "forbidden" | "invalid_data" | "llm_access" | "temporary" | "internal";
		reason: string;
	} | null;
	requested_by: string;
	judged: number; // cặp đã có kết luận
	failed: number; // cặp đã hỏi mà không có kết luận hợp lệ, hoặc không được gửi cho LLM
	remaining: number | null; // null khi chưa biết. Với scan là số ít nhất, vì lượt quét đọc theo từng trang
	cost_usd: number; // gồm cả uncertain_usd
	uncertain_usd: number; // lần gọi chưa có hoặc không có câu trả lời, tính theo mức cao nhất
	attempts: number; // số lần chạy kể từ khi xét thêm được cặp mới
	next_try_at: string | null; documents: number;
	created_at: string; started_at: string | null; finished_at: string | null;
	replaced_by: string | null; // tác vụ mới, khi status là outdated
	has_result: boolean; can_cancel: boolean; can_resume: boolean;
	can_replace: boolean; // dừng vì cách đối chiếu đã đổi, và người xem được tạo lượt mới
};

type Outbound = {
	allowed: boolean; // máy chủ được cấu hình để gửi
	stopped: boolean; can_change: boolean;
	history: { stopped: boolean; changed_by: string; note: string; changed_at: string }[]; // mới nhất trước
	today: { calls: number; cost_usd: number; uncertain_usd: number; max_usd: number };
};

type Source = {
	enabled: boolean; can_sync: boolean; autoscan: boolean;
	status: {
		synced_at: string | null; checked_at: string | null; // lần cuối đối soát nội dung mọi tệp
		lost_since: string | null; problem: string | null;
		rejected: { path: string; reason: string }[]; // chỉ HR thấy
	} | null;
	files: {
		file_key: string; // giữ nguyên khi tệp đổi tên
		path: string; problem: string | null;
		state: "waiting" | "imported" | "needs_info" | "needs_approval" | "needs_fix" | "removed";
		modified_at: string; // giờ sửa tệp, không phải ngày hiệu lực
		synced_at: string | null; doc_id: string | null; version: string | null;
		checksum: string | null; needs_meta: boolean; can_import: boolean;
	}[];
};

type ChatAnswer = {
	id: string; question: string; expected: string; expected_source: string | null;
	retrieved: Passage[]; answer: string | null; cited: string[];
	source_correct: boolean | null; error: string | null; hidden: boolean;
	withheld: { passage: Passage; reason: string }[]; // đoạn không được gửi cho LLM, câu trả lời chưa xét tới
	outcome: "correct" | "needs_review" | "index_outdated" | "source_missing" | "wrong_answer" | "unchecked" | "error";
	reason: string; // nguồn sai ở đâu, trống khi vai trò không được xem đủ các nguồn
	sources: { doc_id: string; version: string; locator: string | null }[]; // nguồn chatbot tự khai
	reviews: { correct: boolean; reviewed_by: string; note: string; reviewed_at: string }[]; // cũ nhất trước
	can_review: boolean;
};
type ChatReply = {
	question: string; as_of: string; // ngày nêu trong câu hỏi, không có thì là hôm nay
	answer: string | null; error: string | null;
	retrieved: Passage[]; cited: string[];
	doubted: string[]; // phần của cited đang có cảnh báo chưa xử lý vào ngày được hỏi
	withheld: { passage: Passage; reason: string }[];
};
type ChatRun = {
	run_id: string; stage: "before" | "after"; as_of: string; created_at: string;
	target: "sample" | "http"; target_name: string;
	model: string | null; prompt_version: string | null; retrieval: string | null; index_version: string | null;
	run_number: number; // lần chạy thứ mấy của cùng chatbot ở cùng giai đoạn
	library: { doc_id: string; version: string }[]; // bản đang áp dụng trong kho vào as_of, lúc chạy
	answers: ChatAnswer[];
};
// Chatbot đích còn dùng bản cũ của doc_id. questions là mã các câu hỏi đã lộ bản cũ.
type SyncTask = {
	id: number; target: string; doc_id: string; as_of: string; questions: string[];
	opened_at: string; closed_at: string | null; closed_by: string | null;
	missing: {
		key: number; id: string; question: string | null; can_waive: boolean; closes_task: boolean;
		reason: "question_unknown" | "not_asked" | "duplicate_id" | "question_changed" | "too_early"
			| "no_answer" | "wrong_source" | "not_reviewed" | "wrong_answer";
	}[];
	missing_elsewhere: number;
	waivers: { id: string; question: string | null; waived_by: string; waived_at: string; note: string }[];
	closed_unconfirmed: boolean;
};
```

`hidden` là `true` khi vai trò không được xem một trong hai nguồn, điều khoản cũ mà nguồn thay thế, phiên bản chính sách đã bỏ điều khoản đó, hoặc tài liệu mà bộ đối chiếu đã đọc thêm. Quyền được tính lại ở mỗi yêu cầu, nên thu hồi quyền có hiệu lực ngay với cảnh báo, báo cáo, bản nháp và lượt hỏi chatbot đã lưu. Khi đó `reason`, `question`, `ask` và `proposed_text` đều là `null`, và cả hai đoạn được trả về như đoạn bị ẩn. `compatible`, `upcoming` và `unchecked` theo cùng quy tắc, `reason` được thay bằng câu báo bị ẩn.

File Word được chia theo tiêu đề và theo các dòng "Điều", "Mục", "Chương" gõ tay. Số thứ tự tự động của Word được tính lại để vị trí trùng với số người dùng thấy. File không có tiêu đề nào thì mỗi đoạn là một vị trí. Mỗi dòng của bảng thành một dòng chữ. File còn thay đổi chưa chốt trong Track Changes bị từ chối. Mỗi trang PDF có chữ là một vị trí, giữ đúng số trang của file. PDF không trang nào có chữ bị từ chối.

Chữ gõ bằng phông TCVN3 (`.Vn*`) và VNI (`VNI-*`) trong Word và PDF được chuyển sang Unicode. Bản sửa của đoạn dùng phông cũ được trả về dạng Markdown, không ghi vào file Word. Chữ gạch ngang trong Word và PDF bị bỏ khỏi trích dẫn và được ghi vào `gaps`. Bảng PDF có kẻ khung được dựng lại từ tọa độ: mỗi hàng là một dòng như bảng của Word, và có tên cột trước từng ô khi hàng tiêu đề in đậm.

`Reading.gaps` ghi phần của file gốc mà bộ đọc bỏ qua, lưu cùng lúc với tài liệu. `matters` là `true` khi phần đó có thể chứa quy định:

- **`true`:** trang PDF không có chữ, trang gần như chỉ có ảnh, hộp chữ, chú thích, bảng tính hoặc file nhúng, biểu đồ, ảnh từ 6 x 2 cm trở lên hoặc không rõ cỡ.
  - Word: chữ ở đầu trang và chân trang, ký hiệu riêng của phông chữ, ô đánh dấu, công thức, và chữ nằm trong cấu trúc chưa được hỗ trợ.
  - PDF: ô đã điền, con dấu, chữ gõ thêm lên trang, file đính kèm, bảng không kẻ khung hoặc chưa dựng lại chắc chắn, hàng bị ngắt giữa hai trang, chữ bị gạch bằng công cụ ghi chú, trang quá phức tạp để kiểm tra.
  - Markdown: ảnh chèn, bảng và khối nhúng viết bằng HTML, tiêu đề đầu file khác tên tài liệu, chú thích HTML từ ba từ trở lên, chữ gạch ngang (vẫn nằm trong trích dẫn), shortcode và biến không bao quanh nội dung.
  - Mọi định dạng: chữ gạch ngang, chữ nghi là phông cũ mà không chắc cách chuyển, trang đọc bằng OCR.
- **`false`:** ảnh nhỏ hơn, ảnh được Word đánh dấu trang trí, ảnh nằm dưới lớp chữ OCR, chữ ẩn, bình luận, chữ ký số, shortcode bao quanh nội dung, chú thích HTML ngắn, và lề trang chỉ có số trang hoặc tên tài liệu. Trang PDF trắng và mục lục Word không được ghi.

`status` là `full` nghĩa là bộ đọc không phát hiện phần nào bị bỏ qua, không phải bảo đảm đã đọc hết. Bộ đọc không nhận ra chữ PDF đã vẽ thành nét khi trang còn chữ khác, bảng mã cũ khác TCVN3 và VNI, và bảng không kẻ khung có dưới ba dòng hoặc chỉ có hai cột mà cột sau không có số.

`KG_OCR=on` đọc trang PDF chỉ có một ảnh bằng Tesseract có sẵn trên máy. Đoạn đó có tiêu đề "Trang N. Đọc bằng OCR" và phần thiếu loại `ocr`, nên không dùng để đóng cảnh báo được tới khi người phụ trách xác nhận.

`parser` ghi tên và số phiên bản của bộ đọc. Tải lại cùng phiên bản mà bộ đọc hiện nay đọc ra chữ khác bộ đọc cũ thì trả `409 version_conflict`. Chữ đã lưu không đổi, vì cảnh báo cũ trích từ đó, và bản đó được thêm một phần thiếu loại `other` với `matters` là `true`. Muốn dùng nội dung đọc lại thì tải lên với số phiên bản mới. Đọc ra chữ y hệt thì chỉ `parser` và `gaps` được cập nhật.

`unread` liệt kê tài liệu còn phần thiếu với `matters` là `true` mà chưa ai xác nhận. Ở `/scans` và `/audits`, giao diện hiện danh sách này trong phần chưa được kiểm tra. Ở `Alert`, danh sách gồm hai bản trong cảnh báo và bản mới hơn đang chờ kiểm tra lại. Bản mới còn thiếu thì bản cũ của cùng tài liệu không được nhắc lại.

`/rescans` không đóng cảnh báo khi bản mới, hoặc tài liệu ở phía bên kia, còn nằm trong `unread`. Bản mới có `status` là `unknown` cũng bị giữ. Cảnh báo có phần đọc được đã phù hợp nằm trong `held` và vẫn mở. Để đóng, người phụ trách hoặc HR gửi `reading-confirmations`, hoặc tải bản đã gõ lại thành chữ, rồi quét lại. Lần xác nhận hết giá trị khi file tải lại làm `gaps` thay đổi. Người không phụ trách tài liệu tải lại file cùng chữ thì `gaps` đã ghi không đổi.

`unchecked` liệt kê điều khoản không được quét và đoạn liên quan chưa được đối chiếu, kèm lý do. Giao diện phải hiện danh sách này, vì "không có cảnh báo" không có nghĩa là đã kiểm tra hết.

`compared_pairs` của lượt quét là số cặp có kết luận hợp lệ. Một cặp gồm một điều khoản đang quét và một đoạn ở tài liệu khác. Bằng 0 nghĩa là chưa có gì để đối chiếu, không phải là không có điểm trái. `missing_pairs` là các cặp tìm thấy mà chưa có kết luận hợp lệ, chia theo lý do:

- **`failed`:** bộ đối chiếu lỗi, chưa kết luận, hoặc trả kết luận không qua được bước kiểm tra.
- **`blocked`:** cặp không được gửi ra ngoài.
- **`unreached`:** hết ngân sách, vượt 50 đoạn, hoặc tác vụ đang tạm dừng.

Cách đếm:

- Cặp được xét cho hôm nay và cho ngày thay đổi có hiệu lực vẫn là một cặp. Bản đang áp dụng và bản sắp tới của cùng điều khoản cũng vậy. Một lần xét bị thiếu thì cả cặp là còn thiếu.
- Không tính cặp có một bên không áp dụng, cặp với bản cũ hoặc tài liệu bị chính sách này thay thế, và điều khoản được bỏ qua theo thiết kế. Các mục đó vẫn nằm trong `compatible` hoặc `unchecked`, nên không dùng độ dài của `unchecked` làm số cặp còn thiếu.
- Chỉ tính cặp mà phòng ban của người xem với tới cả hai tài liệu. Vì vậy hai người mở cùng một kết quả có thể thấy số khác nhau.

Lượt quét dùng phiên bản áp dụng vào `as_of` và các phiên bản sẽ áp dụng sau đó. Phiên bản có ngày hiệu lực muộn nhất được áp dụng, thứ tự tải lên chỉ dùng khi trùng ngày. Tài liệu bị thay thế không còn áp dụng, trừ khi tài liệu thay thế nó đã bị rút lại, tức là lưu trữ mà không ghi ngày kết thúc và không có bản nối tiếp. Mỗi điều khoản được đối chiếu với tối đa 50 đoạn.

Mỗi cặp hai đoạn chỉ có một cảnh báo còn giá trị, dù được đối chiếu ở nhiều ngày. Lượt sau dùng lại cảnh báo đang `pending`, `approved`, `verifying` hoặc `exception`, và giữ `due_on` sớm hơn. Cảnh báo `pending` và `verifying` được cập nhật `as_of` và kết luận, còn `approved` và `exception` giữ nguyên bằng chứng đã duyệt. Khi bộ đối chiếu gặp lỗi, kết luận đã có được giữ nguyên.

Phiên bản mới còn giữ nguyên văn và tên mục thì nhận ngoại lệ của phiên bản trước, và quyết định cũ được chép vào `decisions`. Tên mục phải giống vì nó có thể nêu phạm vi. Quyết định đồng ý không được chép.

### Vụ việc

Một vụ việc gom mọi cảnh báo và lần quan sát của một vấn đề. Hai cặp đoạn thuộc cùng vụ việc khi:

- quy định nguồn còn nguyên lời văn và tên mục, kể cả ở phiên bản sau hoặc tài liệu thay thế. Đổi lời văn, hoặc bỏ điều khoản, là sang giai đoạn hiệu lực khác và có vụ việc khác;
- và đoạn đích là cùng một mục qua các phiên bản, dù đã sửa, hoặc câu cũ nằm nguyên văn ở mục khác còn chỗ cũ không giữ nó nữa.

Bản sửa vẫn sai nằm trong vụ việc cũ, giữ hạn và lịch sử. Khi bản sửa có thêm một đoạn khác trái cùng điều khoản, API mở vụ việc riêng và đưa vào `links` để người duyệt chọn gộp hay giữ riêng.

`alert` là cảnh báo đại diện: cảnh báo còn mở trên phiên bản mới nhất. `GET /alerts` vẫn trả mọi cảnh báo, nên số dòng có thể nhiều hơn số vụ việc.

`upcoming` là đoạn sẽ trái chính sách từ ngày `applies_from`. Nó chưa có cảnh báo, không có hạn và không tính vào `unfinished`. Lượt quét vào ngày đó hoặc sau đó chuyển chính vụ việc này sang `pending`. API không tự chuyển theo lịch, chỉ đặt `needs_check`.

Khi chính sách sang giai đoạn mới và đoạn đích đã được đối chiếu với bản đang áp dụng, cảnh báo của giai đoạn cũ được khép. `continued_in` chỉ tới vụ việc của giai đoạn mới nếu đoạn đó vẫn trái.

Kho có từ trước được tạo vụ việc khi API khởi động, trong một giao dịch. Mở lại nhiều lần không tạo thêm.

### Người giữ việc

```ts
type Task = {
	people: string[] | null; // null ở bản demo, hoặc khi người xem không đọc được bằng chứng
	reason: string; attention: string | null; mine: boolean;
	can_transfer: boolean; revision: number;
	history: { kind: "reopened" | "transferred" | "escalated"; day: string | null; at: string | null;
		actor: string | null; recipient_name: string | null; reason: string | null }[];
};
type Notice = { id: number; kind: NoticeKind; case_id: string; created_at: string; read: boolean;
	current: boolean; due_on: string | null };
type NoticeKind = "opened" | "reopened" | "transferred" | "escalated" | "unattended";
type Outbox = { problem: string | null; stopped: boolean;
	counts: { waiting: number; sent: number; failed: number; dropped: number };
	problems: { id: number; username: string; status: "waiting" | "failed"; problem: string; attempts: number;
		created_at: string; kind: NoticeKind; case_id: string }[] };
type Calendar = { days: { day: string; kind: "off" | "work"; note: string }[]; can_change: boolean;
	changes: { days: string[]; kind: "off" | "work" | null; note: string; changed_by: string; changed_at: string }[] };
type Days = { median: number | null; cases: number };
type FollowUp = { reopened: number; to_close: Days; wrong: Days; still_wrong: Days };
```

`assignee` vẫn là tên để hiển thị. Người nhận thật được tính lại ở mỗi yêu cầu, từ người đang phụ trách tài liệu và các tài khoản đang dùng được:

1. Việc đã chuyển thuộc về người được chuyển.
2. Việc quá hạn thuộc về người phụ trách tài liệu nguồn. Nếu có người chuyển việc sau ngày quá hạn thì theo lần chuyển đó.
3. Còn lại thuộc về các tài khoản có `unit` trùng với người phụ trách tài liệu, quyết định được cảnh báo và đọc được mọi bằng chứng. Tên đơn vị không bao giờ được tách ra để đoán người nhận.

Khi không còn ai đủ điều kiện, `attention` nêu lý do và việc là `mine` của `hr`. Khi chia phòng ban, đó là người phân xử của phòng ban giữ tài liệu cần sửa. Ở bản demo, `mine` so tên vai với tên đơn vị.

Mỗi vụ việc chỉ có một lần `escalated` cho tới khi nó được mở lại. API ghi sự kiện này ở lần đọc đầu tiên sau hạn, hoặc khi luồng nền xét ngày mới.

`unattended` được ghi một lần cho mỗi đợt việc không còn ai nhận. Đợt kết thúc khi lại có người nhận, khi việc được chuyển hoặc mở lại. Mất người lần nữa là một đợt mới, có thông báo chưa đọc mới. Máy chủ xét ngay sau khi tài khoản đổi, và 10 phút một lần cho các thay đổi khác. Người nhận mất rồi trở lại giữa hai lần xét thì không có đợt nào được ghi.

Thông báo được ghi cùng giao dịch với thay đổi của việc, và mỗi người nhận một lần cho mỗi sự kiện. `current` là `false` khi việc đã khép hoặc không còn là việc của người đó. `unread` chỉ đếm thông báo còn `current`. Email có thêm các điều kiện ở [hướng dẫn vận hành](../VAN-HANH.md#thông-báo-và-email).

`FollowUp` tính theo vụ việc mà người xem được biết. `median` là `null` khi chưa có vụ việc nào tính được:

- **`to_close`:** từ ngày mở tới ngày xử lý xong. Việc có từ trước khi kho ghi lịch sử không được tính, vì không rõ ngày mở.
- **`wrong`:** từ ngày cả quy định và đoạn trái cùng áp dụng tới ngày xử lý xong. Chỉ tính `CONFLICT` và `STALE`, không tính ngoại lệ.
- **`still_wrong`:** như `wrong`, tính tới hôm nay với việc còn mở.

`expiring` là các ngoại lệ hết hạn trong 30 ngày tới: `{case_id, alert_id, target, expires_on, decided_by}[]`.

Hạn xử lý là 5 ngày làm việc, bỏ qua thứ Bảy, Chủ nhật và ngày `off`, tính cả ngày `work`. Đổi lịch không đổi hạn đã giao.

### Ngoại lệ có hạn

Khi đánh dấu ngoại lệ, có thể ghi `scope`, `basis` và `expires_on`. Ngoại lệ còn giá trị tới hết ngày `expires_on`. Ngoại lệ không có hạn, gồm mọi ngoại lệ cũ, giữ nguyên như trước. Ngoại lệ được mở lại thành `pending` trong cùng vụ việc, lịch sử giữ nguyên, khi:

- đã qua `expires_on`; hạn xử lý mới là 5 ngày làm việc sau ngày đó;
- hoặc phiên bản đang áp dụng của nguồn hay đích không còn đoạn nào giữ đúng lời văn và tên mục đã được chấp nhận.

Việc này xảy ra ở lần đọc danh sách tiếp theo, hoặc khi luồng nền xét ngày mới, không cần quét. Lượt quét cho một ngày sau `expires_on` cũng mở lại.

### Duyệt đúng bản

Giao diện gửi lại `Alert.evidence` khi quyết định. API trả 409 `evidence_changed` và không ghi gì khi:

- nguồn hoặc đích có bản khác đang áp dụng vào hôm nay, hoặc vào `as_of` nếu `as_of` ở tương lai. `outdated` báo trước điều này. Cách làm tiếp: đích đổi thì gọi `/rescans`, nguồn đổi thì gọi `/scans`, rồi quyết định trên cảnh báo mới;
- hoặc hai đoạn, kết luận, lý do, câu hỏi, bản sửa đề xuất hay phần khóa duyệt đã đổi sau khi người duyệt mở. Cách làm tiếp: tải lại cảnh báo.

Client cũ không gửi `evidence` chỉ được chấp nhận khi lịch sử quan sát cho thấy bằng chứng chưa từng đổi từ lúc cảnh báo được tạo. Khi đó mọi người mở cảnh báo đều thấy cùng nội dung. Nếu đã đổi, hoặc cảnh báo có từ trước khi kho giữ lịch sử, API trả 409.

`POST /audits` rà soát toàn kho mà không cần có gì thay đổi. Nó đối chiếu mọi điều khoản đặt ra quy định trong các tài liệu áp dụng vào `as_of` với đoạn liên quan ở tài liệu khác. Đoạn liên quan là 5 đoạn đứng đầu khi truy xuất, cộng mọi đoạn có ít nhất một nửa số từ của điều khoản, tối đa 50 đoạn mỗi điều khoản. Mỗi cặp đoạn được đối chiếu nhiều nhất một lần, cặp dễ trái nhau được đối chiếu trước.

- `documents` là số tài liệu đang áp dụng, `clauses` là số điều khoản đặt ra quy định trong đó. `skipped` liệt kê tài liệu không áp dụng vào ngày này.
- `related_pairs` là số cặp đoạn liên quan tìm được. `pairs` là số cặp đã có kết luận. `pairs` nhỏ hơn `related_pairs` khi lượt chạy chạm giới hạn hoặc có cặp gặp lỗi.
- Cặp chưa tới lượt nằm trong `unchecked`. `out_of_budget` là `true` khi lượt chạy dừng vì hết ngân sách. Gọi lại với cùng `as_of` thì làm tiếp phần còn lại, vì câu trả lời hợp lệ của LLM đã được lưu. Lượt chạy dừng khi hết ngân sách, hoặc khi bộ đối chiếu lỗi 5 cặp liền nhau. Cặp lỗi vẫn thành cảnh báo `NEEDS_REVIEW` bị khóa duyệt, như ở `/scans`.
- `source` là bên đã được xác nhận là nguồn chuẩn. Khi hai bên ngang quyền, văn bản có tên chính sách hoặc có khai báo thay thế được chọn trước, sau đó xếp theo mã tài liệu. Cảnh báo còn giá trị của cùng hai đoạn giữ nguyên chiều, nên không tạo cảnh báo thứ hai. Nếu sau đó có người xác nhận bên kia là nguồn chuẩn, cảnh báo chưa ai quyết định được thay bằng cảnh báo theo chiều mới.
- Lượt rà soát không xét điều khoản đã bị bỏ và không nhắc trước việc sắp xảy ra. Hai việc này thuộc `/scans`.

Khi chưa ai xác nhận bên nào là nguồn chuẩn, cảnh báo `CONFLICT` và `STALE` nói rõ điều đó trong `reason` và không có `proposed_text`. `CONFLICT` khi đó được giao cho người phụ trách của cả hai tài liệu. Bên cần sửa có thể là `source`, nên `/rescans` cũng đối chiếu lại các cảnh báo mà `source` thuộc tài liệu vừa sửa.

Lượt quét lại không đóng cảnh báo vừa có người ghi quyết định trong lúc đối chiếu. Cảnh báo đó giữ quyết định của họ và không nằm trong `resolved`.

Trong `ScanResult`, `upcoming` liệt kê các đoạn sẽ trái chính sách vào ngày chính sách mới, hoặc bản mới đã tải lên của tài liệu đích, bắt đầu có hiệu lực. Trong `Evaluation`, `upcoming` là phần giải thích của các đoạn đó, hoặc `null` khi không có.

Khi file không ghi `visible_to`, bản mới giữ danh sách đang lưu của phiên bản hiện tại. Tài liệu thay thế một tài liệu khác lấy phần chung của hai danh sách. Để công khai, liệt kê đủ bốn vai trò. Bản nháp Markdown tải từ cảnh báo không ghi `visible_to`, nên tải lên lại luôn theo quyền đang áp dụng.

Tài liệu không có danh sách nào để theo thì tùy chế độ. Với `KG_AUTH=password`, nó vào vùng chờ phân loại: chỉ HR và người phụ trách thấy nội dung, và nội dung không được gửi cho LLM. Với `demo`, mọi vai trò đều xem được.

Nội dung chỉ rời máy khi `KG_OUTBOUND=on` và nhà cung cấp nằm trong `KG_OUTBOUND_PROVIDERS`. Khi đang bật, đoạn thuộc tài liệu chờ phân loại hoặc có `local_only` vẫn không được gửi. `local_only` mặc định là `true` khi tài liệu có phiên bản không mở cho mọi vai, cho tới khi có người chọn khác qua `access`. Các đoạn đó nằm trong `unchecked` hoặc `withheld` kèm lý do, và không tạo kết luận nào. `evaluate` trả 409 `outbound_blocked` khi cặp đó không được gửi.

Tác vụ nền cho cùng kết quả với đường dẫn đồng bộ tương ứng. `result` được che theo người đang xem, không theo người tạo. Khi `status` là `paused`, `result` là phần đã xét: cảnh báo của phần này đã vào kho, và đoạn chưa tới lượt nằm trong `unchecked`. Lỗi tạm thời của LLM được thử lại sau 30, 60 rồi 120 giây, trong lúc đó `status` là `queued` và `next_try_at` có giá trị. Thiếu quyền, dữ liệu sai và khóa LLM hỏng thì dừng ngay với `failed`.

Một tác vụ chỉ giữ kết luận của một cấu hình đối chiếu, được lưu lúc xếp việc: loại bộ đối chiếu, nhà cung cấp, mô hình, mã băm chỉ dẫn và schema, mã băm mã nguồn của luật và các bước kiểm tra, mô hình embedding và giới hạn số đoạn được đọc. Ngân sách, giới hạn trong ngày và thời gian không thuộc cấu hình. API không trả cấu hình này ra. Nó được so trước khi dùng lại phần đã xét, trước mỗi cặp hỏi bộ đối chiếu và trước khi lưu:

- **`judge_changed`:** cấu hình đã đổi. Tác vụ là `paused`, không hỏi thêm và không lưu thêm kết quả. `stop.reason` nêu phần đã đổi. Đổi cấu hình về như cũ thì `resume` chạy tiếp được.
- **`judge_unknown`:** tác vụ được tạo trước khi kho ghi cấu hình và đã xét một phần, nên không biết phần đó dùng mô hình nào. Chỉ còn cách tạo lượt mới. Tác vụ cũ chưa xét cặp nào thì nhận cấu hình đang dùng rồi chạy bình thường.

Sau `replace`, tác vụ cũ là `outdated` với `replaced_by`. Nó giữ `result`, `stop`, số cặp và chi phí. Tác vụ `outdated` vì tài liệu hoặc quyền đã đổi thì có `stop` là `null` và bỏ phần đang làm. Phần đã lưu ở một lần tạm dừng trước đó vẫn mở được.

Người duyệt tự xác nhận câu trả lời của chatbot đúng hay sai về nội dung. API chỉ tự chấm nguồn qua `source_correct` và `outcome`. `outcome` chỉ là `correct` hoặc `wrong_answer` sau khi có người xác nhận:

- **`index_outdated`:** có ít nhất một nguồn được dẫn là bản cũ, tài liệu hết áp dụng hoặc đoạn đã thay, xét theo ngày được hỏi. Lượt chạy mở một `SyncTask` cho mỗi tài liệu như vậy, và không đổi trạng thái cảnh báo nào.
- **`source_missing`:** không dẫn nguồn mong đợi, hoặc kho chưa có bản nào của nguồn đó áp dụng vào ngày được hỏi.
- **`needs_review`:** nguồn không có gì sai, chưa ai xác nhận câu trả lời.
- **`unchecked`:** câu hỏi chưa được gửi, hoặc nguồn mong đợi không được gửi cho LLM. **`error`:** không lấy được câu trả lời hợp lệ.

`SyncTask` đóng khi ở lượt chạy mới nhất của chatbot đó, mọi câu từng lộ bản cũ đều có mặt đúng một lần, giữ nguyên nội dung, `correct`, và nguồn vẫn đúng với kho lúc xác nhận. `as_of` của lượt đó không được sớm hơn `as_of` của việc. Câu khác không ảnh hưởng.

- `missing` là các câu chưa đạt và lý do. Hai câu khác nội dung dưới cùng mã là hai dòng khác `key`. `question` là câu gốc, `null` khi lượt chạy đã bị dọn hoặc người gọi không được xem. Trống khi việc đã đóng.
- `missing_elsewhere` là số câu còn thiếu về tài liệu của phòng ban khác chưa được chia sẻ. Mã của các câu đó không có trong `questions`, `missing` và `waivers`. Việc có từ trước khi kho lưu nguồn của từng câu thì `questions` vẫn đủ mã. Câu đã xóa về tài liệu chưa được chia sẻ thì không ai bỏ được, cho tới khi hai phòng ban chia sẻ tài liệu hoặc câu được hỏi lại.
- `waivers` là các câu đã được bỏ. `note` trống khi người gọi không được xem nguồn mong đợi của câu.
- `closed_unconfirmed` là `true` khi việc đóng vì mọi câu đều bị bỏ, chưa có câu nào được xác nhận đúng.

Bỏ câu cần quyền chốt câu trả lời của câu đó, nếu không thì nhận 403. Câu không có nguồn mong đợi hoặc không còn rõ nguồn cần HR giữ `doc_id`. Việc hoặc câu mà người gọi không được thấy trả 404. Chỉ bỏ được câu có `reason` là `question_unknown`, `not_asked` hoặc `question_changed`, còn lại nhận 409 `blocked`. Khi `closes_task` là `true` mà `close_task` chưa là `true`, nhận 409 `acknowledgement_required` và không có gì thay đổi.

Hợp đồng HTTP với chatbot đích nằm trong [KET-NOI-CHATBOT.md](../KET-NOI-CHATBOT.md).

`expected_source` luôn có dạng `"<mã tài liệu>, <vị trí>"`, ví dụ `"HR-02, Mục 2.1"`. Giá trị là `null` khi câu hỏi không có nguồn kỳ vọng. Khi vai trò không được xem tài liệu đó, giá trị chỉ còn mã tài liệu, ví dụ `"HR-02"`, và `expected` là câu báo bị ẩn.

Trong `ChatAnswer`, `hidden` là `true` khi chatbot đã trả lời nhưng vai trò không được xem đủ các đoạn đã truy xuất. Khi chatbot đích không khai đủ các đoạn đã đọc, chỉ người đọc được mọi tài liệu trong kho mới xem được câu trả lời. Khi đó `answer` và `error` đều là `null`, còn `outcome` vẫn hiện. `error` khác `null` chỉ khi chatbot không trả lời được.

## Lỗi

Mọi lỗi trả về `{error: {code, message}}`. `message` là tiếng Việt và nêu cách xử lý.

| Mã HTTP | `code` | Khi nào |
|---|---|---|
| 400 | `invalid_document` | File thiếu thông tin hoặc sai định dạng, tài liệu và tài liệu nó thay thế không có vai nào chung mà file không ghi `visible_to`, hoặc hai tài liệu khai báo thay thế lẫn nhau |
| 400 | `invalid_access` | Danh sách người được xem không có HR |
| 400 | `invalid_decision` | Ngày hết hạn của ngoại lệ đã qua, hoặc gửi phạm vi, căn cứ, ngày hết hạn cho quyết định không phải ngoại lệ |
| 400 | `invalid_recipient` | Không chuyển được việc cho tài khoản này. `message` nêu lý do |
| 400 | `invalid_account` | Tên đăng nhập, tên hiển thị hoặc mật khẩu không hợp lệ |
| 400 | `wrong_password` | Mật khẩu hiện tại không đúng khi đổi mật khẩu |
| 401 | `unauthenticated` | Chưa đăng nhập, phiên đã hết hạn hoặc đăng nhập sai |
| 403 | `forbidden` | Vai trò không được xem nguồn hoặc không được duyệt |
| 403 | `password_change_required` | Tài khoản còn dùng mật khẩu do HR đặt |
| 403 | `demo_is_local` | Bản demo (`KG_AUTH=demo`) được mở từ máy khác, hoặc bằng địa chỉ khác `localhost` |
| 403 | `wrong_origin` | Yêu cầu thay đổi dữ liệu đến từ một trang khác |
| 404 | `not_found` | Không có tài liệu hoặc cảnh báo |
| 409 | `version_conflict` | Cùng phiên bản nhưng khác nội dung, hoặc bộ đọc hiện nay đọc file ra nội dung khác bản đã lưu |
| 409 | `account_exists` | Tên đăng nhập đã có |
| 409 | `last_hr` | Thay đổi làm mất tài khoản HR cuối cùng còn dùng được |
| 409 | `blocked` | Cảnh báo bị khóa duyệt vì trích dẫn không khớp, hoặc tài liệu không còn phần thiếu nào cần xác nhận, hoặc câu trả lời của chatbot chưa đúng nguồn |
| 409 | `task_changed` | Người khác vừa chuyển việc này |
| 409 | `evidence_changed` | Quyết định dựa trên bản đã bị thay hoặc bằng chứng đã đổi |
| 409 | `version_conflict` | Đoạn cần sửa đã đổi ở phiên bản mới hơn |
| 409 | `outbound_blocked` | Cặp đang đối chiếu có tài liệu không được gửi cho LLM, hoặc chính sách chưa cho gửi câu hỏi tới chatbot đích |
| 409 | `chat_target_off` | Chưa khai báo chatbot đích |
| 411 | `length_required` | Yêu cầu không ghi `Content-Length` |
| 422 | `invalid_request` | Dữ liệu gửi lên sai kiểu |
| 429 | `too_many_attempts` | Nhập sai mật khẩu 5 lần trong 15 phút |
| 500 | `internal` | Lỗi máy chủ, xem log |
| 503 | `busy` | Quá nhiều lượt đăng nhập cùng lúc |
| 503 | `retrieval_unavailable` | Không tải được mô hình embedding |
| 503 | `llm_not_configured` | Chức năng cần LLM nhưng chưa có khóa |
