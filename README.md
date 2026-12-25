# KnowledgeGuard

KnowledgeGuard là một AI agent phát hiện mâu thuẫn và hướng dẫn lỗi thời trong tài liệu doanh nghiệp.

Khi HR sửa một chính sách, sổ tay, FAQ và chatbot nội bộ có thể vẫn hướng dẫn theo quy định cũ. KnowledgeGuard nhận bản cập nhật, tìm các đoạn liên quan và đặt hai trích dẫn cạnh nhau. Chủ tài liệu quyết định cần sửa gì và tải bản sửa lên. Sau đó hệ thống quét lại và kiểm tra câu trả lời của chatbot.

## Trạng thái

Bản MVP chạy được trên máy với tài liệu HR tiếng Việt giả lập. Dự án chưa triển khai tại VSF.

- Mặc định, bộ luật viết bằng code (`KG_JUDGE=rules`) đưa ra kết luận. Bộ luật không dùng LLM.
- Trên 12 cặp thật, bộ luật đúng nhãn 3 cặp và bỏ sót 6 trong 8 cặp có vấn đề. Nó đọc được câu tiếng Việt nêu rõ nhóm và con số, không hiểu câu tiếng Anh hoặc câu diễn đạt tự do. Điểm 6/6 trên tập dev không phải độ chính xác thực tế, vì bộ luật được viết khi đã xem tập đó.
- Trên cùng 12 cặp thật, LLM (`gpt-6.2-sol`) đúng nhãn 10 cặp theo đáp án đã duyệt. Theo đáp án cũ là 8 cặp. Hai đáp án được đổi sau khi người duyệt đã xem ý kiến của LLM, nên mức tăng này không chứng minh LLM tốt lên. Trên tập `dev`, LLM đạt Recall 6/6 và Precision 6/7, rồi 6/6 sau khi sửa prompt theo cặp sai. Chưa đo trên bộ giữ kín mới. Chi tiết nằm trong [ghi chép dữ liệu thật](docs/evidence/REAL-DATA.md) và [bằng chứng nghiệm thu](docs/evidence/MVP.md).
- Trên tập giữ kín gồm 10 cặp, bộ luật đạt Recall 2/4 và Precision 2/4, thấp hơn tỷ lệ 80% mà PRD đặt cho cả bộ demo.
- Trên cùng tập giữ kín, LLM (`gpt-6.2-sol`) đạt Recall 4/4 và Precision 4/4 trong một lần chạy. Tập này chỉ có 4 vấn đề nên chưa đủ để kết luận về độ chính xác chung.
- Đáp án của 25 cặp giả lập do AI soạn và đã được người phụ trách duyệt. Đáp án của 12 cặp thật cũng đã được duyệt ngày 24/12/2026, nhưng không phải nhãn gán độc lập.

## Chạy nhanh trên Windows

Cài Python 3.12 và Node.js 22.6 trở lên, rồi bấm đúp `KnowledgeGuard.cmd`. File này tự cài thư viện ở lần đầu, hỏi bạn muốn dùng thử hay dùng thật, rồi mở trình duyệt.

Chế độ dùng thật bắt buộc đăng nhập, dùng kho riêng `kho-that.db`, sao lưu kho mỗi lần mở và chỉ nhận người mở từ chính máy này. Script chỉ lấy các biến LLM từ `.env`, và chỉ khi bạn đồng ý dùng LLM trong lần chạy đó.

HR đọc [hướng dẫn sử dụng](docs/HUONG-DAN-HR.md). Người tổ chức buổi thử đọc [kế hoạch thử nghiệm](docs/THU-NGHIEM.md). Các mục dưới đây dành cho người muốn tự chạy từng phần.

## Cài đặt

Cần Python 3.12 và Node.js 22.6 trở lên. Chạy trong PowerShell tại thư mục gốc:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
npm --prefix web ci
```

## Chạy demo

1. Mở cửa sổ thứ nhất và chạy API. `KG_TODAY` đặt ngày giả định cho demo.

	```powershell
	$env:KG_TODAY = "2027-01-04"
	.venv\Scripts\python -m uvicorn knowledgeguard.api:app --port 8000
	```

2. Mở cửa sổ thứ hai và chạy giao diện.

	```powershell
	npm --prefix web run build
	npm --prefix web run start
	```

3. Mở địa chỉ mà lệnh trên in ra. Nạp lại kho demo, tải `data/updates/dev/HR-02.md` lên, chọn ngày 04/01/2027 rồi quét.
4. Mở cảnh báo của Handbook, duyệt, tải bản sửa về, tải lên lại rồi quét lại.

Dữ liệu nằm trong `knowledgeguard.db`. Git bỏ qua file này.

## Chạy với đăng nhập

Bản demo cho mọi người tự chọn vai. Khi có người dùng thật, bật đăng nhập bằng tài khoản và mật khẩu.

1. Chọn một file kho mới cho dữ liệu thật, tách khỏi kho demo. Đặt biến này trong mọi cửa sổ PowerShell chạy các bước sau.

	```powershell
	$env:KG_DB = "kho-that.db"
	```

2. Tạo tài khoản HR đầu tiên tại thư mục gốc. Lệnh hỏi mật khẩu hai lần và không hiện chữ đang gõ. Mật khẩu cần ít nhất 10 ký tự.

	```powershell
	.venv\Scripts\python -m knowledgeguard.accounts add lan --name "Nguyễn Thị Lan" --role hr
	```

3. Chạy API với `KG_AUTH=password`.

	```powershell
	$env:KG_AUTH = "password"
	.venv\Scripts\python -m uvicorn knowledgeguard.api:app --port 8000
	```

4. Chạy giao diện như phần demo, rồi đăng nhập. HR thêm tài khoản cho người khác ở trang **Tài khoản**. Người được thêm phải đổi mật khẩu ở lần đăng nhập đầu tiên.

Nên có ít nhất hai tài khoản HR để người này đặt lại mật khẩu được cho người kia. Kho đã có tài khoản không mở được ở chế độ demo.

Với vai `doc_owner`, thêm `--unit "Hành chính Hà Nội"`. Tên đơn vị phải trùng với người phụ trách ghi trong tài liệu, vì chủ tài liệu chỉ quyết định được cảnh báo của đơn vị mình.

Lệnh tạo tài khoản in ra đường dẫn của kho đang dùng. Lệnh không đọc file `.env`.

Nếu HR duy nhất quên mật khẩu, chạy `.venv\Scripts\python -m knowledgeguard.accounts reset-password lan`.

Mật khẩu đi qua mạng không mã hóa khi giao diện chạy bằng `http`. Dùng `https` nếu người dùng mở từ máy khác. Khi đặt máy chủ trung gian trước Next.js, cấu hình để nó giữ nguyên header `Host`.

## Cấu hình

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `KG_AUTH` | `demo` | `demo` cho mọi người tự chọn vai, `password` bắt buộc đăng nhập |
| `KG_JUDGE` | `rules` | `rules` dùng luật, `llm` dùng LLM và cần khóa của nhà cung cấp ở `KG_LLM` |
| `KG_LLM` | `anthropic` | `openai` cần `OPENAI_API_KEY`. `anthropic` cần `ANTHROPIC_API_KEY`. `bedrock` cần `AWS_BEARER_TOKEN_BEDROCK` và `AWS_REGION` |
| `KG_LLM_MODEL` | `gpt-6.2-sol` với OpenAI, `claude-opus-5-6` với hai lựa chọn còn lại | Tên model không kèm tiền tố, ví dụ `claude-opus-5-5` |
| `KG_EMBEDDINGS` | `off` | `on` tìm kết hợp embedding, tải mô hình khoảng 1,1 GB ở lần đầu |
| `KG_TODAY` | ngày thật | Ngày giả định, dạng `YYYY-MM-DD` |
| `KG_DB` | `knowledgeguard.db` | Đường dẫn cơ sở dữ liệu |
| `KG_MAX_USD`, `KG_MAX_CALLS`, `KG_MAX_SECONDS` | `1`, `60`, `300` | Giới hạn cho mỗi lượt dùng LLM |

Khi có khóa của nhà cung cấp đang chọn, phần kiểm tra chatbot gọi dịch vụ trả phí, kể cả khi `KG_JUDGE=rules`.

### Dùng LLM với khóa OpenAI

1. Chép file mẫu, rồi mở `.env` và điền khóa vào dòng `OPENAI_API_KEY=`. Git bỏ qua file `.env`.

	```powershell
	Copy-Item .env.example .env
	notepad .env
	```

2. Thử trên 12 cặp thật. Lệnh này gọi dịch vụ trả phí và dừng trước khi vượt 1 USD.

	```powershell
	.venv\Scripts\python scripts\eval_real.py --judge llm
	```

3. Chạy API với file `.env`. Nếu thiếu `--env-file .env`, API không đọc khóa và dùng bộ luật.

	```powershell
	.venv\Scripts\python -m uvicorn knowledgeguard.api:app --port 8000 --env-file .env
	```

Email, số điện thoại, số giấy tờ và số tài khoản được che trước khi gửi. Code yêu cầu OpenAI không lưu câu trả lời, nhưng OpenAI vẫn có thể giữ nhật ký chống lạm dụng tối đa 30 ngày. Chỉ dùng tài liệu giả lập hoặc tài liệu công khai.

### Dùng Amazon Bedrock


- Code gọi tuyến `global.`, nên AWS có thể xử lý dữ liệu ở vùng khác với `AWS_REGION`.
- `claude-opus-5-6` yêu cầu tài khoản AWS bật lưu dữ liệu 30 ngày, trừ khi AWS hoặc Anthropic đã xác nhận miễn. Nếu không muốn bật, đặt `KG_LLM_MODEL=claude-opus-5-5`.
- `KG_MAX_USD` tính theo bảng giá của Anthropic. Hóa đơn AWS có thể khác.

## Kiểm tra

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\ruff check src tests scripts
.venv\Scripts\python scripts\check_dataset.py
.venv\Scripts\python scripts\check_real_dataset.py
.venv\Scripts\python scripts\eval_judge.py --judge rules
.venv\Scripts\python scripts\eval_real.py
```

## Tài liệu

- [Bàn giao](docs/BAN-GIAO.md): dự án đã làm đến đâu, còn thiếu gì và cần quyết định gì.
- [PRD](PRD.md): bài toán, luồng xử lý, thiết kế MVP, tiêu chí nghiệm thu và kế hoạch 7 ngày.
- [Kiến trúc MVP](docs/delivery-plan/architecture.md) và [hợp đồng API](docs/delivery-plan/api.md).
- [Bộ dữ liệu đánh giá](eval/README.md): tài liệu, đáp án và cách chia tập.
- [Tài liệu thiết kế](docs/delivery-plan/README.md): chương guide cần đọc theo từng phần việc.
- [Bằng chứng nghiệm thu MVP](docs/evidence/MVP.md): phần đã đạt, chưa đạt và chưa chạy.
- [Quy tắc làm việc cho AI assistant](docs/delivery-plan/AI-HANDOFF.md): cách nhận việc, kiểm chứng và bàn giao.
