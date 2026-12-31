#!/usr/bin/env bash
set -euo pipefail
umask 077

refuse() {
    printf 'Từ chối khởi động: %s\n' "$1" >&2
    exit 2
}

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
temp_root="$(cd -- "${TMPDIR:-/tmp}" && pwd -P)"
cd -- "$root"
if [[ -e .data-dir || -L .data-dir ]]; then
    refuse "Có tệp .data-dir trong thư mục dự án."
fi

port="${SANDBOX_PORT-8010}"
if [[ ! "$port" =~ ^[0-9]{4,5}$ ]] || (( 10#$port < 8001 || 10#$port > 65535 )); then
    refuse "Cổng SANDBOX_PORT phải là số từ 8001 đến 65535."
fi
port="$((10#$port))"

python=python3
if [[ -x "$root/.venv/bin/python" ]]; then
    python="$root/.venv/bin/python"
elif common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" &&
     [[ -x "$common/../.venv/bin/python" ]]; then
    python="$common/../.venv/bin/python"
fi

if ! "$python" -I -B -c '
import socket, sys
with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", int(sys.argv[1])))
    sock.listen()
' "$port" 2>/dev/null; then
    refuse "Cổng $port đang được sử dụng hoặc không thể mở."
fi

prefix="${temp_root%/}/focusdesk-sandbox."
sandbox=""
pid=""
cleanup() {
    trap '' INT TERM
    if [[ -n "$pid" ]]; then
        kill -TERM "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    fi
    case "$sandbox" in
        "$prefix"??????????) rm -rf -- "$sandbox" ;;
    esac
}
trap cleanup EXIT
trap 'exit 0' INT TERM
sandbox="$(mktemp -d "${prefix}XXXXXXXXXX")"
export DATA_DIR="$sandbox" BACKUP_DIR="$sandbox/backups"
export AI_PROVIDER=offline GEMINI_API_KEY="" OPENAI_API_KEY=""
export FOCUSDESK_REQUIRE_VAULT=0 PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring
unset DEFAULT_USER_ID

if [[ -L "$sandbox" || "$(cd -- "$DATA_DIR" && pwd -P)" != "$sandbox" ]]; then
    refuse "DATA_DIR nằm ngoài thư mục tạm."
fi

if [[ "${SANDBOX_DRY_RUN:-0}" == 1 ]]; then
    for name in DATA_DIR BACKUP_DIR AI_PROVIDER GEMINI_API_KEY OPENAI_API_KEY \
                FOCUSDESK_REQUIRE_VAULT PYTHON_KEYRING_BACKEND DEFAULT_USER_ID; do
        if [[ -v "$name" ]]; then
            printf '%s=%s\n' "$name" "${!name}"
        fi
    done
    exit 0
fi

# Older python-dotenv versions search parent directories even in offline mode.
printf 'def load_dotenv(*args, **kwargs): return False\n' > "$sandbox/dotenv.py"
export PYTHONPATH="$sandbox" PYTHONDONTWRITEBYTECODE=1 TMPDIR="$sandbox"
export HOME="$sandbox"
unset PYTHONPYCACHEPREFIX
for name in "${!UVICORN_@}"; do
    unset "$name"
done

printf 'http://127.0.0.1:%s\nDATA_DIR=%s\n' "$port" "$DATA_DIR"
"$python" -m scripts.dev_sandbox_seed "$sandbox"
printf 'Ctrl+C để dừng và xóa dữ liệu tạm\n'
"$python" -m uvicorn backend.app.main:app --host 127.0.0.1 --port "$port" --no-access-log &
pid="$!"
wait "$pid"
pid=""
