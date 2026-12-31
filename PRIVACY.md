# Chính sách quyền riêng tư của FocusDesk / FocusDesk Privacy Policy

- Ngày hiệu lực / Effective date: 31/12/2026
- Trang chính thức / Official page: https://github.com/ToiLaConCa/FocusDesk/blob/main/PRIVACY.md
- Tác giả / Author: ToiLaConCa
- Liên hệ / Contact: catran2007se@gmail.com
- Phạm vi / Scope: bản cài đặt desktop cho Windows (`.exe` và Microsoft Store) và Linux, chạy offline, tắt AI / the desktop app for Windows (`.exe` and Microsoft Store) and Linux, offline, with AI turned off

[Tiếng Việt](#tiếng-việt) · [English](#english)

---

## Tiếng Việt

### 1. Tóm tắt
FocusDesk là ứng dụng học tập miễn phí, chạy trên máy của bạn. Dữ liệu học nằm trên máy bạn và tác giả không nhận được dữ liệu đó. FocusDesk:

- không yêu cầu email hay mật khẩu;
- không có quảng cáo, không gắn công cụ phân tích hành vi (analytics);
- không gửi dữ liệu của bạn tới máy chủ của tác giả hay tới API AI nào.

Các phần của ứng dụng trao đổi với nhau qua địa chỉ nội bộ `127.0.0.1`, tức là ngay trong máy bạn.

### 2. Dữ liệu được lưu trên máy bạn

| Nơi lưu | Nội dung | Dùng để |
|---|---|---|
| Cơ sở dữ liệu SQLite `moodlearn.db` | Tên hiển thị bạn đặt, ảnh thẻ (nếu có), tâm trạng học tập theo ngày (nếu bạn chọn), môn học, nội dung trích từ tài liệu, câu hỏi, ghi chú, câu trả lời, thời gian trả lời, lịch ôn, điểm, trận boss, cài đặt | Vận hành việc học và hiển thị tiến độ |
| Thư mục `uploads` | Bản sao tài liệu bạn thêm vào | Đọc tài liệu và tạo câu hỏi |
| Thư mục `backups` | Bản sao dữ liệu do ứng dụng tự tạo trước khi nâng cấp cơ sở dữ liệu hoặc trước khi nhập một bản sao lưu | Khôi phục khi có sự cố |
| `pin.json` | Mã PIN và mã khôi phục ở dạng băm scrypt có salt, số chữ số của PIN, số lần gõ sai | Khoá ứng dụng |
| IndexedDB, localStorage | Bản sao tạm của dữ liệu học và trạng thái giao diện, trong cửa sổ của ứng dụng | Hiển thị giao diện. Cửa sổ chạy ở chế độ riêng tư, nên phần này được thiết kế để không giữ lại sau khi đóng ứng dụng |
| `logs/focusdesk.log` | Nhật ký kỹ thuật và lỗi, có thể chứa đường dẫn tệp trên máy bạn | Tìm nguyên nhân sự cố |

Ảnh, ghi chú và tâm trạng là tuỳ bạn nhập.

**Bản Microsoft Store (khi được phát hành).** Bản này giữ dữ liệu trong thư mục riêng của gói:
`%LOCALAPPDATA%\Packages\ToiLaConCa.FocusDesk-StudyFlashcards_9gda7decewmsy\LocalState`

Nếu máy đang có dữ liệu của bản cài `.exe`, lần mở đầu tiên ứng dụng chép dữ liệu đó (kể cả mã PIN đã băm và tài liệu) sang thư mục trên, đúng một lần và ngay trong máy bạn. Nếu không chép được, ứng dụng báo cho bạn và giữ nguyên dữ liệu cũ. Tuỳ lỗi, ứng dụng có thể hỏi bạn có muốn mở với dữ liệu trống không. Từ đó hai bản tách rời nhau: xoá dữ liệu ở bản này **không** xoá dữ liệu ở bản kia.

**Về mục Tâm trạng.** Đây là tính năng tuỳ chọn để bạn tự theo dõi cảm hứng học tập. Bạn có thể chọn một trong ba mức cho ngày hôm đó: Mệt mỏi, Bình thường, Hăng hái, và đổi lại trong ngày. Cơ sở dữ liệu trên máy giữ một mức cho mỗi ngày (lần chọn mới nhất) kèm thời điểm ghi. Ứng dụng dùng mức này để quyết định số câu của bài học hôm đó. Bản sao tạm của bài học trong cửa sổ ứng dụng cũng có thể chứa mức đã dùng cho bài đó, kể cả mức bạn đã đổi (xem dòng IndexedDB, localStorage ở bảng trên).
- Bạn có thể bỏ qua bằng nút **Vào luôn** hoặc **Để sau, vào học**. Khi đó cơ sở dữ liệu không ghi tâm trạng nào cho ngày đó, và bài học dùng số câu của mức Bình thường.
- FocusDesk không phải ứng dụng y tế. Mục này không nhằm thu thập dữ liệu sức khoẻ, không dùng để chẩn đoán hay theo dõi bệnh.
- Tâm trạng chỉ nằm trên máy bạn, ứng dụng không gửi ra mạng. Các ngày đã ghi được xoá khi bạn dùng **Xóa toàn bộ dữ liệu**; hiện chưa có nút xoá riêng từng ngày.

### 3. Bảo vệ dữ liệu: những gì có và chưa có
- **Dữ liệu chính và tệp sao lưu chưa được mã hoá.** Người mở được thư mục dữ liệu hoặc tệp sao lưu có thể đọc được nội dung.
- Mã PIN và mã khôi phục được lưu dưới dạng băm **scrypt** với salt ngẫu nhiên. Ứng dụng không lưu mã gốc.
- Mã PIN (4 hoặc 5 chữ số) và mã khôi phục chỉ khoá việc mở ứng dụng. Chúng **không** mã hoá tệp. PIN ngắn nên có thể bị dò ra nếu người khác lấy được `pin.json`: đừng dùng lại mã PIN ngân hàng hay điện thoại.
- Tệp sao lưu bạn xuất ra không kèm PIN hay mã khôi phục. Hãy cất tệp ở nơi chỉ bạn mở được.
- Nên dùng tài khoản riêng có mật khẩu trên máy tính. Nếu cần bảo vệ mạnh hơn, hãy bật mã hoá ổ đĩa của hệ điều hành.

### 4. Bên thứ ba
FocusDesk không bán, không chia sẻ dữ liệu của bạn, và tác giả không có bản sao dữ liệu nào để chia sẻ.

**Microsoft Edge WebView2 (chỉ trên Windows).** FocusDesk hiển thị giao diện qua WebView2, một thành phần do Microsoft cung cấp và cập nhật. Việc WebView2 xử lý dữ liệu, nếu có, theo [Tuyên bố về quyền riêng tư của Microsoft](https://privacy.microsoft.com/privacystatement), nằm ngoài kiểm soát của FocusDesk. Nếu máy chưa có WebView2, việc cài thành phần này có thể cần kết nối tới Microsoft. Bản Microsoft Store không tự cài: ứng dụng hỏi bạn trước khi mở trang tải của Microsoft trong trình duyệt.

Nếu bạn tải ứng dụng từ một cửa hàng hay trang web, nơi đó có chính sách riêng. Khi bạn tự gửi email cho tác giả, tác giả nhận được địa chỉ email và nội dung bạn gửi, và chỉ dùng để trả lời, hỗ trợ.

### 5. Thời gian lưu
- Dữ liệu học được giữ tới khi bạn xoá.
- Nhật ký làm bài (`study_logs`) quá 180 ngày được gộp thành số liệu theo ngày, rồi các dòng chi tiết bị xoá.
- Tác vụ xử lý tài liệu đã xong hoặc lỗi bị xoá sau 30 ngày.
- Lịch sử ôn tập (`review_log`) **hiện chưa có hạn tự xoá**. Bản sao trong `backups` và tệp nhật ký lỗi cũng vậy.

### 6. Xem, mang đi và xoá dữ liệu
- **Xem và sửa:** ngay trong ứng dụng.
- **Mang đi:** dùng mục **Sao lưu** để xuất dữ liệu ra một tệp.
- **Xoá từng phần:** xoá môn học, tài liệu, ghi chú hoặc gỡ ảnh thẻ trong ứng dụng.
- **Giới hạn hiện tại:** xoá một tài liệu có thể chưa xoá các câu hỏi đã tạo từ nó. Xoá một môn vẫn để lại lịch sử ôn tập và điểm hoạt động của môn đó. Các bản sao trong `backups` không đổi.

**Khi gỡ ứng dụng**, dữ liệu học được xử lý khác nhau tuỳ cách cài:

| Cách cài | Khi gỡ ứng dụng |
|---|---|
| Bộ cài thông thường (`.exe` trên Windows) và bản Linux | Dữ liệu học **được giữ lại** trên máy. Muốn xoá, dùng nút trong ứng dụng hoặc xoá bằng tay như bên dưới |
| Microsoft Store (MSIX), khi bản này được phát hành | Windows **xoá luôn dữ liệu học** nằm trong thư mục riêng của ứng dụng. Hãy dùng mục **Sao lưu** để xuất dữ liệu ra tệp **trước khi gỡ** |

**Xoá toàn bộ dữ liệu bằng nút trong ứng dụng:**
1. Xuất bản sao lưu nếu bạn còn muốn giữ dữ liệu.
2. Mở **Cá nhân**, bấm **Lật thẻ**, chọn **Sao lưu**, rồi **Xóa toàn bộ dữ liệu**.
3. Nhập mã PIN nếu có, đánh dấu ô xác nhận và bấm **Xóa và đóng app**.

Khi ứng dụng đóng, nó xoá cơ sở dữ liệu, tài liệu đã thêm, ảnh, mã PIN, các bản sao trong `backups`, dữ liệu của phiên bản cũ, và làm trống tệp nhật ký. Nếu bị ngắt giữa chừng, lần mở sau sẽ xoá tiếp. Các tệp sao lưu bạn đã lưu ở nơi khác không bị xoá, hãy tự xoá chúng.

**Xoá bằng tay** (bộ cài thông thường và bản Linux, ví dụ khi đã gỡ ứng dụng): đóng FocusDesk rồi xoá thư mục dữ liệu:
- Windows: `%LOCALAPPDATA%\FocusDesk`
- Linux: `~/.local/share/FocusDesk-Thu`

Nếu bạn từng dùng cả bản `.exe` lẫn bản Microsoft Store, hãy xoá ở từng bản: gỡ bản Store không xoá thư mục `%LOCALAPPDATA%\FocusDesk` của bản `.exe`.

Thao tác này không hoàn tác được. Tác giả không giữ dữ liệu của bạn nên không thể xoá hay khôi phục hộ.

### 7. Trẻ em
FocusDesk không thu thập dữ liệu về máy chủ, kể cả của trẻ em. Người dùng nhỏ tuổi nên dùng ứng dụng với sự đồng ý của cha mẹ hoặc người giám hộ.

### 8. Thay đổi và liên hệ
Nếu ứng dụng thay đổi cách xử lý dữ liệu, chính sách này sẽ được cập nhật cùng ngày hiệu lực mới. Câu hỏi về quyền riêng tư và bảo mật: **catran2007se@gmail.com**. Đừng gửi mã PIN, mã khôi phục hay tệp sao lưu qua email.

---

## English

### 1. Summary
FocusDesk is a free study app that runs on your computer. Your study data stays on your computer and the author does not receive it. FocusDesk:

- does not ask for an email address or password;
- has no advertising and no analytics;
- does not send your data to a server run by the author or to any AI API.

The parts of the app talk to each other over the local address `127.0.0.1`, which means inside your own computer.

### 2. Data stored on your computer

| Location | Content | Purpose |
|---|---|---|
| SQLite database `moodlearn.db` | The display name you choose, card photo (if any), daily study mood (if you pick one), subjects, text extracted from documents, questions, notes, answers, answer times, review schedule, points, boss battles, settings | Running your study sessions and showing progress |
| `uploads` folder | Copies of the documents you add | Reading documents and creating questions |
| `backups` folder | Copies the app makes before it upgrades the database or imports a backup | Recovery if something goes wrong |
| `pin.json` | Salted scrypt hashes of the PIN and recovery code, the number of PIN digits, the count of wrong attempts | Locking the app |
| IndexedDB, localStorage | Temporary copies of study data and interface state inside the app window | Showing the interface. The window runs in private mode, so this part is designed not to be kept after the app closes |
| `logs/focusdesk.log` | Technical log and errors, which may contain file paths on your computer | Finding the cause of problems |

Photo, notes and mood are yours to enter or leave out.

**Microsoft Store version (once released).** It keeps its data in the private folder of its package:
`%LOCALAPPDATA%\Packages\ToiLaConCa.FocusDesk-StudyFlashcards_9gda7decewmsy\LocalState`

If the computer has data from the regular `.exe` version, the first start copies that data (including the hashed PIN and your documents) to this folder, once and inside your computer only. If the copy fails, the app tells you and leaves the old data as it was. Depending on the error, the app may ask whether to open with empty data. From then on the two versions are separate: deleting data in one does **not** delete it in the other.

**About Mood (Tâm trạng).** This is an optional feature for following your own motivation to study. You may pick one of three levels for the day: tired (Mệt mỏi), normal (Bình thường) or eager (Hăng hái), and change it during the day. The database on your computer keeps one level for each day (your latest choice) and the time it was recorded. The app uses it to decide how many questions that day's lesson has. Temporary copies of lessons inside the app window may also contain the level used for that lesson, including one you have since changed (see the IndexedDB, localStorage row in the table above).
- You can skip it with **Vào luôn** (Go straight in) or **Để sau, vào học** (Later, start the lesson). The database then records no mood for that day, and the lesson has the number of questions of the normal level.
- FocusDesk is not a medical app. This feature is not meant to collect health data and is not used to diagnose or monitor any condition.
- Mood stays on your computer and the app does not send it over the network. Recorded days are deleted when you use **Xóa toàn bộ dữ liệu** (Delete all data); there is no button yet to delete a single day.

### 3. Protection: what exists and what does not
- **The main data and backup files are not encrypted.** Anyone who can open the data folder or a backup file may be able to read it.
- The PIN and recovery code are stored as **scrypt** hashes with a random salt. The app does not store the codes themselves.
- The PIN (4 or 5 digits) and recovery code only lock the opening of the app. They do **not** encrypt files. A short PIN could be guessed by someone who gets hold of `pin.json`, so do not reuse the PIN of your bank card or phone.
- Backup files you export do not include the PIN or recovery code. Keep them where only you can open them.
- We recommend a separate, password-protected account on your computer. For stronger protection, turn on disk encryption in your operating system.

### 4. Third parties
FocusDesk does not sell or share your data, and the author holds no copy of it to share.

**Microsoft Edge WebView2 (Windows only).** FocusDesk shows its interface through WebView2, a component supplied and updated by Microsoft. Any data processing by WebView2 is governed by the [Microsoft Privacy Statement](https://privacy.microsoft.com/privacystatement) and is outside the control of FocusDesk. If WebView2 is missing, installing it may require a connection to Microsoft. The Microsoft Store version does not install it by itself: the app asks you before it opens Microsoft's download page in your browser.

A store or website from which you download the app has its own policy. If you email the author, the author receives your email address and message, and uses them only to reply and give support.

### 5. Retention
- Study data is kept until you delete it.
- Answer logs (`study_logs`) older than 180 days are merged into daily totals, and the detailed rows are deleted.
- Finished or failed document-processing jobs are deleted after 30 days.
- The review history (`review_log`) **currently has no automatic deletion date**. The same is true of copies in `backups` and the error log.

### 6. Viewing, exporting and deleting data
- **View and edit:** in the app.
- **Export:** use **Sao lưu** (Backup) to save your data to one file.
- **Delete in part:** delete subjects, documents or notes, or remove the card photo, in the app.
- **Current limits:** deleting a document may leave questions that were created from it. Deleting a subject leaves its review history and activity points. Copies in `backups` do not change.

**When you uninstall the app**, what happens to your study data depends on how it was installed:

| Installed from | On uninstall |
|---|---|
| The regular installer (`.exe` on Windows) and the Linux version | Your study data **stays** on the computer. To delete it, use the button in the app or delete it by hand as described below |
| Microsoft Store (MSIX), once that version is released | Windows **deletes your study data** too, because it is in the app's private folder. Use **Sao lưu** (Backup) to export your data to a file **before uninstalling** |

**To delete everything with the button in the app:**
1. Export a backup if you still want to keep your data.
2. Open **Cá nhân** (Profile), press **Lật thẻ** (Flip card), choose **Sao lưu** (Backup), then **Xóa toàn bộ dữ liệu** (Delete all data).
3. Enter your PIN if you have one, tick the confirmation box and press **Xóa và đóng app** (Delete and close).

As the app closes, it deletes the database, the documents you added, the photo, the PIN, the copies in `backups` and data kept from older versions, and empties the log file. If this is interrupted, the next start finishes it. Backup files you saved elsewhere are not deleted; please delete them yourself.

**To delete by hand** (regular installer and Linux version, for example after uninstalling): close FocusDesk and delete the data folder:
- Windows: `%LOCALAPPDATA%\FocusDesk`
- Linux: `~/.local/share/FocusDesk-Thu`

If you have used both the `.exe` and the Microsoft Store version, delete the data in each: uninstalling the Store version does not delete the folder `%LOCALAPPDATA%\FocusDesk` of the `.exe` version.

This cannot be undone. The author does not hold your data and cannot delete or restore it for you.

### 7. Children
FocusDesk does not collect data on a server from anyone, including children. Younger users should use the app with the consent of a parent or guardian.

### 8. Changes and contact
If the app changes how it handles data, this policy will be updated with a new effective date. Privacy and security questions: **catran2007se@gmail.com**. Please do not email your PIN, recovery code or backup files.
