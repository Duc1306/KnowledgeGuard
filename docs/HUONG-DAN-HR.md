# Hướng dẫn dùng KnowledgeGuard cho HR

KnowledgeGuard tìm những đoạn trong sổ tay, câu hỏi thường gặp và tài liệu khác đang ghi trái với chính sách. Công cụ không tự sửa tài liệu. Bạn là người quyết định.

Công cụ có thể bỏ sót và có thể báo nhầm. Không có cảnh báo không có nghĩa là mọi tài liệu đều đúng.

## Mở công cụ

1. Bấm đúp file `KnowledgeGuard.cmd` trong thư mục dự án. Lần đầu, máy cần có mạng và mất vài phút để cài.
2. Gõ `2` để dùng với tài liệu thật. Gõ `1` nếu bạn chỉ muốn thử với tài liệu giả lập.
3. Lần đầu dùng với tài liệu thật, tạo tài khoản HR theo câu hỏi trên màn hình. Chữ của mật khẩu không hiện ra khi bạn gõ.
4. Trình duyệt tự mở. Giữ cửa sổ màu đen trong lúc dùng. Muốn dừng, bấm vào cửa sổ đó rồi nhấn Ctrl+C.

Khi được hỏi có dùng LLM không, chọn không nếu công ty chưa cho phép gửi tài liệu ra ngoài. Khi đó công cụ dùng bộ luật chạy ngay trên máy. Bộ luật chỉ đọc được câu tiếng Việt nêu rõ nhóm người và con số.

## Đưa tài liệu vào kho

1. Bấm **Tải tài liệu lên** ở đầu trang.
2. Chọn một hoặc nhiều file Word, PDF có chữ hoặc Markdown. Công cụ không đọc được ảnh chụp và bản scan.
3. Điền thông tin của file:

| Ô | Điền gì |
|---|---|
| Mã tài liệu | Mã ngắn, không đổi giữa các phiên bản, ví dụ `HR-02` |
| Phiên bản | Ví dụ `v1`. Nội dung đổi thì phiên bản phải đổi |
| Người phụ trách | Người hoặc phòng sẽ sửa tài liệu này |
| Có hiệu lực từ ngày | Ngày tài liệu bắt đầu áp dụng, không phải ngày ký |
| Thay thế tài liệu | Mã của văn bản cũ, nếu file này thay thế nó |
| Ai được xem nội dung? | Chỉ chọn những vai được phép đọc |

4. Ở mục **File này là gì?**, chọn **Tài liệu đang dùng** cho sổ tay và câu hỏi thường gặp.

## Khi có chính sách mới

1. Tải chính sách lên và chọn **Nguồn chuẩn đã được ban hành**.
2. Chọn ngày cần kiểm tra. Nếu chính sách chưa có hiệu lực, chọn một ngày sau khi nó có hiệu lực.
3. Bấm nút quét kho.
4. Đọc phần chưa kiểm tra được, nếu có. Bạn cần tự đọc các đoạn đó.
5. Bấm **Mở đoạn đầu tiên cần xem lại** để bắt đầu xử lý.

## Khi muốn kiểm tra tài liệu đang có

1. Mở **Kho tài liệu**, rồi chọn **Rà soát toàn kho**.
2. Chọn ngày và bấm **Rà soát toàn kho**.

Nếu cảnh báo ghi chưa ai xác nhận nguồn chuẩn, mở tài liệu có thẩm quyền trong kho, bấm **Xác nhận là nguồn chuẩn**, rồi rà soát lại. Trang của tài liệu ghi lại ai đã xác nhận và lúc nào.

## Xử lý cảnh báo

Mở **Hàng chờ** và chọn một cảnh báo. Đọc hai đoạn đặt cạnh nhau trước khi quyết định. Các nút quyết định nằm ở cuối màn hình. Quyết định xong, bấm **Mở việc tiếp theo** để làm tiếp.

| Nhãn | Nghĩa |
|---|---|
| Mâu thuẫn | Hai đoạn áp dụng cho cùng nhóm người, cùng thời điểm, nhưng không thể cùng đúng |
| Lỗi thời | Đoạn này lặp lại quy định cũ đã bị thay thế |
| Cần xác minh | Thiếu thông tin để kết luận, ví dụ không ghi áp dụng cho ai |

| Quyết định | Khi nào chọn |
|---|---|
| Đồng ý sửa | Tài liệu sai thật. Bấm **Tải bản nháp đã sửa**, đọc lại, rồi tải lên và chọn **Bản đã sửa theo cảnh báo** |
| Yêu cầu xác minh | Bạn chưa chắc và cần hỏi người phụ trách |
| Đánh dấu ngoại lệ | Khác nhau nhưng hợp lệ. Ghi rõ căn cứ, vì lần quét sau sẽ dùng lại quyết định này |

Nếu bạn đã tải tài liệu lên bằng Word, bản nháp là chính file Word đó, với chỗ sửa được đánh dấu bằng Track Changes:

1. Mở bản nháp bằng Word và đọc chỗ được đánh dấu.
2. Trong thẻ **Review** (Xem lại), chọn **Accept All Changes** (Chấp nhận tất cả thay đổi), rồi lưu.
3. Tải file lên, giữ nguyên tên file để công cụ tự điền mã và phiên bản. Điền ngày bản mới có hiệu lực.

Đôi khi công cụ không tìm được đúng chỗ trong file Word. Khi đó bản nháp là file Markdown. Hãy sửa file Word gốc theo nội dung trong bản nháp rồi tải lên.

Nếu người cài đặt đã mở một thư mục chung cho bản nháp, sau khi đồng ý sửa bạn thấy thêm mục **Bản nháp trong thư mục chung**:

1. Bấm **Xem trước bản nháp**. Đọc chỗ sẽ đổi và đường dẫn của file. Lúc này chưa có gì được ghi.
2. Bấm **Ghi bản nháp vào thư mục**. Nếu tài liệu vừa đổi, công cụ yêu cầu bạn xem trước lại.
3. Ghi nhầm thì bấm **Hoàn tác**. File đã bị ai đó sửa thì công cụ giữ nguyên và báo cho bạn.

Bản nháp trong thư mục chưa phải là bản công bố. Bạn vẫn phải tải bản đã sửa lên kho và kiểm tra lại thì cảnh báo mới đóng. Ai mở được thư mục cũng đọc được cả file, nên công cụ hỏi lại khi tài liệu không mở cho mọi người.

## Giao việc và hạn xử lý

Công cụ giao mỗi cảnh báo cho các tài khoản thuộc đơn vị phụ trách tài liệu. Đánh dấu **Việc của tôi** ở **Hàng chờ** để chỉ xem việc của bạn. Trang **Thông báo** liệt kê việc mới, việc được chuyển, việc quá hạn và việc không còn người nhận.

Để chuyển việc:

1. Mở cảnh báo, tìm mục **Người xử lý** và bấm **Chuyển cho người khác**.
2. Chọn người nhận và ghi lý do. Danh sách chỉ có người đọc được cả hai tài liệu và có quyền quyết định.
3. Bấm **Chuyển việc**. Hạn xử lý không đổi.

Khi người giữ việc bị khóa tài khoản, đổi đơn vị hoặc mất quyền xem, việc quay về **Việc của tôi** của HR và cần giao lại. Việc quá hạn được chuyển cho người phụ trách chính sách.

Hạn xử lý là 5 ngày làm việc. Để bỏ qua ngày nghỉ của công ty, mở **Tổng quan**, bấm **ngày nghỉ và ngày làm bù**, rồi chép các ngày theo thông báo nghỉ. Hạn của việc đã giao không đổi.

## Báo cáo cho quản lý

Mở **Tổng quan** để xem việc còn tồn, việc quá hạn, việc được mở lại và ngoại lệ sắp hết hạn. Bấm **Tải báo cáo Word** để lấy các số này cùng từng cảnh báo. Báo cáo chỉ có nội dung mà tài khoản của bạn được xem. Số nào ghi "chưa tính được" là vì chưa có vụ việc nào đủ dữ liệu.

## Tài khoản và dữ liệu

- HR thêm người dùng ở trang **Tài khoản**. Người mới phải đổi mật khẩu ở lần đăng nhập đầu tiên.
- Với vai **Chủ tài liệu**, điền **Đơn vị phụ trách** đúng như ô **Người phụ trách** của các tài liệu họ giữ. Họ chỉ quyết định được cảnh báo có tài liệu của đơn vị mình. HR quyết định được mọi cảnh báo.
- Nếu kho được chia theo phòng ban, vai HR có tên là **Người phân xử** và chỉ phụ trách phòng ban của mình. Mở một tài liệu để chia sẻ nó với phòng ban khác. Cảnh báo giữa hai phòng ban do bên có đoạn cần sửa quyết định, sau khi bên kia đã chia sẻ tài liệu.
- Tài khoản HR cũng điền được **Đơn vị phụ trách**, khi HR giữ tài liệu. Nhờ đó việc về các tài liệu này tới thẳng tài khoản đó.
- Nên có hai tài khoản HR. Nếu một người quên mật khẩu, người kia đặt lại được.
- Dữ liệu nằm trong file `kho-that.db` trong thư mục dự án. Mỗi lần mở, công cụ chép một bản vào thư mục `sao-luu` và giữ 10 bản mới nhất, cùng bản cuối của 14 ngày dùng gần nhất.
- Muốn quay về bản cũ, dừng công cụ, đổi tên file `kho-that.db` để giữ lại, rồi chép bản sao lưu ra và đặt tên là `kho-that.db`.
- Hai nơi này chứa nội dung tài liệu. Không gửi chúng cho người không được phép đọc.

## Khi gặp trục trặc

| Hiện tượng | Cách xử lý |
|---|---|
| Báo cổng 3100 đang bận | Tìm cửa sổ KnowledgeGuard khác đang mở và dùng cửa sổ đó, hoặc dừng nó |
| Nhập sai mật khẩu nhiều lần nên bị chặn | Đợi 15 phút, hoặc nhờ HR đặt lại mật khẩu |
| Tải PDF lên nhưng báo không có chữ | File là bản scan. Tìm bản Word hoặc PDF xuất từ Word |
| Đã tải bản sửa nhưng cảnh báo nằm ở mục **Chưa đóng được vì tài liệu đọc thiếu** | File có phần công cụ không đọc, ví dụ chữ ở đầu trang, hộp chữ hoặc ảnh. Mở trang của tài liệu, tự đọc các phần được liệt kê, xác nhận đã đọc, rồi kiểm tra lại. Mỗi phiên bản chỉ cần làm một lần |
| Báo tài liệu đang chờ phân loại | Chưa ai chọn ai được xem tài liệu này. HR hoặc người phụ trách mở trang của tài liệu và chọn |
| Cảnh báo bị khóa duyệt | Trích dẫn không còn khớp tài liệu. Bấm quét lại theo hướng dẫn trên cảnh báo |
