#!/usr/bin/env bash
# export-for-teacher.sh [<commit>] [<out-dir>]
# Zip a clean copy of one commit for the teacher: tracked files only (git archive), minus .env, data/,
# office documents, assets-src and tests/qgen/kiem_tra (CC BY-NC-SA excerpts, not allowed in GPL 3 source); then gitleaks over the extracted contents. Never uploads anything.
# The zip is written to <out-dir> only after every check passed.
# Exit 0 = zip written and clean. Exit 1 = check failed (no zip written). Exit 2 = bad usage/missing tool.
set -euo pipefail

COMMIT="${1:-HEAD}"
OUT_DIR="${2:-$HOME/exports}"
command -v gitleaks >/dev/null || { echo "ERROR: gitleaks not found" >&2; exit 2; }
command -v python3 >/dev/null || { echo "ERROR: python3 not found" >&2; exit 2; }
SHA="$(git rev-parse --verify --short "$COMMIT^{commit}")" || { echo "ERROR: bad commit '$COMMIT'" >&2; exit 2; }
mkdir -p "$OUT_DIR"
ZIP="$OUT_DIR/focusdesk-$SHA.zip"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
TMPZIP="$WORK/out.zip"
CHK="$WORK/x"; mkdir -p "$CHK"

OFFICE_EXT=(doc docx docm dot dotx dotm xls xlsx xlsm xlsb xlt xltx xltm xla xlam ppt pptx pptm pot potx potm
            pps ppsx ppsm ppam sldx odt ods odp odg rtf pub vsd vsdx)
EXCLUDES=(
  ':(exclude,glob)**/.env' ':(exclude,glob)**/.env.*.local'
  ':(exclude)data' ':(exclude)assets-src' ':(exclude,glob)**/assets-src/**'
  ':(exclude)tests/qgen/kiem_tra' ':(exclude).office' ':(exclude).worktrees' ':(exclude).shots'
)
for e in "${OFFICE_EXT[@]}"; do EXCLUDES+=(":(exclude,glob,icase)**/*.$e"); done

git archive --format=zip --prefix="focusdesk-$SHA/" -o "$TMPZIP" "$COMMIT" -- . "${EXCLUDES[@]}"

python3 -I - "$TMPZIP" "$CHK" <<'PY'
import sys, zipfile
zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])
PY

if gitleaks detect --no-git --source "$CHK" --config "$(dirname "$0")/gitleaks-export.toml" --no-banner --redact >/dev/null 2>&1; then
  echo "gitleaks: PASS"
else
  echo "gitleaks: FAIL (no zip written); run gitleaks on the commit to see findings" >&2; exit 1
fi

if ! python3 -I - "$TMPZIP" "${OFFICE_EXT[*]}" <<'PY'
import sys, zipfile
names = zipfile.ZipFile(sys.argv[1]).namelist()
office = tuple("." + e for e in sys.argv[2].split())
bad = [n for n in names if "/data/" in n or n.endswith("/.env") or "assets-src" in n or "tests/qgen/kiem_tra/" in n or n.lower().endswith(office)]
if bad:
    print("ERROR: excluded paths present:", bad[:5]); sys.exit(1)
print(f"files: {len(names)}")
PY
then echo "ERROR: validation failed (no zip written)" >&2; exit 1; fi

mv "$TMPZIP" "$ZIP"
echo "zip: $ZIP  (not uploaded)"
