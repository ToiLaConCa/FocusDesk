# CONTRACT — API (nguồn sự thật). Đổi ở đây TRƯỚC, code sau, qua Leader.

Quy ước chung
- Base: `/api`. JSON UTF-8. Lỗi: `{"detail": "<tiếng Việt cho người>", "code": "<UPPER_SNAKE>"}`. Kể cả 422 (dữ liệu gửi lên sai, mặc định `INVALID_PAYLOAD`): thân lỗi không bao giờ lặp lại giá trị đã gửi, vì có thể là mật khẩu hay API key.
- Auth: mọi `/api/*` (trừ `/health`, `/auth/setup`, `/auth/login`) cần header `Authorization: Bearer <token>` (xem C8). Sai/thiếu/hết hạn → 401 `UNAUTHORIZED`. `user_id` luôn lấy từ token, KHÔNG nhận từ client. (Thay thế cơ chế `ACCESS_TOKEN` chung cũ.)
- Tài nguyên tĩnh: `GET /assets/...` phục vụ `frontend/assets` (không cần auth, chặn path traversal, kèm header `Cache-Control: public, max-age=86400`); `frontend/sw.js` (`focusdeck-v15`) precache toàn bộ tệp trong `frontend/assets`.
- Trường `chapter` và `source_file` của câu hỏi: mọi API trả về danh sách câu hỏi (`POST /subjects/{id}/sessions/start` — cả phiên mới và mở lại, `GET /subjects/{id}/flashcards`, `GET /practice`, `GET /sync/pull`, `GET /subjects/{id}/questions`) đều kèm `"chapter"` lấy từ `chunks.chapter` theo `chunk_id` (cùng `user_id`), thiếu/rỗng → `"Khác"`, và `"source_file": string | null` lấy từ `documents.filename` qua `chunk_id` (cùng `user_id`, thiếu/khác user → `null`).
- **Không endpoint nào trả plaintext API key.**

## Đã có (giữ nguyên hành vi): 
`GET /bootstrap`, `PUT /settings`, `GET|POST /subjects`, `DELETE /subjects/{id}`,
`GET|POST /subjects/{id}/documents`, `DELETE /documents/{id}` (xem C20), `GET /subjects/{id}/path`,
`POST /subjects/{id}/sessions/start`, `GET /subjects/{id}/flashcards`,
`POST /questions/{id}/answer`, `GET|POST|PUT|DELETE /notes`, `GET /notes/{id}/export`, `GET /progress`.

## Thay đổi / thêm mới

### C1. AI config (Backend + Frontend)
`GET /ai-config` →
```json
{"provider":"gemini","model":"gemini-2.5-flash","base_url":null,
 "has_key":true,"key_hint":"…abcd","providers":["gemini","openai","ollama","offline"]}
```
`PUT /ai-config` body `{provider, model?, base_url?, api_key?}` — `api_key` bỏ trống = giữ key cũ; `""` rõ ràng + `clear_key:true` = xoá. Trả như GET.
`POST /ai-config/test` body giống PUT (tuỳ chọn, để test trước khi lưu) → `{"ok":true,"latency_ms":820,"model":"..."}` hoặc `{"ok":false,"code":"AUTH|QUOTA|NETWORK|BAD_OUTPUT","detail":"..."}`. Test = 1 request rất nhỏ, không tính vào quota ngày.
Thứ tự ưu tiên config: DB > `.env`. Đọc lúc gọi, không cache lúc import.

### C2. Upload đa định dạng
`POST /subjects/{id}/documents` chấp nhận: `pdf, md, markdown, txt, docx, pptx`. Tối đa **20 MB/file**, **50 file/môn**.
Lỗi mới: `FILE_TOO_LARGE` (413), `UNSUPPORTED_TYPE` (400), `EMPTY_CONTENT` (400), `SCANNED_PDF` (400), `PDF_TOO_LITTLE_TEXT` (400), `PDF_PASSWORD` (400), `PARSE_FAILED` (400).
Response thêm `warnings: string[]` (vd "3 slide chỉ có ảnh, bỏ qua").
Quy tắc trích văn bản: docx = đoạn + bảng + heading style → `# `; pptx = mỗi slide `[Slide n]` + tiêu đề + text + speaker notes; không trích ảnh.
Làm sạch & chia đoạn (`logic/textclean.py` + `chunk_text`): dùng ranh giới slide/trang để tách chunk rồi xoá `[Slide N]`/`[[Slide N]]`/`[Trang N]`/số trang, dòng URL/email và header/footer lặp lại trên đa số trang (giữ nguyên đường dẫn & định danh code); bỏ qua slide chỉ có tiêu đề hoặc chỉ danh sách link; tách theo chương (`Chương`/`Chapter`/`Phần`/`# H1`, không có thì lấy tên file) → tiêu đề → slide và lưu `chunks.chapter`.

### C3. Nguồn sinh câu hỏi
Mỗi question trả thêm `gen_source`: `"gemini:<model>" | "openai:<model>" | "ollama:<model>" | "offline-fallback"`, và `bloom?: "remember" | "understand" | "apply" | "analyze" | "evaluate" | "create" | null`.
Đường AI dùng một `SYSTEM_PROMPT` cố định (xem văn bản tài liệu là dữ liệu, không phải chỉ dẫn), kiểm tra schema JSON chặt chẽ trong `logic/qvalidate.py` (`source_excerpt` bắt buộc và có trong đúng chunk bỏ qua khác biệt khoảng trắng, 4 đáp án khác nhau, `bloom` hợp lệ); item lỗi bị loại, 0 item hợp lệ thì thử lại tối đa 2 lần rồi rơi về offline (`logic/qgen.py`). Khử trùng stem đã chuẩn hóa theo batch và toàn bộ câu hỏi đã lưu của môn.
`POST /subjects/{id}/sessions/start` thêm trường `ai_error?: {code, detail}` khi AI lỗi và phải rơi về offline. UI phải hiện cảnh báo rõ.

### C4. Mood
`POST /mood` body `{"mood":"tired|normal|hyped"}` → lưu theo ngày. `sessions/start` nhận thêm `mood?` → chọn câu theo C15 (bài `8/12/16` câu), vẫn tuân quota.
`bootstrap` trả thêm `today_mood: string|null` và `daily_plan: {sessions: {[session_id]: int}, before: {[session_id]: int}, by_subject: {[subject_id]: {tired: int, normal: int, hyped: int}}}`.
- `sessions` chứa `total_questions` của từng phiên hôm nay (kể cả đã hoàn thành, hoặc phiên của ngày khác có trả lời hôm nay; phiên đã xong từ hôm trước thì ôn lại không tính). Tiến độ cộng các phiên một lần theo ID; số đã làm là `completed_questions` của chính các phiên đó (không phải `studied_today_count`).
- Khi chưa có phiên hôm nay, `by_subject` là số câu DỰ KIẾN cho từng môn theo C15, gồm câu đến hạn, từng sai, câu mới có sẵn và phần dự kiến sinh trong hạn mức. Phiên học dở từ ngày trước tính cả phiên (gồm câu đã xong), đúng tổng mà `sessions/start` trả về. Số dự kiến có thể lớn hơn phiên thật (ví dụ tài liệu quá ngắn nên sinh được ít câu hơn hạn mức); mở phiên thì thanh chuyển sang số thật của phiên. Nếu đã có phiên hôm nay thì `by_subject` rỗng.

### C5. Báo câu sai
Nút "Báo câu hỏng" trong bài học dùng `/questions/drop` và `/questions/restore` (C30) để hoàn tác được.
`POST /questions/{id}/report` body `{"reason":"wrong|unclear|offtopic"}` → `{ok:true}`; câu bị report không xuất hiện lại trong pool.

### C6. Backup
`GET /export` → file zip (DB + uploads, KHÔNG gồm API key). `POST /import` (zip) → khôi phục; chỉ chạy khi DB rỗng hoặc có `?force=true`.

### C7. Health
`GET /health` (không cần auth) → `{"ok":true,"version":"x.y.z"}`.

---
# Phần mở rộng M3–M9 (đăng nhập, dữ liệu, job, offline-first)

### C8. Đăng nhập (M3)
- `POST /auth/setup` `{username, password}` → chỉ chạy được khi chưa có user nào; tạo chủ máy là `user-0`; trả như login. Có user rồi → 409 `ALREADY_SETUP`.
- `POST /auth/login` `{username, password, device_name}` → `{token, expires_at, user:{id,username}}`. Token = 32 byte ngẫu nhiên; DB chỉ lưu sha256 của token (bảng `auth_tokens(id, user_id, token_hash, device_name, created_at, expires_at, revoked)`).
- Hạn token: 60 ngày (env `TOKEN_TTL_DAYS`), tự gia hạn mỗi lần dùng. Mục đích: mở app lúc server tắt vẫn vào được bằng phiên đã lưu.
- `POST /auth/logout` (thu hồi token hiện tại), `GET /auth/me`, `POST /auth/change-password` `{old,new}` → thu hồi mọi token khác; sai `old` → 401 `INVALID_CREDENTIALS`, phiên đang dùng vẫn giữ. `new` ngắn hơn 10 ký tự hoặc trùng `old` → 400 `INVALID_PASSWORD`, không đổi gì. `GET /auth/devices`, `DELETE /auth/devices/{id}`.
- Mật khẩu: tối thiểu 10 ký tự; băm argon2 (`argon2-cffi`). Chống dò: 5 lần sai/phút/IP+username → 429 `TOO_MANY_ATTEMPTS`; thông báo lỗi sai user/pass luôn giống nhau.
- Tạo thêm user (tương lai): `POST /admin/users` chỉ chủ máy — NGOÀI phạm vi giai đoạn này, nhưng mọi truy vấn phải sẵn sàng đa user (xem C11).

### C9. Đồng bộ (M7)
Nguyên tắc: **server → máy**: nội dung (kéo về). **máy → server**: sự kiện append-only (đẩy lên).
`GET /sync/pull?cursor=<int>&limit=500` →
```json
{"cursor": 1234, "has_more": false,
 "changes": {"subjects":[...], "documents":[...], "sessions":[...], "questions":[...], "notes":[...], "jobs":[...]},
 "deleted": [{"entity":"question","id":"..."}]}
```
Server giữ bảng `change_log(seq AUTOINCREMENT, user_id, entity, entity_id, op, ts)`; `cursor` = `seq` lớn nhất đã trả. Lần đầu `cursor=0` (kéo toàn bộ, phân trang bằng `has_more`). Mỗi phần tử trong `changes.questions` kèm `"chapter"` (`chunks.chapter` qua `chunk_id`, thiếu/rỗng → `"Khác"`) và `"source_file": string | null` (`documents.filename` qua `chunk_id`, cùng `user_id`).
`POST /sync/push` `{device_id, events:[{event_id, type, payload, client_ts}]}` với `type` ∈ `answer | note_upsert | note_delete | mood`.
→ `{accepted:[event_id], duplicate:[event_id], rejected:[{event_id, code}]}`. Cùng `event_id` gửi lại → `duplicate`, không xử lý lần hai (idempotent).
Xung đột: `answer` là sự kiện, không bị bỏ và không ghi đè nhau; tới sai thứ tự thì lịch ôn được tính lại theo thời điểm trả lời (C18); `note_upsert` dùng `client_ts` lớn hơn thắng (last-write-wins); ghi nhận sự kiện bị thua vào log, không xoá âm thầm.
Id thực thể mới tạo từ máy dùng UUID do máy sinh.
**Ghi chú:** ghi chú viết lúc chưa tới được server mang `id` tạm là thời điểm tính bằng ms (từ 10^12 trở lên, `id` của server không bao giờ tới mức đó) và `client_id` (UUID của máy). `note_upsert` và `note_delete` có `id` của server thì chỉ khớp đúng `id` ấy; `id` tạm hoặc không có thì tìm theo `client_id`, nhiều dòng thì lấy dòng mới nhất. Hai dòng của server là hai ghi chú, kể cả khi trùng `client_id` (bản cũ để lại). Trên máy, ghi chú còn thay đổi chờ gửi (hoặc đã chờ lúc hỏi danh sách) thì dòng từ server cũ hơn: không thay dòng của máy, cả khi mở danh sách lẫn khi kéo về. `POST /notes` nhận thêm `client_id` tuỳ chọn (tối đa 100 ký tự): đã có ghi chú mang mã đó thì trả lại ghi chú ấy, không tạo thêm. Máy nhận dòng của server có cùng `client_id` thì bỏ bản tạm trong cùng transaction.

#### C9.1. Ngày học và sổ hoạt động (P0)
- `payload` của event `answer` thêm `local_date` (`YYYY-MM-DD`) và `local_hour` (số nguyên 0–23): giờ địa phương của thiết bị lúc làm bài. `client_ts` giữ nguyên (UTC).
- Hai trường được kiểm theo cặp. Cặp **hợp lệ** khi: `local_date` đúng `YYYY-MM-DD`, là ngày có thật và không sau ngày hiện tại của server quá 1 ngày; `local_hour` là số nguyên (không phải bool, chuỗi hay số lẻ) trong 0–23.
- Thiếu một trong hai hoặc không hợp lệ → bỏ cả hai, lấy theo thứ tự: (1) `client_ts` (ISO 8601, không có múi giờ thì hiểu là UTC) đổi sang giờ địa phương của server, chỉ dùng khi đọc được và ngày thu được cũng qua kiểm tra ngày ở trên; (2) giờ server lúc nhận. Không từ chối event vì ba trường này.
- `POST /questions/{id}/answer` (online) không cần hai trường này: server lấy giờ địa phương của nó.
- Server ghi mỗi câu trả lời vào `activity_log(event_id, user_id, subject_id, kind, is_correct, local_date, local_hour, created_at)`: append-only, `UNIQUE(user_id, event_id)`, `kind='answer'`. Không có khóa ngoại tới môn/câu hỏi và dọn dẹp (C11) không xoá bảng này.
- Streak, heatmap và các thống kê theo ngày/giờ đọc từ `activity_log`, theo `local_date`/`local_hour`.
- `event_id` luôn là UUID: event sync dùng `event_id` của client; answer online do server sinh UUIDv4; dòng backfill dùng **UUIDv5** với namespace cố định `56c84437-652d-51df-a4e3-b4050563dd00` (không bao giờ đổi), nên cùng dữ liệu nguồn luôn ra cùng ID. `local_hour` được phép `NULL` chỉ với dữ liệu backfill không còn giờ.
- Backfill: mỗi dòng `study_logs` → 1 dòng, tên UUIDv5 `log:<id>`, `local_date=study_date`, `local_hour` và `created_at` lấy từ `created_at` (UTC; giờ đổi sang giờ server). Mỗi dòng `daily_study_stats` → `total_attempts` dòng, tên `stat:<user_id>:<subject_id>:<study_date>:<n>` (n từ 1; `is_correct=1` khi n ≤ `correct_attempts`), `local_date=study_date`, `local_hour=NULL`, `created_at` của dòng stats. `kind='answer'`.
- Backfill chạy một lần trong migration tạo `activity_log` (`schema_version`), ghi bằng `INSERT OR IGNORE` nên chạy lại trên cùng dữ liệu không nhân đôi. Không gọi lại sau đó: C11 chuyển log cũ sang `daily_study_stats` nên cùng một câu trả lời sẽ mang ID khác.

### C10. Upload bất đồng bộ + Job (M6)
`POST /uploads` multipart `{file, subject_id, upload_id (UUID máy sinh), sha256}` → **202** `{job_id, status:"received"}`. Cùng `upload_id`, hoặc cùng `sha256` trong cùng môn mà job còn đang chạy hay tài liệu còn đó → trả job/tài liệu cũ kèm `status` thật của nó (idempotent), không trừ quota lần nữa. Job đã `failed` hoặc tài liệu đã bị xóa thì **không** tính là trùng theo `sha256`: tạo job mới và đọc lại file; riêng job lỗi sau khi tài liệu đã lưu thì chạy tiếp chính job đó. Thêm lại file của tài liệu đã xóa thì câu hỏi cũ còn trong môn được gắn lại (kể cả khi đã sửa, và khi tài khoản đã đủ câu), giữ lịch ôn, không tạo trùng; câu chưa từng có thì được thêm. Khớp theo `questions.source_key` (NULL được): `<sha256 của file>:<16 ký tự đầu sha256 của câu gốc>`. Câu tạo trước 1.2.0 chỉ có `<sha256 của file>` nên khớp theo phần chưa sửa; câu của tài liệu đã xóa trước 1.2.0 là NULL, chỉ khớp khi còn nguyên. Tên hiển thị (`filename`) giữ nguyên như máy gửi, kể cả dấu tiếng Việt; tên trên ổ đĩa là ASCII.
`GET /jobs/{id}` và `GET /jobs?ids=a,b` → `{id, type, status, progress, error?:{code,detail}, result?}`.
Trạng thái: `received → parsing → generating → ready` | `failed` (kèm `error.code`). Job nằm trong bảng `jobs`; server khởi động lại thì job dở dang tự chạy tiếp (`parsing/generating` về `received` hoặc tiếp tục).
Worker: một vòng lặp nền trong tiến trình FastAPI, tối đa 1 job sinh AI cùng lúc; lỗi tạm thời (QUOTA/NETWORK) thử lại lịch 1 → 5 → 15 phút, tối đa 3 lần; `BAD_OUTPUT` thử lại ≤2 lần. Quota ngày chỉ trừ khi sinh thành công.
Upload 1 lần/1 request (≤20MB). Chunk/resume chỉ làm nếu Q7 chứng minh cần.
Endpoint cũ `POST /subjects/{id}/documents` giữ cho tương thích; bên trong dùng chung pipeline job.
`POST /subjects/{id}/prefetch` `{days_ahead: 1..7}` → sinh trước phiên Day N+1.. trong hạn mức ngày; trả `job_id`. Máy gọi sau mỗi lần sync khi còn quota.

### C11. Dữ liệu & hạn mức (M5)
- SQLite: `PRAGMA journal_mode=WAL; synchronous=NORMAL; busy_timeout=5000; foreign_keys=ON`.
- Bảng `schema_version(version, applied_at)`; migration là danh sách hàm đánh số, chạy tuần tự và **idempotent**, tự sao lưu `moodlearn.db` → `data/backups/` trước khi migrate.
- Index tối thiểu: `questions(user_id, subject_id, id)`, `questions(user_id, next_review_date)`, `study_logs(user_id, created_at)`, `chunks(user_id, subject_id)`, `documents(user_id, subject_id)`, `notes(user_id, subject_id)`, `change_log(user_id, seq)`.
- Hạn mức mặc định (đổi qua env): 30 môn, 50 file/môn, 500MB upload/user, 20 000 câu hỏi/user. Vượt → 409 `QUOTA_EXCEEDED` kèm `limit` và `used`.
- `GET /usage` → `{storage_bytes, subjects, documents, questions, limits:{...}}`.
- Dọn dẹp (chạy mỗi ngày, trong worker): xoá câu đã bị `report`; gộp `study_logs` cũ hơn 180 ngày thành thống kê theo ngày; xoá file upload mồ côi; xoá job `ready/failed` cũ hơn 30 ngày.
- Mọi truy vấn có điều kiện `user_id = ?` lấy từ token. Có test cô lập 2 user (Q8).

---
# Phần mở rộng P1 (F3 — EXP, Level, Streak)

### C12. Tiến độ game (P1 F3)
- `GET /game` (cần auth, cô lập theo `user_id`) →
```json
{
  "exp": 120,
  "level": 2,
  "exp_into_level": 20,
  "exp_for_next": 200,
  "streak": 3,
  "longest_streak": 5,
  "at_risk": false,
  "days": [{"date": "2026-12-12", "count": 4}]
}
```
- Chỉ câu trắc nghiệm có EXP: `activity_log.kind = 'answer'`. Thẻ flashcard ghi `kind = 'card'`: vẫn tính vào streak, heatmap và số câu trong ngày, không có EXP (Fish, 24/12). Thẻ đã làm trước ngày đó giữ EXP đã có.
- `exp`, `level`, `exp_into_level`, `exp_for_next`: tính từ `activity_log` (`kind = 'answer'`, mỗi `event_id` một lần nên đồng bộ lại không nhân đôi, xoá môn học không mất EXP) theo `backend/app/game_config.json` (mặc định: đúng `+10`, sai `+2`, level `n` cần thêm `100 * n` EXP).
- `streak`, `longest_streak`, `at_risk`, `days` (đúng 365 ngày `{date, count}` kết thúc hôm nay): tính từ `activity_log` theo `local_date`. `/bootstrap` và `/progress` dùng chung hàm tính `streak`.

### C13. Luyện tập lại (P1-5)
- `GET /practice?subject_id=&size=` (cần auth, cô lập theo `user_id`; `subject_id` tùy chọn; `size` mặc định `10`, tối đa `20`, kẹp trong `[1, 20]`). Không gọi AI, không trừ quota ngày.
- Thứ tự chọn câu thuần túy (`backend/app/logic/practice.py`):
  1. Loại bỏ câu chưa từng trả lời (`last_result IS NULL` và `wrong_count = 0` và `repetitions = 0` và chưa có `study_logs`), câu đã bị báo cáo (`is_reported = 1`), và không lặp ID.
  2. Ưu tiên câu có `wrong_count > 0` trước (`wrong_count` giảm dần, cùng số lần sai thì cũ nhất lên trước theo `created_at` tăng dần rồi `id` tăng dần).
  3. Sau đó đến các câu đã từng trả lời khác (`wrong_count = 0`), cũ nhất lên trước (`created_at` tăng dần, rồi `id` tăng dần).
- Trả về JSON (mỗi câu hỏi trong `questions` kèm `"chapter"` từ `chunks.chapter` qua `chunk_id`, thiếu/rỗng → `"Khác"`):
```json
{
  "questions": [ ... ],
  "total": 5,
  "wrong_priority_count": 3,
  "subject_id": null,
  "size": 10,
  "empty_reason": null
}
```
- Khi `total == 0`, `empty_reason` trả chuỗi tiếng Việt giải thích lý do (chưa có câu hỏi hoặc chưa có câu đã trả lời).
- Khi làm bài trong chế độ "Luyện tập lại", client gửi sự kiện `answer` qua pipeline chuẩn (`/sync/push` với `session_id = -1` để không làm đổi bộ đếm `daily_sessions` hay quota sinh câu).

---
# Phần mở rộng P3 (Tổ chức câu hỏi theo chương & độ khó)

### C14. Câu hỏi theo môn > chương > độ khó (P3-C)
- `GET /subjects/{id}/questions?chapter=` (cần auth, cô lập theo `user_id`; nếu môn không tồn tại hoặc thuộc user khác → 404). Không gọi AI, không trừ quota ngày.
- Loại trừ câu đã bị báo cáo (`is_reported = 1`).
- Ánh xạ độ khó thuần túy (`backend/app/logic/organize.py`, `difficulty_from_bloom`):
  - `remember`, `understand` → `"easy"`
  - `apply`, `analyze` → `"medium"`
  - `evaluate`, `create` → `"hard"`
  - `null` (hoặc không có / không nhận diện) → `"medium"`
- Chương (`chapter`): lấy từ `chunks.chapter` qua `questions.chunk_id`; nếu thiếu chunk hoặc `chunks.chapter` rỗng → `"Khác"`.
- Tham số lọc tùy chọn `?chapter=`: lọc `groups`, `total`, `counts` theo chương chỉ định; `chapters` luôn liệt kê toàn bộ các chương hiện có của môn (để UI giữ đủ danh sách lọc, `"Khác"` xếp cuối).
- Trả về JSON (mỗi câu hỏi trong `questions` kèm `"chapter"` từ `chunks.chapter` qua `chunk_id`, thiếu/rỗng → `"Khác"`):
```json
{
  "subject_id": 1,
  "chapter_filter": null,
  "total": 4,
  "counts": {"easy": 1, "medium": 2, "hard": 1},
  "chapters": [
    {"chapter": "Chương 1", "total": 3, "counts": {"easy": 1, "medium": 1, "hard": 1}},
    {"chapter": "Khác", "total": 1, "counts": {"easy": 0, "medium": 1, "hard": 0}}
  ],
  "groups": [
    {
      "chapter": "Chương 1",
      "total": 3,
      "counts": {"easy": 1, "medium": 1, "hard": 1},
      "by_difficulty": {
        "easy": [ ... ],
        "medium": [ ... ],
        "hard": [ ... ]
      }
    }
  ]
}
```

### C15. Chọn phiên học hằng ngày (P3-D)
- Hàm thuần `backend/app/logic/daily.py` (`select_daily_questions(questions, mood, today, ...)`, `select_chunks_round_robin(chunks, limit)`) nhận `today` tường minh, loại trừ câu đã báo cáo (`is_reported = 1`) và không lặp ID. Hai câu `origin = 'luat'` cùng `source_excerpt` là cùng một ý: một buổi học, buổi mở lại hay lượt ôn tự do chỉ lấy một, câu kia chờ buổi sau (câu đến hạn thì vẫn còn hạn).
- Thứ tự dựng phiên ngày mới (`POST /api/subjects/{id}/sessions/start`; mọi câu hỏi trả về ở cả phiên mới và mở lại đều kèm `"chapter"` từ `chunks.chapter` qua `chunk_id`, thiếu/rỗng → `"Khác"`):
  1. `due`: câu đã từng trả lời có `next_review_date <= today` (ưu tiên `wrong_count` giảm dần, `next_review_date` tăng dần).
  2. Cả bài dài theo mood: `tired = 8`, `normal = 12`, `hyped = 16` câu. `due` được chọn trước, tối đa bằng độ dài đó.
  3. `new`: câu chưa từng trả lời trong kho (`session_id IS NULL`), chọn rải đều theo chương (round-robin, `"Khác"` xếp cuối), lấp phần còn lại của bài (hoặc `count` nếu truyền tường minh).
  4. `wrong`: câu có `wrong_count > 0` chưa đến hạn (ưu tiên `wrong_count` giảm dần, cũ nhất trước) chỉ lấp chỗ còn trống sau khi hết câu mới, kể cả câu mới vừa sinh. **Câu mà lần trả lời gần nhất là đúng và trong hôm nay thì không lấy lại trong ngày** (Fish 26/12/2026); sai lần nữa thì lại lấy. Trong phiên chúng đứng sau `due`, trước `new`.
- `sessions/start` lấy câu chưa trả lời từ kho (`session_id IS NULL`) trước khi gọi AI; chỉ sinh phần thiếu (`shortfall`) trong hạn mức ngày/tài khoản trên các chunk chọn rải đều theo chương.
- Không còn `due`, `new`, `wrong` và không sinh thêm được ⇒ **409** `DONE_TODAY`, `detail` = "Hôm nay hết câu mới rồi, mai ôn tiếp N câu." (N = số câu của môn, hoặc của phần đã chọn, tới hạn vào ngày mai), không tạo phiên. Gửi lại với `again: true` thì mở một bài ôn từ các câu đã học. Bài đó đóng lại khi chưa trả lời câu nào thì mở lại cũng theo hai bước này, không bị ghi xong 0/0; môn đã có câu mới thì ngày đó khép lại như trước, để bài sau lấy câu mới. `daily_plan` của môn đó là 0.
- Mở lại ngày đã `completed` trả nguyên tập câu của ngày đó để ôn; các ngày cũ và lịch sử SM-2 không bị thay đổi.
- Mở lại ngày chưa hoàn thành (`select_reopen_questions`, không gọi AI / không tốn quota): trả tối đa `total_questions - completed_questions` câu theo thứ tự câu riêng của ngày chưa trả lời → `due` → `wrong` (bỏ qua câu đã trả lời từ lúc tạo phiên và câu đã báo cáo). Nếu số câu khả dụng ít hơn phần còn lại, hạ `total_questions = completed_questions + available` (đánh dấu `completed` nếu `available = 0`) và ghi `change_log`.
- Điểm của phiên (`completed_questions`, `correct_count`): mỗi câu chỉ tính **một lần** trong một phiên, theo lần trả lời đầu tiên **tính theo giờ trả lời** (không phải giờ server nhận); làm lại trong phiên hoặc ôn lại ngày đã hoàn thành không đổi số liệu phiên (SM-2, `review_log`, activity/EXP vẫn ghi như cũ). Số liệu được tính lại từ `review_log` sau mỗi câu, nên gửi theo thứ tự nào cũng ra một kết quả. Phiên đầy ở câu thứ `total_questions`; câu trả lời sau đó không tính. `completed_at` = giờ trả lời lần đầu của câu làm phiên đầy (giờ địa phương của server ở thời điểm đó; giới hạn đồng hồ sai như `answered_at` ở C18). Chỉ tính lại khi phiên bắt đầu sau khi có `review_log` (DB v10) và log giải thích được số đang lưu (số câu, số đúng và, với ngày đã xong, `completed_at`). Không giải thích được (ngày học từ trước khi có `review_log`, hoặc ngày được đóng lúc mở lại vì hết câu để hỏi, khi đó `completed_at` là lúc mở lại): ngày đã xong giữ nguyên, ngày đang dở cộng thêm mỗi câu chưa có trong log.

### C16. Khóa ngày học tuần tự (P3-E)
- Hàm thuần `backend/app/logic/daylock.py` (`check_day_access`, `check_session_id_unlocked`, `is_session_completed`, `find_blocking_day`, `resolve_target_day`): khi bỏ trống `day_number` (`None`), giải về `day_number` nhỏ nhất (`>= 0`) chưa có phiên; ngày `N` chỉ được mở/bắt đầu khi mọi ngày trước đó (`0..N-1`) đã có trạng thái `completed`. Các ngày đã `completed` vẫn mở lại để ôn bình thường.
- `POST /subjects/{id}/sessions/start` (kể cả khi truyền `day_number` tới ngày đã prefetch hay khi bỏ trống `day_number`): nếu chưa thỏa điều kiện khóa, trả **409** `{"detail": "...", "code": "DAY_LOCKED", "target_day": N, "blocking_day": k}`.
- `POST /sync/push` (`type="answer"`) và `POST /questions/{id}/answer`: câu trả lời nhắm vào ngày đang bị khóa bị từ chối với mã `DAY_LOCKED` và không được dùng để hoàn thành hoặc mở khóa ngày.
- Path UI (`frontend/js/logic/daylock.js`): các ngày sau hiển thị khóa, không thể bắt đầu, chạm vào hiện lý do ngắn; chỉ ngày chưa hoàn thành hiện tại hiển thị `"Học tiếp"`; cùng quy tắc giải gap và mở lại ngày chưa hoàn thành khi offline dựa trên cache IndexedDB (`sessions`, `questions`: câu riêng chưa trả lời rồi `due` từ cache).

---
# Phần mở rộng Learning engine

### C17. Trần token AI (M3, M3b)
**Một cửa, một khóa**
- Mọi lần gọi AI (kể cả thử lại và `POST /ai-config/test`) đi qua `backend/app/ai_guard.py`. Provider `offline` không tính.
- Một `asyncio.Lock` (theo event loop đang chạy, không dùng `threading.Lock` trong code async) giữ suốt: kiểm trần → gọi → ghi. Không có giữ chỗ.
- Sinh câu trong buổi và test-connection chờ khóa tối đa 5 giây: buổi học nhận `ai_error.code = "AI_BUSY"` kèm câu offline, test-connection trả `{"ok": false, "code": "AI_BUSY", ...}`. Job nền chờ đến lượt.
- Server đang chờ AI vẫn trả lời request khác (ví dụ `/api/health`) ngay.

**Trần**
- Theo user: `token_cap_day` mỗi ngày (giờ địa phương) và `token_cap_file` mỗi tài liệu mỗi ngày (chỉ khi mọi chunk của lần gọi cùng một tài liệu).
- Ước tính = (`số ký tự / ai_chars_per_token` + `ai_max_output_tokens` của loại việc) × `ai_reserve_safety_factor` (1.5), làm tròn lên. Trước khi gọi: `đã dùng + ước tính <= trần`, nếu không thì **không gọi**. Vượt trần tối đa đúng một lần gọi.
- `ai_max_output_tokens` là cấu hình theo loại việc: `generate_questions` = 6144, `check_questions` = 2048 (C24), `test_connection` = 2. Hai số đầu **chưa đo**, chỉnh sau khi có usage thật (task P3).

**Ghi sau khi gọi** (`ai_usage`, `estimated`: 0 = số thật, 1 = ước tính)
| Trường hợp | Ghi |
|---|---|
| Có phản hồi kèm usage (kể cả câu trả lời hỏng) | số thật |
| Chắc chắn chưa gửi: `ConnectError` (DNS/TLS/refused), `ConnectTimeout`, `PoolTimeout`, `UnsupportedProtocol` | không ghi |
| `AUTH` / `QUOTA`, hoặc test-connection Ollama (không sinh token) | không ghi |
| Đã gửi nhưng không có usage (`ReadTimeout`, `WriteTimeout`, `ReadError`, `WriteError`, `RemoteProtocolError`, lỗi truyền khác, phản hồi thiếu usage) | ước tính |

Mã lỗi công khai của mọi lỗi mạng vẫn là `NETWORK`.

**Thử lại**
- Lỗi sau khi gửi: tối đa **1** lần thử lại cho cả job (mỗi lần gửi đều có thể bị tính tiền). Buổi học không tự thử lại.
- Câu trả lời bị cắt (Gemini `finishReason = "MAX_TOKENS"`, OpenAI `finish_reason = "length"`, Ollama `done_reason = "length"`): qua validator như thường; nếu cần sinh lại thì sinh lại đúng **1** lần với **ít câu hơn** (`max(1, số câu // 3)`, ví dụ 3 → 1).
- Lần sinh lại vẫn bị cắt: job `failed`, `error_code = "TRUNCATED"`, `error_detail` tiếng Việt, không tự thử lại. Buổi học trả `ai_error.code = "TRUNCATED"` kèm câu offline (banner hiện có). Không bao giờ im lặng.
- Gemini trả lời thành nhiều đoạn (`content.parts`): nối mọi đoạn văn bản rồi mới đọc, trừ đoạn suy nghĩ (`thought`).

**Cầu dao và kiểm kết nối**
- Lỗi chưa-gửi đầu tiên mở cầu dao của host provider đó 60 giây (trong bộ nhớ). Khi mở: không gọi AI; buổi học dùng câu offline ngay; job hoãn đến lúc đóng và **không** tính là một lần thử. Test-connection là phép thử chủ động nên bỏ qua cầu dao, thành công thì đóng cầu dao của provider đó, và job đang hoãn vì cầu dao chạy lại ngay (`next_run_at = NULL`).
- Mỗi lô job (một lần chạy job upload/prefetch) kiểm kết nối **một lần** trước phần AI: mở TCP tới host, hạn 2 giây, bất đồng bộ; thất bại thì coi như lỗi chưa-gửi. Bỏ qua khi có cấu hình proxy. Không kiểm trước từng lần gọi.

**Thử lại job (endpoint: M3b)**
- `POST /api/jobs/{id}/retry`: chỉ chủ job (user khác: 404). Job `failed` → `received`, `attempts = 0`, xóa lỗi, trả 200 kèm job. Job `failed` loại `upload`/`document` mất file nguồn: 409 `SOURCE_MISSING` (job `prefetch` không có file nguồn).
- **Idempotent theo job:** đổi `failed` → `received` bằng một câu `UPDATE` có điều kiện trạng thái, worker nhận job cũng vậy, nên một job không bao giờ được xếp hay chạy hai lần cùng lúc. Bấm lại khi job đang chờ, đang chạy hoặc đã xong: trả 200 kèm chính job đó, không đổi gì, không gọi AI.
- **Token thì không khử trùng:** mỗi lần gọi provider đã thực sự gửi đều được ghi một dòng theo bảng trên, kể cả thử lại (tự động hay bấm nút) của cùng job.

**Chặn prefetch tự động sau job hỏng (M3b)**
- Áp cho **mọi** job `failed` (cắt cụt, sai định dạng/schema, provider từ chối, hết lượt thử mạng, lỗi hệ thống), cả upload lẫn prefetch.
- Job ghi `failed_chunk_ids` (các chunk đã hoặc sắp gửi đi) vào `result_json` **trước** khi gọi AI.
- Trong `prefetch_failure_cooldown_hours` (config, 24) kể từ lúc hỏng: nếu lô chunk mà prefetch chọn có bất kỳ chunk nào đang bị chặn thì **không gọi AI**, không lấy chunk khác thế vào, không tạo thêm job; `POST /subjects/{id}/prefetch` trả job hỏng đó.
- Hết chặn khi bấm thử lại (job không còn `failed`) hoặc hết cooldown.
- Test: sau một job hỏng, 5 lần đồng bộ không tốn token nào (môn có nhiều chunk hơn một lô).

**Hiện lỗi trên UI (M3c)**
- Job `upload` và `prefetch` bị `failed` hiện kèm lỗi rõ và nút "Thử lại" gọi endpoint trên, kể cả sau khi tải lại trang. Offline thì nút báo lý do.

**Thinking khi sinh câu hỏi** (mức thấp nhất; tên model khớp chính xác, model không có trong bảng thì **không gửi** tham số; tra tài liệu chính thức ngày 2026-12-13)
| Provider / model | Tham số |
|---|---|
| Gemini `gemini-3.6-flash`, `gemini-3.5-flash-lite` (mặc định), `gemini-3.1-flash-lite`, `gemini-3-flash-preview` | `generationConfig.thinkingConfig.thinkingLevel = "MINIMAL"` (vẫn có thể suy nghĩ chút ít) |
| Gemini `gemini-3.8-flash`, `gemini-3.1-pro-preview`, `gemini-3-pro-preview`, `gemini-4-carbon`, `gemini-4-argon`, `gemini-4-neon`, `gemini-4-hydrogen` | `…thinkingLevel = "LOW"` (không tắt được) |
| Gemini `gemini-2.5-flash-lite` | `generationConfig.thinkingConfig.thinkingBudget = 0` |
| OpenAI (`api.openai.com`) `gpt-5.5`, `gpt-6-sol` | `reasoning_effort = "none"` |
| OpenAI `gpt-6.1-sol`, `gpt-6.3-astra` | `reasoning_effort = "low"` |
| OpenAI `gpt-4o-mini` (mặc định, không phải model reasoning) | không gửi |
| Ollama, mọi model (gồm `qwen2.5:7b`) | `"think": false` ở cấp ngoài cùng của `/api/chat`; model không tắt được sẽ dùng mức thấp nhất |
| OpenRouter và server tương thích khác | không gửi |

- Ollama từ chối `think` (HTTP 400 có nhắc `think` trong nội dung lỗi): gọi lại ngay **không** có `think`, nhớ theo `base_url` (trong bộ nhớ) để các lần sau không gửi; lần bị từ chối không ghi token, không tính là lần thử, không mở cầu dao. Câu chữ lỗi thật **chưa kiểm chứng**.

- Với host `api.openai.com`, giới hạn đầu ra gửi bằng `max_completion_tokens` (`max_tokens` đã deprecated); host khác giữ `max_tokens`.
- Nguồn: ai.google.dev/gemini-api/docs/generate-content/thinking, aistudio.google.com/api-reference/generate-content/generate-content, developers.openai.com/api/docs/guides/reasoning, developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create, docs.ollama.com/capabilities/thinking, github.com/ollama/ollama.

**Hết trần**
- `ai_error = {"code": "TOKEN_BUDGET", "detail": "..."}` kèm câu offline-fallback; không thử lại. Job upload/prefetch **không** `failed`: lưu câu offline và hoàn tất, ghi cảnh báo. `POST /ai-config/test` trả `{"ok": false, "code": "TOKEN_BUDGET", ...}`.

### C18. Độ chắc chắn, "Không biết" và lịch SM-2 tính ở server (M-SM2)
Duyệt bởi Fish ngày 2026-12-20; spec đầy đủ ở `docs/MILESTONE_SM2_APP.md`. Server là nguồn sự thật của lịch ôn; client không tự tính SM-2.
- `POST /questions/{id}/answer` thêm `confidence?: "sure"|"guess"`, `dont_know?: bool` (mặc định false), `response_ms?: int` (0–3 600 000). `dont_know=true` ⇒ `selected_index` và `confidence` không dùng để chấm (nhưng `confidence` sai giá trị hoặc `dont_know` không phải bool vẫn bị 422). Lỗi 422 có dạng `{"detail","code"}`: `INVALID_CONFIDENCE`, `INVALID_DONT_KNOW`, `INVALID_QUALITY` (flashcard `quality` ∉ {1,3,4,5}), `INVALID_RESPONSE_MS`. Phản hồi thêm `quality` và `result` (`correct|wrong|dont_know`).
- q do server tính (bỏ qua `quality` client ở quiz): bảng ở C29. Flashcard dùng `quality` ∈ {1,3,4,5}.
- Lịch: `backend.sim.sm2.sm2_update` (I(1)=1, I(2)=6, I(n)=round(I·EF), q<3 giữ EF, sàn 1.3). Câu đã có lịch giữ nguyên; thẻ cũ lệch lịch (I(2)=4) tới khi lapse.
- `"Không biết"` tính cho streak, chỉ nhận EXP tham gia (bằng mức câu sai, `exp.wrong`), không nhận EXP đúng.
- `POST /sync/push`: payload `answer` thêm `confidence`, `dont_know`, `response_ms`; giá trị sai ⇒ `rejected` `INVALID_PAYLOAD`. Phản hồi thêm `results: {event_id: {quality, result, next_review_date, interval_days, repetitions, ease_factor}}` cho event `answer` trong `accepted` và cho `duplicate` có `review_log` (event xử lý trước v11 không có mục). Event xử lý theo thứ tự trong request; client gửi theo `seq` xếp hàng bền vững.
- **Câu trả lời tới muộn** (`answered_at` cũ hơn lần ôn mới nhất của câu, ví dụ máy thứ hai vừa có mạng lại): server phát lại các lần ôn của câu trong `review_log` theo `answered_at` (bằng nhau thì theo thứ tự nhận) qua `sm2_update` và luật trước hạn của C29, bắt đầu từ `(0, 0, 2.5)`. Đến hạn = `local_date` của lần ôn mới nhất + interval; `last_result` theo lần ôn mới nhất.
  - Chỉ phát lại khi log giải thích được lịch đang có: đi theo `prev_*` của từng dòng theo thứ tự nhận phải ra đúng lịch hiện tại, và số câu sai trong log bằng `wrong_count`. Dữ liệu đã tính theo thứ tự nhận trước quy tắc này vẫn hợp lệ. Các dòng đầu có từ trước DB v11 (không có `prev_/new_`) không phát lại được: lấy `prev_*` của dòng mới đầu tiên làm điểm bắt đầu thay cho `(0, 0, 2.5)`; câu tới muộn mà cũ hơn các dòng đó thì tính tiếp từ lịch hiện tại, và ở câu có các dòng đó `wrong_count` chỉ cần không nhỏ hơn số câu sai trong log. Thiếu dòng, dữ liệu nhập vào, giờ không đọc được hay ở tương lai ⇒ tính tiếp từ lịch hiện tại như câu tới đúng thứ tự. Giới hạn: nếu một dòng bị xoá mà các dòng còn lại vẫn khớp từng bước với một lịch sử hợp lệ khác thì không nhận ra được, và lịch tính theo các dòng còn lại (app không xoá `review_log`).
  - Không sửa dòng `review_log` cũ. Dòng của câu tới muộn ghi `prev_/new_` của chính bước đó theo thời gian. EXP, streak, heatmap vẫn đếm mỗi `event_id` một lần như cũ; số liệu phiên theo C15.
  - `results`: bình thường là lịch ngay sau event đó, kể cả với `duplicate`. Câu nào trong log có câu trả lời tới sai thứ tự (so theo UTC), hoặc có dòng không dùng được giờ, ngày hay `quality` (gồm dòng backfill), thì mọi event của câu đó (mới nhận hay `duplicate`) trả lịch **hiện tại** của câu, vì máy lưu `results` làm lịch của câu. Câu đã bị xoá thì không còn lịch hiện tại: trả lịch của bước đó.
  - `answered_at` lấy từ `client_ts`; không đọc được, hoặc ngày sau ngày hiện tại của server quá 1 ngày (như `local_date` ở C9.1) ⇒ giờ server lúc nhận.
- `GET /bootstrap` thêm `ask_confidence` trong phần cài đặt người dùng.
- DB v11: `review_log` thêm 6 cột nullable `prev_/new_` × `repetitions, interval_days, ease_factor`; ghi cùng giao dịch với câu trả lời.

### C19. Chế độ bảo trì (Maintenance)
- Biến môi trường `FOCUSDESK_MAINTENANCE=1` (mặc định tắt; đọc theo từng request).
- Khi bật: mọi route API ghi (`POST`, `PUT`, `DELETE`, bao gồm `/api/sync/push`, `/sync/push`, `/api/uploads`, `/uploads` và các route đổi trạng thái khác) trả **503** `{"detail": "...", "code": "MAINTENANCE"}` kèm header `Retry-After`, chạy trước mọi bước auth, validation hay ghi DB — đảm bảo client không bao giờ nhận `rejected` khiến hàng đợi bị xoá trong lúc nâng cấp.
- `GET /api/health` (và các request `GET`) vẫn hoạt động bình thường.

### C20. Phạm vi v1: một tài khoản, một máy, một cửa sổ (Fish quyết 2026-12-23)
Giới hạn đã biết: `docs/KNOWN_LIMITS.md`.
- **Một tài khoản.** `POST /auth/setup` khi đã có user ⇒ 409 `ALREADY_SETUP` (C8), không đổi gì trong DB. `GET /health` thêm `has_account: bool`; `true` thì màn đăng nhập không hiện lối "thiết lập chủ máy". Tài khoản đã có sẵn trong DB vẫn đăng nhập được, không bị xoá.
- **Máy chính và thiết bị thứ hai.** Một "máy" là một hồ sơ trình duyệt, nhận ra bằng `device_id` (uuid trong IndexedDB `meta`, còn nguyên khi đăng xuất). Mỗi tài khoản có tối đa một **máy chính**: trình duyệt đăng nhập đầu tiên liên hệ được với server từ bản này trở đi. **Thiết bị thứ hai** là mọi trình duyệt khác, kể cả trình duyệt khác trên cùng máy tính, cửa sổ ẩn danh, hoặc chính máy chính sau khi bị xoá dữ liệu trình duyệt.
  - `POST /auth/primary-device` `{device_id, password?}` (cần đăng nhập) → `{primary: bool}`. Chưa có máy chính ⇒ đặt máy này, `true`. Trùng ⇒ `true`. Khác và không có `password` ⇒ `false`, không đổi gì. Khác và `password` đúng ⇒ đặt máy này, `true`. Sai mật khẩu ⇒ 403 `WRONG_PASSWORD` (không phải 401, để máy không bị đăng xuất), tính vào giới hạn thử sai như đăng nhập. `device_id` không phải uuid ⇒ 422 `INVALID_DEVICE_ID`. Lưu ở `user_settings.primary_device_id` (DB v12).
  - App hỏi lúc mở, sau đăng nhập và khi có mạng lại; nhớ câu trả lời theo tài khoản. Chưa hỏi được lần nào thì coi như thiết bị thứ hai.
  - **Thiết bị thứ hai không làm bài offline:** không mở bài từ dữ liệu đã lưu; trước mỗi câu trả lời hỏi `GET /health` (chờ tối đa 2 giây), không tới được thì báo lý do, không ghi và không xếp hàng câu đó, câu hỏi vẫn mở để trả lời lại. Ghi chú, mood, tải file vẫn xếp hàng như cũ.
  - Câu trả lời đang chờ đồng bộ trên thiết bị thứ hai (làm từ trước, hoặc mất mạng đúng lúc gửi) **không bao giờ bị xoá**: app báo số câu đang chờ và gửi khi có mạng.
  - Áp cho mọi máy: gửi lỗi tạm thời (mạng, 429, 5xx, `INTERNAL_ERROR`) thì gửi lại mãi, cách nhau tối đa 60 giây, không bỏ sau N lần. Mọi yêu cầu trong một lượt đồng bộ có giới hạn chờ (60 giây; tải file thêm 1 giây cho mỗi 50 KB), nên một yêu cầu bị treo không giữ câu trả lời lại mãi. Chỉ câu server từ chối hẳn mới rời hàng chờ, và app báo "N thao tác chưa đồng bộ được".
  - **Mở khoá:** Hồ sơ → "Đặt máy này làm máy chính" → nhập mật khẩu. Máy chính cũ thành thiết bị thứ hai ở lần liên hệ kế tiếp. Không có quyền gì khác gắn với máy chính.
- **Một cửa sổ.** Mở tab thứ hai của app trong cùng trình duyệt ⇒ tab đó hiện cảnh báo, tự hết khi tab kia đóng. Không chặn thao tác.
- **Xoá tài liệu** `DELETE /documents/{id}?subject_id=`: `subject_id` bắt buộc (thiếu ⇒ 422). Tài liệu không thuộc môn đó ⇒ 404, không xoá dòng hay file nào.
- **Qua nửa đêm:** xem C34.
- **Trần interval:** lịch lưu và dùng cho ngày kế tối đa 36500 ngày, để trả lời đúng nhiều lần liên tiếp không vượt lịch. `backend/sim/sm2.py` không đổi.

### C21. Số liệu trang Tiến độ (UI2, Fish duyệt bản mẫu 2026-12-24)
`GET /progress` thêm (không đổi trường cũ; `coverage_pct` còn trong phản hồi nhưng app không hiện nữa). Câu đã báo lỗi không tính ở đâu.
- `subjects[].known_pct`: số nguyên 0–100 = `mastered_questions / total_questions`, nửa thì làm tròn lên ("Đã thuộc x%"; thuộc: xem C29).
- `subjects[].chapters`: `[{name, known, learning, total}]`, các chương có câu hỏi theo thứ tự tài liệu; câu không có chương ⇒ `Khác`, đứng cuối. Trục radar = `known / total`.
- `GET /subjects` thêm `remembering_count` (Fish 26/12/2026): số câu có `repetitions > 0`, gồm cả câu đã thuộc. Thẻ môn ở Trang chủ ghi "Đang nhớ x/y câu · thuộc z%", Góc học nói cùng số đó khi bấm vào sách. Trả lời sai thì về 0, không còn tính.
- `subjects[].learning_questions` và `chapters[].learning` (Fish 2026-12-24): số câu **đang học** = `repetitions > 0` và chưa thuộc (trả lời sai thì về 0, không còn tính). Thanh hai màu: đậm = `known / total`, nhạt nối tiếp = `learning / total`.
- `subjects[].total_attempts`, `correct_attempts`, `accuracy_pct`: đếm mọi câu trả lời của môn trong `activity_log`, không phải `study_logs` (bảng đó bị dọn sau 180 ngày).
- `due_7d`: đúng 7 mục `{date, count}` từ hôm nay: số câu **đã từng trả lời** tới hạn ôn ngày đó; câu quá hạn tính vào hôm nay.
- `often_wrong`: tối đa 3 mục `{question_id, subject_id, question, wrong_count}`, sai nhiều nhất trước, bỏ câu đã thuộc.
- `accuracy_7d`: % đúng của 7 ngày gần nhất theo `local_date` (mọi câu trả lời trong `review_log`), `null` khi chưa có câu nào.
- Heatmap cả năm dùng `GET /game` `days` (C12); cấp và XP cũng từ đó.

### C22. Trận boss (UI3, luật ở `docs/MOODLEARN_FEATURES.md` mục "Luật trận" và "Thẻ buff")
**Nguyên tắc.** Mọi con số nằm trong `game_config.json` mục `boss`. Luật là hàm thuần ở hai nơi, cùng bộ mẫu `tests/vectors/boss.json`: `backend/app/logic/boss.py` và `frontend/js/logic/boss.js`. Trạng thái trận **không lưu**, luôn tính lại từ các câu trả lời của trận (`replay`). Server không tin kết quả máy khách gửi. Trong trận không gọi AI.

**Chương và boss, theo từng môn.** Ngày học của một môn = ngày (`local_date`) có từ 5 câu trả lời của môn đó trong `activity_log` (mọi `kind`). **Ngày học thứ mấy hôm nay** = số ngày học trước hôm nay + 1. Boss số `n` là chặng của ngày học thứ `15 × n`: mở từ ngày đó (đã xong `15 × n − 1` ngày học trước hôm nay), câu trả lời trong trận làm nên ngày học ấy; `n` lẻ là boss phụ (`minor`), chẵn là boss chính (`main`). Qua boss `n` = thắng, hoặc thua cả lần đấu lại. Chưa qua thì boss kế chưa mở; ngày học vẫn cộng tiếp.

**Trận.** `replay(rules, battle, answers)` → `{hp, hearts, streak, heals, shield, wrong_before, down, right, turn, result, score, stars, bonus_exp}`:
- Đúng: `streak + 1`, sát thương 10; mỗi câu đúng liên tiếp thứ 3 là 20; `double` nhân đôi. Máu về 0 ⇒ `down`: trận vẫn hỏi nốt để chấm sao, từ đó câu sai không mất gì.
- Sai hoặc "Không biết": `streak = 0`, mất 1 tim, boss hồi 5 (tối đa 3 lần, không quá máu đầy; sai lúc boss đầy máu thì không tính là một lần hồi). Hết giờ thì app gửi như "Không biết". Có khiên ⇒ không mất tim, boss không hồi, khiên mất; câu kế vẫn khó hơn. **Câu kế** (`wrong_before`) là câu khó nhất còn lại, thêm 1 đáp án nếu câu đó có `extra_options`; boss chính cho 30 giây. Không cộng dồn, trả lời đúng là hết.
- Kết thúc: hết tim khi boss chưa gục ⇒ `lost` ngay, app cho làm nốt các câu còn lại như luyện tập (không gửi `battle`). Hết câu ⇒ `won` nếu `down`, không thì `lost`.
- `score = 4000 × right / số câu` (làm tròn xuống). Sao: thua 0; thắng 1; từ 3000: 2; từ 3400: 3; từ 3800: 4; đấu lại tối đa 3.
- `bonus_exp` khi thắng: 60 (phụ) hoặc 150 (chính) + 20 cho mỗi sao trên 2. Đấu lại: một nửa. Mỗi câu vẫn có EXP như câu trắc nghiệm (đấu lại: một nửa, `activity_log.kind = 'answer_half'`).
- Thẻ dùng ở lượt nào gửi kèm câu trả lời lượt đó: `shield` (chờ tới lần sai kế), `double` (chỉ lượt đó), `hint` (bỏ 2 đáp án sai; trả lời đúng thì **không đổi lịch ôn**, sai thì ghi như thường), `swap` (câu dự bị thay câu đang hỏi; câu bị đổi không ghi gì, không hỏi lại trong trận; gợi ý đã dùng cho câu bị đổi được trả lại, không gửi kèm).

**Đề** (`pick_questions`, chốt khi tạo trận): câu của môn, đã từng trả lời, chưa bị báo lỗi. Yếu = lần cuối sai, hoặc từng sai mà chưa thuộc; chắc = `repetitions >= 2` và không yếu; vừa = còn lại. 50 % yếu, 30 % vừa, 20 % chắc; nhóm nào thiếu thì lấy bù từ nhóm khác theo thứ tự yếu, vừa, chắc. Trong nhóm: câu trả lời trong chương này trước, rồi sai nhiều trước, rồi `id`. Đấu lại: câu sai của trận trước đứng đầu. Thiếu câu ⇒ số câu và máu giảm cùng tỷ lệ (máu làm tròn gần nhất, số tim giữ nguyên); dưới 8 câu ⇒ chưa mở (`NOT_ENOUGH_QUESTIONS`). Câu dự bị cho `swap`: 1 câu mỗi thẻ, lấy tiếp theo, có thể không có.

**Thẻ.** 25 lượt trả lời đúng một câu **đã tới hạn** (lần trước + giãn cách ≤ hôm nay) = 1 thẻ, tối đa 3 mỗi chương; kho tối đa 4; hết sau mỗi boss chính. Loại thẻ do người chơi chọn lúc vào trận (boss phụ 1 thẻ, boss chính 2). Kho = min(4, tổng thẻ kiếm được mỗi chương − thẻ đã mang vào trận), tính từ sau boss chính gần nhất. Tất cả tính lại từ `review_log` và các trận, không lưu số dư.

**DB v13.**
- `boss_battles(id, user_id, subject_id, number, attempt 1|2, kind, questions JSON [id…], spares JSON, hp, hearts, cards JSON, created_at, started_on, finished_on, result, stars, score, bonus_exp)`, `UNIQUE(user_id, subject_id, number, attempt)`. `finished_on` và bốn cột cuối chỉ ghi lúc trận kết thúc (`boss_battles.finish_battles`), trong transaction của lần đẩy có câu cuối, sau khi mọi câu của lần đẩy đó đã ghi, hoặc khi app gọi `settle`.
- `boss_answers(user_id, event_id, battle_id, turn, question_id, correct, cards JSON, swapped_id)`, `UNIQUE(battle_id, turn)`, `UNIQUE(user_id, event_id)`. Không khoá ngoại tới `questions`; xoá môn thì xoá trận của môn.

**API.**
- `GET /boss?subject_id=` → `{rules, study_days: ["YYYY-MM-DD"…], number, kind, passed: [{number, kind, stars, result}], days_left, available, reason, cards: {stock, due_right, next_in}, battle}`. `reason`: `null`, `NOT_YET` (còn `days_left` = `15 × n` − ngày học thứ mấy hôm nay), `REMATCH_LATER` (cần thêm 1 ngày học sau trận thua), `NOT_ENOUGH_QUESTIONS`. `battle`: trận đang dở (`null` nếu không có): `{id, number, kind, attempt, hp, hearts, cards, total, questions: [câu hỏi như /practice, thêm bloom_level 1–4], spares, answers: [{turn, question_id, correct, cards, swapped}]}`. `total` = số lượt của trận, đưa vào `replay` = số câu trả lời đã ghi + số câu còn hỏi. Câu bị xoá, báo lỗi hoặc đổi đi trước lượt của nó thì không hỏi nữa.
- `GET /boss/shelf` → `{won, items}` cho kệ boss trong góc học, gộp mọi môn: `won` = số trận đã thắng; `items` nhiều nhất 4, hai trận thắng gần nhất trước, rồi các boss sắp tới gần nhất (bên này thiếu thì bên kia thêm). Đã thắng: `{subject_id, subject, day, kind, stars, date}`. Sắp tới: `{subject_id, subject, day, kind, days_left}`. `day` = 15 × số thứ tự boss.
- `POST /boss/battles` `{subject_id, cards: []}` → trận như trên. Đang có trận dở ⇒ trả lại trận đó, không tạo mới; trận dở không còn câu nào để hỏi thì được chốt kết quả trước (chưa trả lời câu nào thì bỏ trận). Không mở được ⇒ 409 với `code` là `reason`. Quá số thẻ mang vào, quá kho hoặc thẻ lạ ⇒ 422 `INVALID_CARDS`.
- `POST /boss/battles/{id}/settle` → như `GET /boss`. App gọi khi mở lại một trận mà mọi câu trả lời đã ở trên server và chúng đã quyết định trận (câu cuối bị báo lỗi hoặc xoá lúc trận đang đóng, hoặc một lượt bị từ chối vì câu đã xoá): server ghi kết quả một lần, gọi lại không đổi gì; chưa quyết định thì trận vẫn dở. Trận của người khác hoặc không có ⇒ 404.
- App chỉ tính thêm câu trả lời trên máy khi nó còn nằm trong hàng đợi gửi; lúc ngoại tuyến thì theo bản trận đã lưu. Chỉ lượt có thẻ `swap` mới dùng mất một câu khác của đề, là câu `swapped`.
- Câu trả lời đi qua `POST /sync/push` như câu trắc nghiệm (`mode: "quiz"`, `session_id: -1`) thêm `battle: {id, turn, cards: [], swapped}`; `swapped` = `id` câu bị đổi đi, bắt buộc khi `cards` có `swap`. `turn` tăng dần, tối đa số câu + số câu dự bị: câu trả lời cho câu dự bị đã bị xoá thì bị từ chối, và câu nó thay được hỏi lại ở lượt sau. `review_log.mode = 'boss'`. `battle` sai (trận khác người, đã xong, sai lượt, câu không thuộc đề, thẻ không có) ⇒ câu vẫn được ghi như luyện tập, chỉ bỏ phần trận.
- `GET /game`: `exp` cộng thêm `bonus_exp` của các trận và một nửa EXP của `answer_half`. EXP đã có không giảm khi xoá môn: `bonus_exp` của trận bị xoá giữ trong `activity_log` dưới dạng `kind = 'boss_bonus'`, `amount`.

### C23. Đường ray Luyện tập (UI4)
- `GET /subjects/{id}/path` thêm: `days` = các **ngày học** của môn (cùng định nghĩa C22), cũ trước: `[{date, answers, correct, stars, lesson_day}]`; `answers`, `correct` = tổng số câu đã trả lời và số câu đúng của môn, mọi ngày. Tất cả tính từ `activity_log`, không lưu.
- `stars`: 1 sao khi xong ngày, từ 70 % đúng: 2, từ 90 %: 3 (`game_config.json` mục `rail`; Fish duyệt 24/12).
- `lesson_day`: `day_number` của bài hằng ngày có nhiều câu trả lời nhất trong ngày đó, `null` nếu hôm ấy chỉ luyện tập tự do hoặc đánh boss.
- `GET /subjects` thêm vào mỗi môn: `study_days` (số ngày học, định nghĩa C22) và `last_study_day` (ngày học gần nhất, `null` nếu chưa có). **"Ngày N" là một số duy nhất** trên Trang chủ, màn quiz, phiếu kết quả và đường ray: ngày học thứ mấy hôm nay = `study_days` nếu `last_study_day` là hôm nay, không thì `study_days + 1` (`FocusDeskRail.studyDay`, đúng cả khi ngoại tuyến sang ngày mới). Bài mở từ một chặng cũ mang số của chặng đó. `day_number` chỉ là thứ tự bài hằng ngày, không hiện thành "Ngày".
- **Chương** `n` = boss đang chờ (`GET /boss` → `number`): các ngày học thứ `15(n−1)+1 … 15n−1` là 14 chặng, ngày thứ `15n` là boss. Qua boss thì sang chương mới, kể cả khi số ngày học đã vượt. Xếp chặng là hàm thuần `frontend/js/logic/rail.js` (kiểm ở `tests/e2e/test_rail_logic.py`).

### C24. Câu hỏi AI: mức, tỉ lệ theo chương, kiểm chéo (BE1, Fish giao 2026-12-24)
Chỉ cho đường AI; câu offline (`logic/qgen.py`) giữ nguyên. Lời nhắc ở `logic/question_prompts.py`, luật thuần ở `logic/question_mix.py`, bộ kiểm ở `logic/qvalidate.py`.
- **Mức** (từ `bloom`): `remember` = nhớ, `understand` = hiểu, `apply | analyze | evaluate | create` = vận dụng.
- **Giai đoạn của chương**, tính từ `chapters` của C21: `known` khi % đã thuộc (`known_percent`) ≥ `known_chapter_pct` (60); `new` khi chưa có câu nào đang học hay đã thuộc (kể cả chưa có câu hỏi); còn lại `learning`.
- **Tỉ lệ nhớ/hiểu/vận dụng cho mỗi 5 câu** (`learning_config.json`): `question_mix_new` 2/2/1, `question_mix_learning` 1/2/2, `question_mix_known` 0/2/3. Số câu của một lần gọi chia lần lượt cho các chương có trong lô chunk (theo thứ tự chunk), cộng lại theo giai đoạn, rồi chia mức theo phần dư lớn nhất; hòa thì ưu tiên hiểu, vận dụng, nhớ.
- **Bộ kiểm** thêm vào C3: loại câu hỏi về tài liệu ("theo tài liệu", "được nhắc đến", "được mô tả", "Tài liệu trình bày những … nào"… trong câu hỏi, lựa chọn hoặc hai mặt thẻ; "được mô tả bằng/bởi …" là hỏi kiến thức nên được phép); khóa bắt buộc `why_wrong` = 4 chuỗi theo thứ tự `options`, lựa chọn sai nào cũng phải có lý do. Lưu gộp vào `explanation`: đoạn vì sao đúng, dòng trống, `Vì sao các lựa chọn khác sai:`, mỗi lựa chọn sai một dòng `- <lựa chọn>: <lý do>`. Không mức nào vượt số đã định cho giai đoạn đó: câu dư bị bỏ.
- **Kiểm chéo**: sau bộ kiểm, mọi câu vận dụng còn lại được giải lại trong **một** lần gọi riêng (`task_type = "check_questions"`), chỉ gửi câu hỏi và 4 lựa chọn, không gửi đáp án, giải thích, thẻ hay trích nguồn. Phản hồi phải chỉ gồm mảng đáp án (có thể nằm trong khối ```json hoặc bọc một khoá như `answers`); có chữ khác quanh nó, hay một phần tử không đúng dạng `{id, steps?, answer}` với `answer` từ -1 đến 3, là hỏng cả lượt. Đáp án khác, `-1`, thiếu hoặc hỏng ⇒ bỏ câu đó. Lần gọi lỗi, hết trần token hay cầu dao đang mở ⇒ bỏ mọi câu vận dụng của lô (câu chưa kiểm không bao giờ được lưu), giữ các câu còn lại; không thử lại. Lô chỉ có câu vận dụng mà lần kiểm lỗi kiểu gì (kể cả chưa gửi được) thì job tính là một lần thử sau khi gửi (C17), vì lượt sinh câu đã tốn token. Không có câu vận dụng thì không gọi.
- **Token**: lần kiểm chéo đi qua `ai_guard` như mọi lần gọi (C17: khóa, trần, cầu dao, ghi `ai_usage`). Các chunk của lần gọi này là chunk của **các câu vận dụng**, nên trần của một tài liệu tính theo tài liệu của chúng, không theo cả lô. `ai_usage.task_type` (migration v14; trống ở dòng cũ = `generate_questions`). `GET /usage` thêm `ai_tokens_today: {generate_questions, check_questions, test_connection, total}` theo giờ địa phương: `check_questions` chính là phần tốn thêm. `ai_max_output_tokens`: `generate_questions` 6144 (câu dài hơn vì có `why_wrong`), `check_questions` 2048. Hạn chờ một lần gọi sinh câu: 90 giây (Ollama 180); kiểm chéo: 45 (Ollama 60).
- **Tốn thêm bao nhiêu** (ước tính cho 5 câu, 3 ký tự = 1 token, chưa đo trên AI thật): sinh câu khoảng 3.700 token với 3 đoạn tài liệu, 5.800 với 8 đoạn; kiểm chéo thêm khoảng 290 / 400 / 510 token cho 1 / 2 / 3 câu vận dụng, tức **+5 đến 14 %** và một lần gọi mỗi lô. Số thật xem `GET /usage`.

### C25. Công tắc AI (`AI_ENABLED`)
- Biến môi trường `AI_ENABLED` (`"1"` hoặc `"true"` = bật; mặc định **tắt**), đọc một lần lúc khởi động (`config.AI_ENABLED`).
- Chỉ khi bật thì server mới gắn `api_ai.py` gồm các route: `GET|PUT /api/ai-config`, `POST /api/ai-config/test`, `POST /api/subjects/{id}/prefetch`, `POST /subjects/{id}/prefetch`.
- Khi tắt: mọi phương thức trên các route trên trả **404**. Server không import thư viện/module AI, bỏ qua kiểm tra TCP/cầu dao, sinh câu hỏi trực tiếp bằng `logic/qgen.py`, xử lý job `prefetch` còn tồn thành `ready` với 0 câu hỏi, và không sinh thông báo chứa `"AI"`, `"API key"`, `"Gemini"`.

### C26. Nguồn gốc và dạng của câu hỏi (DB v15)
- `questions.origin`: `luat` = bộ luật mới sinh từ tài liệu, `tay` = người học tự gõ, `ai_cu` = AI của bản cũ sinh, `luat_cu` = bộ sinh offline cũ.
- `questions.dang`: `trac_nghiem` (4 lựa chọn), `tu_go` (gõ đáp án), `lat_the` (lật thẻ), `liet_ke` (kể đủ các ý).
- Migration v15 chỉ thêm hai cột (`NOT NULL`, mặc định `luat_cu` và `trac_nghiem`) và đặt `origin = 'ai_cu'` khi `gen_source` bắt đầu bằng `gemini:`, `openai:` hoặc `ollama:`. `gen_source` lạ giữ `luat_cu`. Không xoá, không đổi giá trị nào khác; bản sao lưu tự động trước migration là DB v14.
- Câu mới: `origin` do `database.question_origin(gen_source)` quyết định, trừ câu của bộ luật mới (C27) luôn là `luat`.
- Mọi API đang trả `gen_source` trả thêm `origin` và `dang` (`/practice`, `/subjects/{id}/questions`, phiên học, thẻ ghi nhớ, boss, `/sync/pull`). Câu đã lưu trên máy từ trước có thể chưa có hai trường này cho tới lần kéo kế tiếp: giao diện phải coi thiếu `dang` là `trac_nghiem`.

### C27. Thả file thì có câu hỏi, không cần AI
Khi `AI_ENABLED` tắt, job `upload` sinh câu bằng `backend/qgen` qua `backend/app/logic/rule_questions.py` (file duy nhất gọi bộ sinh). Bật AI thì giữ đường cũ.
- Đọc file và sinh câu chạy ngoài vòng lặp chính (`asyncio.to_thread`); giới hạn dung lượng và kiểm zip bomb chạy trước khi mở file. `jobs.progress` tăng từ 0,5 tới 0,95 theo số phần (C28) đã xong. Server dừng giữa chừng thì lần bật sau job làm tiếp các phần còn lại.
- File không đọc được: job `failed`, `error.detail` là nguyên câu tiếng Việt của bộ sinh. Đọc được: `ready`, kể cả khi 0 câu, và `result.message` là lời nhắn của bộ sinh; giao diện hiện nguyên văn.
- Lưu **mọi** câu bộ sinh trả về, câu tốt trước, trong cùng một giao dịch với trạng thái của phần chứa nó: không bao giờ có nửa phần, và một phần không được lưu hai lần. `origin = 'luat'`, `gen_source = 'offline-fallback'`, `bloom = 'remember'`, `source_excerpt` = câu gốc, `chunk_id` = chunk cùng tài liệu chứa câu gốc (không có thì chunk giống nhất), `explanation` rỗng, thẻ = câu hỏi và đáp án.
- `dang`: đủ 4 lựa chọn là `trac_nghiem`; thiếu đáp án nhiễu là `tu_go`; thẻ nhớ là `lat_the`; liệt kê là `liet_ke`. Ba dạng sau có `options` = `[đáp án]`, `correct_index = 0`.
- Giới hạn 5 câu mỗi file và 25 câu mỗi ngày không áp cho câu `luat`. Giới hạn tổng của tài khoản vẫn áp: vượt thì lưu câu tốt nhất trước và báo số câu không lưu được trong `result.warnings`; phần chưa lưu được câu nào vẫn là `chua_tao`.
- **Câu đem ra hỏi**: bài học, ôn tập, thẻ, bản sao ngoại tuyến (`/sync/pull`) và mọi số đếm dùng chung một điều kiện `logic/question_kinds.ASKED_KINDS` (cả bốn dạng). Boss chỉ hỏi `trac_nghiem` (`CHOICE_KINDS`).
- Bài học lấy câu `luat` chưa học trước, rồi tới câu cũ. Môn đã có câu `luat` hoặc câu tự gõ (`tay`) thì không gọi bộ sinh cũ (`logic/qgen.py`) nữa, và tài liệu đã chia phần (C28) không bao giờ đưa cho bộ sinh cũ. Môn chưa có câu nào mà tài liệu đang đọc dở hoặc không ra câu ⇒ `POST /subjects/{id}/sessions/start` trả 400 `NO_QUESTIONS`, `detail` nói rõ lý do. Hộp "Thêm môn học" gửi file qua `/api/uploads` như chỗ thả file.

### C28. Phần của tài liệu (DB v16)
Chia tài liệu dài để học từng phần. File gốc không bị cắt hay sửa: một phần chỉ là vị trí đầu và cuối trong chữ đọc được từ file.
- Bảng `phan`: `id, user_id, document_id, thu_tu, tieu_de, trang_dau, trang_cuoi, vi_tri_dau, vi_tri_cuoi, so_tu, trang_thai ('chua_tao' | 'da_tao' | 'khong_co_cau'), loi_nhan`. Thêm `questions.phan_id`. Xoá tài liệu thì xoá phần; câu hỏi ở lại, `phan_id` về trống. Migration chỉ thêm; tài liệu và câu hỏi cũ có `phan_id` trống và chạy như trước.
- Cách chia (`logic/doc_parts.py`, hàm thuần): mỗi chương hay tiêu đề mở một phần; phần dưới 400 từ nhập với phần kề trong cùng chương; phần quá khoảng 2.500 từ (trên 2.900) chia đều ở ranh giới trang, đoạn, rồi mới tới dòng. PDF dùng mục lục có sẵn trong file, không có thì chia theo trang. Ghép các phần lại được đúng từng từ của tài liệu.
- Các phần ngắn kề nhau được bộ sinh đọc chung một lượt (tới 2.500 từ) để thuật ngữ và đáp án nhiễu không nghèo đi; mỗi câu gắn với phần chứa câu gốc của nó.
- Thả file: chia và tạo câu cho mọi phần. PDF không có chữ thì lỗi ngay, trước khi lưu phần nào. Trong lúc tạo, `result` của job có `parts_done`, `parts_total`. Danh sách tài liệu của môn trả thêm `question_count`.
- `GET /api/documents/{id}/parts` → `{document_id, subject_id, filename, job_id, parts: [{id, thu_tu, tieu_de, trang_dau, trang_cuoi, so_tu, trang_thai, loi_nhan, questions, unseen, due}]}` (`trang_*` trống nếu không phải PDF; ba số đếm theo C27; `job_id` là job `phan` chưa xong của tài liệu).
- `POST /api/documents/{id}/parts`: chia một tài liệu cũ chưa có phần, trả như trên. Đã có phần thì giữ nguyên. Mất file gốc ⇒ 409 `SOURCE_MISSING`.
- `POST /api/documents/{id}/generate` `{"phan_ids": [...]}` (1–500) ⇒ 202 `{job_id, status}`, job `type = 'phan'`. Danh sách rỗng hoặc có phần của tài liệu khác ⇒ 422. Phần đã làm rồi thì bỏ qua. Bấm lại cùng lựa chọn khi job chưa xong thì nhận lại job đó. File không còn giống lúc chia ⇒ job `failed`, `PARTS_CHANGED`.
- `POST /subjects/{id}/sessions/start` nhận thêm `phan_ids?: [int]`, `GET /practice` nhận thêm `phan_ids=1,2`: chỉ lấy câu của các phần đó. Phần chưa có câu ⇒ 400 `NO_QUESTIONS`. Không gửi thì như cũ. `sync/pull` trả thêm `phan_id` của câu.

### C29. Chấm điểm theo đề cương mục 4.4
Một mô-đun thuần giữ mọi con số: `backend/app/logic/grading.py`. Công thức SM-2 (`backend/sim/sm2.py`) không đổi.

| Cách trả lời | q |
|---|---|
| Chọn đáp án: đúng + `sure` | 5 |
| Chọn đáp án: đúng, không hỏi độ chắc chắn (`ask_confidence = 0` hoặc thiếu `confidence`) | 4 |
| Chọn đáp án: đúng + `guess`, hoặc đúng mà nhanh hơn thời gian đọc tối thiểu | 3 |
| Tự gõ: đúng / đúng nhưng thiếu dấu hoặc sai chính tả nhẹ / đúng sau khi xem gợi ý | 5 / 4 / 3 |
| Thẻ và liệt kê, tự chấm: quên / khó / được / dễ | 1 / 3 / 4 / 5 |
| Sai | 1 |
| Không biết | 0 |

- **Thời gian đọc tối thiểu** = `max(800 ms, 100 ms × số từ của câu hỏi và các lựa chọn)`. Thiếu `response_ms` thì không áp dụng. Chỉ dùng cho câu chọn đáp án.
- **Tự gõ**: event `answer` và `POST /questions/{id}/answer` nhận thêm `answer_text?` (tối đa 300 ký tự) và `used_hint?: bool`. Có `answer_text` thì server chấm theo chữ, bỏ qua `selected_index` và `confidence`. So sau khi chuẩn hoá NFC, chữ hoa/thường, khoảng trắng và dấu câu ở hai đầu. Sai chính tả nhẹ = chỉ khác dấu tiếng Việt, hoặc lệch 1 ký tự khi đáp án dài 5–9 chữ, 2 ký tự khi từ 10; số phải đúng hẳn. Gõ trúng đáp án của câu khác cùng môn là sai, dù gần giống. Chữ người học gõ không được lưu trên máy chủ. Giao diện chấm bằng cùng luật (`js/logic/typed-grade.js`) để báo ngay cả khi mất mạng; lịch ôn vẫn chỉ do máy chủ tính.
- **Trong bài học kiểu trả lời câu hỏi**: `trac_nghiem` chọn đáp án; `tu_go` gõ, có gợi ý (chữ đầu và độ dài) và Không biết; `lat_the`, `liet_ke` bấm Xem đáp án rồi tự chấm Quên / Khó / Nhớ / Dễ, gửi như thẻ (`mode = 'flashcard'`, `quality` 1/3/4/5) nên không có EXP (C12).
- **Đúng trước hạn** (`local_date` < `next_review_date`, q ≥ 3): lịch giữ nguyên (`repetitions`, `interval_days`, `ease_factor`, `next_review_date`), vẫn ghi `review_log` với `prev_*` = `new_*`, vẫn tính EXP, streak và phiên. Sai trước hạn thì về đầu như thường. Lần trả lời đầu tiên của một câu luôn tính. Phát lại log (C18) dùng cùng luật; dòng ghi trước khi có luật này được phát lại đúng như lúc nó được tính.
- **Đã thuộc** = `repetitions >= 3`, lần ôn có tính gần nhất cách lần có tính trước đó từ 6 ngày, và q của lần gần nhất ≥ 4. Trang tiến độ, danh sách môn và `sync/pull` dùng chung một mảnh SQL (`answer_log.REMEMBERED_IDS`). Sai một lần là hết thuộc ngay. Câu không có đủ dòng trong `review_log` (dữ liệu trước DB v10) thì chưa được tính là thuộc.

### C30. Xem lại, thêm, sửa, bỏ câu hỏi
- `GET /api/subjects/{id}/review?document_id=&phan_ids=1,2&cursor=&limit=` → `{questions: [{id, subject_id, phan_id, dang, origin, question, options, correct_index, explanation, source_excerpt, state}], total, next_cursor}`. Mọi dạng câu, theo thứ tự tạo, tối đa 50 câu một trang; `cursor` là `next_cursor` của trang trước. `state`: `moi` | `da_hoc` | `bo`. Câu `liet_ke` trả từng ý trong `options`. Câu bị báo sai không nằm trong danh sách.
- `POST /api/subjects/{id}/questions` `{client_id (UUID), dang, question, options, correct_index?, explanation?, source_excerpt?, phan_id?}` ⇒ 201, câu có `origin = 'tay'`. Gửi lại cùng `client_id` thì nhận lại câu đã tạo. Môn chưa có tài liệu nào vẫn học được câu tự gõ.
- `PATCH /api/questions/{id}` đổi `question, options, correct_index, explanation, source_excerpt`; không gửi thì giữ. Lịch ôn, nhật ký ôn, `origin` và `dang` giữ nguyên.
- `POST /api/questions/drop` và `/restore` `{"ids": [...]}` (1–200, có một câu lạ thì không đổi câu nào) ⇒ `{ok, changed}`. Bỏ là `is_reported = 1, report_reason = 'bo'`: câu rời khỏi bài học, luyện tập, boss, mọi số đếm và bản offline, nhưng dọn dẹp định kỳ không xoá nó. `restore` không lấy lại câu bị báo sai.
- Luật chữ (`logic/question_edit.py`): câu hỏi 500 ký tự, lựa chọn, đáp án và ý 200, giải thích và đoạn nguồn 1000. `trac_nghiem` đúng 4 lựa chọn khác nhau, `tu_go` và `lat_the` một đáp án, `liet_ke` 2–10 ý không có dấu chấm phẩy. Sai ⇒ 422 `INVALID_QUESTION`. Chữ được lưu nguyên, giao diện phải hiện bằng `textContent`.
- Câu của người khác ⇒ 404. Mỗi thay đổi ghi `change_log`.

### C31. App cài trên máy tính: một người, không đăng nhập (`FOCUSDESK_DESKTOP=1`)
- **Từ 26/12/2026: tên + PIN, không mật khẩu, xem C35.** Chỗ nào ở mục này trái với C35 thì theo C35.
- Chỉ trình khởi động của app đặt biến này; nó giữ người ngoài ở ngoài (cổng ngẫu nhiên trên `127.0.0.1`, cookie ngẫu nhiên mỗi lần mở). Không đặt thì mọi thứ như cũ và `/api/desktop*` trả 404.
- `GET /api/health` thêm `desktop: true`. `GET /api/desktop` → `{desktop: true, user: null | {id, name}}`. `POST /api/desktop/name` `{name}` (1–40 ký tự sau khi cắt, không có ký tự điều khiển, sai ⇒ 422) tạo người dùng duy nhất hoặc đổi tên họ. `GET /api/desktop/about` → `{name, version, version_name, data_dir, source_url, privacy, licences: [{name, text}]}` cho hộp Giới thiệu & Pháp lý: `version` là số kỹ thuật (1.2.0), `version_name` là tên cho người dùng (Beta 1.2), `privacy` là toàn văn `PRIVACY.md`, `licences` xếp `LICENSE`, ngay sau đó là `NOTICE`, rồi các tệp trong `GIAY_PHEP/` (`NGUON` đứng trước).
- Mọi API khác không cần token. Chưa có tên ⇒ 401 `NAME_NEEDED`. Trong chế độ này `/api/auth/*` không còn, trừ `/api/auth/me`.
- Người dùng này không có mật khẩu nào đúng: mở cùng dữ liệu bằng bản có đăng nhập thì không ai vào được.
- **Từ chối khởi động** (thông báo tiếng Việt, mã thoát khác 0) khi thiếu `DATA_DIR`, có `.data-dir` hoặc `FOCUSDESK_REQUIRE_VAULT`, hay thư mục đã có `moodlearn.db` mà không có dấu `.focusdesk-desktop`, hoặc có tài khoản mang mật khẩu. Không đọc `.env`.
- Trang chủ (`GET /`) mang sẵn dấu `data-desktop` và người dùng trong `#desktopUser`, để trang biết ngay trước khi vẽ. Trình duyệt không giữ gì qua lần mở sau (cổng đổi, nên với trình duyệt là một trang khác): mọi thứ cần nhớ nằm ở máy chủ, câu trả lời chỉ được báo là xong khi máy chủ đã nhận.

### C32. Màn Thống kê (đề cương mục 4: chỉ số và biểu đồ)
`GET /api/stats`. Câu đã báo hỏng không tính, trừ ở `rule_questions`.
- `days`: đúng 30 mục `{date, answered, right}` tới hôm nay, đếm từ `activity_log` như C21 (không tính `boss_bonus`).
- `subjects`: `[{id, name, answered, right, known, total}]`. `answered`, `right` tính từ trước tới nay; `known` theo C29.
- `reviews_to_known`: trung bình số lần trả lời một câu, từ lần đầu tới lúc câu đó **lần đầu** đạt "đã thuộc" (C29). Chỉ tính câu đang thuộc; `null` khi chưa có câu nào.
- `due`: đúng 14 mục `{date, count}`, cùng luật với `due_7d` (C21). `often_wrong`: như C21, tối đa 10 mục.
- `rule_questions`: `{total, reported}`, chỉ câu `origin = 'luat'`: bao nhiêu câu bộ sinh đã tạo, bao nhiêu câu người học đã bỏ hoặc báo hỏng.

### C33. So sánh ba thuật toán xếp lịch
`GET /api/compare` → `{items: 100, days: 60, seeds: 10, cases: [{id, s0, growth, added_later, algorithms: [{id, before, before_sd, retention, retention_sd, reviews, per_review, daily}]}]}`.
- Chạy `backend/sim` với người học giả lập, không dùng dữ liệu của người học thật. `cases[].id`: `fast-forget`, `medium`, `slow-forget`, và hai nhóm thêm sau khi đã xem kết quả đầu (`added_later: true`): `slower-forget`, `slowest-forget` (tham số ở `docs/sim.md`). `algorithms[].id`: `sm2`, `leitner`, `fixed` (1, 3, 7, 14, 30, 60 ngày), luôn theo thứ tự này.
- Mỗi số là trung bình của hạt giống 1–10; mọi thuật toán dùng cùng bộ câu, tham số và hạt giống. `before` là tỷ lệ nhớ đo mỗi ngày trước khi ôn, `retention` đo sau khi ôn (câu vừa ôn tính là nhớ, kể cả vừa trả lời sai); cả hai 0–1. `per_review` = `retention / reviews × 100`. `daily` có 60 số, đo trước khi ôn.
- Kết quả không đổi nên máy chủ chỉ tính một lần (dưới 1 giây).

### C34. Ngày mới (Fish quyết 26/12/2026)
- **Một chỗ hỏi ngày.** Máy chủ: `backend/app/clock.py`. Giao diện: `frontend/js/logic/today.js` (`localToday()`). Đều theo giờ của máy. Không chỗ nào khác tự tính "hôm nay"; `tests/backend/test_new_day.py` canh việc này.
- **Đổi cùng lúc.** App đang mở mà sang ngày mới thì câu đến hạn, số câu trong ngày, chuỗi ngày, lịch tuần và bảng Thống kê đổi trong một lần vẽ: trong vòng 30 giây, hoặc ngay khi có người quay lại cửa sổ (máy vừa mở nắp). Không tới được máy chủ thì sau 5 giây số câu trong ngày vẫn về 0.
- **Câu trả lời thuộc ngày nó được trả lời** (`local_date` của C9.1), kể cả khi bài mở từ hôm trước. Mỗi `event_id` chỉ tính một lần. Ô số câu trong ngày x/y chỉ đếm câu được trả lời lần đầu hôm nay; `daily_plan.before` là số câu của bài đã trả lời từ hôm trước, bị trừ khỏi cả x và y, và `by_subject` chỉ tính câu còn lại. Mood gửi lên không kèm `date` thì lấy ngày theo giờ máy của `client_ts`, không phải ngày UTC.
- `POST /api/greeting` → `{show: bool, date}`. `show` là `true` đúng một lần mỗi ngày cho mỗi người dùng (`user_settings.greeted_on`), kể cả tắt mở lại nhiều lần. `GET /bootstrap` bỏ `should_show_mood_popup`.
- App chỉ hỏi khi có người quay lại: mở app, đăng nhập, cửa sổ được chọn lại, hoặc chuột hay phím sau ít nhất 5 phút yên. Không hỏi vì đồng hồ, cũng không chen vào lúc đang dùng app qua nửa đêm. Đang làm bài, đánh boss, mở bảng, gõ dở hay tải file lên thì chờ xong rồi mới hiện. Đã chọn tâm trạng hôm nay hoặc chưa có môn nào thì không hiện gì. Phím Esc hoặc bấm ra ngoài là bỏ qua. Hiện giờ phần hiện ra là bảng tâm trạng; cảnh chào sẽ thay vào chỗ đó.

### C35. App cài trên máy tính: tên + PIN, thư mục tài khoản, sao lưu (Fish quyết 26/12/2026)
PIN khoá app, **chưa mã hoá file dữ liệu**: ai đọc được file thì đọc được dữ liệu. Chỉ có khi `FOCUSDESK_DESKTOP=1`.

**Thư mục.** `DATA_DIR` là thư mục gốc của app. Mỗi tài khoản một thư mục `accounts/<id>/` (bản đầu chỉ `user-0`): `data/` (database, `uploads/`), `backups/`, `tmp/`, `pin.json`. Linux: thư mục 700, file 600.
- Dữ liệu kiểu cũ (`moodlearn.db` ở gốc) được chuyển lúc mở app, trước khi database được mở: chép sang chỗ tạm, kiểm tra, sửa đường dẫn tài liệu, rồi đổi tên một lần. Bản cũ còn nguyên cho tới lúc đó, sau đó được cất ở `truoc-khi-chuyen/`, app không tự xoá. Bị tắt ở bước nào thì lần mở sau làm tiếp hoặc làm lại.
- Thiếu chỗ đĩa hoặc bản chép hỏng ⇒ không mở app, dữ liệu cũ không đổi.

**Khoá ở máy chủ.** Có PIN thì mỗi lần mở app là khoá; trạng thái đã mở chỉ nằm trong bộ nhớ của tiến trình. Đang khoá thì **mọi đường dẫn đều bị từ chối `423 LOCKED`**, trừ trang và file giao diện, `GET /api/health`, `GET /api/desktop`, `POST /api/desktop/unlock`, `POST /api/desktop/recover`. API thêm sau này tự bị khoá.
- `GET /api/desktop` → `{desktop, user, pin: "new"|"off"|"on"|"damaged", digits: 4|5|null, locked, wait, restart, reset_command}`. `new`: chưa chọn có dùng PIN hay không. `wait`: số giây còn phải chờ trước lần nhập PIN sau. `reset_command`: lệnh đặt lại PIN với đường dẫn thật của bản đang chạy. Trang chủ mang sẵn cùng thông tin trong `#desktopUser` (`{id, name}` hoặc `null`) và `#desktopLock`; `#desktopLock` có thêm `sound` (bốn trường của C36, hoặc `null`), vì phim mở đầu chạy trước khi được hỏi cài đặt.
- `POST /api/desktop/pin` `{pin, old?}`: đặt PIN 4 hoặc 5 chữ số; đang có PIN thì `old` là bắt buộc. → `{recovery}`: mã khôi phục, chỉ trả **một lần** lúc bật PIN; đổi PIN thì `null` (mã cũ vẫn dùng được).
- `POST /api/desktop/pin/skip` (chỉ khi `new`), `POST /api/desktop/pin/off` `{pin}`.
- `POST /api/desktop/lock`: khoá lại app đang mở; trang phải tải lại để nội dung cũ không còn trong cửa sổ. `POST /api/desktop/unlock` `{pin}`. Không ghi được bộ đếm xuống đĩa ⇒ `507 NO_SPACE`, chưa so mã. `POST /api/desktop/recover` `{code, pin?}`: thiếu `pin` thì chỉ cho biết mã đúng (`{recovery: null}`), chưa đổi gì; có `pin` thì mở khoá, đặt PIN mới, trả mã khôi phục mới. Mã gồm 16 ký tự, viết `XXXX-XXXX-XXXX-XXXX`, không phân biệt hoa thường, dấu gạch hay khoảng trắng.
- Sai ⇒ `403 PIN_WRONG` `{left, wait}`. Từ lần sai thứ 5 phải chờ 30 giây, rồi 1, 5, 15, 60 phút sau mỗi lần sai nữa; đang chờ ⇒ `429 PIN_WAIT` `{wait}`. Mọi chỗ nhập PIN dùng chung một bộ đếm; mã khôi phục có bộ đếm riêng, nên đang chờ vì sai PIN vẫn dùng được mã. Bộ đếm ghi xuống đĩa **trước** khi so mã nên tắt app không xoá được. Chỉnh đồng hồ lùi thì chờ nhiều nhất thêm một lượt.
- PIN và mã khôi phục lưu dạng scrypt có muối. Không số gốc nào vào file, log hay câu trả lời lỗi.
- Quên cả hai: đóng app, chạy `FocusDesk --dat-lai-pin` trên máy đó. Lần mở sau app hỏi đặt PIN mới. Dữ liệu học không đổi.

**Sao lưu.** `GET /api/desktop/backup` → một file `.zip`: `focusdesk.json`, `moodlearn.db`, `uploads/…` (tên file đánh số, tên gốc nằm trong database). Không có PIN, mã khôi phục hay khoá API.
- `POST /api/desktop/restore`, thân yêu cầu là chính file đó: kiểm tra file, nâng cấp bản chép của database nếu cũ hơn, rồi để sẵn → `{restart: true, documents, questions}`. Từ lúc đó mọi đường dẫn bị từ chối `423 RESTART_NEEDED`, trừ danh sách ở phần Khoá; lần mở app sau mới đổi: dữ liệu đang có được cất nguyên vào `backups/truoc-khi-nhap-<giờ>/`, PIN của máy này giữ nguyên.
- Không nhận (`400 BAD_BACKUP`, `409 BACKUP_NEWER`, `507 NO_SPACE`) thì dữ liệu đang có không đổi.

**Xóa toàn bộ dữ liệu.** `POST /api/desktop/erase` `{pin}` (đang có PIN thì bắt buộc đúng, dùng chung bộ đếm sai) → `{restart: true}`. Từ lúc đó mọi đường dẫn bị từ chối `423 RESTART_NEEDED`. Đóng app thì xóa thật: `accounts/` (database, tài liệu, bản cất, PIN), `truoc-khi-chuyen*/`, dữ liệu kiểu cũ, `webview/`, nội dung `logs/`. Bị tắt giữa chừng thì lần mở sau xóa tiếp trước khi làm việc khác. File lạ trong thư mục và file sao lưu người dùng đã lưu ở chỗ khác không bị đụng tới.

### C36. Âm thanh (Fish duyệt 26/12/2026)
- `GET /bootstrap` và `GET /progress` không đổi nghĩa; `GET /bootstrap` thêm `sound_on`, `sound_volume`, `music_on`, `music_volume`. `PUT /settings` nhận thêm bốn trường đó, trường không gửi thì giữ nguyên. `*_on` là bool, `*_volume` là số 0–1. Mặc định bật cả hai, 0,6 và 0,5. Lưu ở máy chủ vì app cài sẵn mở trên một cổng khác mỗi lần.
- `sound_on = false` tắt cả tiếng lẫn nhạc. Nhạc nền chỉ có trong app cài sẵn.
- Giọng của lửa (`flame-voice.js`) theo `sound_on` và `sound_volume`, không có trường riêng. Lửa im trong bài học và trận boss, khi chuyển mục, khi tự cử động mà không ai chạm, trong phim mở đầu và lúc bén lửa.

### C37. Ảnh thẻ (DB v19, Fish duyệt màn 26/12/2026)
- `GET /api/profile/photo` → ảnh JPEG của người đang dùng, hoặc `204` khi chưa có. `PUT /api/profile/photo`, thân yêu cầu là chính ảnh JPEG đã cắt sẵn (app cắt 384 × 512 trong cửa sổ) → `{ok: true}`. `DELETE /api/profile/photo` → `{ok: true}`, gọi lại không lỗi.
- Tối đa 300 KB ⇒ quá thì `413 PHOTO_TOO_LARGE`. Không bắt đầu và kết thúc như một file JPEG ⇒ `400 BAD_PHOTO`. Ảnh đang có không đổi khi bị từ chối.
- Ảnh nằm trong database (`user_photos(user_id, image, updated_at)`), nên đi theo bản sao lưu và bị khoá cùng PIN. Trả kèm `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`.

### C38. Số câu mỗi bài (DB v20, Fish duyệt ngăn "Cài đặt học" 26/12/2026)
- `user_settings.lesson_size` (3–30, mặc định 12): số câu của một bài khi tâm trạng Bình thường. Mệt mỏi và Hăng hái giữ đúng tỉ lệ cũ 8 : 12 : 16, làm tròn, nên để mặc định thì vẫn là 8, 12, 16. Áp dụng từ bài mở sau đó; bài đang dở giữ nguyên số câu.
- `PUT /settings` nhận thêm `lesson_size`, trường không gửi thì giữ nguyên. `GET /bootstrap` thêm `lesson_size` và `lesson_sizes: {tired, normal, hyped}`; mọi chỗ ghi số câu trên màn hình đọc từ đây.
- `questions_per_session` không đổi nghĩa: số câu mỗi lần nhờ AI tạo.

### C39. PDF ảnh scan và hướng dẫn (Beta 1.2.1)
- `SCANNED_PDF`: PDF mà sau khi bỏ dòng lặp ở đầu/chân trang thì không trang nào có tới 40 chữ cái, cả tệp còn dưới 40 từ, bộ sinh không ra câu nào từ phần chữ đã trích, **và** ít nhất nửa số trang có ảnh (watermark của app quét không tính là chữ). Job `failed`, không tạo tài liệu hay câu hỏi, tệp tạm bị xóa. PDF ít chữ mà không có ảnh thì đi đường cũ (không có chữ nào: `EMPTY_CONTENT`). PDF có vài trang là ảnh nhưng còn trang có chữ, hay slide mỗi trang vài chữ mà cả tệp đủ 40 từ, thì vẫn đọc.
- `PDF_TOO_LITTLE_TEXT`: đủ các điều kiện trên nhưng phần còn lại vẫn có chữ cái (PDF có chữ thật mà quá ngắn, hoặc scan 1–2 trang có watermark chưa đủ trang để nhận ra dòng lặp). `SCANNED_PDF` chỉ dùng khi không còn chữ cái nào. Hai lỗi xử lý như nhau.
- `PDF_PASSWORD`: PDF cần mật khẩu để mở (cả hai đường đọc: `parser.parse_pdf` và `rule_questions.read_document`), `POST /subjects/{id}/documents` trả `400`, job nạp tệp thì `failed`, cùng câu tiếng Việt hướng dẫn mở bỏ mật khẩu rồi nạp lại; frontend hiện thẳng câu từ máy chủ. File chỉ khoá in/sao chép/sửa (mật khẩu mở rỗng, RC4 và AES-128/256) vẫn đọc bình thường.
- `detail` là câu tiếng Việt hiện thẳng cho người dùng; frontend không thêm câu khác vào.
- Hướng dẫn 3 bước tự hiện đúng một lần: ngay sau khi người mới đặt tên (bước 1 của màn mở đầu) và xong bước PIN. Máy đã có tên (cài đè, mở lại) không bao giờ tự hiện. Trạng thái chỉ nằm trong bộ nhớ của trang, không thêm cột hay API.
- Mở lại được từ nút (i) cạnh khung tải tài liệu và từ tờ "Giới thiệu & Pháp lý" ở Cá nhân.
- Câu hỏi trong khung minh họa là câu bộ sinh tạo thật từ đúng đoạn note mẫu; có test so lại.

### C40. Gói Microsoft Store (1.0.0)
- `packaging/app/goi_store.py`: `ten_goi()` gọi `GetCurrentPackageFamilyName` qua `ctypes`, trả `None` ngoài gói hoặc ngoài Windows. `thu_muc_du_lieu()` ưu tiên `FOCUSDESK_DATA`, rồi `%LOCALAPPDATA%/Packages/<PFN>/LocalState/FocusDesk`, rồi thư mục của bản cài hôm nay.
- `chep_mot_lan(cu, moi)`: chạy trước `nap_app`, chỉ trong gói khi không có `FOCUSDESK_DATA`. Không làm gì khi đã có `LocalState/da-chep.json` (nằm ngoài `moi` nên xoá toàn bộ dữ liệu không làm dữ liệu cũ quay lại), khi `moi` đã có `accounts/` hoặc `moodlearn.db` (lúc đó ghi luôn dấu, phòng khi mất điện ngay trước bước ghi), khi `cu` không có dữ liệu, hoặc `cu` có `xoa.json`.
- Chỉ đọc `cu`: giữ nguyên tên, từng byte và `mtime`. Khoá `cu/dang_chay.lock` nếu đang có mà không tạo hay ghi vào nó và giữ khoá trong lúc chép; đang bị giữ ⇒ thông báo `"FocusDesk bản cài cũ đang mở. Hãy đóng nó rồi mở lại."` và thoát mã `3`.
- Chép từng byte `accounts/` và `OLD_FILES` của `desktop_home` và dấu `.focusdesk-desktop` nếu có (database kèm `-wal`, không chép `-shm`) sang `moi`'s sibling `".dang-chep"`; bỏ qua `logs`, `webview`, `tmp`, `dang_chay.*`, `truoc-khi-chuyen*`. Kiểm tra chỗ trống trước; rồi trên bản chép: kiểm tra database mới hơn, `integrity_check`, `sync_tree`; đổi tên sang `moi`, rồi mới ghi `LocalState/da-chep.json`. Tắt ngang ở bước nào thì lần mở sau xoá `.dang-chep` rồi bắt đầu lại, kể cả khi không còn gì để chép. Hai cửa sổ mở cùng lúc: `LocalState/chep.lock` cho từng cái làm, cái sau chờ, và không ai tạo `moi` trước lượt mình. Không xoá được `.dang-chep` thì báo rõ chỗ nằm; còn gì phải chép thì thoát mã `1`, không thì mở app.
- Mọi lỗi khác: xoá `.dang-chep`, giữ nguyên `cu`, hỏi Có/Không về việc mở với dữ liệu trống (Không = thoát mã `1`, lần sau hỏi lại; Có = ghi `{"bo_qua": true}` vào `LocalState/da-chep.json`). Database mới hơn bản app: không hỏi, báo lỗi dưới đây và thoát mã `1`.
- Không mở database mới hơn bản app (`desktop_home.NEWEST_DB = 21`, test gắn với `max(MIGRATIONS)`): `desktop_home.prepare()` từ chối trước khi thay đổi bất cứ gì (`account/data`, `account/nhap`, database gốc): `RuntimeError("Dữ liệu này của một bản FocusDesk mới hơn. Hãy cập nhật app. Dữ liệu không đổi.")`. Đọc phiên bản bằng `mode=ro`; database và `-wal` giữ nguyên từng byte. `database.init_db()` từ chối tương tự trước khi ghi bất cứ gì. Database đang bị chương trình khác giữ (không đọc được phiên bản) cũng bị từ chối, với câu riêng; dữ liệu ở chế độ chỉ đọc có câu riêng khác.
- Trong gói: trình khởi động đặt `FOCUSDESK_STORE=1` và `api_desktop.reset_command()` trả `"focusdesk.exe --dat-lai-pin"`.
- Trong gói khi thiếu WebView2: hộp thoại Có/Không `"Máy này thiếu Microsoft Edge WebView2 Runtime, phần FocusDesk cần để hiện cửa sổ. Mở trang tải của Microsoft?"`; chọn Có mở `https://developer.microsoft.com/microsoft-edge/webview2/` trong trình duyệt; thoát mã `2`. Bản `.exe` giữ nguyên thông báo cũ.
