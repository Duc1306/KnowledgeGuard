# KG-11: đọc bảng, phông cũ, chữ gạch ngang và OCR

Đo ngày 26/12/2026 trên Windows, Python 3.12, `pypdf` 7.4.2.

**Giới hạn.** Các file trong phần đo chính là file tự sinh, chưa phải file thật của công ty. Người viết bộ đọc cũng là người viết mẫu, nên kết quả chỉ cho biết các lỗi đã nghĩ tới đã được xử lý. Cần đo lại trên file HR thật trước khi nói về độ chính xác.

## Trước và sau

Lệnh: `python scripts/eval_reading.py`. Có 30 file: 9 Word, 16 PDF, 5 Markdown. 5 file trong đó là file bình thường để đo báo nhầm. "Trước" là cùng lệnh chạy với mã nguồn trước thay đổi này.

| Kết quả | Trước | Sau |
|---|---|---|
| Đọc đúng | 9 | 23 |
| Đọc sai hoặc thiếu, có báo và chặn đóng cảnh báo | 0 | 7 |
| **Đọc sai mà không báo** | **21** | **0** |
| File bình thường nhưng báo thiếu | 0 | 0 |

Với bảng, mẫu chỉ đòi con số nằm cùng dòng với đúng nhóm của nó. Mẫu không đòi tên cột, vì bộ đọc cũ không có tên cột. Bộ đọc cũ đã giữ đúng hàng ở 4 trong 8 bảng PDF. Bộ đọc cũ sai ở bảng vẽ theo từng cột, ô xuống dòng, ô gộp và hàng bị cắt giữa hai trang.

Bảy file còn đọc sai nhưng có báo: hai file TCVN3 đã mất tên phông (Word và PDF), Markdown chép từ TCVN3, hàng bảng bị cắt giữa hai trang, chú thích HTML, chữ gạch ngang và shortcode trong Markdown.

## Kiểm tra trên nội dung không tự viết

| Việc | Kết quả |
|---|---|
| Đọc 41 file Markdown trong `data/docs/dev`, `data/updates/dev`, `data/fixes/dev`, `data/real` (không đọc `holdout`) | 0 đoạn bị nghi nhầm là phông cũ. 5 ghi chú mức thấp về shortcode, không chặn gì |
| 13.826 từ có dấu trong các file trên và tài liệu dự án | Bộ kiểm tra âm tiết chỉ không nhận "NĐ" và "đ" |
| 35 file trên in thành PDF bằng Chrome, 40 trang | Tọa độ và `pypdf` thấy cùng bộ chữ ở mọi trang. 0 phần thiếu bị báo nhầm. 4 trang có bảng |
| 35 file đó lưu bằng Microsoft Word thành `.docx` và PDF, 41 trang | Như trên |
| Bảng mã TCVN3 so với `iconv -f TCVN` | Khớp 74/74 ký tự |
| File TCVN3 và VNI được Word lưu thành `.doc` rồi `.docx` | Đọc đúng cả bốn câu, gồm câu phông `.VnTimeH` |

Hai file do Word tạo được giữ làm test: `tests/fixtures/bang-word.pdf` và `tests/fixtures/phong-cu-word.docx`. Nội dung là giả lập.

Bảng mã VNI chưa có nguồn thứ hai để đối chiếu tự động. Máy này không cài phông `.Vn*` và `VNI-*`, nên chưa có PDF nào nhúng phông cũ thật.

## Thời gian đọc

PDF 60 trang nhiều bảng: 3,3 giây trước, 7,3 giây sau. Một trang bản vẽ có 60.000 nét: 1,9 giây trước, 5,7 giây sau, và được ghi là chưa kiểm tra được. Mỗi số đo một lần trên máy đang chạy việc khác.

## OCR

**Chưa chạy OCR thật.** Máy này không có lệnh `tesseract`. Test dùng bộ đọc giả, chỉ chứng minh được rằng:

- `KG_OCR` mặc định tắt. Bật mà thiếu Tesseract hoặc thiếu gói `vie` thì API không khởi động và nêu lý do.
- Trang OCR có tiêu đề "Trang N. Đọc bằng OCR", tài liệu không thành đọc đủ, và cảnh báo chỉ đóng sau khi người phụ trách xác nhận.

Trang ghép từ nhiều ảnh không được đọc thử, vì không chắc thứ tự.

## Chưa nhận ra được

- Bảng mã cũ khác, ví dụ VPS, VISCII và BK HCM.
- Bảng PDF không kẻ khung có dưới ba dòng, hoặc chỉ hai cột mà cột sau không có số.
- Chữ PDF đã vẽ thành nét khi trang còn chữ khác.
- Chữ gạch ngang trên trang PDF bị vẽ nghiêng, và chữ gạch bằng ảnh.
- Phông `.Vn*` chỉ đặt ở kiểu bảng của Word: chữ không được chuyển, nhưng file có từ hai từ sai khác nhau trở lên vẫn bị báo.
