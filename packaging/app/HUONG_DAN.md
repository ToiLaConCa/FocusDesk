# Build thử FocusDesk (dành cho Fish)

## Trên Linux, làm trước
`bash packaging/app/build_linux.sh`, không cần sudo, khoảng 1,5 phút. Cần mạng cho lần đầu và 15 GB trống. Đây là app thật, không AI, không cần mạng khi dùng. Xong thì mở **FocusDesk Thử** trong menu ứng dụng, gõ tên, thêm môn rồi thả tài liệu vào.
- App nằm ở `~/.local/opt/FocusDesk-Thu` (khoảng 670 MB), dữ liệu ở `~/.local/share/FocusDesk-Thu`. Không đụng FocusDesk thật.
- Mỗi lần build lại, bản đang cài được cất vào `packaging/app/ra/ban_cu`, thay cho bản cũ ở đó: luôn chỉ có một bản cũ.
- Dữ liệu nằm riêng nên build lại hay gỡ app đều không mất. Gỡ: xoá `~/.local/opt/FocusDesk-Thu` và `~/.local/share/applications/focusdesk-thu.desktop`.
- Tự kiểm tra lúc nào cũng được, trên dữ liệu tạm: `~/.local/opt/FocusDesk-Thu/FocusDesk --self-test`.
- Không mở được thì gửi `~/.local/share/FocusDesk-Thu/logs/focusdesk.log`.
- Quên cả PIN lẫn mã khôi phục: đóng app, chạy `~/.local/opt/FocusDesk-Thu/FocusDesk --dat-lai-pin`. Mở lại thì app hỏi đặt PIN mới, dữ liệu học giữ nguyên.
- Dữ liệu của bản trước được chuyển vào `accounts/user-0` ở lần mở đầu; bản cũ nằm nguyên trong `truoc-khi-chuyen`. Thấy app mới đủ dữ liệu rồi thì có thể tự xoá thư mục đó.

# Trên Windows, để sau (chưa chạy lần nào)

Mục đích: biết máy Windows có build, mở và cài được không. Không đụng dữ liệu học của Fish. Lần đầu mất khoảng 10–15 phút, phần lớn là chờ tải thư viện.

## 1. Cài trên Windows
1. **Python 3.13, bản 64-bit**, tải ở python.org. Lúc cài, tích ô có chữ `py launcher` nếu thấy. Không cần quyền quản trị.
2. **Inno Setup 6 hoặc 7**, tải ở jrsoftware.org. Thiếu nó vẫn build được app, chỉ không ra file cài.
3. Cần mạng cho lần build đầu và khoảng 3 GB trống.

## 2. Chép gì sang
Chỉ một tệp: `packaging/app/ra/FocusDesk-build-thu.zip` (chưa thấy thì trên máy Linux gõ `python3 packaging/app/gom_de_chep.py`).
Trên Windows: bấm chuột phải vào tệp, chọn **Extract All**, xoá đường dẫn có sẵn trong ô rồi gõ `C:\fd`. **Không** chép cả thư mục dự án, trong đó có dữ liệu thật.

## 3. Gõ lệnh
Mở thư mục `C:\fd\packaging\app`, bấm vào thanh địa chỉ, gõ `powershell` rồi Enter. Trong cửa sổ hiện ra gõ:

```powershell
powershell -ExecutionPolicy Bypass -File build_windows.ps1
```

Đạt thì thấy lần lượt: `Build dat.`, `Kiem goi dat.`, `Self-test dat.`, `File cai: FocusDesk-Setup-0.1.0.exe`.
Chạy lại bao nhiêu lần cũng được, kết quả ghi đè vào thư mục `ra`.

## 4. Thử bằng tay
Chạy `ra\FocusDesk-Setup-0.1.0.exe`. Windows có thể hiện "Windows protected your PC" vì bộ cài chưa kí số: bấm **More info**, rồi **Run anyway**. Sau đó đánh dấu từng dòng:

- [ ] Cài xong mà không hỏi mật khẩu quản trị
- [ ] Mở từ Start Menu, thấy phim mở đầu và nghe có tiếng, gõ tên, đặt PIN, cất mã khôi phục, thêm môn, thả một file vào có câu hỏi
- [ ] Đóng rồi mở lại: app hỏi PIN; gõ tiếng Việt có dấu trong ô tên môn được
- [ ] Cá nhân, Lật thẻ, Sao lưu: xuất ra được một tệp .zip, nhập lại chính tệp đó được
- [ ] Đóng app, gõ trong PowerShell `& "$env:LOCALAPPDATA\Programs\FocusDesk\FocusDesk.exe" --dat-lai-pin`: có hộp thoại báo đã bỏ PIN, mở lại vẫn còn môn học
- [ ] Mở thêm lần nữa: vẫn chỉ một cửa sổ
- [ ] Tắt wifi rồi mở lại: vẫn lên
- [ ] Tắt app, vào Settings > Apps gỡ FocusDesk: thư mục `%LOCALAPPDATA%\FocusDesk` vẫn còn (dán đường đó vào thanh địa chỉ để xem)

## 5. Gửi lại
1. Tệp `ra\ket_qua.txt`, `ra\danh_sach_goi.txt`, và `ra\dist\FocusDesk\_internal\backend\qgen\GIAY_PHEP\THU_VIEN.txt` (để đối chiếu giấy phép).
2. Danh sách ở mục 4: dòng nào không đạt thì kèm ảnh màn hình.
3. Nếu app không mở: tệp `%LOCALAPPDATA%\FocusDesk\logs\focusdesk.log`.
4. Nếu lệnh ở mục 3 dừng giữa chừng: ảnh cả cửa sổ PowerShell.

## 6. Đóng gói MSIX cho Microsoft Store
Sau khi chạy xong `build_windows.ps1` (đã có `ra\dist\FocusDesk`) và máy có Windows 10/11 SDK (`makepri`, `makeappx`, `signtool`):

```powershell
powershell -ExecutionPolicy Bypass -File msix\build_msix.ps1 -Test
```

- Lệnh trên tạo `ra\FocusDesk-1.0.0.0-x64.msix` (bản chưa ký để nộp Microsoft Store), `ra\FocusDesk-1.0.0.0-x64-test.msix` (bản ký thử 2 ngày) và `ra\FocusDesk-1.0.0.0-x64-test.cer` (khoá riêng trong user store được tự xoá cuối lệnh).
- Bỏ `-Test` nếu chỉ cần tạo gói `.msix` chưa ký cho Store.
- Để cài thử trên máy: mở tệp `.cer` -> **Install Certificate** -> **Local Machine** -> **Trusted People**, rồi mở `FocusDesk-1.0.0.0-x64-test.msix` để cài và thử xong gỡ qua **Settings > Apps**.
