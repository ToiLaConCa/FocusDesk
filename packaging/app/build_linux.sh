#!/usr/bin/env bash
# Đóng gói và cài app thử FocusDesk-Thu cho người dùng hiện tại, không cần sudo:  bash build_linux.sh
# Cài vào ~/.local/opt/FocusDesk-Thu, dữ liệu ở ~/.local/share/FocusDesk-Thu. Không đụng FocusDesk thật.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

TRONG=$(($(df --output=avail -B1 . | tail -1) / 1000000000))                    # mỗi bản khoảng 700 MB
[ "$TRONG" -ge 15 ] || { echo "Ổ đĩa chỉ còn ${TRONG} GB, dưới 15 GB thì không build."; exit 1; }

if [ ! -x .venv/bin/python ]; then
    if command -v uv >/dev/null; then uv venv --seed --python 3.13 .venv; else python3 -m venv .venv; fi
fi
.venv/bin/python -m pip install --quiet -r requirements-build.txt
.venv/bin/python -m PyInstaller --noconfirm --log-level WARN --distpath ra/dist --workpath ra/build focusdesk.spec
.venv/bin/python giay_phep.py ra/dist/FocusDesk                             # giấy phép của mọi thư viện trong gói, màn Giới thiệu đọc
.venv/bin/python kiem_goi.py ra/dist/FocusDesk                              # .env, database, .git, test, thư viện AI: có là dừng, không cài

TAM="$(mktemp -d)"
FOCUSDESK_DATA="$TAM" ra/dist/FocusDesk/FocusDesk --self-test || { tail -n 40 "$TAM/logs/focusdesk.log"; echo "Self-test không đạt, chưa cài."; exit 1; }
echo "Self-test đạt."

DICH="$HOME/.local/opt/FocusDesk-Thu"
mkdir -p "$HOME/.local/opt" "$HOME/.local/share/applications"
if [ -e "$DICH" ]; then mkdir -p ra; rm -rf ra/ban_cu; mv "$DICH" ra/ban_cu; fi      # giữ đúng một bản cũ để quay lại được
mv ra/dist/FocusDesk "$DICH"                                                # chuyển chứ không chép: đỡ 700 MB
rm -rf ra/build ra/dist
for n in 16 22 24 32 48 64 128 192 256 512; do                              # mỗi cỡ một hình: dưới 64 là bản không chữ
    install -Dm644 "icon/focusdesk-$n.png" "$HOME/.local/share/icons/hicolor/${n}x$n/apps/focusdesk-thu.png"
done
cat > "$HOME/.local/share/applications/focusdesk-thu.desktop" <<HET
[Desktop Entry]
Type=Application
Name=FocusDesk Thử
Comment=Ôn bài từ tài liệu của bạn
Exec="$DICH/FocusDesk"
Icon=focusdesk-thu
Terminal=false
Categories=Education;
StartupWMClass=FocusDesk
HET
echo "Đã cài. Mở FocusDesk Thử trong menu ứng dụng, hoặc chạy: $DICH/FocusDesk"
