# Câu hỏi mentor có thể hỏi

Dùng file này để tập trả lời sau phần slide và video. Mỗi câu trả lời nói trong khoảng 15 đến 30 giây. Cột "Mở ra" là thứ cho mentor xem nếu họ muốn thấy bằng chứng.

**Cách trả lời:** nói kết luận trước, một lý do, rồi dừng. Không biết thì nói "Em chưa đo phần đó", đừng đoán.

## Tám câu dễ gặp nhất

Nếu ít thời gian, học thuộc tám câu này.

**1. Dự án giải quyết vấn đề gì, cho ai?**
Khi HR đổi một chính sách, quy định cũ vẫn nằm trong sổ tay, trang hỏi đáp và ghi chú. KnowledgeGuard tìm những chỗ đó, giao cho đúng người, và chỉ đóng việc khi tài liệu đã sửa thật. Người dùng chính là HR và người phụ trách tài liệu.

**2. Sao không đưa hết tài liệu cho ChatGPT rồi hỏi?**
ChatGPT trả lời một lần rồi thôi. Dự án cần biết văn bản nào đang có hiệu lực, ai phụ trách, và theo dõi tới khi sửa xong. Em có so thử trên 15 cặp `dev`: hỏi LLM một lần gọi đúng loại 3/6 lỗi, agent của em đúng 6/6. Phần hơn đến từ việc đưa thêm ngày hiệu lực và điều khoản cũ. Bộ này nhỏ và đã dùng khi phát triển, nên chỉ là dấu hiệu ban đầu.
*Mở ra: [MVP](evidence/MVP.md), mục "So sánh agent với cách hỏi LLM một lần".*

**3. Con số 23/24 lấy từ đâu, có tin được không?**
Từ 70 cặp giả lập mà hệ thống chưa từng thấy, chấm một lần. LLM tìm ra 23 trong 24 lỗi và không báo nhầm cặp hợp lệ nào. Nhưng bộ này chỉ giữ các cặp mà hai bên chọn cùng một nhãn, nên dễ hơn thực tế. Em chưa coi đây là độ chính xác trên tài liệu thật.
*Mở ra: file `bang-diem-llm.txt`, chỉ có điểm tổng.*

**4. Bộ luật chỉ tìm ra 11/24, sao vẫn giữ?**
Vì nó miễn phí, chạy trên máy và không gửi gì ra ngoài. Lỗi nó báo trong bộ này đều là lỗi thật. Công ty chưa cho phép dùng LLM thì vẫn có cái để dùng. Cho phép rồi thì bật LLM.

**5. LLM bịa thì sao?**
LLM không được tự quyết. Nó phải chép nguyên văn câu làm căn cứ ở cả hai bên, rồi code đối chiếu với tài liệu gốc. Không khớp thì nút **Đồng ý sửa** bị khóa. Cuối cùng vẫn là con người duyệt.

**6. Dữ liệu nhân sự nhạy cảm, có bị gửi ra ngoài không?**
Mặc định là không. Khi bật LLM, email và số điện thoại được che trước khi gửi, còn tài liệu giới hạn người xem được giữ lại. Em chưa che được tên riêng, địa chỉ và ngày sinh, nên chưa gửi tài liệu thật.

**7. Đã có ai dùng thật chưa?**
Chưa. Bước tiếp theo là cho 3 đến 5 người làm HR thử, đo số phút và số chỗ bỏ sót so với cách làm thủ công.
*Nếu bạn đã cho người thử trước buổi trình bày, thay câu này bằng kết quả thật.*

**8. Phần nào em tự làm, phần nào AI làm?**
Nói thật, vì lịch sử commit có ghi AI là đồng tác giả. Gợi ý: "Em dùng AI để viết phần lớn code. Em chọn bài toán, quyết định phạm vi, duyệt đáp án, tổ chức bộ đánh giá và quyết định cái gì không làm." *Sửa lại cho đúng với việc bạn đã làm, và chuẩn bị một ví dụ về lần bạn không đồng ý với AI.*

## Về bài toán

**9. Làm sao biết vấn đề này có thật?**
GitLab công khai lịch sử sửa handbook của họ. Có trường hợp hai trang nói khác nhau tới 5 tháng mới sửa. Em chưa có số liệu tại doanh nghiệp Việt Nam.
*Mở ra: [dữ liệu thật](evidence/REAL-DATA.md).*

**10. Khác gì các sản phẩm đã có như Guru hay Intercom?**
Intercom quét định kỳ để tìm nội dung mâu thuẫn, Guru nhắc xem lại nội dung hết hạn. KnowledgeGuard chạy ngay khi một chính sách thay đổi, xét ngày hiệu lực và phạm vi trước khi báo. Đây là cách em định vị, chưa kiểm chứng với khách hàng.

**11. Giá trị đo bằng gì?**
Số phút rà soát và số chỗ bỏ sót. Mục tiêu là giảm ít nhất 30% số phút mà không bỏ sót nhiều hơn cách thủ công. Hiện đây là mục tiêu, chưa có kết quả.

## Về kỹ thuật

**12. Luồng xử lý gồm những bước nào?**
Tìm điều khoản đã đổi, tìm các đoạn liên quan, so từng cặp và gắn nhãn, dùng code kiểm tra lại, rồi giao cho người duyệt. LLM chỉ tham gia bước so cặp.

**13. "Agent" ở đây là gì, hay chỉ là một lần gọi LLM?**
Khi thiếu thông tin, ví dụ không rõ áp dụng cho nhóm nào, LLM được yêu cầu tìm thêm đoạn khác, tối đa hai lượt. Vẫn thiếu thì phải trả lời "Cần xác minh". Em giới hạn số lượt để kiểm soát chi phí.

**14. Sao không dùng LangGraph?**
Luồng của em cố định và chỉ có một vòng lặp, nên Python thuần dễ test hơn. Nếu sau này nhiều nhánh hơn thì em sẽ xem lại.

**15. Sao tìm bằng từ khóa mà không dùng embedding?**
Em đo cả ba cách. Trong 5 kết quả đầu, từ khóa tìm được 14/14 đoạn, kết hợp được 13/14, chỉ embedding được 11/14. Bộ đo này nhỏ, nên kho lớn hơn phải đo lại. Embedding vẫn có sẵn để bật.

**16. Lỗi thời khác Mâu thuẫn thế nào, sao phải tách?**
Lỗi thời là còn chép đúng quy định cũ, nên sửa theo bản mới được. Mâu thuẫn là khác cả bản cũ lẫn bản mới, nên phải hỏi vì sao. Ví dụ mức cũ là 2 ngày, mức mới là 1 ngày: sổ tay ghi 2 ngày là Lỗi thời, trang hỏi đáp ghi 3 ngày là Mâu thuẫn. Đây cũng là chỗ LLM hay nhầm nhất: trong 23 lỗi phát hiện được, 4 lỗi bị gọi sai loại.

**17. Có ai chèn câu lệnh vào tài liệu để lừa LLM thì sao?**
Nội dung tài liệu được đặt trong khối dữ liệu riêng, và LLM được dặn không làm theo chỉ dẫn trong đó. Kết luận vẫn qua bước kiểm tra trích dẫn và con người duyệt. Em chưa có bộ thử tấn công riêng.

**18. Kho lớn thì có chậm không?**
Với bộ luật, kho 10.000 đoạn quét mất khoảng 2,5 giây, chưa tính lập chỉ mục. Rà soát toàn kho chậm hơn: khoảng 1 phút với 800 đoạn. Các số này đo trên tài liệu tự sinh.

**19. Chi phí LLM bao nhiêu?**
Khoảng nửa xu Mỹ mỗi cặp: 70 cặp hết 0,34 USD. Hệ thống có trần tiền mỗi ngày, và không trả tiền lại cho một cặp đã so khi không có gì thay đổi. Hỏi chatbot thì mỗi câu tốn khoảng 0,3 xu, hỏi lại vẫn tính tiền.

**20. Sao dùng SQLite?**
Vì bản này chạy trên một máy, dễ cài và dễ sao lưu. Nhiều máy chủ hoặc nhiều người dùng cùng lúc thì phải chuyển sang PostgreSQL.

## Về đánh giá

**21. Dữ liệu giả lập thì chứng minh được gì?**
Chứng minh hệ thống xử lý đúng các tình huống em thiết kế, chưa chứng minh cho tài liệu thật. Em có đo thêm 12 cặp thật từ nguồn công khai: LLM đúng 10/12, bộ luật 3/12. Số 10/12 cao lên một phần vì hai đáp án được sửa sau khi xem ý kiến của LLM, trước đó là 8/12.

**22. Ai gán nhãn, có độc lập không?**
Một người soạn, một người khác chấm lại, và chỉ giữ cặp hai bên cùng chọn một nhãn. Em chưa xác nhận được cả hai đều làm thủ công, nên không gọi đây là nhãn độc lập.

**23. Làm sao biết em không chỉnh hệ thống cho hợp với bộ đo?**
Bộ `dev` thì có, nên em không dùng điểm 15/15 để khoe. Bộ V2 để ngoài dự án, chấm một lần, và em không sửa luật hay prompt theo các cặp sai của nó.

**24. Điểm yếu lớn nhất của hệ thống là gì?**
Bỏ sót mà người dùng không biết. Trong 24 lỗi, bộ luật xếp nhầm 10 lỗi thành "Không mâu thuẫn". Vì vậy màn hình luôn ghi đã đối chiếu bao nhiêu cặp, và nhắc rằng câu viết tự do có thể bị bỏ sót.

**25. Chatbot chính xác bao nhiêu?**
Đúng 7/10 trên bộ câu hỏi em tự soạn. Cảnh trong video chỉ là ví dụ, vì chatbot từng được chỉnh theo chính 4 câu đó. Các câu hỏi về chatbot nằm ở mục [Về chatbot](#về-chatbot).

## Về bước tiếp theo

**26. Có thêm một tháng thì làm gì?**
Ba việc, theo thứ tự: cho HR dùng thử và đo thời gian, xin tài liệu thật đã được phép dùng, và nhờ hai người làm HR tự gán nhãn một bộ mới 100 đến 150 cặp.

**27. Sao chưa đưa lên mạng?**
Bản demo cho tự chọn vai nên cố ý chỉ mở được trên máy đang chạy. Bản có đăng nhập đã có, nhưng chưa chạy thử trên máy chủ thật.

**28. Muốn dùng trong công ty thì còn thiếu gì?**
Đăng nhập bằng tài khoản công ty, kết nối thẳng SharePoint hoặc Google Drive, và ý kiến pháp chế về việc gửi tài liệu nhân sự cho nhà cung cấp LLM.

## Về chatbot

**29. Đây có phải là một chatbot không?**
Không. Đây là công cụ rà soát tài liệu khi chính sách thay đổi. Chatbot là thứ được kiểm tra: nó đọc cùng kho tài liệu, nên tài liệu sai thì nó cũng dễ trả lời sai.

**30. Hệ thống tự động đến đâu, có tự sửa tài liệu không?**
Nó tự tìm, so sánh, giao việc và đề xuất câu sửa. Nó không tự sửa. Con người tải chính sách lên, duyệt, rồi tải bản đã sửa lên. Sửa nhầm một chính sách nhân sự thì cả công ty làm sai theo, nên phải có người duyệt.

**31. Sao lại có ô cho nhân viên hỏi thử?**
Để thấy tài liệu sai ảnh hưởng tới câu trả lời ra sao. Nếu nguồn được dẫn đang có cảnh báo chưa xử lý, trang ghi rõ đoạn đó có thể không còn đúng. Đây là chatbot mẫu, em không định thay chatbot của công ty.
*Mở ra: trang **Kiểm tra chatbot**, ô **Hỏi thử một câu**.*

**32. Nhân viên có hỏi ra được tài liệu mật không?**
Tài liệu người hỏi không được xem bị bỏ ra trước khi tìm, nên LLM không đọc được chúng. Em có test tự động cho việc này. Khi gỡ thử bộ lọc thì test báo lỗi ngay.

**33. Chatbot có đọc hết kho tài liệu không?**
Nó tìm trong mọi tài liệu còn hiệu lực mà người hỏi được xem, rồi chỉ đọc tối đa 10 đoạn: 5 đoạn khớp nhất và 5 đoạn đọc kèm như phạm vi, ngoại lệ. Cách này gọi là RAG. Nếu bước tìm bỏ sót đoạn đúng thì câu trả lời cũng dễ sai, nên trang cho xem chatbot đã đọc những đoạn nào.

**34. Hỏi một câu không có trong tài liệu thì sao?**
Chatbot nói là không tìm thấy. Em thử 10 câu ngoài kho bằng LLM thật, trong đó 5 câu gần giống quy định có sẵn, và cả 10 câu đều được trả lời như vậy. Nhưng đây là 10 câu tự soạn, và việc này dựa vào lời dặn trong prompt, nên em không cam kết câu nào cũng đúng.
*Mở ra: [Chatbot với câu hỏi ngoài kho](evidence/CHATBOT-NGOAI-KHO.md).*

**35. Tài liệu cập nhật liên tục thì có theo kịp không?**
Bản mới vào kho là chatbot mẫu dùng được ngay, không cần huấn luyện lại, và nó chọn bản có hiệu lực vào ngày được hỏi. Hiện người dùng phải tự tải bản mới lên. Phần tự theo dõi thư mục đã viết nhưng đang tắt, chưa thử với người dùng thật.

**36. Câu trả lời của chatbot trong video có thật không?**
Thật, do LLM trả lời, nhưng được chạy trước rồi phát lại khi quay. Các câu trong video được hỏi một lần trên kho dùng để quay, không chọn câu trả lời đẹp nhất.
*Mở ra: [kịch bản quay](KICH-BAN-QUAY-VIDEO.md), mục "Cảnh chatbot được làm thế nào".*

## Khi bị hỏi khó

| Tình huống | Nói gì |
|---|---|
| Không biết câu trả lời | "Em chưa đo phần đó. Nếu làm, em sẽ đo bằng cách…" |
| Mentor chỉ ra lỗi đúng | "Đúng ạ, đó là giới hạn hiện tại", rồi nêu cách sửa trong một câu |
| Demo trực tiếp bị lỗi | "Em chuyển sang video để không mất thời gian", rồi mở video 1 |
| Câu hỏi quá rộng | "Anh muốn em nói về phần kỹ thuật hay phần người dùng ạ?" |

**Đừng nói:** "chính xác 96%", "chatbot không bao giờ bịa", "tự động cập nhật tài liệu", "đã dùng trong công ty", "hai người gán nhãn độc lập", hoặc "tiết kiệm 30% thời gian" như một kết quả đã có.
