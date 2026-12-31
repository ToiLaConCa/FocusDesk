# UI_DATA: mỗi số trên màn lấy từ đâu

Rà ngày 24/12/2026 theo các bản mẫu trong `docs/design/`. Đường dẫn bỏ phần `/api`. Trường nào ghi ở đây đều được
`tests/backend/test_ui_data_doc.py` đọc lại và đối chiếu với phản hồi thật: đổi tên trường hoặc quên thêm thì test rớt.
Mục nào ghi "chưa vào bản chính" thì test bỏ qua; khi gộp nhánh đó, xoá ghi chú ở tiêu đề để test kiểm luôn.

Nguồn gốc của mọi số học tập: câu trả lời (`review_log` cho lịch ôn, `activity_log` cho ngày, chuỗi, EXP). Không màn nào tự đếm
riêng; phần tính trên máy (cột "Tính ở máy") là hàm thuần trong `frontend/js/logic/`, có bộ mẫu chung với server khi server cũng tính.

## Chỗ sai hoặc thiếu đã tìm thấy

| Chỗ | Trước | Nay |
|---|---|---|
| "Chính xác %" từng môn (Tiến độ) | đếm trong `study_logs`, bảng này bị dọn sau 180 ngày nên phần trăm tự đổi dù không học gì | đếm trong `activity_log`, giữ mọi câu; đường ray cũng đếm ở đó |
| Số câu "đang học" | không có | `learning_questions`, `chapters[].learning` (C21) |
| EXP khi lật flashcard | `/game` cộng EXP cho cả thẻ, trong khi flashcard không có XP | sửa ở UI3 (C12: chỉ câu trắc nghiệm có EXP) |
| "Ngày N" | Trang chủ, quiz, phiếu kết quả dùng số thứ tự bài hằng ngày (từ 0), đường ray dùng số ngày học (từ 1) | một số cho mọi màn: `study_days`, `last_study_day` (C23) |
| Vì sao lựa chọn kia sai (phiếu giải thích) | không có | sửa ở BE1 phần câu hỏi (C24) |

Còn thiếu, chưa làm:
- **Đáp án thứ 5 của boss** sau câu sai (`extra_options`) chưa có nơi nào sinh ra, app bỏ qua luật này (BOARD `boss-extra-options`, chờ Fish).

Không có số nào trên các màn đang giả.

## Trang chủ

| Số trên màn | Lấy từ | Tính ở máy |
|---|---|---|
| Hôm nay đã làm x/y câu, ôn lại +n | `GET /bootstrap` → `daily_plan.sessions`, `daily_plan.by_subject` | cộng câu trả lời còn trong máy: `logic/daily-plan.js` |
| Chuỗi ngày | `GET /game` → `streak` (chưa có thì `GET /bootstrap` → `streak`) | |
| Tên, màu môn | `GET /subjects` → `[].name`, `[].color` | màu không trùng nhau: `logic/subject-color.js` |
| Số tài liệu | `GET /subjects` → `[].doc_count` | |
| Ngày N | `GET /subjects` → `[].study_days`, `[].last_study_day` | ngày học thứ mấy hôm nay: `logic/rail.js`; môn mới: 1 |
| Đã thuộc x% và thanh | `GET /subjects` → `[].mastered_count`, `[].question_count` | làm tròn: `logic/known-percent.js` |

## Tiến độ

| Số trên màn | Lấy từ | Tính ở máy |
|---|---|---|
| Ngọn lửa và số ngày liên tiếp | `GET /game` → `streak` | |
| Còn n câu, thanh từng ô | như Trang chủ | như Trang chủ |
| Cấp, còn n XP tới cấp sau | `GET /game` → `level`, `exp_into_level`, `exp_for_next` | hiệu hai số |
| Đã thuộc x%, thuộc a/b câu, phần đậm của thanh | `GET /progress` → `subjects[].mastered_questions`, `subjects[].total_questions` | `logic/known-percent.js` |
| Đang học n câu, phần nhạt của thanh | `GET /progress` → `subjects[].learning_questions` | |
| Ngày hoàn thành | `GET /progress` → `subjects[].completed_days` | |
| Chính xác x% | `GET /progress` → `subjects[].accuracy_pct` | |
| Số note | `GET /progress` → `subjects[].note_count` | |
| Chương nào còn yếu (đậm = thuộc, nhạt = đang học) | `GET /progress` → `subjects[].chapters[].name`, `subjects[].chapters[].known`, `subjects[].chapters[].learning`, `subjects[].chapters[].total` | tối đa 8 chương yếu nhất |
| Sắp đến hạn ôn, 7 cột | `GET /progress` → `due_7d[].date`, `due_7d[].count` | |
| Hay sai, 7 ngày qua đúng x% | `GET /progress` → `often_wrong[].question`, `often_wrong[].wrong_count`, `accuracy_7d` | |
| Cả năm qua | `GET /game` → `days[].date`, `days[].count` | |

Đang ngoại tuyến: màn vẽ số của lần đồng bộ gần nhất; riêng "hôm nay" cộng cả câu chưa gửi.

## Thẻ flashcard

Mọi API trả câu hỏi đều trả cùng một dạng hàng (`_serialize_question`), bảng dưới ghi API đơn giản nhất. Bài hằng ngày lấy từ
`POST /subjects/{id}/sessions/start`, luyện tập từ `GET /practice`, ngoại tuyến từ bản sao trong máy (`GET /sync/pull`).

| Số trên màn | Lấy từ | Tính ở máy |
|---|---|---|
| Mặt trước, mặt sau, giải thích | `GET /subjects/{id}/flashcards` → `[].flashcard_front`, `[].flashcard_back`, `[].explanation` | |
| k/n đã nhớ, m cần đọc lại, còn n thẻ | | từ chính lượt học: `logic/quiz-run.js` |
| Quên / Khó / Nhớ, nghĩ n giây | | `logic/card-grade.js` |
| Ôn lại sau n ngày | phản hồi của `POST /sync/push`: kết quả từng câu có `interval_days`, `next_review_date`; ghi vào bản sao trong máy | |

## Quiz

| Số trên màn | Lấy từ | Tính ở máy |
|---|---|---|
| Câu hỏi, đáp án, giải thích | `GET /subjects/{id}/flashcards` → `[].question`, `[].options`, `[].correct_index`, `[].explanation` | |
| Nguồn | `GET /subjects/{id}/flashcards` → `[].source_file`, `[].source_excerpt` | |
| Ngày ôn lại; "n câu quay lại vào ngày mai", "n câu cần ôn lại hôm nay" (bài làm qua nửa đêm) | như "Ôn lại sau n ngày" ở trên: lịch do server tính, máy không tự đoán | đếm câu tới hạn: `logic/quiz-run.js`; chưa đồng bộ thì ghi rõ là chưa có |
| Câu k/n, đúng liên tiếp, XP của bài, điểm | | `logic/quiz-run.js`; XP mỗi câu so với `game_config.json` trong `test_exp.py` |
| Chuỗi ngày trên phiếu | `GET /game` → `streak` | |

## Đường ray

| Số trên màn | Lấy từ | Tính ở máy |
|---|---|---|
| Chặng, ngày, sao, chặng hôm nay | `GET /subjects/{id}/path` → `days[].date`, `days[].stars`, `days[].lesson_day` | xếp chặng: `logic/rail.js` |
| Chương n, boss phụ/chính, còn n ngày | `GET /boss` → `number`, `kind`, `days_left`, `reason` | |
| x câu đúng trên y lượt, vòng % | `GET /subjects/{id}/path` → `correct`, `answers` | chia hai số |
| Cấp, XP, chuỗi | `GET /game` → `level`, `exp_into_level`, `exp_for_next`, `streak` | |
| Còn n câu của bài hôm nay | `GET /subjects/{id}/path` → `sessions[].total_questions`, `sessions[].completed_questions`, `sessions[].correct_count` | |

## Boss

| Số trên màn | Lấy từ | Tính ở máy |
|---|---|---|
| Boss nào, mở chưa, vì sao | `GET /boss` → `number`, `kind`, `available`, `reason`, `days_left` | |
| Số câu, máu, tim lúc vào trận | `GET /boss` → `rules`; vào trận thì theo trận server tạo (`battle`) | |
| Kho thẻ, còn n lượt nhận thẻ | `GET /boss` → `cards.stock`, `cards.due_right`, `cards.next_in` | |
| Máu, tim, đúng liên tiếp, hiệu ứng, sao, điểm, EXP thưởng | | `logic/boss.js`, cùng bộ mẫu `tests/vectors/boss.json` với server; server tự tính lại, không tin số của máy |
