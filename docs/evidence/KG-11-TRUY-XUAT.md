# KG-11: Tốc độ quét kho lớn và quyết định về xếp hạng lại

Trạng thái: Chờ review
Ngày đo: 26/12/2026, do AI viết code tự chạy trên một máy Windows 11 có 8 lõi và 8 GB RAM. Máy đang chạy nhiều việc khác và chỉ còn 0,3 đến 1 GB RAM trống. Tài liệu này chỉ nói về phần truy xuất của KG-11, không gồm đọc bảng và OCR.

## Kết luận

- Phần chậm nhất của lượt quét không phải là tìm kiếm mà là bước lọc đoạn cùng chủ đề. Bước này phân tích lại điều khoản nguồn cho từng đoạn trong kho. Nay nó chỉ phân tích một lần.
- API dùng lại chỉ mục khi nội dung kho không đổi. Khi có tài liệu mới, chỉ đoạn mới phải tách từ lại.
- Kết quả tìm, quét và rà soát trên dữ liệu dev giống hệt trước khi sửa.
- Chưa nên thêm bộ xếp hạng lại, và không có code nào được thêm cho việc này.

## Thời gian đo được

Trung vị, trong ngoặc là lần nhanh nhất và chậm nhất. Bộ luật, tìm theo từ khóa, quét HR-02 vào ngày 04/01/2027. Cột 10.000 đoạn sau khi sửa lặp 5 lần, các cột khác lặp 3 lần.

| Bước | 10.000 đoạn, trước | 10.000 đoạn, sau | 30.000 đoạn, trước | 30.000 đoạn, sau |
|---|---|---|---|---|
| Có chỉ mục khi kho không đổi | 1,10 giây (0,99–1,11) | 0,21 giây (0,20–0,25) | 4,7 giây (4,5–7,1) | 0,87 giây (0,75–0,89) |
| Có chỉ mục sau khi thêm 1 tài liệu | như trên | 0,53 giây (0,41–0,90) | như trên | 1,7 giây (1,6–2,0) |
| Quét, chưa kể chỉ mục | 7,5 giây (7,5–7,8) | 2,5 giây (2,3–3,8) | 27,4 giây (24,8–31,8) | 6,9 giây (6,9–7,1) |
| Riêng phần tìm trong lượt quét, 4 lần tìm | 0,36 giây | 0,28 giây | 1,2 giây | 0,92 giây |

Với 1.000 đoạn, lượt quét chưa kể chỉ mục giảm từ khoảng 1,0 xuống 0,5 giây.

Lập chỉ mục từ đầu không nhanh hơn trước. Việc này còn xảy ra ở lượt đầu sau khi mở API. Phần tìm không đổi thuật toán, nên chênh lệch ở dòng cuối là do máy.

Đo lại bằng `python scripts/bench_retrieval.py`. Ba cỡ kho hết hơn một phút khi máy ít bận, và tới gần bốn phút khi máy thiếu RAM. Kho đo gồm tài liệu dev và tài liệu tự sinh từ một bộ từ cố định, mỗi đoạn khoảng 50 từ. Văn bản thật có thể cho thời gian khác. Số "trước" được đo trên mã trước khi sửa, bằng bản đầu của script này với cùng kho tự sinh. Sau khi có số trong bảng, cách đặt tên từ hiếm trong kho tự sinh được viết gọn lại. Chạy lại ở 10.000 đoạn cho lượt quét 3,1 giây (2,7–5,1) lúc máy bận hơn.

## Cách dùng lại chỉ mục

`IndexCache` giữ tối đa 3 chỉ mục. Mỗi lần cần tìm, API đọc lại các phiên bản áp dụng vào ngày đó cùng mọi đoạn của chúng, rồi so với nội dung mà chỉ mục cũ được lập ra. Chỉ khi giống hệt thì chỉ mục cũ mới được dùng.

- **Thay đổi của kho.** Không cần báo cho bộ nhớ đệm. Thêm phiên bản, nạp lại demo, đổi người được xem hoặc sửa đoạn đều làm nội dung khác đi, kể cả khi tiến trình khác ghi vào file kho. Xác nhận nguồn chuẩn không ảnh hưởng tới kết quả tìm nên không làm mất chỉ mục.
- **Ngày.** Hai ngày có cùng các phiên bản áp dụng thì dùng chung một chỉ mục.
- **Phạm vi quyền.** Hiện mọi lượt quét, rà soát và chatbot đều tìm trên cả kho, nên chỉ có một phạm vi. Nếu sau này có lượt tìm trong phạm vi hẹp hơn, phạm vi đó phải có một `IndexCache` riêng. Nếu quên thì tài liệu ngoài phạm vi vẫn không lọt vào, vì nội dung đọc được đã khác.
- **Bộ nhớ.** Sau 5 lần đổi kho liên tiếp, 3 chỉ mục giữ 17 MB với 1.000 đoạn và 127 MB với 10.000 đoạn, rồi không tăng nữa. Chưa đo 3 chỉ mục ở 30.000 đoạn, ước tính khoảng 350 đến 400 MB.
- **Nhiều luồng.** Các luồng cùng hỏi một lúc thì một luồng lập chỉ mục, các luồng khác chờ rồi dùng chung.

Cách này tốn thời gian đọc lại kho ở mỗi lượt: 0,2 giây với 10.000 đoạn. Đổi lại không có đường nào để chỉ mục cũ bị dùng nhầm.

## Kiểm tra kết quả không đổi

| Cách kiểm tra | Kết quả |
|---|---|
| Chạy mã trước và sau khi sửa trên dev, so thứ tự và điểm tới từng bit. Mỗi điều khoản dev là một truy vấn, 6 đến 7 ngày, sau 8 bước: nạp demo, thêm 3 chính sách, thêm phiên bản mới của 3 tài liệu, xác nhận nguồn chuẩn, đổi người xem, nạp lại demo | 52 lượt so, giống hệt |
| Cùng kho đó, so mọi cảnh báo, cặp phù hợp và phần chưa kiểm tra của lượt quét HR-02, CT-02, LV-02 và lượt rà soát, ở 5 ngày | 20 lượt so, giống hệt |
| `eval_retrieval.py` với mô hình embedding thật, trước và sau | Kết quả in ra giống hệt |
| `tests/test_index_cache.py`: so với chỉ mục lập mới sau từng thay đổi, có và không có embedding giả, tiến trình khác ghi kho, phạm vi hẹp, giới hạn bộ nhớ, 8 luồng, qua API | 12 test đạt. Bỏ từng phần trong 7 phần bảo vệ thì mỗi lần có ít nhất một test hỏng |

## Có nên xếp hạng lại không

`eval_retrieval.py` trên dev, 42 đoạn, 14 cặp còn hiệu lực, 4 truy vấn:

| Cách tìm | recall@5 | Thứ hạng của 14 đoạn đúng |
|---|---|---|
| Từ khóa (mặc định) | 14/14 | 1, 1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4, 5 |
| Từ khóa kết hợp embedding | 13/14 | 1, 1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 5, 6 |
| Chỉ embedding | 11/14 | Ba đoạn ở hạng 6, 9 và 10 |

Trộn thêm 1.000 và 10.000 đoạn tự sinh, tìm theo từ khóa vẫn cho đúng 14 thứ hạng như trên. Nhiều đoạn đúng dùng chung một truy vấn nên không thể cùng đứng hạng 1.

Lộ trình chỉ cho thêm bộ xếp hạng lại khi đoạn đúng đã vào danh sách rộng nhưng rơi khỏi trang đầu. Với cách tìm mặc định, không có đoạn nào như vậy. Ngoài ra lượt quét không dừng ở 5 đoạn đầu mà đọc tiếp các đoạn cùng chủ đề, tối đa 50 đoạn. Trong `.cache` chỉ có mô hình embedding, không có mô hình xếp hạng lại, và không mô hình nào được tải thêm.

Bằng chứng này còn yếu: dev chỉ có 4 truy vấn, đã được xem khi viết danh sách đồng nghĩa, và đoạn tự sinh không nói về cùng chủ đề nên dễ loại. Nên đo lại khi có tập thật với nhiều tài liệu gần giống nhau. Nếu lúc đó recall@50 cao mà recall@5 thấp thì mới thử xếp hạng lại.

## Giới hạn còn lại

- **Rà soát toàn kho** tăng nhanh theo cỡ kho vì mỗi điều khoản tìm một lần và số cặp phải đối chiếu tăng theo. Đo một lần với bộ luật: 200 đoạn hết 10 giây, 400 đoạn 22 giây, 800 đoạn 63 giây, trong đó tìm chiếm 1, 3 và 11 giây. Phần này chưa được tối ưu.
- **Phần còn lại của lượt quét** ở 10.000 đoạn chủ yếu là đối chiếu khoảng 100 cặp bằng bộ luật và lọc đoạn cùng chủ đề. Với LLM, thời gian gọi mô hình sẽ lớn hơn các phần này. Chưa đo với LLM.
- **Embedding** chưa được đo tốc độ trên kho lớn. `CachedEmbedder` trong `api.py` nhớ vector của mọi đoạn và câu hỏi đã gặp, khoảng 3 KB mỗi văn bản, và chưa có giới hạn. Mặc định embedding đang tắt.
