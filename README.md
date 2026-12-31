# FocusDesk

Ứng dụng desktop để học và ôn tập, chạy 100% offline trên Windows và Linux.

![Phiên bản](https://img.shields.io/badge/version-1.0.0%20beta-f28c28)
[![Giấy phép: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)
![Nền tảng](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-555)

Thêm tài liệu của bạn vào, FocusDesk chia nội dung thành từng phần, tạo câu hỏi bằng bộ luật rồi xếp lịch ôn theo SM-2. Mọi thứ diễn ra trên máy: không tài khoản mạng, không máy chủ bên ngoài, không dùng AI.

| Trang chủ | Bài học |
| --- | --- |
| ![Trang chủ: các môn học, chuỗi ngày và cấp độ](docs/screenshots/trang-chu.png) | ![Bài học: một câu trắc nghiệm bốn lựa chọn](docs/screenshots/bai-hoc.png) |
| **Lật thẻ** | **Thống kê** |
| ![Lật thẻ: mặt đáp án của một thẻ](docs/screenshots/lat-the.png) | ![Thống kê: số câu đúng và sai theo ngày, theo môn](docs/screenshots/thong-ke.png) |

## Tính năng

| | |
| --- | --- |
| Tài liệu | Nhận PDF, DOCX, PPTX, Markdown và TXT, tiếng Việt hoặc tiếng Anh. Mỗi tài liệu được chia thành các phần để học dần. |
| Câu hỏi | Tạo bằng luật ngôn ngữ và từ điển đi kèm. Mỗi câu giữ lại đoạn nguồn để đối chiếu; câu chưa ổn thì sửa hoặc báo ngay trong app. |
| Ôn tập | SM-2 quyết định ngày ôn tiếp theo của từng câu, dựa trên kết quả trả lời. |
| Cách học | Bài học hằng ngày, lật thẻ, luyện tập tự do và trận boss. |
| Dữ liệu | Lưu trong một tệp SQLite trên máy. Có khóa PIN, xuất và nhập bản sao lưu. |

Hai giới hạn nên biết trước: app không có OCR nên không đọc được PDF chỉ gồm ảnh quét, và câu hỏi tạo bằng luật vẫn có câu gượng hoặc sai. Hãy đối chiếu với tài liệu gốc khi ôn thi.

## Cài đặt

**Windows 10/11 (64-bit).** Tải `FocusDesk-Setup-1.0.0.exe` ở trang [Releases](https://github.com/ToiLaConCa/FocusDesk/releases/latest) rồi mở để cài, không cần quyền quản trị. Bộ cài chưa có chữ ký số nên Windows có thể hiện cảnh báo SmartScreen; hãy đối chiếu mã SHA-256 với tệp `SHA256.txt` cùng trang trước khi chọn "Vẫn chạy" (Run anyway). App cần Microsoft Edge WebView2 Runtime; máy nào chưa có thì bộ cài tải từ Microsoft.

**Linux (64-bit).** Chưa có bộ cài sẵn. Script dưới đây build rồi cài vào `~/.local/opt/FocusDesk-Thu`, không cần `sudo`. Cần Python 3.13 (hoặc `uv`) và khoảng 15 GB đĩa trống lúc build.

```bash
git clone https://github.com/ToiLaConCa/FocusDesk.git
cd FocusDesk
bash packaging/app/build_linux.sh
```

Dữ liệu nằm ở `%LOCALAPPDATA%\FocusDesk` trên Windows và `~/.local/share/FocusDesk-Thu` trên Linux. Gỡ app không xóa hai thư mục này.

## Chạy từ mã nguồn

Cần Python 3.13; bản 3.14 chưa cài được đủ thư viện. Trên Linux:

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r packaging/app/requirements-build.txt
FOCUSDESK_DATA="$PWD/data" .venv/bin/python packaging/app/khoi_dong.py
```

Máy chưa có Python 3.13 thì thay dòng đầu bằng `uv venv --seed --python 3.13 .venv`.

`FOCUSDESK_DATA` tách dữ liệu lúc phát triển khỏi dữ liệu của bản đã cài. Thêm `--self-test` để app tự chạy thử một buổi học trên dữ liệu tạm mà không mở cửa sổ.

Cách build bộ cài Windows nằm trong [packaging/app/HUONG_DAN.md](packaging/app/HUONG_DAN.md).

## Kiến trúc

App mở một cửa sổ webview và một server FastAPI trong cùng tiến trình. Server chỉ nghe ở `127.0.0.1` và chỉ nhận yêu cầu từ đúng cửa sổ đó.

```text
tài liệu → tách văn bản → chia phần → tạo câu hỏi → bài học → lịch ôn SM-2
```

| Thư mục | Nội dung |
| --- | --- |
| `backend/app/` | API, xử lý tài liệu, lịch ôn, nâng cấp database |
| `backend/qgen/` | Bộ sinh câu hỏi theo luật và dữ liệu từ |
| `backend/sim/` | SM-2 và mô phỏng so sánh các cách xếp lịch ôn |
| `frontend/` | Giao diện bằng JavaScript và CSS thuần, không cần bước build |
| `packaging/app/` | Đóng gói bằng PyInstaller, Inno Setup và MSIX |
| `tests/` | Test backend, bộ sinh câu hỏi và giao diện |

Cửa sổ dùng pywebview: Qt WebEngine trên Linux, WebView2 trên Windows. API được mô tả trong [docs/CONTRACT.md](docs/CONTRACT.md).

## Quyền riêng tư

FocusDesk không gửi tài liệu, câu trả lời hay thống kê ra khỏi máy. Xem [PRIVACY.md](PRIVACY.md).

## Góp ý và báo lỗi

FocusDesk chạy offline và không tự gửi báo cáo lỗi hay phản hồi nào. Muốn góp ý, bạn chủ động gửi qua:

- [GitHub Issues](https://github.com/ToiLaConCa/FocusDesk/issues): báo lỗi hoặc đề xuất tính năng. Nội dung ở đây ai cũng xem được.
- Email catran2007se@gmail.com: khi bạn không muốn trao đổi công khai.

Khi báo lỗi, hãy ghi phiên bản app, hệ điều hành và các bước gây ra lỗi. Đừng gửi mã PIN, mã khôi phục hay tài liệu riêng tư.

## Giấy phép

[GNU General Public License v3.0](LICENSE), thông tin bản quyền ở [NOTICE](NOTICE). Dữ liệu từ, phông chữ và thư viện đi kèm giữ giấy phép riêng, xem [backend/qgen/GIAY_PHEP](backend/qgen/GIAY_PHEP) và [packaging/app/giay_phep](packaging/app/giay_phep).
