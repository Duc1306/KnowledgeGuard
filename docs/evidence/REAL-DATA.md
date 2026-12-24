# Dữ liệu thật

Bộ này có 12 cặp lấy từ 17 trích đoạn thật. Điểm trên bộ này báo cáo riêng, không cộng vào 25 cặp giả lập.

Đáp án nằm ở `eval/answers/real.jsonl`. Tài liệu nằm ở `data/real/`. Nhãn do AI đề xuất, người phụ trách duyệt ngày 24/12/2026 và đổi hai nhãn.

## Từng cặp

| Mã | Nhãn | Nội dung | Căn cứ của nhãn |
|---|---|---|---|
| R01 | `STALE` | GitLab ngừng hoàn tiền VPN cá nhân, trang Zero Trust vẫn ghi được hoàn | GitLab xóa đoạn cũ |
| R02 | `NEEDS_REVIEW` | Máy Mac mới dùng Fleet, chính sách thiết bị vẫn ghi Jamf | Người duyệt chọn |
| R03 | `STALE` | Fleet tự cài phần mềm bảo vệ trên Linux, chính sách thiết bị vẫn bắt tự cài | GitLab sửa sau 5 tháng |
| R04 | `CONFLICT` | Hạn nộp chi phí qua iiPay là ngày 3 hay ngày 8 | Người soạn suy luận |
| R05 | `COMPATIBLE` | Nghỉ tang không giới hạn, nhưng quá 25 ngày phải xin gia hạn | Người duyệt chọn |
| R06 | `COMPATIBLE` | 120 USD mỗi ngày cho bữa ăn công tác, 80 USD mỗi bữa cho hoạt động nhóm | Người soạn suy luận |
| R07 | `NEEDS_REVIEW` | Bữa ăn nhóm 80 USD hay 100 USD khi trả bằng thẻ công ty | Người soạn suy luận |
| R08 | `NEEDS_REVIEW` | Fleet là bắt buộc, công cụ Compass vẫn được mô tả là đọc Jamf | Người soạn suy luận |
| R09 | `STALE` | Phụ cấp lưu trú 300.000 đồng, bản gốc Thông tư 40/2017 ghi 200.000 đồng | Bộ Tài chính sửa thông tư của mình |
| R10 | `COMPATIBLE` | Lương tối thiểu vùng I năm 2024 và năm 2026 | Quan hệ Thay thế |
| R11 | `COMPATIBLE` | Lương tối thiểu vùng I và lương cơ sở khu vực công | Người soạn suy luận |
| R12 | `STALE` | Lương cơ sở 2.340.000 đồng, thông tư hướng dẫn vẫn ghi 1.800.000 đồng | Quan hệ Thay thế |

R01 đến R08 lấy từ handbook công khai của GitLab. R09 đến R12 lấy từ bộ dữ liệu vbpl.vn trên Hugging Face. Trường `evidence` của mỗi cặp là đường dẫn tới căn cứ.

R10 theo cùng quy ước với cặp P04. Văn bản cũ đã hết hiệu lực và ghi rõ ngày hết, nên không phải cảnh báo.

## Lần duyệt ngày 24/12/2026

Người phụ trách chọn nhãn cho cả 12 cặp trên phiếu duyệt. Mười nhãn giữ nguyên, hai nhãn thay đổi:

| Mã | Nhãn cũ | Nhãn đã duyệt | Lý do |
|---|---|---|---|
| R02 | `STALE` | `NEEDS_REVIEW` | Hai đoạn không nói Fleet đã thay Jamf hay hai phần mềm dùng song song |
| R05 | `CONFLICT` | `COMPATIBLE` | 25 ngày là mốc phải xin gia hạn, không phải số ngày tối đa |

Các nhãn này đã được người duyệt, nhưng không phải nhãn gán độc lập:

- Ở 10/12 cặp, người duyệt xem đáp án cũ và ý kiến của LLM trước khi chọn. Hai cặp còn lại là R03 và R09.
- Ở R03, người duyệt chọn `NEEDS_REVIEW` trước, rồi chốt `STALE` sau khi trao đổi với AI.
- Ở R09, người duyệt chọn `NEEDS_REVIEW` trước, rồi đổi sang `STALE` sau khi đáp án hiện ra.
- Cả hai nhãn thay đổi đều trùng với nhãn LLM đã chọn.

Trường `label_basis` của R02 và R05 đổi thành `người soạn suy luận`, vì nhãn mới không còn dựa trên lần sửa của GitLab.

## Bộ này chứng minh được gì

- Lỗi tài liệu lỗi thời có xảy ra ở tổ chức thật. Ở R03, hai trang của GitLab đã lệch nhau trên nhánh chính cho tới khi được sửa. Ở R02, hai trang cũng ghi khác nhau, nhưng chưa rõ có mâu thuẫn hay không.
- Ba nhãn (R01, R03, R09) dựa trên lần sửa của chính tổ chức ban hành.
- Trích dẫn khớp nguồn. Ngày 24/12/2026, mọi dòng nội dung và tiêu đề mục đã được đối chiếu với nguồn trên mạng.

## Bộ này không chứng minh được gì

- Không đại diện cho tài liệu nội bộ của doanh nghiệp Việt Nam. Tám cặp là tiếng Anh, bốn cặp là văn bản pháp luật.
- Không ước lượng được tỷ lệ lỗi thực tế, vì các cặp được chọn có chủ đích.
- Không đo được khả năng tìm trong kho lớn, vì kho chỉ có 17 trích đoạn.
- Model có thể đã thấy các văn bản này khi huấn luyện.

## Điểm còn có thể tranh luận

1. **R01.** GitLab xóa đoạn cũ khoảng 80 phút trước khi đăng quy định mới lên trang chi phí. Hai câu chưa từng cùng nằm trên nhánh chính. Cặp này ghép hai ảnh chụp trong cùng ngày 14/07/2026.
2. **R04.** GitLab chưa sửa trang Finance. Có thể coi là `STALE` nếu hạn ngày 8 là một mức cũ hơn. Lịch sử từ tháng 1/2024 chỉ có ngày 6 rồi ngày 3.
3. **R05.** Hai câu nằm trong cùng một trang. GitLab đã bỏ câu không giới hạn ngày 21/10/2026, nên người khác có thể gán `CONFLICT`. Yêu cầu thay đổi chỉ ghi "clarifying bereavement policy", không nói hai câu mâu thuẫn.
4. **R12.** Quan hệ Thay thế nối Nghị định 73/2024 với Nghị định 24/2023, không nối trực tiếp với Thông tư 41/2023. Bộ dữ liệu ghi Thông tư 41 còn hiệu lực. Trang caselaw.vn, theo kết quả tìm kiếm, ghi hết hiệu lực ngày 13/01/2025. Ngày đối chiếu 01/08/2024 nằm trước mốc này.
5. **R07, R08.** Người khác có thể gán `CONFLICT` cho R07 hoặc `STALE` cho R08.
6. **R02.** GitLab sửa chính sách thiết bị sau 17 ngày, nên người khác có thể gán `STALE`.
7. **R03.** LLM chọn `CONFLICT`, vì hai đoạn không nêu điều khoản cũ đã bị thay thế. Nhãn `STALE` dựa trên việc GitLab sửa đoạn cũ sau 5 tháng.

## Cách chấm

- Chấm từng cặp với đúng tài liệu của cặp đó. Kho có hai phiên bản của trang chi phí và của chính sách thiết bị, nạp chung sẽ sinh thêm cảnh báo.
- Trích dẫn trong đáp án là một phần của mục, không phải cả mục như ở bộ giả lập.
- Trang GitLab thường không ghi ngày hiệu lực. Khi đó `effective_from` là ngày commit và `effective_from_basis` ghi rõ điều này.
- `effective_to` của trang GitLab để trống vì trang không ghi ngày hết hiệu lực.

## Kiểm tra

```bash
python scripts/check_real_dataset.py
python scripts/check_real_dataset.py --self-test
python scripts/check_real_dataset.py --online
```

`--self-test` làm hỏng bản sao theo 10 cách và xác nhận script báo lỗi. `--online` tải lại nguồn và đối chiếu từng dòng. Không mở được vbpl.vn trực tiếp (lỗi 403), nên văn bản pháp luật chỉ được đối chiếu với bộ dữ liệu trên Hugging Face.

Giấy phép và ghi nguồn nằm ở `data/real/NOTICE.md`.

## Điểm của bộ luật trên bộ này

Đo ngày 24/12/2026 bằng `python scripts/eval_real.py`. Script đưa thẳng từng cặp đoạn vào bộ luật, nên không đo bước tìm kiếm.

| Kết quả | Số cặp |
|---|---|
| Đúng nhãn | 3/12 (R05, R10, R11, đều là `COMPATIBLE`) |
| Bỏ sót, bộ luật nói `COMPATIBLE` | 6 trong 8 cặp có vấn đề (R01 đến R04, R07, R08) |
| Có cảnh báo nhưng sai loại | 2 (R09, R12: `CONFLICT` thay vì `STALE`) |
| Hỏi thừa ở cặp hợp lệ | 1 (R06: `NEEDS_REVIEW` thay vì `COMPATIBLE`) |
| Báo nhầm cặp hợp lệ là `CONFLICT` hoặc `STALE` | 0 |

Bảng trên tính theo nhãn đã duyệt. Theo nhãn cũ, bộ luật đúng 2/12 và bỏ sót 7 trong 9 cặp. Mức tăng đến từ việc đổi nhãn R05, bộ luật không thay đổi.

Sáu cặp bị bỏ sót đều viết bằng tiếng Anh. Bộ luật chỉ có từ khóa tiếng Việt, nên coi chúng là hai nội dung khác nhau. R05 đúng nhãn cũng vì lý do này, không phải vì bộ luật hiểu mốc 25 ngày. Ở R09 và R12, script không đưa điều khoản bị thay thế vào, nên bộ luật không thể biết giá trị cũ.

Một phiên bản bộ luật trước đó cùng ngày đúng 3/12 theo nhãn cũ. R06 chuyển sang `NEEDS_REVIEW` sau khi thêm luật hỏi lại khi hai câu gần giống nhau nhưng khác một chi tiết. Luật không được chỉnh theo bộ 12 cặp này.

## Điểm của LLM trên bộ này

Đo hai lần ngày 24/12/2026 bằng `python scripts/eval_real.py --judge llm`, model `gpt-6.2-sol` của OpenAI, mỗi lần khoảng 0,10 USD. Giữa hai lần, prompt được thêm lời dặn giữ `NEEDS_REVIEW` khi vẫn thiếu phạm vi, dựa trên một cặp sai ở tập `dev`. Hai lần cho cùng một nhãn ở cả 12 cặp. LLM không chạy lại sau khi duyệt nhãn, cột bên phải chấm lại đúng các câu trả lời đó.

| Kết quả | Theo nhãn cũ | Theo nhãn đã duyệt |
|---|---|---|
| Đúng nhãn | 8/12 | 10/12 |
| Recall, đúng cả loại `CONFLICT` hoặc `STALE` | 3/7 (R01, R04, R09) | 3/5 (R01, R04, R09) |
| Precision, đúng cả loại | 3/5 | 3/5 |
| Có cảnh báo nhưng sai loại (`CONFLICT` thay vì `STALE`) | 2 (R03, R12) | 2 (R03, R12) |
| Hỏi lại thay vì cảnh báo | 1 (R02) | 0 |
| Bỏ sót, LLM nói `COMPATIBLE` | 1 (R05) | 0 |
| Báo nhầm cặp hợp lệ | 0 | 0 |

Mức tăng từ 8/12 lên 10/12 đến từ việc đổi nhãn R02 và R05 sau khi người duyệt đã xem ý kiến của LLM. Đây không phải bằng chứng LLM tốt lên, nên khi báo cáo hãy ghi cả hai con số.

Ở R03 và R12, LLM ghi lý do là không có bằng chứng điều khoản cũ đã bị thay thế. Script không đưa điều khoản đó vào.

Kết quả của `verify` trên 12 câu trả lời này:

- 24/24 câu làm căn cứ có trong nguyên văn, ở cả hai lần.
- Phép so nhãn không bắt được cặp nào trong các cặp lệch nhãn: 4 cặp theo nhãn cũ, 2 cặp theo nhãn đã duyệt.
- Ở lần đầu, R01 và R09 đúng nhãn `STALE` nhưng bị khóa duyệt, vì dữ liệu đưa vào không ghi tài liệu bị thay thế. Từ lần hai, trường hợp này chỉ kèm lời nhắc cho người duyệt.
