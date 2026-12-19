# Changelog

All notable changes to **mpv-live-subtrans** are documented in this file.

## [v1.0.6] - 2026-12-20

### Security
- **Redacted IPC `panic` messages:** `subtrans.py` now resolves the active API key regardless of `debug_log` and passes fatal exception messages through `redact_secrets()` before writing `{"panic": ...}` to the IPC file.
- **POSIX permissions for `--key-file`:** `main.lua` now runs best-effort `chmod 600` on ephemeral `--key-file` files on non-Windows platforms.

### Fixed
- **MIT `LICENSE` bundled in release archive:** Release `.zip` packages now include `scripts/llm-subtrans/LICENSE` to satisfy MIT license distribution requirements without cluttering the root of `portable_config/`.
- **UTF-8 BOM handling in Lua `read_conf_api_key`:** Strips a leading UTF-8 BOM before reading `api_key` so key comparisons match Python's `utf-8-sig` behavior.
- **Unified `VERSION` & `User-Agent`:** Replaced hardcoded `mpv-live-subtrans/1.0` headers in `subtrans.py` with a single `VERSION = "1.0.6"` / `USER_AGENT` constant.
- Added a unit test covering IPC `panic` secret redaction and `USER_AGENT` version consistency (`20` → `21` passing tests).

## [v1.0.5] - 2026-12-20

### Fixed
- **Unified env var precedence between Lua and Python:** `subtrans.py` now checks `GEMINI_API_KEY` / `GOOGLE_API_KEY` before `OPENAI_API_KEY`, matching `main.lua` so having both variables set never sends an OpenAI key to the Gemini endpoint.
- **Restored `--script-opts=llm_subtrans-api_key=...` safely:** When an API key is passed via mpv CLI `--script-opts` (no `.conf` file or overriding `.conf`), `main.lua` writes it to a short-lived `--key-file` that `subtrans.py` reads once and deletes immediately — keeping `mpv --log-file` completely free of secrets.
- **Pre-flight HTTP redirect validation:** Added a strict `HTTPRedirectHandler` inside `fetch_http_subtitle` to reject redirects to non-HTTP(S) schemes *before* following them.
- **Broadened `400/422` `reasoning_effort` retry match:** Added `"unsupported"` alongside `"reasoning"`, `"thinking"`, `"unknown"`, and `"unrecognized"` when retrying without `reasoning_effort`.

## [v1.0.4] - 2026-12-19

### Added
- **HTTP/HTTPS external subtitle support:** Enabled downloading remote external subtitles directly via stdlib `urllib` (great for Stremio/Jellyfin/Plex streams), detecting format by `tr.codec` or content even when URLs lack a file extension, with 5 MB size cap, 20s timeout, HTML error page rejection, and non-HTTP redirect blocking.
- **Conservative Arabic readability polish (`polish_arabic=yes`):** Automatically converts `?`, `,`, `;` adjacent to Arabic letters into `؟`, `،`, `؛`, removes lone trailing periods (preserving `..`/`...`/decimals/URLs/HTML tags), and normalizes dialogue dash spacing (`- text`).
- **ASS vector drawing (`\p1`) filter:** Drops ASS/SSA vector drawing cues both in the built-in parser and after `ffmpeg` conversion (even when `strip_sdh=no`), saving tokens and preventing corrupted prompts.
- Expanded `tests/test_subtrans.py` from 13 to 20 passing tests.

### Improved
- **Upgraded System Prompt:** Added explicit quote-escaping (`\"`), concise screen-line target (`≤ 42 chars`), consistent personal-name transliteration into the target script, and target-conditional Arabic punctuation rules (keeping non-Arabic `dest_lang` prompts clean).
- **Unified `CONTEXT_WINDOW = 12`:** Replaced scattered `5`/`8` context slice limits so recent dialogue context consistently spans 12 cues.

### Fixed
- **OSD BiDi parentheses & punctuation:** Wrapped all `mp.osd_message` calls in `main.lua` through a shared `osd_ar()` helper with `U+200F (RLM)` marks so parentheses and checkmarks align properly.

## [v1.0.3] - 2026-12-19

### Security
- **Fixed API key & OS env leak in `mpv --log-file`:** Stopped passing `OPENAI_API_KEY` and `utils.get_env_list()` in `subprocess` `env` inside `main.lua`. `subtrans.py` now reads `api_key` directly via `--conf-path` (or inherits OS environment variables directly), so `mpv --log-file` never dumps your secret key or environment variables.

### Fixed
- **Completion OSD color flash:** Updated the periodic IPC timer in `main.lua` to render `phase == "done"` immediately in green (or amber when `untranslated_fallback_count > 0`) rather than briefly flashing white.

### Added
- Added a unit test verifying direct `--conf-path` credential loading (`13` → `14` passing tests).
- Added a `luac5.2 -p scripts/llm-subtrans/main.lua` syntax check job to GitHub Actions CI.

## [v1.0.2] - 2026-12-19

### Fixed
- **Lazy output creation:** Prevented leaving behind empty 0-byte `.ar.srt` or stale `.partial` files when translation fails or is cancelled before the first cue is written.
- **OSD BiDi checkmark alignment:** Added Unicode Right-to-Left Mark (`U+200F`) around Arabic OSD status lines in `main.lua` so `✓` and punctuation render cleanly beside the English `LLM SubTrans (Model)` prefix.
- **README version links & minimum mpv requirement:** Updated download links to point to `releases/latest` (instead of hardcoded `v1.0.0`), bumped documented minimum mpv version to `0.36+` (for `utils.get_env_list()`), and added an explicit privacy reminder never to attach `llm_subtrans.conf`.

### Improved
- **Two-tier Circuit Breaker:** Transient `500/502/503/504/529` errors now place a model into a temporary 180-second cooldown instead of blacklisting it for the entire session, allowing long films to recover the primary model once the outage passes. Permanent session exclusion remains for `PerDay` quota exhaustion and `404`.
- **Transparent fallback reporting:** When an interior cue cannot be recovered by micro-patching and keeps its original source text to preserve sync, the completion OSD and IPC payload now report the exact `untranslated_fallback_count`.
- **Cleaner release archive:** Release `.zip` packages now include only `scripts/` and `script-opts/` (no `README.md`/`LICENSE` dropped into the root of a user's `mpv` config folder).

### Added
- Expanded `tests/test_subtrans.py` from 9 to 13 tests covering temporary cooldown vs permanent `404`, early API error cleanup (no 0-byte `.srt`), `untranslated_fallback_count` reporting, and Smart Resume from truncated partial `.srt` tails.
- Added `.github/ISSUE_TEMPLATE/bug_report.yml` and this `CHANGELOG.md`.

## [v1.0.1] - 2026-12-18

### Added
- Added **`gemini-4-helium`** (and `gemini-helium`) to the default Gemini fallback chain and `MODEL_META`, with `reasoning_effort="low"` and a 60s timeout for fast streaming.
- Documented the full default Gemini fallback chain in `README.md`.

### Fixed
- Updated the GitHub Actions CI matrix for Ubuntu 26.04 (removed unavailable Python 3.8 on Ubuntu while keeping Python 3.8 coverage on Windows and macOS/Linux on 3.10/3.12).

## [v1.0.0] - 2026-12-18

### Added
- Initial stable release of `mpv-live-subtrans`: zero-dependency Python 3.8+ standard-library SSE engine + portable `mpv` Lua controller.
- 1-to-1 NDJSON ID-locking with interior missing-cue micro-patching.
- Pure-dialogue SDH filter (`--strip-sdh`) and clean dialogue track scoring (skipping PGS/VobSub bitmap tracks).
- Smart Checkpoint & Resume (`.partial` markers + timestamp validation + context restoration).
- Optional `uosc` button/menu integration, dual subtitles (`Alt+t`), default keybindings (`Ctrl+t`, `Alt+t`, `Ctrl+Shift+t`), and built-in SRT/VTT/ASS parsers when `ffmpeg` is absent.
- Optional sanitized diagnostic logging (`debug_log=yes`), `unittest` suite, GitHub Actions CI, bilingual `README.md`, and MIT license.
