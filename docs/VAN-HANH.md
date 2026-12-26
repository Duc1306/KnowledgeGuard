# Vận hành KnowledgeGuard trên máy chủ

Tài liệu này dành cho người cài đặt. Nó hướng dẫn mở KnowledgeGuard cho nhiều người qua `https`, sao lưu, khôi phục và dọn dữ liệu cũ. Nếu chỉ dùng trên một máy Windows, bấm đúp `KnowledgeGuard.cmd` là đủ.

> Chưa có máy chủ thật nào chạy theo tài liệu này. Các lệnh đã được thử trên một máy, xem [KG-05](evidence/KG-05.md). Đọc mục [Điều chưa có](#điều-chưa-có) trước khi đưa tài liệu nội bộ vào.

## Hai chế độ

| | `KG_MODE=local` (mặc định) | `KG_MODE=server` |
|---|---|---|
| Dùng khi | Một người dùng thử trên máy của mình | Nhiều người mở qua mạng |
| Bản demo tự chọn vai | Được, và chỉ mở được trên chính máy đang chạy | Bị từ chối khi khởi động |
| Địa chỉ người dùng mở | Đọc từ `X-Forwarded-Host` do Next.js ghi | Chỉ tin `KG_PUBLIC_URL`, bỏ qua mọi header `X-Forwarded-*` |
| Cookie phiên | Có `Secure` khi mở bằng `https` | Luôn có `Secure` |
| Phiên không hoạt động | Hết hạn sau 12 giờ kể từ lúc đăng nhập | Hết hạn sau 60 phút không hoạt động, và tối đa 12 giờ |

Ở chế độ server, API không khởi động khi gặp một trong các lỗi dưới đây. Nó liệt kê mọi lỗi trong một lần, kèm cách sửa.

- `KG_AUTH` không phải `password`.
- Có `KG_TODAY`, tức là đang giả lập ngày.
- `KG_PUBLIC_URL` còn thiếu, không phải `https`, hoặc kèm đường dẫn.
- `KG_DB` trỏ tới kho demo, file không tồn tại, hoặc kho chưa có tài khoản HR đang dùng được.
- `KG_DRAFT_DIR` không phải thư mục đã có, hoặc trùng với thư mục nguồn.
- Một biến khác có giá trị sai, hoặc `KG_JUDGE=llm` mà thiếu khóa.

Đặt `KG_PUBLIC_URL` mà quên `KG_MODE=server` cũng bị từ chối.

## Cài đặt

Cần Python 3.12, Node.js 22.6 trở lên và một proxy `https` như Caddy hoặc nginx. Các lệnh dưới đây viết cho Linux. Trên Windows, thay `.venv/bin/python` bằng `.venv\Scripts\python`.

1. Cài đúng các phiên bản thư viện đã qua bộ test.

	```bash
	python3.12 -m venv .venv
	.venv/bin/python -m pip install -r requirements-lock.txt
	.venv/bin/python -m pip install --no-deps -e .
	npm --prefix web ci
	npm --prefix web run build
	```

2. Đặt các biến này cho cả API lẫn những lệnh ở dưới. Cất khóa LLM ở nơi chỉ tài khoản chạy dịch vụ đọc được.

	```bash
	export KG_MODE=server
	export KG_AUTH=password
	export KG_PUBLIC_URL=https://kg.congty.vn
	export KG_DB=/var/lib/knowledgeguard/kho.db
	```

3. Tạo hai tài khoản HR, để người này đặt lại mật khẩu được cho người kia. Lệnh hỏi mật khẩu và không hiện chữ đang gõ.

	```bash
	.venv/bin/python -m knowledgeguard.accounts add lan --name "Nguyễn Thị Lan" --role hr
	```

4. Chạy API và giao diện. Cả hai chỉ nghe trên chính máy chủ.

	```bash
	.venv/bin/python -m uvicorn knowledgeguard.api:app --host 127.0.0.1 --port 8000
	cd web && KG_API_URL=http://127.0.0.1:8000 node --import ./scripts/no-telemetry.mjs node_modules/next/dist/bin/next start -p 3100 -H 127.0.0.1
	```

	Chỉ chạy một tiến trình API cho mỗi kho. Bộ đếm nhập sai mật khẩu và khóa giữa các lượt quét nằm trong bộ nhớ của tiến trình đó.

5. Trỏ proxy `https` vào cổng 3100. Ví dụ với Caddy:

	```
	kg.congty.vn {
		reverse_proxy 127.0.0.1:3100
	}
	```

	Với nginx, đặt `client_max_body_size 10m` để tải được file, và `proxy_read_timeout 600s` vì một lượt quét bằng LLM có thể dài vài phút.

6. Mở `https://kg.congty.vn` từ một máy khác và đăng nhập. Mở thẳng `http://<địa chỉ máy chủ>:3100` phải không vào được.

Dùng `systemd` hoặc công cụ tương đương để hai tiến trình tự chạy lại. Quyền đọc thư mục chứa `KG_DB` và các bản sao lưu chỉ nên cấp cho tài khoản chạy dịch vụ, vì file kho không được mã hóa.

## Tài khoản và phiên

- Khóa tài khoản, đổi vai trò hoặc đặt lại mật khẩu ở trang **Tài khoản** có hiệu lực từ yêu cầu tiếp theo của người đó. Tác vụ nền của người đó dừng trước cặp tiếp theo. Lượt quét chạy thẳng trên màn hình thì vẫn chạy hết.
- Trong hộp **Sửa tài khoản**, HR thấy số phiên đang mở và bấm **Kết thúc mọi phiên** khi ai đó mất máy. Người dùng vẫn đăng nhập lại được. Nếu mật khẩu có thể đã lộ, hãy đặt lại mật khẩu.
- `KG_SESSION_IDLE_MINUTES` đổi số phút không hoạt động. Biến này dùng được cả ở chế độ `local`.

## Tác vụ nền và chi phí LLM

Nút **Chạy trong nền** ở trang quét và trang rà soát xếp việc vào trang **Tác vụ nền**. Các tác vụ chạy lần lượt. Người khác vẫn tải tài liệu và duyệt cảnh báo được trong lúc đó.

- **Tắt máy giữa chừng.** Mở lại API thì tác vụ tự chạy tiếp. Cặp đã xét không được hỏi lại.
- **Tạm dừng.** Tác vụ dừng khi hết ngân sách của lượt, hết giới hạn trong ngày hoặc khi HR dừng gửi ra ngoài. Phần đã xét vẫn được lưu thành cảnh báo. Bấm **Chạy tiếp** để làm phần còn lại.
- **Cách đối chiếu đã đổi.** Đổi `KG_JUDGE`, nhà cung cấp, mô hình, `KG_EMBEDDINGS`, hoặc cập nhật phần mềm có sửa luật hay chỉ dẫn gửi LLM thì tác vụ chưa xong sẽ tạm dừng trước lần hỏi tiếp theo. Bấm **Tạo lượt mới** để xét lại từ đầu. Phần đã xét và chi phí nằm lại ở tác vụ cũ. Nên chờ các tác vụ xong rồi mới đổi cấu hình hoặc cập nhật.
- **Kết quả đã cũ.** Có người thêm phiên bản hoặc đổi quyền xem trong lúc chạy thì kết quả đang làm bị bỏ, và một tác vụ mới được xếp thay.
- **Chi phí chưa xác định.** Khi LLM không trả lời, hệ thống không biết lần gọi đó đã bị tính tiền chưa nên tính theo mức cao nhất. Số thật nằm ở hóa đơn của nhà cung cấp.
- **Dừng khẩn cấp.** HR mở trang **Tác vụ nền**, ghi lý do rồi bấm **Dừng gửi ra ngoài**. Việc dừng có hiệu lực ngay với quét, tác vụ nền và chatbot, và vẫn giữ sau khi khởi động lại. Câu hỏi đã gửi đi thì không rút lại được.

`KG_MAX_USD_PER_DAY` tính theo ngày trên đồng hồ của máy chủ. Nạp lại kho demo không xóa sổ chi phí.

## Theo dõi một thư mục

KnowledgeGuard đọc được một thư mục trên máy chủ, kể cả thư mục do Google Drive hoặc OneDrive đồng bộ về. Nó không ghi, đổi tên hay xóa gì trong đó. Tính năng này mặc định tắt.

```bash
export KG_SOURCE_DIR=/srv/tai-lieu-hr
```

Đặt `KG_DB` ở ngoài thư mục này. Tài khoản chạy dịch vụ chỉ cần quyền đọc. HR và chủ tài liệu xem kết quả ở **Kho tài liệu**, mục **Thư mục được theo dõi**.

| Việc xảy ra trong thư mục | Kết quả trong kho |
|---|---|
| Thêm file Markdown có thông tin đầu trang | Vào kho và chờ HR phân loại ai được xem, dù file tự ghi `visible_to` |
| Thêm file Word hoặc PDF | Chờ HR điền thông tin. File `.meta` cùng tên thay được bước này |
| Sửa file và tăng số phiên bản | Thêm phiên bản mới, giữ người phụ trách và quyền xem đang lưu. File ghi ít vai hơn thì theo file |
| Sửa file mà giữ số phiên bản | Chưa vào kho. Người sửa file cần tăng số phiên bản |
| File khai báo thay thế tài liệu khác | Chờ HR đồng ý |
| Đổi tên hoặc chuyển thư mục con | Vẫn là tài liệu cũ |
| Xóa file | Phiên bản đó bị chặn khỏi tìm kiếm, chatbot và bản nháp ở lần xem tiếp theo. HR và người phụ trách còn xem được lịch sử. Bản cũ hơn không tự áp dụng trở lại |
| Đưa file trở lại | Đọc xong file thì phiên bản đó và các bản cũ hơn của file được mở lại |
| Đưa bản cũ về thay bản mới | Bản mới bị chặn. Bản cũ xem được nhưng chưa tự áp dụng. Muốn áp dụng thì tăng số phiên bản và ghi ngày hiệu lực không sớm hơn bản mới |
| Xóa file đang có cảnh báo | Cảnh báo ở lại hàng chờ, kể cả khi kiểm tra lại. Chưa đồng ý sửa hay đưa bản nháp ra được cho tới khi file trở lại hoặc có bản khác |
| Mất kết nối với cả thư mục | Không thu hồi gì. Trang thư mục báo mất kết nối từ lúc nào |

Giờ sửa file không bao giờ được dùng làm ngày hiệu lực. File vừa sửa trong 5 giây được để lại cho lần sau. File hỏng được đọc lại 5 lần rồi báo cho HR. Liên kết tượng trưng và junction bị từ chối. Mỗi 6 giờ, hệ thống đọc lại nội dung mọi file để bắt thay đổi mà giờ sửa và cỡ file không cho thấy.

`KG_SOURCE_AUTOSCAN=on` tự xếp một lượt quét nền cho mỗi phiên bản mới. Với `KG_JUDGE=llm`, việc này tốn tiền mà không có ai bấm, trong giới hạn của `KG_MAX_USD_PER_DAY`.

## Thông báo và email

Thông báo trong ứng dụng luôn bật khi có đăng nhập. Email mặc định tắt. Máy chủ chỉ gửi email khi có đủ ba điều:

1. Chính sách cho phép: `KG_OUTBOUND=on` và `KG_OUTBOUND_PROVIDERS` có `email`.
2. Máy chủ thư đã khai báo:

	```bash
	export KG_SMTP_HOST=smtp.congty.vn
	export KG_SMTP_SECURITY=starttls
	export KG_SMTP_USER=knowledgeguard
	export KG_SMTP_PASSWORD='...'
	export KG_EMAIL_FROM=knowledgeguard@congty.vn
	export KG_EMAIL_DOMAINS=congty.vn
	```

3. HR đã điền **Email nhận thông báo** ở trang **Tài khoản**.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `KG_SMTP_SECURITY` | `starttls` | `starttls` dùng cổng 587, `tls` dùng cổng 465. Không có lựa chọn gửi mà không mã hóa |
| `KG_SMTP_PORT` | theo dòng trên | Cổng khác, nếu máy chủ thư dùng cổng riêng |
| `KG_SMTP_USER`, `KG_SMTP_PASSWORD` | trống | Bỏ cả hai khi máy chủ thư không cần đăng nhập |
| `KG_EMAIL_DOMAINS` | | Tên miền được nhận, cách nhau bằng dấu phẩy. Tên miền con phải ghi riêng |

Máy chủ kiểm tra chứng chỉ của máy chủ thư. Nếu công ty dùng chứng chỉ nội bộ, đặt `SSL_CERT_FILE` tới file chứng chỉ gốc.

Mỗi thư chỉ có mã vụ việc, loại việc, hạn và liên kết cần đăng nhập. Tên tài liệu, trích đoạn và tên người không nằm trong thư. Các việc của cùng một người được gộp vào một thư.

Ngay trước khi gửi, máy chủ xét lại tài khoản, quyền và việc. Thư không còn đúng người thì bị bỏ. Lỗi tạm thời được thử lại sau 2, 4 rồi 8 phút, tối đa 4 lần. Sau đó người quản lý tài khoản thấy thư bị lỗi ở trang **Thông báo** và bấm **Gửi lại**. Nếu máy chủ tắt đúng lúc đang gửi, người nhận có thể nhận hai thư giống nhau.

Nút **Dừng gửi ra ngoài** ở trang **Tác vụ nền** cũng giữ email lại.

Mỗi ngày một lần, luồng nền mở lại ngoại lệ đã hết hạn và chuyển việc quá hạn, kể cả khi không ai mở trang.

## Chia phòng ban

Mặc định cả kho dùng chung và HR đọc được mọi tài liệu. Chỉ bật phần này khi có phòng ban khác ngoài HR cùng dùng kho.

1. Sao lưu kho.
2. Đặt tên các phòng ban, **phòng ban đang dùng kho đứng đầu**. Tên đứng đầu được ghi vào kho ở lần bật đầu tiên và không đổi được về sau.

	```bash
	export KG_DEPARTMENTS="Nhân sự, Tài chính, CNTT"
	```

3. Chạy lại API. Mọi tài liệu và tài khoản cũ thuộc phòng ban đứng đầu. Không ai mất hay được thêm quyền.
4. Mở trang **Tài khoản**, thêm người của phòng ban mới và chọn phòng ban cho họ. Mỗi phòng ban cần một **Người phân xử**, là người có quyền như HR nhưng chỉ trong phòng ban đó.
5. Nếu kho đang có tài liệu của phòng ban khác, mở từng tài liệu và chọn **Chia sẻ hoặc chuyển phòng ban**.

Khi đã bật:

- Mỗi người chỉ đọc tài liệu của phòng ban mình và tài liệu được chia sẻ, theo đúng vai ghi ở **Ai được xem**.
- **Quản trị tài khoản** là quyền riêng, không kèm quyền đọc. HR có từ trước giữ quyền này. Hãy cấp cho ít nhất hai người. Bỏ quyền này ở những người không cần nữa.
- Người quản trị vẫn tạo được tài khoản ở phòng ban bất kỳ, và chưa có nhật ký thay đổi tài khoản. Chỉ giao quyền này cho người được phép quản lý cả kho.
- Người phân xử của phòng ban nào cũng bấm được **Dừng gửi ra ngoài**. Chỉ người quản trị mở lại được.
- Người quản trị xem tình trạng thư mục được theo dõi, bấm **Đồng bộ ngay** và hủy được mọi tác vụ nền. Tài liệu mới từ thư mục luôn vào phòng ban đứng đầu và chờ phân loại ở đó.
- Tạo tài khoản bằng dòng lệnh thì thêm `--department "Nhân sự"`, và `--admin` cho người quản trị.

API không khởi động khi biến này bị bỏ trống, đổi phòng ban đứng đầu hoặc thiếu một phòng ban đang có dữ liệu. Muốn tắt, chuyển mọi tài liệu và tài khoản về phòng ban đứng đầu, bỏ hết chia sẻ, và để mọi tài khoản HR, chỉ các tài khoản đó, có quyền quản trị.

Chưa đổi được tên phòng ban. Một người cũng chưa thuộc hai phòng ban được.

## Thư mục bản nháp

Khi bật, người duyệt ghi được bản nháp đã duyệt vào một thư mục chung thay vì tải về máy. Đây không phải là công bố. Cảnh báo vẫn mở cho tới khi bản sửa được tải lên kho và kiểm tra lại.

1. Tạo một thư mục riêng. Thư mục này có thể được Google Drive hoặc OneDrive đồng bộ. Đừng dùng thư mục chứa tài liệu gốc, API sẽ từ chối.
2. Kiểm tra ai mở được thư mục. **Quyền xem trong KnowledgeGuard không đi theo file.** Bản nháp chứa toàn bộ tài liệu cần sửa, không chỉ đoạn được sửa.
3. Cho tài khoản chạy dịch vụ quyền ghi vào thư mục, rồi đặt đường dẫn đầy đủ:

	```bash
	export KG_DRAFT_DIR=/srv/chung/ban-nhap
	```

- Bản nháp của tài liệu không mở cho mọi người bị từ chối, trừ khi người phụ trách đánh dấu đồng ý. Khi chia phòng ban, tài liệu chưa chia sẻ cho mọi phòng ban cũng tính là hạn chế.
- Hệ thống không ghi đè file nào. File trùng tên thì bản nháp có thêm số ở cuối.
- **Hoàn tác** chỉ xóa file mà hệ thống đã ghi và chưa ai sửa. Thư viện SharePoint có thể tự ghi thêm thông tin vào file Word, khi đó bạn phải tự xóa.
- File bắt đầu bằng `.kg-` là file tạm. Nếu còn sót sau khi máy dừng đột ngột, bạn xóa được khi API không chạy.
- Đổi `KG_DRAFT_DIR` thì các bản nháp cũ nằm lại ở thư mục cũ và phải tự dọn.
- Việc đồng bộ lên Google Drive hay OneDrive do phần mềm của hãng làm. `KG_OUTBOUND` không chặn được việc này.

## Sao lưu

```bash
.venv/bin/python -m knowledgeguard.maintenance backup
```

Lệnh chép `KG_DB` vào thư mục `sao-luu` cạnh kho, chạy được khi máy chủ đang mở. Nó kiểm tra bản sao rồi in mã băm nội dung. Bản sao không chứa phiên đăng nhập. Đặt lịch chạy hằng ngày bằng `cron`, rồi chép bản sao sang một máy khác, vì hỏng ổ đĩa sẽ mất cả kho lẫn thư mục `sao-luu`.

Bản sao lưu chứa toàn bộ tài liệu, kể cả tài liệu hạn chế, và mật khẩu đã băm. Hãy giữ nó cẩn thận như giữ kho chính.

## Khôi phục

1. Khôi phục sang một file mới. Lệnh từ chối ghi đè file đang có.

	```bash
	.venv/bin/python -m knowledgeguard.maintenance restore /var/lib/knowledgeguard/sao-luu/kho-20270104-020000.db /var/lib/knowledgeguard/kho-moi.db
	```

	Lệnh tự đối chiếu bản sao với kho mới: kiểm tra của SQLite, số phiên bản tài liệu, người được xem, quyết định, tài khoản và quyền, nguồn chuẩn, file gốc và mã băm nội dung. Chỉ dùng kho mới khi lệnh in `Hai kho cùng nội dung.`

2. Nếu kho cũ còn đọc được, xem những gì sẽ mất và những quyền sẽ quay lại.

	```bash
	.venv/bin/python -m knowledgeguard.maintenance compare /var/lib/knowledgeguard/kho.db /var/lib/knowledgeguard/kho-moi.db
	```

3. Dừng API, đặt `KG_DB` sang file mới rồi chạy lại. Giữ file cũ cho tới khi chắc chắn không cần nữa.
4. **Khóa lại ngay** những tài khoản đã bị khóa, và hạn chế lại những tài liệu đã bị thu hẹp người xem sau thời điểm sao lưu. Bản sao lưu không biết các thay đổi đó.
5. Báo mọi người đăng nhập lại. Phiên cũ không dùng được trên kho khôi phục.
6. Mở trang **Tác vụ nền**. Tác vụ chưa xong lúc sao lưu sẽ tự chạy tiếp và có thể gọi LLM lại. Công tắc dừng gửi ra ngoài cũng trở về lúc sao lưu.

Diễn tập định kỳ bằng `scripts/restore_drill.py`. Script dựng kho tạm bằng dữ liệu giả lập, không đụng tới kho đang dùng và cần thư viện trong `requirements-lock.txt`.

## Dọn dữ liệu cũ

Mặc định KnowledgeGuard giữ mọi dữ liệu. Đặt số ngày cho phần muốn dọn, rồi xem trước:

| Biến | Dữ liệu |
|---|---|
| `KG_KEEP_LLM_REPLIES_DAYS` | Câu trả lời LLM được lưu để không phải trả tiền hai lần. Xóa đi thì lần quét sau gọi LLM lại |
| `KG_KEEP_CHAT_DAYS` | Lịch sử các lượt hỏi chatbot |
| `KG_KEEP_BACKUP_DAYS` | Bản sao lưu trong thư mục `sao-luu`. Bản mới nhất luôn được giữ |

```bash
.venv/bin/python -m knowledgeguard.maintenance clean            # chỉ xem trước
.venv/bin/python -m knowledgeguard.maintenance clean --delete   # xóa thật
```

Lệnh này không xóa tài liệu, phiên bản, cảnh báo, quyết định, lịch sử nguồn chuẩn hay tài khoản. Nội dung vừa xóa khỏi kho vẫn còn trong các bản sao lưu cho tới khi chúng quá hạn.

Câu trả lời LLM lưu trước khi có tính năng này được tính tuổi từ lần đầu mở kho bằng bản mới. `KnowledgeGuard.cmd` có cách dọn riêng từ trước: mỗi lần mở, nó giữ 10 bản sao mới nhất và bản cuối của 14 ngày gần đây.

## Nâng cấp

1. Sao lưu, rồi dừng API và giao diện.
2. Lấy mã nguồn mới, chạy lại bước 1 của mục Cài đặt.
3. Chạy lại hai tiến trình. Kho cũ được thêm cột còn thiếu khi mở. Muốn quay về bản trước, dùng bản sao lưu vừa tạo.

## Điều chưa có

- **SSO và danh bạ doanh nghiệp.** Tài khoản do HR tạo tay. Khi một người nghỉ việc hoặc chuyển đơn vị, HR phải tự khóa hoặc đổi tài khoản. Khi đó việc của họ quay về hàng chờ của HR.
- **Xác thực hai lớp.**
- **Mã hóa kho và bản sao lưu.** Dùng ổ đĩa được mã hóa nếu công ty yêu cầu.
- **Tự sao lưu, tự dọn và cảnh báo khi sao lưu hỏng.** Bạn phải tự đặt lịch và theo dõi.
- **Thời gian lưu cho tài liệu gốc, trích đoạn và cảnh báo.** Chúng được giữ mãi. Cần người phụ trách dữ liệu quyết định trước khi thêm cách xóa.
- **Nhiều máy chủ cùng dùng một kho.** SQLite chỉ phù hợp với một máy.
