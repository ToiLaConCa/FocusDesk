#!/usr/bin/env bash
set -euo pipefail
umask 077

VAULT_DIR="${FOCUSDESK_VAULT:-$HOME/.focusdesk-vault}"
MNT_DIR="${FOCUSDESK_MNT:-$HOME/.focusdesk-mnt/data}"
BACKUP_ROOT="${FOCUSDESK_BACKUP_DIR:-$HOME/backups}"

die() {
  echo "LỖI: $*" >&2
  exit 1
}

is_same_or_inside() {
  local target="$1"
  local parent="$2"
  [[ "$parent" == "/" ]] && return 0
  [[ "$target" == "$parent" || "$target" == "$parent/"* ]]
}

if [[ -z "$VAULT_DIR" || -z "$MNT_DIR" || -z "$BACKUP_ROOT" ]]; then
  die "Đường dẫn vault, mount hoặc thư mục backup không được để trống."
fi

if [[ ! -d "$VAULT_DIR" ]]; then
  die "Không tìm thấy thư mục vault nguồn: $VAULT_DIR"
fi

if [[ ! -f "$VAULT_DIR/gocryptfs.conf" ]]; then
  die "Thư mục nguồn không hợp lệ (thiếu gocryptfs.conf): $VAULT_DIR"
fi

VAULT_REAL="$(realpath -m "$VAULT_DIR")"
MNT_REAL="$(realpath -m "$MNT_DIR")"
BACKUP_ROOT_REAL="$(realpath -m "$BACKUP_ROOT")"

if { [[ -e "$MNT_DIR" ]] && mountpoint -q "$MNT_DIR"; } || { [[ -e "$MNT_REAL" ]] && mountpoint -q "$MNT_REAL"; }; then
  die "Mount $MNT_DIR đang được gắn (mounted). Hãy dừng service trước khi sao lưu: systemctl --user stop focusdesk.service focusdesk-vault.service"
fi

if is_same_or_inside "$BACKUP_ROOT_REAL" "$VAULT_REAL"; then
  die "Thư mục đích ($BACKUP_ROOT_REAL) không được nằm trong vault ($VAULT_REAL)."
fi

if is_same_or_inside "$BACKUP_ROOT_REAL" "$MNT_REAL"; then
  die "Thư mục đích ($BACKUP_ROOT_REAL) không được nằm trong mount ($MNT_REAL)."
fi

if [[ -e "$BACKUP_ROOT_REAL" && ! -d "$BACKUP_ROOT_REAL" ]]; then
  die "Đường dẫn đích không phải thư mục: $BACKUP_ROOT_REAL"
fi

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
DEST_DIR="$BACKUP_ROOT_REAL/focusdesk-vault-$TIMESTAMP"

if is_same_or_inside "$DEST_DIR" "$VAULT_REAL" || is_same_or_inside "$DEST_DIR" "$MNT_REAL"; then
  die "Thư mục đích ($DEST_DIR) không được nằm trong vault hoặc mount."
fi

if [[ -e "$DEST_DIR" || -L "$DEST_DIR" ]]; then
  die "Thư mục đích đã tồn tại, từ chối ghi đè: $DEST_DIR"
fi

mkdir -p -m 700 "$BACKUP_ROOT_REAL"
mkdir -m 700 "$DEST_DIR"

cp -a "$VAULT_REAL/." "$DEST_DIR/"
chmod 700 "$DEST_DIR"

if [[ ! -f "$DEST_DIR/gocryptfs.conf" ]]; then
  die "Sao chép thiếu gocryptfs.conf tại đích: $DEST_DIR"
fi

echo "Đã sao lưu vault mã hóa vào: $DEST_DIR"
