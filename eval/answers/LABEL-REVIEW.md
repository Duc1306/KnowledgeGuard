# Phiếu duyệt đáp án

File này chứa đáp án của cả tập giữ kín. Không đưa cho agent của sản phẩm.

AI soạn cả tài liệu lẫn đáp án. Một agent khác gán nhãn lại mà không được xem đáp án và khớp 25/25. Kết quả này không phải bằng chứng độc lập hoàn toàn. Hai lần gán nhãn đều do AI làm, và PRD đã nêu sẵn đáp án cho phần lớn cặp về làm việc từ xa. Vì vậy vẫn cần người duyệt.

Điền "đồng ý" hoặc nhãn bạn chọn vào cột Duyệt.

Ngày 24/12/2026, người phụ trách dự án giữ nguyên 5 cặp có nhãn "Cần xác minh" (P06, P10, P15, P20, P25), vì chúng kiểm tra agent có biết dừng lại khi thiếu bằng chứng hay không. Cùng ngày, người phụ trách chốt 20 cặp còn lại theo nhãn gốc, sau khi AI tra tài liệu gốc cho 9 cặp cần kiểm tra thêm (P01, P04, P07, P09, P11, P16, P19, P23, P24). Không nhãn nào bị đổi.

## Xem trước: 6 cặp dễ gây tranh cãi

| Cặp | Nguồn chuẩn | Đoạn cần so | Nhãn | Nhãn khác có thể chọn | Duyệt |
|---|---|---|---|---|---|
| P06 | HR-02, Mục 2.1: “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần.” | OB-REMOTE, Trang 2: “Mỗi tuần được làm tại nhà 2 ngày.” | Cần xác minh | Lỗi thời | đồng ý |
| P10 | LV-02, Mục 3.1: “Nhân viên chính thức được chuyển tối đa 3 ngày phép năm chưa dùng sang năm sau.” | BT-LV, Tin 2: “Phép chưa dùng được chuyển 5 ngày.” | Cần xác minh | Lỗi thời | đồng ý |
| P15 | CT-02, Mục 2: “Nhân viên chính thức đi công tác trong nước được phụ cấp ăn 400.000 đồng/ngày.” | OB-CT, Trang 2: “Đi công tác được hỗ trợ tiền ăn 300 nghìn mỗi ngày.” | Cần xác minh | Lỗi thời | đồng ý |
| P17 | TB-02, Mục 4: “Trưởng bộ phận là người phê duyệt cuối cùng đối với yêu cầu cấp màn hình rời của khối văn phòng.” | IT-05, Mục 3: “Với khối văn phòng, chỉ Phòng Công nghệ thông tin có quyền phê duyệt cuối cùng đối với yêu cầu cấp màn hình rời.” | Mâu thuẫn | Không có | đồng ý |
| P20 | TB-02, Mục 2: “Nhân viên khối văn phòng được thay laptop sau 48 tháng sử dụng.” | OB-TB, Trang 2: “Máy tính được đổi mới sau 3 năm.” | Cần xác minh | Lỗi thời | đồng ý |
| P25 | DT-02, Mục 2: “Mỗi nhân viên chính thức được hỗ trợ học phí tối đa 10 triệu đồng/năm.” | OB-DT, Trang 2: “Công ty hỗ trợ học phí 10 triệu đồng.” | Cần xác minh | Không mâu thuẫn | đồng ý |

## Các cặp còn lại

| Cặp | Nguồn chuẩn | Đoạn cần so | Nhãn | Duyệt |
|---|---|---|---|---|
| P01 | HR-02, Mục 2.1: “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần.” | HB-04, Mục 4.2: “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 2 ngày/tuần.” | Lỗi thời | đồng ý |
| P02 | HR-02, Mục 2.1: “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần.” | FAQ-HN, Câu 8: “Nhân viên chính thức khối văn phòng Hà Nội được làm tại nhà tối đa 3 ngày/tuần.” | Mâu thuẫn | đồng ý |
| P03 | HR-02, Mục 2.1: “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần.” | FAQ-DN, Câu 3: “Nhân viên chi nhánh Đà Nẵng được làm từ xa tối đa 2 ngày/tuần.” | Không mâu thuẫn | đồng ý |
| P04 | HR-02, Mục 2.1: “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần.” | HR-01, Mục 2: “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 2 ngày/tuần đến hết ngày 31/12/2026.” | Không mâu thuẫn | đồng ý |
| P05 | HR-02, Mục 2.1: “Nhân viên chính thức khối văn phòng Hà Nội được làm việc từ xa tối đa 1 ngày/tuần.” | HB-04, Mục 4.3: “Nhân viên chính thức khối văn phòng Hà Nội được chọn thứ Sáu làm ngày làm tại nhà.” | Không mâu thuẫn | đồng ý |
| P07 | LV-02, Mục 3.1: “Nhân viên chính thức được chuyển tối đa 3 ngày phép năm chưa dùng sang năm sau.” | HB-06, Mục 6.3: “Nhân viên chính thức khối văn phòng được chuyển tối đa 5 ngày phép năm chưa dùng sang năm sau theo chính sách LV-01.” | Lỗi thời | đồng ý |
| P08 | LV-02, Mục 3.1: “Nhân viên chính thức được chuyển tối đa 3 ngày phép năm chưa dùng sang năm sau.” | FAQ-LV, Câu 5: “Không mất ngay. Nhân viên chính thức khối văn phòng được mang tối đa 7 ngày phép năm còn lại sang năm sau.” | Mâu thuẫn | đồng ý |
| P09 | LV-02, Mục 3.1: “Nhân viên chính thức được chuyển tối đa 3 ngày phép năm chưa dùng sang năm sau.” | LV-02-A, Mục A.2: “Số ngày phép năm chưa dùng được chuyển sang năm sau tối đa là 5 ngày.” | Không mâu thuẫn | đồng ý |
| P11 | CT-02, Mục 2: “Nhân viên chính thức đi công tác trong nước được phụ cấp ăn 400.000 đồng/ngày.” | HB-07, Mục 7.1: “Khi đi công tác trong nước, nhân viên chính thức nhận phụ cấp ăn 300.000 đồng/ngày.” | Lỗi thời | đồng ý |
| P12 | CT-02, Mục 4: “Nhân viên nộp chứng từ công tác trong nước trong vòng 5 ngày làm việc sau khi kết thúc chuyến đi.” | FAQ-CT, Câu 2: “Với chuyến công tác trong nước, hạn nộp chứng từ là 10 ngày làm việc sau khi kết thúc chuyến đi.” | Mâu thuẫn | đồng ý |
| P13 | CT-02, Mục 2: “Nhân viên chính thức đi công tác trong nước được phụ cấp ăn 400.000 đồng/ngày.” | FAQ-CT, Câu 6: “Nhân viên chính thức đi công tác nước ngoài được phụ cấp ăn 40 USD/ngày.” | Không mâu thuẫn | đồng ý |
| P14 | CT-02, Mục 2: “Nhân viên chính thức đi công tác trong nước được phụ cấp ăn 400.000 đồng/ngày.” | KT-CT, Mục 1: “Mức phụ cấp ăn cho nhân viên chính thức đi công tác trong nước là 0,4 triệu đồng mỗi ngày.” | Không mâu thuẫn | đồng ý |
| P16 | TB-02, Mục 2: “Nhân viên khối văn phòng được thay laptop sau 48 tháng sử dụng.” | HB-09, Mục 9.1: “Laptop của nhân viên khối văn phòng được thay mới sau 3 năm sử dụng.” | Lỗi thời | đồng ý |
| P18 | TB-02, Mục 2: “Nhân viên khối văn phòng được thay laptop sau 48 tháng sử dụng.” | FAQ-TB, Câu 4: “Màn hình rời của khối văn phòng được thay sau 60 tháng sử dụng.” | Không mâu thuẫn | đồng ý |
| P19 | TB-02, Mục 2: “Nhân viên khối văn phòng được thay laptop sau 48 tháng sử dụng.” | TB-01, Mục 2: “Nhân viên khối văn phòng được thay laptop sau 36 tháng sử dụng, áp dụng đến hết ngày 14/01/2027.” | Không mâu thuẫn | đồng ý |
| P21 | DT-02, Mục 2: “Mỗi nhân viên chính thức được hỗ trợ học phí tối đa 10 triệu đồng/năm.” | FAQ-DT, Câu 3: “Nhân viên chính thức không giữ chức vụ quản lý được hỗ trợ học phí tối đa 15 triệu đồng mỗi năm.” | Mâu thuẫn | đồng ý |
| P22 | DT-02, Mục 3: “Nhân viên nhận hỗ trợ trên 5 triệu đồng cam kết làm việc thêm 12 tháng sau khóa học.” | HB-11, Mục 11.2: “Nhân viên nhận hỗ trợ học phí trên 5 triệu đồng phải làm việc thêm 24 tháng sau khóa học.” | Mâu thuẫn | đồng ý |
| P23 | DT-02, Mục 2: “Mỗi nhân viên chính thức được hỗ trợ học phí tối đa 10 triệu đồng/năm.” | DT-02-A, Mục A.2: “Mức hỗ trợ học phí tối đa là 20 triệu đồng/năm.” | Không mâu thuẫn | đồng ý |
| P24 | DT-02, Mục 2: “Mỗi nhân viên chính thức được hỗ trợ học phí tối đa 10 triệu đồng/năm.” | DT-01, Mục 2: “Mỗi nhân viên chính thức được hỗ trợ học phí tối đa 8 triệu đồng/năm, áp dụng đến hết ngày 31/03/2027.” | Không mâu thuẫn | đồng ý |

## Câu chữ nên làm rõ

- **P17.** Cặp này không có bản sửa trong `data/fixes/`. Hai chủ chính sách phải phân xử trước.
- **P05.** Handbook không nói ngày thứ Sáu có tính vào hạn mức 1 ngày/tuần hay không.
- **P23.** DT-02, Mục 2 ghi "mỗi nhân viên chính thức" nhưng không nhắc ngoại lệ cho cấp quản lý. Ngoại lệ chỉ nằm ở Mục 1.
