#!/usr/bin/env bash
# mpv-live-subtrans — One-line installer & updater for Linux / macOS
# License: MIT | Usage: curl -fsSL https://raw.githubusercontent.com/salem-m87/mpv-live-subtrans/main/install.sh | bash

set -euo pipefail

REPO_SLUG="salem-m87/mpv-live-subtrans"
MPV_DIR="${MPV_CONFIG_DIR:-$HOME/.config/mpv}"

echo "============================================================"
echo "  mpv-live-subtrans — Installer / Updater (Linux & macOS)"
echo "============================================================"
echo ""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dir) MPV_DIR="$2"; shift 2 ;;
    *) shift ;;
  esac
done

echo "Target mpv config directory: $MPV_DIR"

OLD_VER=""
if [[ -f "$MPV_DIR/scripts/llm-subtrans/subtrans.py" ]]; then
  OLD_VER="$(grep -oE '^VERSION = "[^"]+"' "$MPV_DIR/scripts/llm-subtrans/subtrans.py" | head -n 1 | cut -d'"' -f2 || true)"
  echo "  [i] Existing installation detected (v${OLD_VER:-unknown}) — updating while preserving your config."
fi

# 1. Check requirements
PY_BIN=""
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c 'import sys; assert sys.version_info >= (3, 8)' >/dev/null 2>&1; then
      PY_BIN="$cand"
      break
    fi
  fi
done

if [[ -n "$PY_BIN" ]]; then
  echo "  [OK] Python: $("$PY_BIN" --version 2>&1)"
else
  echo "  [!!] Python 3.8+ not found (required). Install python3 first."
fi

if command -v ffmpeg >/dev/null 2>&1; then
  echo "  [OK] FFmpeg found"
else
  echo "  [--] FFmpeg not found (optional; only needed for embedded MKV/MP4 tracks)"
fi

# 2. Fetch latest release zip (with redirect fallback if GitHub API is rate-limited)
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

echo ""
echo "Fetching latest release from GitHub..."
ZIP_URL=""
TAG_NAME=""
if API_JSON="$(curl -fsSL -H "User-Agent: mpv-live-subtrans-installer" "https://api.github.com/repos/$REPO_SLUG/releases/latest" 2>/dev/null)"; then
  ZIP_URL="$(echo "$API_JSON" | grep -oE '"browser_download_url":[[:space:]]*"[^"]+mpv-live-subtrans-[^"]+\.zip"' | head -n 1 | sed -E 's/.*"([^"]+)"$/\1/')"
  TAG_NAME="$(echo "$API_JSON" | grep -oE '"tag_name":[[:space:]]*"[^"]+"' | head -n 1 | sed -E 's/.*"([^"]+)"$/\1/')"
fi

if [[ -z "$ZIP_URL" ]]; then
  FINAL_URL="$(curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/$REPO_SLUG/releases/latest")"
  TAG_NAME="${FINAL_URL##*/}"
  ZIP_URL="https://github.com/$REPO_SLUG/releases/download/$TAG_NAME/mpv-live-subtrans-$TAG_NAME.zip"
fi

if [[ -z "$ZIP_URL" || -z "$TAG_NAME" ]]; then
  echo "Error: Could not resolve latest release zip URL." >&2
  exit 1
fi

echo "Downloading $TAG_NAME..."
curl -fsSL -H "User-Agent: mpv-live-subtrans-installer" "$ZIP_URL" -o "$TMP_DIR/release.zip"

# Verify SHA-256 checksum when published alongside the release archive (v2.1.0+)
SHA_URL="${ZIP_URL}.sha256"
if curl -fsSL -H "User-Agent: mpv-live-subtrans-installer" "$SHA_URL" -o "$TMP_DIR/release.zip.sha256" 2>/dev/null; then
  EXPECTED_SHA="$(grep -oE '[0-9a-fA-F]{64}' "$TMP_DIR/release.zip.sha256" | head -n 1 | tr '[:upper:]' '[:lower:]')"
  if [[ -z "$EXPECTED_SHA" ]]; then
    echo "Error: Invalid SHA-256 checksum format from $SHA_URL." >&2
    exit 1
  fi
  ACTUAL_SHA=""
  if command -v sha256sum >/dev/null 2>&1; then
    ACTUAL_SHA="$(sha256sum "$TMP_DIR/release.zip" | awk '{print tolower($1)}')"
  elif command -v shasum >/dev/null 2>&1; then
    ACTUAL_SHA="$(shasum -a 256 "$TMP_DIR/release.zip" | awk '{print tolower($1)}')"
  elif [[ -n "$PY_BIN" ]]; then
    ACTUAL_SHA="$("$PY_BIN" -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest().lower())' "$TMP_DIR/release.zip")"
  fi
  if [[ -n "$ACTUAL_SHA" && "$ACTUAL_SHA" != "$EXPECTED_SHA" ]]; then
    echo "Error: SHA-256 checksum mismatch for release archive! Expected $EXPECTED_SHA, got $ACTUAL_SHA." >&2
    exit 1
  fi
  echo "  [OK] Verified SHA-256 checksum ($EXPECTED_SHA)"
fi

mkdir -p "$MPV_DIR"
if [[ -n "$PY_BIN" ]]; then
  "$PY_BIN" - "$TMP_DIR/release.zip" "$MPV_DIR" <<'PY'
import os, pathlib, sys, zipfile
zip_p, dest_dir = sys.argv[1], os.path.realpath(sys.argv[2])
root_prefix = dest_dir.rstrip(os.sep) + os.sep
with zipfile.ZipFile(zip_p, "r") as zf:
    for info in zf.infolist():
        if info.is_dir():
            continue
        target = os.path.realpath(os.path.join(dest_dir, info.filename))
        if not target.startswith(root_prefix):
            raise SystemExit(f"Error: Unsafe archive path rejected: {info.filename}")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with zf.open(info, "r") as src, open(target, "wb") as dst:
            dst.write(src.read())
PY
elif command -v unzip >/dev/null 2>&1; then
  if unzip -Z1 "$TMP_DIR/release.zip" | grep -qE '(^/|^\.\./|/\.\./|/\.\.$)'; then
    echo "Error: Unsafe archive path rejected." >&2
    exit 1
  fi
  unzip -oq "$TMP_DIR/release.zip" -d "$MPV_DIR"
else
  echo "Error: Neither python3 nor unzip is available to extract release.zip." >&2
  exit 1
fi

CONF_PATH="$MPV_DIR/script-opts/llm_subtrans.conf"
EXAMPLE_PATH="$MPV_DIR/script-opts/llm_subtrans.conf.example"
if [[ ! -f "$CONF_PATH" && -f "$EXAMPLE_PATH" ]]; then
  cp "$EXAMPLE_PATH" "$CONF_PATH"
fi

# 3. Interactive API key setup when an interactive terminal is attached
if [[ -t 0 || -t 1 ]] && (exec </dev/tty) 2>/dev/null; then
  HAS_KEY=0
  if [[ -f "$CONF_PATH" ]] && grep -qE '^[[:space:]]*(api_key|api_key_file)[[:space:]]*=[[:space:]]*[^[:space:]]+' "$CONF_PATH"; then
    HAS_KEY=1
  fi
  echo ""
  if [[ "$HAS_KEY" -eq 1 ]]; then
    echo "An API key is already saved in $CONF_PATH (preserved automatically)."
    read -r -p "Press Enter to keep it, or paste a new Gemini API key to replace it: " NEW_KEY </dev/tty || true
  else
    echo "Get a free Gemini API key: https://aistudio.google.com/apikey"
    read -r -p "Paste your Gemini API key (or press Enter to set it later): " NEW_KEY </dev/tty || true
  fi
  NEW_KEY="${NEW_KEY#\"}"
  NEW_KEY="${NEW_KEY%\"}"
  NEW_KEY="${NEW_KEY#\'}"
  NEW_KEY="${NEW_KEY%\'}"
  if [[ -n "$NEW_KEY" ]]; then
    mkdir -p "$(dirname "$CONF_PATH")"
    if [[ -n "$PY_BIN" ]]; then
      SUBTRANS_NEW_KEY="$NEW_KEY" "$PY_BIN" - "$CONF_PATH" <<'PY'
import os, pathlib, re, sys
p = pathlib.Path(sys.argv[1])
key = os.environ.get("SUBTRANS_NEW_KEY", "")
lines = p.read_text(encoding="utf-8-sig").splitlines() if p.exists() else []
replaced = False
out = []
for ln in lines:
    if not replaced and re.match(r"^\s*api_key\s*=", ln):
        out.append(f"api_key={key}")
        replaced = True
    else:
        out.append(ln)
if not replaced:
    out.append(f"api_key={key}")
tmp = p.with_name(p.name + ".tmp")
tmp.write_text("\n".join(out) + "\n", encoding="utf-8")
os.replace(tmp, p)
PY
    else
      TMP_CONF="${CONF_PATH}.tmp"
      REPLACED=0
      : > "$TMP_CONF"
      if [[ -f "$CONF_PATH" ]]; then
        while IFS= read -r ln || [[ -n "$ln" ]]; do
          if [[ "$REPLACED" -eq 0 && "$ln" =~ ^[[:space:]]*api_key[[:space:]]*= ]]; then
            printf 'api_key=%s\n' "$NEW_KEY" >> "$TMP_CONF"
            REPLACED=1
          else
            printf '%s\n' "$ln" >> "$TMP_CONF"
          fi
        done < "$CONF_PATH"
      fi
      if [[ "$REPLACED" -eq 0 ]]; then
        printf 'api_key=%s\n' "$NEW_KEY" >> "$TMP_CONF"
      fi
      mv "$TMP_CONF" "$CONF_PATH"
    fi
    chmod 600 "$CONF_PATH" 2>/dev/null || true
    echo "  [OK] Saved API key to $CONF_PATH"
  fi
fi

echo ""
if [[ -n "$OLD_VER" ]]; then
  echo "Updated mpv-live-subtrans (v$OLD_VER -> $TAG_NAME) in $MPV_DIR"
else
  echo "Installed mpv-live-subtrans ($TAG_NAME) into $MPV_DIR"
fi
echo "Open any video in mpv and press Ctrl+t to start live translation!"
