# Changelog

All notable changes to **mpv-live-subtrans** are documented in this file.

## [v2.1.2] - 2027-01-02

### Stability, Security & Audit Hardening
- **ASS Dialogue & Sign Style Classification Fixes (`H1`, `H2`):**
  - Replaced substring `is_sign_style` matching in `_upgrade_ass_style_line()` with word-boundary & unambiguous-root patterns (`ASS_SIGN_STYLE_UNAMBIGUOUS_RE` + `ASS_SIGN_STYLE_BOUNDARY_RE`) excluding dialogue styles so common anime dialogue styles (`Default_Top`, `Main_Top`, `Top`, `Thoughts`, `Subtitle`, `Italicized`, `Shaded`, `Centered`) consistently receive the Arabic font under `ass_arabic_font=auto` while signs (`SignTop`, `Signs`, `OP_Romaji`, `Title`, `TS`) remain untouched.
  - Normalized `*Default` via `.lstrip("*")` in `AssDocument.from_ass_text()` and updated `ASS_DIALOGUE_STYLE_RE` so Aegisub `*Default` dialogue is never misclassified as a sign (preserving SDH stripping, `Actor` speaker hints, numeric lines, and preventing false dialogue deduplication).
- **Zero-Bypass Local `.ass`/`.ssa` Parsing in SRT Mode (`H5`):** Routed local `.ass`/`.ssa` files in `read_external_subtitle()` directly through `parse_ass_ssa_fallback()` instead of `ffmpeg -f srt -`, ensuring the 5-layer Blu-ray FX/drawing/symbol/sign-dedup filter always applies even when `output_format=srt`.
- **Hardened FFmpeg & Process Lifecycle (`H3`):** Unified `stream_ffmpeg_srt()` on `run_ffmpeg_text()` for non-blocking threaded pipe drain, `180s` timeout, `0.1s` cooperative `.cancel` polling, and Windows Job Object attachment; added a 150ms cooperative cancel window in `main.lua` before `abort_async_command` and preserved `.cancel` during `shutdown` teardown.
- **Resilient Smart Resume & Micro-Patch Guard (`H4`):** Automatically retries prior `fallback_seqs` when resuming from a `.partial` checkpoint instead of freezing failed cues in English, and caps micro-patching to `<= 16` missing cues (deferring large out-of-order stream drops cleanly to the next full batch).
- **Installer Supply-Chain Integrity & UX (`H6`, `M9`, `L5`):** Added `SHA-256` release archive verification in both `install.ps1` and `install.sh` plus Zip-Slip path validation in `install.sh`; fixed the false "Save Changes" dirty state in `install.ps1` when `uosc` is installed without the toolbar button yet; cleaned up `button:llm_subtrans` on uninstall; and fixed Arabic BiDi arrow rendering in `badge_update_avail`.
- **ASS Overrides, Windows `MAX_PATH`, `file-loaded` & Polish Fixes (`M1`, `M4`, `M7`, `M9`, `L1`–`L5`):**
  - Fixed bare ASS closing tag lookahead (`{\b}`, `{\u}`, `{\s}`), `{\r}` mid-line style reset closing open inline HTML tags, `\b700`/`\fe-1` override retention, compact atomic temp filenames + Windows `\\?\` long-path handling, `file-loaded` `.ar.ass` track detection & read-only cache precedence, 2-second slow-model `sub-reload` fallback, `stderr_tail` secret redaction in `main.lua`, and removed dead `_parse_json_line_with_glossary`.

### Arabic Typography, Glossary & Usability Upgrades
- **Default `ass_arabic_font=auto` + `WrapStyle: 2 -> 0` + Arabic Font-Size Calibration:** Made `ass_arabic_font=auto` the default (with `off`/`none`/`original` opt-out), automatically upgraded `WrapStyle: 2` to `WrapStyle: 0` in Arabic ASS output to prevent off-screen clipping, and calibrated Arabic font visual metrics (`Dubai ×1.14`, `Tajawal ×1.12`, etc.) when replacing non-Arabic dialogue fonts.
- **Preposition-Aware 46-Char Arabic Wrapping & BiDi Refinement:** Tightened `MAX_ARABIC_SINGLE_LINE_CHARS` to `46`, prevented breaking lines after Arabic prepositions/conjunctions/particles (`في`, `من`, `إلى`, `على`, `لا`, `يا`, etc.), placed `RLE+RLM...PDF` cleanly inside full-line ASS tags (including combined `{\b1\i1}...{\i0\b0}` blocks), fixed reversed leading punctuation on 2-line cues (`!يا إلهي.`) and leading-digit Arabic cues (`!100 مرة قلت لك`), and refined the Arabic system prompt for singular/dual/plural context, natural idioms, and organization memory.
- **Frequency + LRU Series Glossary + Reset Action (`uosc` & `script-binding`):** Upgraded `.glossary_*.json` to v3 with frequency+recency retention so core protagonists are never evicted by one-off side terms in long films/series, and added a one-click **"مسح مسرد المجلد الحالي (Glossary)"** button in `uosc` plus an optional unbound `script-binding` (`llm_subtrans/clear_glossary`) with OSD feedback backed by `subtrans.py --clear-glossary`.
- **Dual Batch Cap (`<= 120` Cues & `<= 3,500` Source Chars):** Bounded batches by both cue count and total source character length to eliminate truncation on dialogue-dense movies and documentaries.
- **Clean ASS `Alt+t` Guard & Automatic `Subs/` / `Subtitles/` Discovery:** Disabled Dual Subtitles (`Alt+t`) on ASS tracks with a clear OSD explanation (preventing overlapping ASS text) while keeping turn-off functional, and added automatic sibling `Subs/` and `Subtitles/` folder scanning when a local video has no embedded text subtitle track (e.g. Blu-ray PGS-only MKVs).

## [v2.1.1] - 2027-01-01

### Arabic ASS Engine & `libass` Typography Upgrades
- **Full Unicode BiDi Across Mid-Line Overrides (`Encoding = -1` & `\fe` Strip):** Upgraded translated Arabic ASS styles (and `AssDocument.from_cues()`) to `Encoding = -1` (`libass` full UAX #9 BiDi mode across style runs) and stripped inline `\fe<n>` overrides in Arabic mode. Fixes `libass` word-order reversal and punctuation collisions on mid-line `{\i1}`, `{\b1}`, `{\u1}`, and `{\c...}` tags (e.g. `ماذا؟ {\i1}أنا{\i0}؟`) while leaving untouched passthrough and symbol-font styles intact.
- **Zero Arabic Letter Disconnection (`Spacing = 0` & `\fsp` Strip):** Automatically zeroes non-zero `Spacing` on translated Arabic ASS styles (including `*Default`) and strips inline `\fsp` overrides when translating to Arabic so `libass` never breaks cursive Arabic letter joining, while preserving original `Spacing` and `\fsp` on untouched passthrough styles (`OP`/`ED`) and non-Arabic target languages.
- **Bare ASS Closing Tags (`{\i}`, `{\b}`, `{\u}`, `{\s}`):** Handled shorthand ASS style-reset closing tags used across Crunchyroll official ASS tracks, eliminating malformed nested `<i>...<i>...</i></i>` tags.
- **Symbol/Grunge Font & Letter-Less Sign Protection + Passthrough Style Font Guard:**
  - Added Layer-4.5 stateful symbol/dingbat/grunge font detection (`splatter`, `Split Splat`, `Wingdings`, `Webdings`, `Symbol`, `Zapf Dingbats`, `FontAwesome`, `Ornaments`, etc.) checking both inline `\fn`/`\r` overrides and `[V4+ Styles]` `Fontname` so decorative brush/icon glyphs pass through untouched (without dropping single-character CJK signs or mixed icon+text lines).
  - Passed letter-less positioned/sign elements (such as stretched divider lines `{\fscx3750}-` and pure numeric signs) through verbatim at zero LLM cost.
  - Restricted `ass_arabic_font` style font replacement strictly to actually translated styles (`is_translated`) so untouched passthrough ending/opening styles (e.g. `Ending_02`) keep their embedded custom Blu-ray fonts.
- **Reversed Leading Arabic Punctuation Fix & `Dubai` Font Priority:** Fixed LLM-emitted leading Arabic `!`/`؟`/`?!` marks in `polish_arabic_lines()` (preserving continuation ellipses `...`, standalone punctuation, and non-Arabic text), and added `Dubai` ahead of `Tahoma`/`Segoe UI`/`Arial` in `ARABIC_PREFERRED_FONTS`.
- **Expanded Automated Regression Suite:** Expanded Python/mpv automated tests to **61 tests** covering `Encoding = -1`, `Spacing = 0`, `\fsp`/`\fe` stripping, bare `{\i}` closing tags, symbol fonts, letter-less signs, passthrough style font preservation, and reversed leading Arabic punctuation, validated end-to-end against a 12-episode Blu-ray ASS season (`GJM` + `Crunchyroll`).

## [v2.1.0] - 2026-12-30

### Security & Stability
- **Fixed Checkpoint Fingerprint Bypass (`C1`):** When an existing `.partial` checkpoint fails SHA-256 fingerprint validation (source subtitle edited or `dest_lang` changed), `run_pipeline()` no longer falls back to timestamp-only matching against the stale output file; instead it safely backs up the old file to cache (`.bak`) and translates fresh.
- **Zero-Orphan FFmpeg Process Lifecycle (`H2`):** Replaced blocking `subprocess.run` in `run_ffmpeg_text()` with cancellable `Popen` + timeout polling, registered `SIGTERM`/`SIGINT`/`atexit` child cleanup handlers, attached child processes to a Windows `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` Job Object (`ctypes`), and added a synchronous `shutdown` event hook in `main.lua` so quitting `mpv` or cancelling mid-extraction leaves zero orphan `ffmpeg` processes or stale `.progress`/`.key` files.
- **Fatal Error Propagation in Micro-Patching (`H3`):** Distinguished `FatalAPIError` (auth `401`/`403`, invalid API key, SSL, daily quota exhaustion, persistent network outage) from empty single-cue LLM responses so `patch_missing_interior_cues()` never swallows fatal failures into untranslated source text.
- **Hardened CLI, Read-Only Folders, Config & Installer Security (`H4`, `H5`, `M1`–`M3`, `L1`–`L5`):**
  - Passed all `main.lua` → `subtrans.py` string/path arguments using `--flag=value` syntax so filenames starting with `-` never crash `argparse`.
  - Enforced `is_dir_writable(dir)` for write/retranslate operations even when a pre-existing `.ar.srt` exists inside a read-only video folder (falling back cleanly to `output_dir`).
  - Removed API key CLI argument exposure in `install.sh` (`ps aux` safe via env/bash), added `force=True` to `logging.basicConfig`, extended `SECRET_TOKEN_RE` for `?key=` / `x-goog-api-key`, moved ephemeral Windows `.key` files to user-private `%TEMP%`, closed `HTTPError` sockets cleanly (zero `ResourceWarning`), and made `persist_conf_key()` and HTTP subtitle cache writes atomic.
  - Upgraded `file_url_to_local_path()` for `file://localhost/...` and UNC paths, hardened Windows `ensure_directory()` against `%VAR%`/`^` metacharacters, and added double-press cancellation guard (`cancelling`).

### Performance & UX
- **Incremental Cached `AssDocument.render()` & Disk-Flush Throttling (`H1`):** Cached rendered dialogue slots in memory so repeated flushes on 55,000-line Blu-ray `.ass` files no longer stall SSE streaming; throttled mid-stream full-file writes to `1.0s` (and `.partial` writes to `3.0s`) while expanding Windows `os.replace` retry backoff to ~1.2s.
- **True Interruptible Live Seek (`H6`):** Checked `.seek` signals mid-stream during SSE reception, immediately aborting and closing the HTTP stream (`SeekInterruptError`) when the viewer jumps far from the active batch (preserving received cues, skipping micro-patch for the abandoned scene, and starting a fast batch at the new position), paired with race-safe `.seek` writes in `main.lua`.
- **Faster Time-To-First-Subtitle (TTFS) & Lighter `mpv`/`uosc` Loop (`M7`, `M8`):** Fast-polled IPC at `0.2s` until the first cue loads (then relaxed to `1.0s`), pre-warmed Python detection asynchronously after startup, shortened cache/IPC filenames to pure ASCII (`MAX_PATH` safe, with legacy `.partial` compatibility), and stopped calling `update_uosc_menu()` every second while the `uosc` menu is closed.

### Translation Quality & Arabic Engine
- **ASS Actor/Speaker Context, Gendered Glossary & 2-Cue Lookahead:** Passed non-generic ASS `Name` columns as optional `"s"` speaker hints in NDJSON, prompted compact `(م)`/`(ث)` gender tags in Arabic rolling glossaries, injected a 2-cue lookahead preview to improve split sentences across batch boundaries, and added an untranslated English echo guard in Arabic mode.
- **Arabic Typography, BiDi & NDJSON Hardening (`M4`–`M6`):**
  - Hardened `NDJSONStreamBuf` against `bool`/`float`/`dict` malformed fields, added multi-object/array/prose-prefix line recovery via `raw_decode()`, and split escaped `\n`/`\N` consistently in both SRT and ASS.
  - Fixed `polish_arabic_lines()` negative-number dash corruption (`<b>-10</b>`), normalized stray Persian `ک`/`ی` → `ك`/`ي`, extended Arabic punctuation rules after digits/parentheses, preserved multi-line/wrapped `<b>`/`<u>`/`<s>` in `AssDocument.render()`, eliminated duplicate `{\an8}` in SRT, isolated compound Latin/numeric tokens (`USB-C`, `C++`, `3:00 PM`) with `LRE...PDF`, and guarded duplicate-timestamp partial resume collisions.
  - Added `ass_arabic_font=auto` zero-dependency installed Arabic font auto-selection (Windows `winreg`, Linux `fc-list`, macOS font directories).

### Maintenance & CI/CD
- Removed ~190 lines of dead legacy v1 code (`run_translation_batches`, `take_cues`, `match_resumable_prefix`, `sanitize_ass_leading_overrides`, `ASS_LEADING_TAGS_RE`, `_parse_json_line`).
- Upgraded GitHub Actions workflows to Node 24 (`actions/checkout@v6`, `actions/setup-python@v6`, `softprops/action-gh-release@v3`), added Python `3.13`, `install.sh`/`install.ps1` syntax validation, and `.sha256` release checksums.

## [v2.0.5] - 2026-12-28

### Fixed
- **Arabic Trailing Punctuation in `libass` (`!`, `.`, `...`, `؟`, `)`):** Wrapped rendered Arabic subtitle lines in `RLE + RLM ... PDF` (`\u202b\u200f...\u202c`) in both `.ass` (`AssDocument.render`) and `.srt` (`format_rtl_aware_lines`), preventing `libass`/FriBidi from throwing trailing punctuation to the visual right side of Arabic lines (`!لا! بل خطئي أنا` → `لا! بل خطئي أنا!`).
- **Preserve Bracketed Anime Signs under `strip_sdh=yes`:** Scoped SDH stripping to spoken dialogue styles (`Default`, etc.) rather than positioned/typeset `Sign` events so visual signs like `[OPEN]` or `(Closed)` are translated instead of silently dropped.
- **Single-Digit Hex Alpha (`\alpha&H0&` / `\1a&H0&`):** Evaluated ASS hex alpha values numerically (`int(hex, 16) < 0xFF`) so lines fading back from `\alpha&HFF&` to single-digit `\alpha&H0&` are no longer skipped as invisible.
- **Preserve Literal Angle Brackets (`<Enter>`, `<Ctrl>`) & Unbalanced Inline Tags:** Narrowed `HTML_TAG_RE` to real subtitle formatting tags and restricted `<b>`/`<u>`/`<s>` → ASS override conversion to balanced tag pairs so literal `<Enter>` or stray `</b>` never gets corrupted.
- **ASS Filter Precision & Edge Cases:** Added `/` separator support to `ASS_KARAOKE_STYLE_RE` (`OP/ED`), tightened Layer-5 per-letter karaoke detection to avoid false positives on short 2-letter `Menu` labels (`OK`/`ON`/`NO`/`GO`), preserved leading `\p1...\p0` vector icons on hybrid icon+dialogue lines, retained `\pbo` baseline offset tags in leading overrides, and prevented deduplication of short `Default` dialogue lines.

### Improved
- **Cleaner, Faster-to-Scan `README.md`:** Collapsed Manual Installation, custom `input.conf`/`uosc` snippets, and the 20-option Configuration Table into `<details>` blocks across both Arabic and English sections.
- Expanded automated tests to **49 Python/mpv tests + 10 Lua behavioral suites**.

## [v2.0.4] - 2026-12-27

### Added & Improved
- **Blu-ray Anime ASS Engine (`subtrans.py`):**
  - **5-Layer Smart Passthrough Filter + Round-Trip `Comment:` Preservation:** Preserves `Comment:` events and skips non-dialogue effects untouched (keeping them in the final `.ar.ass` at zero LLM cost): (1) `Effect` column (`fx`, `Effector [fx]`, `karaoke`, `template`, `code`), (2) stateful `\p1..9` / `\p0` vector drawing scanner (excluding `\pbo`), (3) fully transparent `\alpha&HFF&` lines (unless animated via `\t(...)`), (4) karaoke tags (`\k`/`\kf`/`\ko`/`\kt`) & OP/ED/Romaji styles, and (5) automatic statistical detector for arbitrarily named per-letter karaoke styles.
  - **Frame-by-Frame Sign Deduplication:** Collapses multi-frame animated typeset signs (e.g., 100+ motion-tracked frames with unique `\pos`/`\frz`/`\t(...)`) into a single LLM translation request while restoring every frame's exact original transforms and timestamps — reducing typical Blu-ray anime fansub payloads by ~95–97% while keeping spoken `Default` dialogue never deduplicated.
  - **Balanced-Paren Override Tokenizer, Mid-Line Tag Masking & `libass #295` RTL:** Keeps nested `\t(...)` / `\clip(...)` tags intact, strips invisible `{comment}` brace blocks (`{=0}`, `{Kara Effector...}`), protects genuine mid-line overrides with collision-guarded placeholders (automatically simplifying per-letter color gradients so the LLM sees clean words), and guarantees `U+200F (RLM)` after every `\N` hard line break.
- **Native Arabic BiDi Formatting in `uosc` Menu & Live OSD (`main.lua`):** Wrapped Arabic UI titles, hints, footnotes, tooltips, and live OSD banners in `RLE/RLM...PDF` with `LRE...PDF` isolation for Latin tokens (`mpv-live-subtrans`, `Ctrl+t`, `Alt+t`, `SDH`), fixing inverted parentheses and overlapping text in `libass`.
- Expanded automated tests to **45 Python/mpv tests + 10 Lua behavioral suites**.

## [v2.0.3] - 2026-12-26

### Added
- **Modern Windows GUI Installer & Updater (`install.ps1`):** Zero-dependency dark-theme WPF desktop installer (bilingual Arabic RTL / English LTR) launched via one PowerShell line (`irm ... | iex`). Automatically locates standard or portable `mpv` folders (running process, registry, Scoop, common paths), detects saved API keys across `llm_subtrans.conf`, `mpv.conf`, and OS environment variables, checks/installs Python & FFmpeg via `winget`, manages the `uosc` toolbar button cleanly, and offers smart 4-state actions (*Install / Update / Save Changes locally / Reinstall*).
- **Linux & macOS One-Line Installer (`install.sh`):** Automatic release download (with GitHub redirect fallback), config preservation, and interactive API key setup (`curl -fsSL ... | bash`).

### Fixed
- **Load-order-safe `uosc` toolbar button (`button:llm_subtrans`):** Added `detect_uosc_on_disk()` fallback in `main.lua` (`~~/scripts/uosc` and `~~/scripts/uosc.lua`) triggered after startup, on `file-loaded`, and when opening the menu so `button:llm_subtrans` and `Ctrl+Shift+t` always activate even when `uosc` loads before `llm-subtrans` and its one-shot `uosc-version` broadcast was already sent.
- Expanded automated tests to **40 Python/mpv tests + 9 Lua behavioral suites**.

## [v2.0.2] - 2026-12-26

### Security
- **Zero raw-secret leakage in standalone CLI `stderr`:** Replaced the final uncaught `raise` in `main()` with `sys.exit(1)` after writing the redacted log traceback and redacted IPC `panic`, preventing Python's default excepthook from printing raw provider errors containing API keys to `stderr`.

### Fixed
- **Fast failure on Google `"Please pass a valid API key"` (`HTTP 400`):** Added `"valid api key"` and `"invalid api key"` matching so invalid Gemini API keys fail immediately (~1s) with `"مفتاح API غير صالح"` instead of rotating through the entire fallback chain.
- **SAMI (`.smi`) files with HTML comments (`<!-- ... -->`):** Checked `ffmpeg`-only subtitle formats (`<sami`, `<tt`, `.smi`, `.ttml`, `.sub`) before timestamp matching and tightened SRT/VTT detection to actual timestamp arrows (`HH:MM... --> HH:MM...`), preventing HTML comments from hijacking SAMI files into the SRT parser.
- **ASS HTML formatting & local `.srt/.vtt` content detection:** Converted `<b>`, `<u>`, and `<s>` tags to native ASS overrides (`{\b1}`, `{\u1}`, `{\s1}`) and stripped stray HTML tags in `AssDocument.render()`, and checked `looks_like_ass_text()` for local `.srt/.vtt` files too.
- **Cross-script `.srt` resume guard:** Rejected stale Arabic output cues when resuming with a non-Arabic target language (`dest_lang`), and refined all-cooldown recovery so only expired cooldown models re-enter the candidate list.
- Expanded automated tests to **40 Python/mpv tests + 8 Lua behavioral suites**.

## [v2.0.1] - 2026-12-25

### Fixed
- **Full-content checkpoint fingerprint (`N1`):** Upgraded sparse `.partial` checkpoints to v3 with a SHA-256 hash spanning every cue (`seq`, `time_line`, and source text) plus `dest_lang`, preventing stale resume restoration if an interior subtitle line or target language changed.
- **Safe `output_format=auto` ASS fallback & content-based ASS detection (`N2`, `N7`):** `looks_like_ass_text()` now inspects actual subtitle content instead of blindly trusting a `.ass` extension, and embedded ASS extraction failures under `auto` wrap fallback SRT cues via `AssDocument.from_cues()` so a `.ar.ass` output file is always valid ASS syntax.
- **Scoped glossary isolation (`N3`):** Included `dest_lang` in the glossary hash seed and isolated remote URLs (`http://`, `https://`, `edl://`) to per-URL scope so unrelated web streams or different target languages never cross-contaminate glossaries while local series folders keep automatic episode sharing.
- **Remote `.sub/.smi/.ttml` HTTP conversion via `ffmpeg` (`N4`):** HTTP subtitle links in `ffmpeg`-only formats now convert through a temporary file when `ffmpeg` is available and report a clear `ffmpeg` requirement error when absent.
- **Bare `{\p1}` ASS vector drawing detection & SRT fallback cleanup (`N10`):** Fixed `ASS_DRAWING_TAG_RE` to match bare `{\p1}` and `{\p1\an7}` (not only tags preceded by another override), and stripped non-`\an` ASS override tags in `parse_ass_ssa_fallback`.
- **Dynamic cooldown re-check, BOM-less UTF-16 Arabic, CLI `--base-url` inference, `persist_conf_key` BOM/spacing, and `--extra-prompt=` (`N5`, `N6`, `N8`, `N9`, `N11`):** Re-evaluates recovered primary models during retry waits, detects BOM-less UTF-16 pure/long Arabic text, prefers explicit `--base-url` host over `sk-` prefix in CLI mode, strips UTF-8 BOM and matches spaced `key = val` in Lua `persist_conf_key`, and passes `--extra-prompt=...` safely.
- Expanded automated tests to **36 Python/mpv tests + 8 Lua behavioral suites**.

## [v2.0.0] - 2026-12-25

### Added
- **Seek-Aware Live Priority & Automatic Backfill:** `main.lua` passes the viewer's current playback position (`--start-time-ms`) and live `seek` signals (`.seek`) to `subtrans.py`. Translation starts immediately from the scene you are watching forward, writes chronologically sorted cues atomically so `mpv` displays them within seconds, and automatically backfills earlier scenes in the background.
- **Sparse Smart Checkpoint & Resume (`.partial` JSON v2):** Persists out-of-order translated cues, source fingerprints, and `fallback_seqs` so interrupting and resuming works seamlessly across mid-movie seeks and preserves `untranslated_fallback_count` even on pre-completed runs.
- **Native ASS/SSA Auto Mode for Anime (`output_format=auto|srt|ass`):** Automatically outputs native `.ar.ass` when translating embedded or external `.ass`/`.ssa` tracks — preserving `[Script Info]`, `[V4+ Styles]` (with automatic `Encoding=0 -> 1` upgrade for Arabic `libass` shaping and optional `ass_arabic_font`), vector sign background drawings (`\p1`) with zero LLM token usage, and layout tags (`\pos`, `\move`, `\fad`, `\an`).
- **Zero-Call Folder-Scoped Series Glossary (`glossary_scope=folder|file|off`):** Automatically remembers recurring character names, transliterations, and grammatical gender across episodes in the same folder with zero extra API calls (stored cleanly in `output_dir` cache without cluttering video folders).
- **Smart Arabic Single-Line Wrapper:** Automatically splits overly long single-line Arabic dialogue cues (> 54 visible chars) into 2 balanced lines at natural word/punctuation boundaries while keeping `<i>...</i>` balanced and leaving `\pos`/`\move` ASS signs single-line.
- **Persistent `api_key_file` Option:** Safe file-path option for loading API keys without putting raw secrets on the `mpv` command line.
- **Comprehensive v2 Test & CI Suite:** Added Lua behavioral test suite (`tests/test_main_lua.lua` running on both `lua5.2` and `luajit`), real headless `mpv` E2E integration test with log-leak verification, Lua/Python/Config contract parity test (`21` → `31` Python tests + `7` Lua suites), `SECURITY.md`, and tag-triggered `.github/workflows/release.yml`.

### Security
- **Full Traceback Redaction (`H1`):** Replaced filter-only log scrubbing with `RedactingFormatter` so full Python exception tracebacks (`logging.exception` / `exc_info` / `stack_info`) in `subtrans.debug.log` and `stderr` never leak API keys.
- **CLI Key Hygiene (`H2`):** Removed the recommendation to pass raw keys via `--script-opts=llm_subtrans-api_key=...` (which `mpv` itself logs at startup under `--log-file`) in favor of `llm_subtrans.conf`, OS env vars, or `api_key_file`.

### Fixed & Improved
- **Smart Legacy Encoding Detection (`H3`):** Checked UTF-8/UTF-16 BOMs first, restricted BOM-less UTF-16 to NUL-striped byte streams, and added byte-adjacency linguistic scoring between `cp1256` (Arabic) and `cp1252` (Western European), fixing `Café` / `España` / `São Paulo` corruption.
- **Multilingual ISO 639-1/2 Target Track Exclusion (`H4`):** Added full 2-letter and 3-letter ISO codes (`spa`, `fre`/`fra`, `ger`/`deu`, `tur`, `rus`, `jpn`, `kor`, `zho`, `fas`, etc.) and English/native title matching in `main.lua` so non-Arabic target languages never select the target track itself as source.
- **Instant `429 RPM` Fallback Rotation & Cooldown Wait (`M3`, `M6`):** Hitting per-minute rate limits (`429 RPM`), model-specific `400/422`, or non-matching NDJSON IDs now rotates immediately to the next healthy fallback model (returning to primary once cooldown expires), and properly waits with a live OSD countdown when all models are in cooldown.
- **Source Overwrite Guard, Safe Cache `.bak`, & External Format Checks (`M1`, `M4`):** Blocked overwriting the active external source subtitle file, saved automatic `.bak` backups in `output_dir` before `--force-restart` overwrites pre-existing unmarked subtitles, cached remote HTTP subtitles on disk, eliminated mid-stream `ffmpeg` fallback duplication, and added a clear `ffmpeg` requirement error for `.sub/.smi/.ttml`.
- **Per-Run IPC Isolation, Load-Order-Safe `uosc` & Windows Python Sorting (`M2`, `M5`, `L1`–`L3`):** Isolated temporary IPC files by `run_id` (eliminating same-video restart race conditions), observed `user-data/uosc/version` alongside `uosc-version`, Unified `0.0.0.0` / `.local` endpoint detection, sorted `Python313 > Python39` numerically on Windows, and aligned double-press retranslate window to `4.0s`.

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
