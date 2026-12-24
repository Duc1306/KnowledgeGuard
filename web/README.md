# Giao diện KnowledgeGuard

Next.js 16, CSS modules, không dùng bộ component. Cần Node 22.6 trở lên.

## Chạy với API thật

1. Chạy FastAPI ở `http://127.0.0.1:8000`.
2. Chạy `npm install`, rồi `npm run dev`.
3. Mở http://localhost:3100.

Đặt `KG_API_URL` nếu FastAPI chạy ở địa chỉ khác. Biến này được đọc lúc chạy, nên không cần build lại. Lần build đầu tiên cần mạng để tải phông Tinos và Archivo.

## Phát triển khi chưa có API

`mock/` là API giả lập, lấy nội dung từ `data/docs/dev`. Nó không nằm trong bản build, và giao diện không tự chuyển sang nó khi API thật bị lỗi.

```bash
npm run mock                                      # cổng 8100
KG_API_URL=http://127.0.0.1:8100 npm run dev      # Git Bash
```

Trong PowerShell, đặt `$env:KG_API_URL = "http://127.0.0.1:8100"` trước khi chạy `npm run dev`. `MOCK_LLM=0` giả lập trường hợp chưa cấu hình LLM.

## Kiểm tra

| Lệnh | Việc |
|---|---|
| `npm run typecheck`, `npm run lint`, `npm test`, `npm run build` | Kiểm tra tĩnh, unit test và build |
| `node scripts/keyboard.mjs` | Đi hết luồng duyệt bằng bàn phím trong Chrome hoặc Edge |
| `npm run shots -- <thư mục>` | Chụp mọi màn hình ở 1440 và 390 px |

Hai script cuối nạp lại kho giả lập và dựa vào nội dung của API giả lập. Đừng chạy chúng với kho đang dùng.
