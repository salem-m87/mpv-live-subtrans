-- mpv-live-subtrans — Live Streaming AI Subtitle Translator for mpv (main.lua)
-- Version: 2.1.2
-- License: MIT
--
-- Key v2 features:
--   1. Seek-Aware Live Priority: passes current `time-pos` and live `seek` signals to `subtrans.py`
--      so subtitles appear immediately at the current scene and backfill earlier scenes automatically.
--   2. Native ASS/SSA Auto Mode (`output_format=auto`): preserves anime styles, layers, vector signs,
--      and `\pos`/`\move` positioning automatically when translating `.ass`/`.ssa` sources.
--   3. Automatic Folder-Scoped Series Glossary (`glossary_scope=folder`): keeps character names and
--      grammatical gender consistent across episodes in the same folder with zero extra API calls.
--   4. Multilingual ISO 639-1/2 Track Scoring, Per-Run IPC Isolation, Pure-Dialogue SDH Filter,
--      Smart Sparse Resume, Live OSD, and Optional Load-Order-Safe uosc Integration.

local mp = require("mp")
local utils = require("mp.utils")
local msg = require("mp.msg")
local mp_options = require("mp.options")

local VERSION = "2.1.2"
local SCRIPT_NAME = mp.get_script_name() or "llm_subtrans"
local CONF_NAME = "llm_subtrans"

local GEMINI_DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
local GEMINI_DEFAULT_MODEL = "gemini-3-flash-preview"
local GEMINI_DEFAULT_FALLBACKS = "gemini-3-flash-preview,gemini-4-helium,gemini-3.1-flash-lite,gemini-3.1-flash-lite-preview,gemini-3.5-flash-lite,gemini-4-hydrogen"

local ENV_KEY_PRECEDENCE = {
    "LLM_SUBTRANS_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "GROQ_API_KEY",
}

local options = {
    dest_lang = "Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)",
    target_lang_code = "",
    api_key = "",
    api_key_file = "",
    model = "",
    fallback_models = "",
    base_url = "",
    python_bin = "",
    ffmpeg_bin = "",
    batch_size = 120,
    first_batch_size = 20,
    output_format = "auto",
    output_dir = "~~/cache/llm_subtrans_subtitles",
    save_next_to_video = true,
    strip_sdh = true,
    polish_arabic = true,
    glossary_scope = "folder",
    ass_arabic_font = "auto",
    extra_prompt = "",
    skip_env_check = false,
    debug_log = false,
}
mp_options.read_options(options, CONF_NAME)

local MODEL_META = {
    ["gemini-3-flash-preview"]        = { label = "Gemini 3 Flash", hint = "الأساسي المتوازن" },
    ["gemini-4-helium"]               = { label = "Gemini 4 Helium", hint = "جديد وسريع الاستجابة" },
    ["gemini-helium"]                 = { label = "Gemini Helium", hint = "جديد وسريع الاستجابة" },
    ["gemini-4-hydrogen"]             = { label = "Gemini 4 Hydrogen", hint = "قوي وسريع الاستجابة" },
    ["gemini-3.1-flash-lite"]         = { label = "Gemini 3.1 Flash-Lite", hint = "سريع ومستقر — حصة مرتفعة" },
    ["gemini-3.1-flash-lite-preview"] = { label = "Gemini 3.1 Flash-Lite Preview", hint = "سريع جداً — حصة إضافية" },
    ["gemini-3.5-flash-lite"]         = { label = "Gemini 3.5 Flash-Lite", hint = "سريع وحديث" },
    ["gemini-3.8-flash"]              = { label = "Gemini 3.8 Flash", hint = "تجريبي" },
    ["gemini-3.6-flash"]              = { label = "Gemini 3.6 Flash", hint = "تجريبي" },
    ["gpt-4o-mini"]                   = { label = "GPT-4o mini", hint = "OpenAI سريع ومتوازن" },
    ["gpt-4.1-mini"]                  = { label = "GPT-4.1 mini", hint = "OpenAI الجيل الأحدث" },
    ["deepseek-chat"]                 = { label = "DeepSeek Chat", hint = "DeepSeek V3" },
    ["llama-3.3-70b-versatile"]       = { label = "Llama 3.3 70B", hint = "Groq فائق السرعة" },
}

local TARGET_LANG_SPECS = {
    { code = "ar", iso = { "ar", "ara", "arabic" }, label = "العربية", patterns = { "arabic", "عرب", "فصحى" } },
    { code = "en", iso = { "en", "eng", "english" }, label = "English", patterns = { "english" } },
    { code = "es", iso = { "es", "spa", "spanish" }, label = "Español", patterns = { "spanish", "español", "espanol", "castellano" } },
    { code = "fr", iso = { "fr", "fre", "fra", "french" }, label = "Français", patterns = { "french", "français", "francais" } },
    { code = "de", iso = { "de", "ger", "deu", "german" }, label = "Deutsch", patterns = { "german", "deutsch" } },
    { code = "tr", iso = { "tr", "tur", "turkish" }, label = "Türkçe", patterns = { "turkish", "türkçe", "turkce" } },
    { code = "ru", iso = { "ru", "rus", "russian" }, label = "Русский", patterns = { "russian", "русский" } },
    { code = "pt", iso = { "pt", "por", "portuguese" }, label = "Português", patterns = { "portuguese", "português", "portugues" } },
    { code = "it", iso = { "it", "ita", "italian" }, label = "Italiano", patterns = { "italian", "italiano" } },
    { code = "ja", iso = { "ja", "jpn", "japanese" }, label = "日本語", patterns = { "japanese", "日本語" } },
    { code = "ko", iso = { "ko", "kor", "korean" }, label = "한국어", patterns = { "korean", "한국어" } },
    { code = "zh", iso = { "zh", "chi", "zho", "cmn", "chinese" }, label = "中文", patterns = { "chinese", "mandarin", "中文" } },
    { code = "fa", iso = { "fa", "per", "fas", "persian", "farsi" }, label = "فارسی", patterns = { "persian", "farsi", "فارس" } },
    { code = "hi", iso = { "hi", "hin", "hindi" }, label = "हिन्दी", patterns = { "hindi", "हिन्दी" } },
    { code = "id", iso = { "id", "ind", "indonesian" }, label = "Bahasa Indonesia", patterns = { "indonesian", "bahasa indonesia" } },
    { code = "nl", iso = { "nl", "dut", "nld", "dutch" }, label = "Nederlands", patterns = { "dutch", "nederlands" } },
    { code = "pl", iso = { "pl", "pol", "polish" }, label = "Polski", patterns = { "polish", "polski" } },
    { code = "uk", iso = { "uk", "ukr", "ukrainian" }, label = "Українська", patterns = { "ukrainian", "українська" } },
}

local IMAGE_SUB_CODECS = {
    hdmv_pgs_subtitle = true,
    pgssub = true,
    dvd_subtitle = true,
    dvdsub = true,
    dvb_subtitle = true,
    dvbsub = true,
    xsub = true,
}

local SUPPORTED_EXT_SUBS = {
    srt = true,
    ass = true,
    ssa = true,
    vtt = true,
    sub = true,
    smi = true,
    sami = true,
    ttml = true,
    dfxp = true,
}

local SUPPORTED_HTTP_SUB_CODECS = {
    subrip = true,
    srt = true,
    webvtt = true,
    vtt = true,
    ass = true,
    ssa = true,
    mov_text = true,
    text = true,
}

local ASS_COLOR_RED = "{\\c&H8899FF&}"
local ASS_COLOR_GREEN = "{\\c&H99FF88&}"
local ASS_COLOR_AMBER = "{\\c&H55CCFF&}"
local RLM_UTF8 = "\226\128\143" -- U+200F Right-to-Left Mark (Lua 5.1/LuaJIT safe)
local RLE_UTF8 = "\226\128\171" -- U+202B Right-to-Left Embedding (forces RTL base level in libass/uosc)
local LRE_UTF8 = "\226\128\170" -- U+202A Left-to-Right Embedding (isolates Latin tokens like Ctrl+t / v2.1.2)
local PDF_UTF8 = "\226\128\172" -- U+202C Pop Directional Formatting

local function rtl_ui(text)
    local s = tostring(text or "")
    if s == "" then return "" end
    return RLE_UTF8 .. RLM_UTF8 .. s .. PDF_UTF8
end

local function ltr_span(text)
    local s = tostring(text or "")
    if s == "" then return "" end
    return LRE_UTF8 .. s .. PDF_UTF8
end

local function osd_ar(msg_text, duration)
    mp.osd_message("LLM SubTrans: " .. rtl_ui(msg_text), duration or 3.5)
end

local function redact_secret_text(text)
    local s = tostring(text or "")
    if s == "" then return "" end
    s = s:gsub("Bearer%s+%S+", "Bearer [REDACTED]")
    s = s:gsub("AIza[%w_%-]+", "[REDACTED]")
    s = s:gsub("AQ%.[%w_%-%.]+", "[REDACTED]")
    s = s:gsub("sk%-[%w_%-]+", "[REDACTED]")
    s = s:gsub("gsk_[%w_%-]+", "[REDACTED]")
    return s
end

local function detect_is_windows()
    local platform = mp.get_property("platform")
    if platform then
        return platform == "windows"
    end
    if package.config and package.config:sub(1, 1) == "\\" then
        return true
    end
    return (os.getenv("OS") or ""):lower() == "windows_nt"
end

local IS_WINDOWS = detect_is_windows()

local running = false
local cancelling = false
local active_run_id = 0
local py_handle = nil
local active_timer = nil
local active_ipc_path = nil
local active_key_file_path = nil
local uosc_available = false
local uosc_menu_open = false
local last_pct_str = ""
local live_status_detail = ""
local source_sub_sid = nil
local active_translated_path = nil
local retranslate_confirm_until = 0
local cached_python_exec = nil
local cached_python_bin_opt = nil
local writable_dir_cache = {}

-- ---------------------------------------------------------------------------
-- Utility & Path Functions
-- ---------------------------------------------------------------------------

local function trim(s)
    return ((s or ""):match("^%s*(.-)%s*$"))
end

local function clean_secret(s)
    local v = trim(s)
    v = v:gsub('^"(.*)"$', "%1"):gsub("^'(.*)'$", "%1")
    return trim(v)
end

local function strip_utf8_bom(s)
    if s and s:sub(1, 3) == "\239\187\191" then
        return s:sub(4)
    end
    return s or ""
end

local function escape_ass_text(s)
    local txt = tostring(s or "")
    txt = txt:gsub("[\r\n]+", " ")
    txt = txt:gsub("\\", "\\\239\187\191")
    txt = txt:gsub("{", "\\{"):gsub("}", "\\}")
    return txt
end

local function escape_lua_pattern(s)
    return (s:gsub("([%^%$%(%)%%%.%[%]%*%+%-%?])", "%%%1"))
end

local function file_exists(path)
    if not path or path == "" then return false end
    local info = utils.file_info(path)
    return info ~= nil and info.is_file
end

local function dir_exists(path)
    if not path or path == "" then return false end
    local info = utils.file_info(path)
    return info ~= nil and info.is_dir
end

local function is_url(path)
    return path ~= nil and (path:match("^%a[%w+.-]+://") ~= nil)
end

local function file_url_to_local_path(url)
    if not url or not url:lower():match("^file://") then
        return url
    end
    local rest = url:sub(8)
    rest = rest:gsub("%%(%x%x)", function(hex)
        return string.char(tonumber(hex, 16))
    end)
    if IS_WINDOWS then
        -- Handle `file://localhost/C:/...`, `file:///C:/...`, and UNC `file://server/share/...`
        local local_host_rest = rest:match("^[Ll][Oo][Cc][Aa][Ll][Hh][Oo][Ss][Tt](/.*)$")
        if local_host_rest then
            rest = local_host_rest
        end
        if rest:match("^/+[A-Za-z]:") then
            rest = rest:gsub("^/+([A-Za-z]:)", "%1")
            rest = rest:gsub("/", "\\")
        elseif not rest:match("^/") and rest:match("^[^/\\]+/") then
            -- UNC path: `file://server/share/video.mkv` -> `\\server\share\video.mkv`
            rest = "\\\\" .. rest:gsub("/", "\\")
        else
            rest = rest:gsub("/", "\\")
        end
    else
        local local_host_rest = rest:match("^[Ll][Oo][Cc][Aa][Ll][Hh][Oo][Ss][Tt](/.*)$")
        if local_host_rest then
            rest = local_host_rest
        elseif not rest:match("^/") then
            rest = "/" .. rest
        end
    end
    return rest
end

local function resolve_local_path(path)
    if not path or path == "" then return "" end
    local local_p = file_url_to_local_path(path)
    if is_url(local_p) then
        return local_p
    end
    local ok, norm = pcall(mp.command_native, { "normalize-path", local_p })
    if ok and type(norm) == "string" and norm ~= "" then
        return norm
    end
    local wd = mp.get_property("working-directory") or ""
    if wd ~= "" then
        return utils.join_path(wd, local_p)
    end
    return local_p
end

local function normalize_path_for_compare(path)
    if not path or path == "" then return "" end
    local p = resolve_local_path(path):gsub("\\", "/")
    if IS_WINDOWS then
        p = p:lower()
    end
    return p
end

local function short_hash(str)
    local h = 5381
    for i = 1, #str do
        h = (h * 33 + str:byte(i)) % 4294967296
    end
    return string.format("%08x", h)
end

local function ensure_directory(dir_path)
    if not dir_path or dir_path == "" or dir_exists(dir_path) then
        return true
    end
    if IS_WINDOWS then
        local win_dir = dir_path:gsub("/", "\\")
        -- PowerShell single-quoted literal avoids `cmd.exe` `%VAR%`, `^`, and `&` expansion hazards (L4)
        local ps_escaped = win_dir:gsub("'", "''")
        mp.command_native({
            name = "subprocess",
            args = {
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "New-Item -ItemType Directory -Force -LiteralPath '" .. ps_escaped .. "' | Out-Null",
            },
            playback_only = false,
            capture_stdout = true,
            capture_stderr = true,
        })
        if dir_exists(dir_path) then
            return true
        end
        -- Fast fallback when PowerShell is unavailable (e.g. stripped environments)
        mp.command_native({
            name = "subprocess",
            args = { "cmd", "/d", "/c", "mkdir", win_dir },
            playback_only = false,
            capture_stdout = true,
            capture_stderr = true,
        })
        return dir_exists(dir_path)
    end
    mp.command_native({
        name = "subprocess",
        args = { "mkdir", "-p", dir_path },
        playback_only = false,
        capture_stdout = true,
        capture_stderr = true,
    })
    return dir_exists(dir_path)
end

local function is_dir_writable(dir_path)
    if not dir_path or dir_path == "" then return false end
    if writable_dir_cache[dir_path] ~= nil then
        return writable_dir_cache[dir_path]
    end
    if not dir_exists(dir_path) then
        writable_dir_cache[dir_path] = false
        return false
    end
    local probe = utils.join_path(dir_path, string.format(".mpv_subtrans_probe_%d_%d.tmp", os.time(), math.random(1000, 9999)))
    local f = io.open(probe, "wb")
    if f then
        f:close()
        os.remove(probe)
        writable_dir_cache[dir_path] = true
        return true
    end
    writable_dir_cache[dir_path] = false
    return false
end

local function read_key_from_file(path_opt)
    local raw_p = trim(path_opt)
    if raw_p == "" then return "" end
    local expanded = mp.command_native({ "expand-path", raw_p }) or raw_p
    local f = io.open(expanded, "rb")
    if not f then return "" end
    local content = strip_utf8_bom(f:read("*a") or "")
    f:close()
    return clean_secret(content)
end

-- ---------------------------------------------------------------------------
-- Language & Provider Auto-Detection (ISO 639-1 / ISO 639-2 / English & Native)
-- ---------------------------------------------------------------------------

local function infer_target_lang_spec()
    local explicit = trim(options.target_lang_code):lower()
    local d = (options.dest_lang or ""):lower()

    if explicit ~= "" then
        for _, entry in ipairs(TARGET_LANG_SPECS) do
            if entry.code == explicit then
                return entry
            end
            for _, iso_c in ipairs(entry.iso) do
                if iso_c == explicit then
                    return entry
                end
            end
        end
        return {
            code = explicit,
            iso = { explicit },
            label = explicit:upper(),
            patterns = { explicit },
        }
    end

    for _, entry in ipairs(TARGET_LANG_SPECS) do
        for _, pat in ipairs(entry.patterns) do
            if d:find(pat, 1, true) then
                return entry
            end
        end
    end
    return TARGET_LANG_SPECS[1]
end

local function infer_target_lang_info()
    local spec = infer_target_lang_spec()
    return spec.code, spec.label
end

local function is_local_endpoint(url)
    local u = trim(url or ""):lower()
    if u == "" then return false end
    local authority = u:match("^https?://([^/%?#]+)")
    if not authority then return false end
    local host
    if authority:sub(1, 1) == "[" then
        host = authority:match("^%[([^%]]+)%]") or ""
    else
        host = authority:match("^([^:]+)") or authority
    end
    return host == "localhost"
        or host == "127.0.0.1"
        or host == "0.0.0.0"
        or host == "::1"
        or host:match("%.local$") ~= nil
end

local function lookup_env_var(target_name)
    local direct = os.getenv(target_name)
    if direct and clean_secret(direct) ~= "" then
        return clean_secret(direct)
    end
    local upper_target = target_name:upper()
    for _, kv in ipairs(utils.get_env_list()) do
        local k, v = kv:match("^([^=]+)=(.*)$")
        if k and k:upper() == upper_target then
            local cleaned = clean_secret(v)
            if cleaned ~= "" then
                return cleaned
            end
        end
    end
    return ""
end

local function resolve_api_key_and_provider()
    local key = clean_secret(options.api_key)
    if key == "" then
        key = read_key_from_file(options.api_key_file)
    end
    local matched_env = ""
    if key == "" then
        for _, name in ipairs(ENV_KEY_PRECEDENCE) do
            local val = lookup_env_var(name)
            if val ~= "" then
                key = val
                matched_env = name
                break
            end
        end
    end

    local explicit_base = trim(options.base_url)
    local explicit_model = trim(options.model)
    local explicit_fallbacks = trim(options.fallback_models)

    if key == "" and is_local_endpoint(explicit_base) then
        key = "local"
    end

    local provider = "Gemini"
    local detected_base = GEMINI_DEFAULT_BASE_URL
    local detected_model = GEMINI_DEFAULT_MODEL

    local low_base = explicit_base:lower()
    if low_base ~= "" then
        if low_base:find("generativelanguage.googleapis.com", 1, true) then
            provider = "Gemini"
        elseif low_base:find("openrouter.ai", 1, true) then
            provider = "OpenRouter"
            detected_model = "google/gemini-2.5-flash"
        elseif low_base:find("groq.com", 1, true) then
            provider = "Groq"
            detected_model = "llama-3.3-70b-versatile"
        elseif low_base:find("deepseek.com", 1, true) then
            provider = "DeepSeek"
            detected_model = "deepseek-chat"
        elseif low_base:find("api.openai.com", 1, true) then
            provider = "OpenAI"
            detected_model = "gpt-4o-mini"
        elseif is_local_endpoint(low_base) then
            provider = "Local LLM"
            detected_model = "qwen2.5:7b"
        else
            provider = "OpenAI-Compatible"
            detected_model = "gpt-4o-mini"
        end
        detected_base = explicit_base
    elseif matched_env == "OPENROUTER_API_KEY" or key:match("^sk%-or%-") then
        provider = "OpenRouter"
        detected_base = "https://openrouter.ai/api/v1"
        detected_model = "google/gemini-2.5-flash"
    elseif matched_env == "GROQ_API_KEY" or key:match("^gsk_") then
        provider = "Groq"
        detected_base = "https://api.groq.com/openai/v1"
        detected_model = "llama-3.3-70b-versatile"
    elseif matched_env == "DEEPSEEK_API_KEY" then
        provider = "DeepSeek"
        detected_base = "https://api.deepseek.com/v1"
        detected_model = "deepseek-chat"
    elseif key:match("^sk%-") then
        provider = "OpenAI"
        detected_base = "https://api.openai.com/v1"
        detected_model = "gpt-4o-mini"
    end

    local effective_base = explicit_base ~= "" and explicit_base or detected_base
    local effective_model = explicit_model ~= "" and explicit_model or detected_model
    local effective_fallbacks = explicit_fallbacks
    if effective_fallbacks == "" and provider == "Gemini" then
        effective_fallbacks = GEMINI_DEFAULT_FALLBACKS
    end

    return {
        api_key = key,
        provider = provider,
        base_url = effective_base,
        model = effective_model,
        fallback_models = effective_fallbacks,
    }
end

local active_cfg = resolve_api_key_and_provider()
options.model = active_cfg.model

local function build_configured_models()
    active_cfg = resolve_api_key_and_provider()
    local list = {}
    local seen = {}
    local function add_id(id)
        id = trim(id)
        if id == "" or seen[id] then return end
        seen[id] = true
        local meta = MODEL_META[id]
        list[#list + 1] = {
            id = id,
            label = meta and meta.label or id,
            hint = meta and meta.hint or ("نموذج " .. active_cfg.provider),
        }
    end
    for raw in (active_cfg.fallback_models or ""):gmatch("[^,]+") do
        add_id(raw)
    end
    add_id(active_cfg.model)
    return list
end

local VERIFIED_MODELS = build_configured_models()

local function get_model_info(model_id)
    local target_id = (model_id and model_id ~= "") and model_id or active_cfg.model
    for i, m in ipairs(VERIFIED_MODELS) do
        if m.id == target_id then
            return m, i
        end
    end
    return { id = target_id, label = target_id, hint = "نموذج مخصّص" }, 1
end

local function persist_conf_key(key_name, new_val)
    local script_opts_dir = mp.command_native({ "expand-path", "~~/script-opts" })
    if not script_opts_dir or script_opts_dir == "" then return end
    ensure_directory(script_opts_dir)

    local conf_path = utils.join_path(script_opts_dir, CONF_NAME .. ".conf")
    local raw_content = ""
    local f = io.open(conf_path, "rb")
    if f then
        raw_content = f:read("*a") or ""
        f:close()
    end

    local eol = raw_content:find("\r\n", 1, true) and "\r\n" or "\n"
    local content = strip_utf8_bom(raw_content)
    local safe_key = escape_lua_pattern(key_name)
    local replacement_line = key_name .. "=" .. tostring(new_val)

    local lines = {}
    local replaced = false
    for line in (content .. "\n"):gmatch("(.-)\r?\n") do
        if not replaced and line:match("^%s*" .. safe_key .. "%s*=") then
            lines[#lines + 1] = replacement_line
            replaced = true
        else
            lines[#lines + 1] = line
        end
    end
    -- Remove trailing synthetic empty element if original content ended with newline
    if #lines > 0 and lines[#lines] == "" then
        lines[#lines] = nil
    end
    if not replaced then
        lines[#lines + 1] = replacement_line
    end

    local updated = table.concat(lines, eol) .. eol
    local tmp_path = conf_path .. ".tmp"
    local bak_path = conf_path .. ".bak"
    local out = io.open(tmp_path, "wb")
    if not out then
        return
    end
    local ok_write = out:write(updated)
    out:close()
    if not ok_write then
        os.remove(tmp_path)
        return
    end

    -- Atomic swap (POSIX `os.rename` overwrites directly; Windows swaps via `.bak` safely)
    if os.rename(tmp_path, conf_path) then
        return
    end
    os.remove(bak_path)
    local backed_up = file_exists(conf_path) and os.rename(conf_path, bak_path)
    if os.rename(tmp_path, conf_path) then
        if backed_up then
            os.remove(bak_path)
        end
    else
        if backed_up then
            os.rename(bak_path, conf_path)
        end
        os.remove(tmp_path)
    end
end

-- ---------------------------------------------------------------------------
-- Cross-Platform Python / uv & Environment Resolution
-- ---------------------------------------------------------------------------

local function parse_python_dir_version(dir_name)
    local digits = tostring(dir_name or ""):match("[Pp]ython(%d+)")
    if not digits or #digits < 2 then
        return 0, 0
    end
    local major = tonumber(digits:sub(1, 1)) or 0
    local minor = tonumber(digits:sub(2)) or 0
    return major, minor
end

local function sort_python_dirs_desc(entries)
    table.sort(entries, function(a, b)
        local maj_a, min_a = parse_python_dir_version(a)
        local maj_b, min_b = parse_python_dir_version(b)
        if maj_a ~= maj_b then
            return maj_a > maj_b
        end
        if min_a ~= min_b then
            return min_a > min_b
        end
        return tostring(a) > tostring(b)
    end)
    return entries
end

local function probe_python_candidate(bin)
    if not bin or bin == "" then
        return nil
    end
    local lower_bin = bin:lower()
    if lower_bin == "uv" or lower_bin:match("[/\\]uv$") or lower_bin:match("[/\\]uv%.exe$") then
        local ret = mp.command_native({
            name = "subprocess",
            args = { bin, "--version" },
            playback_only = false,
            capture_stdout = true,
            capture_stderr = true,
        })
        if ret and ret.status == 0 and (ret.stdout or ""):match("^uv ") then
            return { bin, "run", "--no-project" }
        end
        return nil
    end

    -- Resolve real sys.executable (bypasses Windows Store stubs AND unwraps `py.exe` wrapper!)
    local probe_code = "import sys; assert sys.version_info >= (3, 8); print(sys.executable)"
    local ret = mp.command_native({
        name = "subprocess",
        args = { bin, "-c", probe_code },
        playback_only = false,
        capture_stdout = true,
        capture_stderr = true,
    })
    if not ret or ret.status ~= 0 then
        return nil
    end
    local real_exe = trim((ret.stdout or ""):match("([^\r\n]+)") or "")
    if real_exe ~= "" and file_exists(real_exe) then
        return { real_exe, "-u" }
    end
    return { bin, "-u" }
end

local function build_python_candidates()
    local configured = trim(options.python_bin)
    if configured ~= "" then
        local expanded = mp.command_native({ "expand-path", configured }) or configured
        return { expanded, configured }
    end

    local list = {}
    local function add(c)
        if c and c ~= "" then
            list[#list + 1] = c
        end
    end

    if IS_WINDOWS then
        add("python")
        add("py")
        add("python3")
        add("uv")
        local local_app = os.getenv("LOCALAPPDATA") or ""
        local user_profile = os.getenv("USERPROFILE") or ""
        if local_app ~= "" then
            local py_root = utils.join_path(local_app, "Programs\\Python")
            local entries = utils.readdir(py_root, "dirs")
            if entries then
                sort_python_dirs_desc(entries)
                for _, d in ipairs(entries) do
                    local exe = utils.join_path(utils.join_path(py_root, d), "python.exe")
                    if file_exists(exe) then add(exe) end
                end
            end
        end
        if user_profile ~= "" then
            local scoop_py = utils.join_path(user_profile, "scoop\\shims\\python.exe")
            local cargo_uv = utils.join_path(user_profile, ".cargo\\bin\\uv.exe")
            local local_uv = utils.join_path(user_profile, ".local\\bin\\uv.exe")
            if file_exists(scoop_py) then add(scoop_py) end
            if file_exists(local_uv) then add(local_uv) end
            if file_exists(cargo_uv) then add(cargo_uv) end
        end
    else
        add("python3")
        add("python")
        add("uv")
        local home = os.getenv("HOME") or ""
        local unix_extras = {
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/usr/bin/python3",
            "/opt/homebrew/bin/uv",
            "/usr/local/bin/uv",
            home ~= "" and (home .. "/.local/bin/uv") or "",
            home ~= "" and (home .. "/.cargo/bin/uv") or "",
        }
        for _, p in ipairs(unix_extras) do
            if p ~= "" and file_exists(p) then
                add(p)
            end
        end
    end
    return list
end

local function prewarm_python_probe()
    if cached_python_exec ~= nil or options.skip_env_check then
        return
    end
    local cur_opt = trim(options.python_bin)
    local cands = build_python_candidates()
    local first_cand = cands[1]
    if not first_cand or first_cand == "" then
        return
    end
    local low = first_cand:lower()
    if low == "uv" or low:match("[/\\]uv$") or low:match("[/\\]uv%.exe$") then
        mp.command_native_async({
            name = "subprocess",
            args = { first_cand, "--version" },
            playback_only = false,
            capture_stdout = true,
            capture_stderr = true,
        }, function(ok, ret)
            if ok and ret and ret.status == 0 and (ret.stdout or ""):match("^uv ") then
                if cached_python_exec == nil and trim(options.python_bin) == cur_opt then
                    cached_python_exec = { first_cand, "run", "--no-project" }
                    cached_python_bin_opt = cur_opt
                end
            end
        end)
        return
    end
    local probe_code = "import sys; assert sys.version_info >= (3, 8); print(sys.executable)"
    mp.command_native_async({
        name = "subprocess",
        args = { first_cand, "-c", probe_code },
        playback_only = false,
        capture_stdout = true,
        capture_stderr = true,
    }, function(ok, ret)
        if not ok or not ret or ret.status ~= 0 then
            return
        end
        if cached_python_exec == nil and trim(options.python_bin) == cur_opt then
            local real_exe = trim((ret.stdout or ""):match("([^\r\n]+)") or "")
            if real_exe ~= "" and file_exists(real_exe) then
                cached_python_exec = { real_exe, "-u" }
            else
                cached_python_exec = { first_cand, "-u" }
            end
            cached_python_bin_opt = cur_opt
        end
    end)
end

local function get_python_exec_args()
    local cur_opt = trim(options.python_bin)
    if cached_python_exec and cached_python_bin_opt == cur_opt then
        local copy = {}
        for i, v in ipairs(cached_python_exec) do copy[i] = v end
        return copy
    end

    if options.skip_env_check and cur_opt ~= "" then
        local expanded = mp.command_native({ "expand-path", cur_opt }) or cur_opt
        local lower_bin = expanded:lower()
        if lower_bin == "uv" or lower_bin:match("[/\\]uv$") or lower_bin:match("[/\\]uv%.exe$") then
            cached_python_exec = { expanded, "run", "--no-project" }
        else
            cached_python_exec = { expanded, "-u" }
        end
        cached_python_bin_opt = cur_opt
        local copy = {}
        for i, v in ipairs(cached_python_exec) do copy[i] = v end
        return copy
    end

    for _, cand in ipairs(build_python_candidates()) do
        local resolved = probe_python_candidate(cand)
        if resolved then
            cached_python_exec = resolved
            cached_python_bin_opt = cur_opt
            local copy = {}
            for i, v in ipairs(resolved) do copy[i] = v end
            return copy
        end
    end
    return nil
end

-- ---------------------------------------------------------------------------
-- Track Discovery (Multilingual ISO 639-1/2 + Clean Dialogue Scoring + PGS Guard)
-- ---------------------------------------------------------------------------

local function is_target_lang_track(tr)
    local spec = infer_target_lang_spec()
    local l = trim(tr.lang or ""):lower()
    local t = (tr.title or ""):lower()
    local fn = (tr["external-filename"] or ""):lower()

    for _, iso_c in ipairs(spec.iso) do
        if l == iso_c or l:match("^" .. escape_lua_pattern(iso_c) .. "[%-_]") then
            return true
        end
        local esc = escape_lua_pattern(iso_c)
        if fn:match("%." .. esc .. "%.srt$") or fn:match("%." .. esc .. "%.ass$") or fn:match("%." .. esc .. "%.ssa$") then
            return true
        end
    end

    for _, pat in ipairs(spec.patterns) do
        local pat_low = pat:lower()
        if pat_low:match("^[a-z]+$") then
            if t:match("%f[%a]" .. escape_lua_pattern(pat_low) .. "%f[%A]") then
                return true
            end
        elseif t:find(pat_low, 1, true) then
            return true
        end
    end
    return false
end

local function is_image_sub(tr)
    return IMAGE_SUB_CODECS[(tr.codec or ""):lower()] == true
end

local function is_ass_source_track(tr)
    if not tr then return false end
    local codec = (tr.codec or ""):lower()
    if codec == "ass" or codec == "ssa" then
        return true
    end
    if tr.external and tr["external-filename"] then
        local fn = (tr["external-filename"]:match("^[^?#]+") or tr["external-filename"]):lower()
        if fn:match("%.ass$") or fn:match("%.ssa$") then
            return true
        end
    end
    return false
end

local function is_english_track(tr)
    local l = (tr.lang or ""):lower()
    local meta = ((tr.title or "") .. " " .. (tr["external-filename"] or "")):lower()
    return l == "en" or l == "eng" or l:match("^en%-") ~= nil
        or meta:find("english", 1, true) ~= nil
        or meta:match("%f[%a]eng%f[%A]") ~= nil
end

local function is_sdh_track(tr)
    if tr["hearing-impaired"] == true then
        return true
    end
    local meta = ((tr.title or "") .. " " .. (tr["external-filename"] or "")):lower()
    if meta:match("%f[%a]sdh%f[%A]") or meta:match("%f[%a]cc%f[%A]") or meta:find("hearing", 1, true) or meta:find("impaired", 1, true) then
        return true
    end
    return false
end

local function is_auxiliary_track(tr)
    if tr["forced"] == true then return true end
    local meta = ((tr.title or "") .. " " .. (tr["external-filename"] or "")):lower()
    return (meta:find("signs", 1, true) or meta:find("songs", 1, true) or meta:find("forced", 1, true) or meta:find("commentary", 1, true)) ~= nil
end

local function get_indexed_sub_tracks()
    local tracks = mp.get_property_native("track-list") or {}
    local subs = {}
    local embedded_idx = 0
    for _, tr in ipairs(tracks) do
        if tr.type == "sub" then
            if not tr.external then
                tr._embedded_sub_idx = embedded_idx
                embedded_idx = embedded_idx + 1
            else
                tr._embedded_sub_idx = -1
            end
            subs[#subs + 1] = tr
        end
    end
    return subs
end

local function describe_track(tr)
    local p = { "#" .. tostring(tr.id) }
    if tr.lang and tr.lang ~= "" then p[#p + 1] = "[" .. tr.lang:upper() .. "]" end
    if tr.title and tr.title ~= "" then
        p[#p + 1] = tr.title
    elseif tr.external and tr["external-filename"] then
        local _, name = utils.split_path(tr["external-filename"])
        p[#p + 1] = name
    else
        p[#p + 1] = is_sdh_track(tr) and "SDH" or "Dialogue"
    end
    if tr.codec then p[#p + 1] = "(" .. tr.codec .. ")" end
    return table.concat(p, " ")
end

local function score_source_track(tr, current_sid)
    if is_target_lang_track(tr) or is_image_sub(tr) then
        return -1000
    end
    local s = 0
    if is_english_track(tr) then
        s = s + 100
    elseif not tr.lang or tr.lang == "" or tr.lang == "und" then
        s = s + 40
    else
        s = s + 10
    end

    if is_auxiliary_track(tr) then
        s = s - 120
    end

    if options.strip_sdh and is_sdh_track(tr) then
        s = s - 45
    end

    if current_sid and tr.id == current_sid then
        s = s + 20
    end
    if tr.external then
        s = s + 5
    end
    return s
end

local function discover_sibling_folder_subtitle(raw_video_path)
    local resolved_video = resolve_local_path(raw_video_path or "")
    if resolved_video == "" or is_url(resolved_video) then
        return nil, nil
    end
    local vid_dir, vid_name = utils.split_path(resolved_video)
    if not vid_dir or vid_dir == "" then
        return nil, nil
    end
    local vid_stem = (vid_name or ""):gsub("%.[^%.]+$", "")
    local vid_stem_low = vid_stem:lower()

    local folder_names = { "Subs", "Subtitles", "subs", "subtitles" }
    local search_dirs = {}
    local seen_dirs = {}
    local function add_dir(d, rel_prefix)
        if not d or d == "" then return end
        local key = normalize_path_for_compare(d)
        if not seen_dirs[key] and dir_exists(d) then
            seen_dirs[key] = true
            search_dirs[#search_dirs + 1] = { path = d, label = rel_prefix }
        end
    end

    for _, fn in ipairs(folder_names) do
        local sub_root = utils.join_path(vid_dir, fn)
        add_dir(sub_root, fn)
        if vid_stem ~= "" then
            add_dir(utils.join_path(sub_root, vid_stem), fn .. "/" .. vid_stem)
        end
    end
    if #search_dirs == 0 then
        return nil, nil
    end

    local best_track = nil
    local best_score = -500
    local best_rel = nil
    local ext_to_codec = {
        srt = "subrip",
        ass = "ass",
        ssa = "ssa",
        vtt = "webvtt",
        sub = "sub",
        smi = "sami",
        sami = "sami",
        ttml = "ttml",
        dfxp = "ttml",
    }

    for _, entry in ipairs(search_dirs) do
        local files = utils.readdir(entry.path, "files")
        if type(files) == "table" then
            table.sort(files)
            for _, fname in ipairs(files) do
                local ext = (fname:match("%.([^%.\\/]+)$") or ""):lower()
                if SUPPORTED_EXT_SUBS[ext] then
                    local stem_no_ext = fname:gsub("%.[^%.]+$", "")
                    local low_name = stem_no_ext:lower()
                    local lang_hint = ""
                    local dot_lang = low_name:match("%.([a-z][a-z][a-z]?)$")
                    if dot_lang then
                        lang_hint = dot_lang
                    elseif low_name:find("english", 1, true) or low_name:match("[^a-z]eng$") or low_name:match("^eng[^a-z]") or low_name == "eng" then
                        lang_hint = "eng"
                    elseif low_name:find("arabic", 1, true) or low_name:match("[^a-z]ara$") or low_name == "ara" or low_name:match("[^a-z]ar$") then
                        lang_hint = "ar"
                    end
                    local full_path = utils.join_path(entry.path, fname)
                    local synth = {
                        id = -1,
                        type = "sub",
                        external = true,
                        ["external-filename"] = full_path,
                        codec = ext_to_codec[ext] or ext,
                        lang = lang_hint,
                        title = stem_no_ext,
                        _embedded_sub_idx = -1,
                        _auto_discovered_subs = true,
                    }
                    if not is_target_lang_track(synth) then
                        local sc = score_source_track(synth, nil)
                        if vid_stem_low ~= "" and low_name:find(vid_stem_low, 1, true) then
                            sc = sc + 60
                        end
                        if ext == "ass" or ext == "ssa" or ext == "srt" then
                            sc = sc + 10
                        end
                        if sc > best_score then
                            best_score = sc
                            best_track = synth
                            best_rel = entry.label .. "/" .. fname
                        end
                    end
                end
            end
        end
    end

    if best_track then
        return best_track, "تم اكتشاف ترجمة تلقائياً في مجلد " .. best_rel
    end
    return nil, nil
end

local function select_source_sub_track(preferred_sid)
    local subs = get_indexed_sub_tracks()
    if #subs == 0 then
        local sibling_tr, sibling_note = discover_sibling_folder_subtitle(mp.get_property("path"))
        if sibling_tr then
            return sibling_tr, sibling_note
        end
        return nil, "لا يوجد أي مسار ترجمة في هذا الفيديو"
    end

    if preferred_sid then
        for _, tr in ipairs(subs) do
            if tr.id == preferred_sid then
                if is_image_sub(tr) then
                    return nil, "المسار المحدد صوري (Blu-ray PGS/VobSub) ولا يمكن استخراجه كنص"
                end
                return tr, nil
            end
        end
    end

    local cur = mp.get_property_native("current-tracks/sub")
    local cur_sid = cur and cur.id or nil
    local saw_pgs = (cur and is_image_sub(cur)) or false

    if cur and not is_target_lang_track(cur) and not is_image_sub(cur) then
        if not (options.strip_sdh and is_sdh_track(cur)) and not is_auxiliary_track(cur) then
            for _, tr in ipairs(subs) do
                if tr.id == cur.id then
                    return tr, nil
                end
            end
        end
    end

    local best, best_score = nil, -500
    for _, tr in ipairs(subs) do
        if is_image_sub(tr) then
            saw_pgs = true
        end
        local sc = score_source_track(tr, cur_sid)
        if sc > best_score then
            best_score = sc
            best = tr
        end
    end

    if best then
        local info_note = nil
        if saw_pgs then
            info_note = "تم تجاوز المسار الصوري (PGS) واختيار مسار الحوار النصي تلقائياً"
        elseif cur and cur.id ~= best.id and is_sdh_track(cur) and not is_sdh_track(best) then
            info_note = "تم اختيار مسار الحوار الصافي تلقائياً بدلاً من مسار SDH"
        end
        return best, info_note
    end

    -- Fallback: scan sibling `Subs/` or `Subtitles/` folders when embedded tracks are PGS-only or target-lang only
    local sibling_tr, sibling_note = discover_sibling_folder_subtitle(mp.get_property("path"))
    if sibling_tr then
        return sibling_tr, sibling_note
    end

    if saw_pgs then
        return nil, "الفيلم يحتوي على ترجمة صورية فقط (Blu-ray PGS/VobSub) — أضف ملف .srt خارجي"
    end
    return nil, "لم يتم العثور على مسار ترجمة نصي مناسب للترجمة منه"
end

local function resolve_effective_output_format(sub_track)
    local fmt = trim(options.output_format):lower()
    if fmt == "ass" then
        return "ass"
    elseif fmt == "srt" then
        return "srt"
    end
    -- `auto` mode: output native `.ass` when source track is ASS/SSA, else `.srt`
    if sub_track and is_ass_source_track(sub_track) then
        return "ass"
    end
    return "srt"
end

local function compute_target_paths(sub_track, run_id, for_write)
    local cache_dir = mp.command_native({ "expand-path", options.output_dir })
    local base_no_ext = mp.get_property("filename/no-ext") or "translated"
    local safe_base = base_no_ext:gsub('[<>:"/\\|?*]', "_")
    local lang_code, _ = infer_target_lang_info()

    local effective_track = sub_track
    if effective_track == nil then
        effective_track = select_source_sub_track(nil)
    end
    local out_fmt = resolve_effective_output_format(effective_track)
    local ext_suffix = "." .. lang_code .. "." .. out_fmt

    local raw_video_path = mp.get_property("path") or ""
    local resolved_video = resolve_local_path(raw_video_path)
    local path_hash = short_hash(normalize_path_for_compare(resolved_video ~= "" and resolved_video or base_no_ext))

    -- Short ASCII cache stems prevent Windows MAX_PATH (260-char) overflows and Unicode path issues (M7)
    local run_tag = run_id and (".run_" .. tostring(run_id)) or ""
    local ipc_path = utils.join_path(cache_dir, "subtrans_" .. path_hash .. run_tag .. ".progress")
    local partial_path = utils.join_path(cache_dir, "subtrans_" .. path_hash .. "." .. out_fmt .. ".partial")
    -- Backwards-compatible lookup for legacy v2.0.x `.safe_base.hash.<fmt>.partial` checkpoints
    local legacy_v2_partial = utils.join_path(cache_dir, "." .. safe_base .. "." .. path_hash .. "." .. out_fmt .. ".partial")
    if not file_exists(partial_path) and file_exists(legacy_v2_partial) then
        partial_path = legacy_v2_partial
    end

    local out_path
    local cached_out = utils.join_path(cache_dir, safe_base .. "." .. path_hash .. ext_suffix)
    if options.save_next_to_video and resolved_video ~= "" and not is_url(resolved_video) then
        local dir, _ = utils.split_path(resolved_video)
        local candidate_out = utils.join_path(dir, base_no_ext .. ext_suffix)
        local dir_writable = is_dir_writable(dir)
        -- For write operations, require writable dir so read-only folders never crash (H5).
        -- For read operations on a read-only folder, prefer an existing cached translation if present
        -- (so retranslations written to cache are never shadowed by stale read-only subtitles) (M4).
        if dir_writable then
            out_path = candidate_out
        elseif (not for_write) and file_exists(candidate_out) and not file_exists(cached_out) then
            out_path = candidate_out
        else
            if for_write then
                msg.warn("Video directory is read-only; saving translated subtitle in cache:", cache_dir)
            end
            out_path = cached_out
        end
    else
        out_path = cached_out
    end

    -- When checking without an active source track, also recognize an existing `.ass` or `.srt` translation
    if sub_track == nil and trim(options.output_format):lower() == "auto" and not file_exists(out_path) then
        local alt_fmt = (out_fmt == "srt") and "ass" or "srt"
        local alt_suffix = "." .. lang_code .. "." .. alt_fmt
        local alt_partial = utils.join_path(cache_dir, "subtrans_" .. path_hash .. "." .. alt_fmt .. ".partial")
        local alt_legacy_v2 = utils.join_path(cache_dir, "." .. safe_base .. "." .. path_hash .. "." .. alt_fmt .. ".partial")
        if not file_exists(alt_partial) and file_exists(alt_legacy_v2) then
            alt_partial = alt_legacy_v2
        end
        if options.save_next_to_video and resolved_video ~= "" and not is_url(resolved_video) then
            local dir, _ = utils.split_path(resolved_video)
            local alt_candidate = utils.join_path(dir, base_no_ext .. alt_suffix)
            if file_exists(alt_candidate) and ((not for_write) or is_dir_writable(dir)) then
                return alt_candidate, ipc_path, alt_partial, alt_fmt
            end
        end
        local alt_cached = utils.join_path(cache_dir, safe_base .. "." .. path_hash .. alt_suffix)
        if file_exists(alt_cached) then
            return alt_cached, ipc_path, alt_partial, alt_fmt
        end
    end

    return out_path, ipc_path, partial_path, out_fmt
end

local function find_loaded_track_by_file(filepath)
    if not filepath then return nil end
    local target = normalize_path_for_compare(filepath)
    for _, tr in ipairs(get_indexed_sub_tracks()) do
        if tr.external and tr["external-filename"] and normalize_path_for_compare(tr["external-filename"]) == target then
            return tr.id
        end
    end
    return nil
end

local function write_cancel_signal(ipc_path)
    if not ipc_path or ipc_path == "" then return end
    local f = io.open(ipc_path .. ".cancel", "wb")
    if f then
        f:write("1")
        f:close()
    end
end

local function write_seek_signal(ipc_path, pos_ms)
    if not ipc_path or ipc_path == "" then return end
    local payload = tostring(math.max(0, math.floor(pos_ms or 0)))
    local tmp = ipc_path .. ".seek.tmp"
    local dst = ipc_path .. ".seek"
    local f = io.open(tmp, "wb")
    if f then
        f:write(payload)
        f:close()
        -- POSIX atomic overwrite first; on Windows replace safely without silently dropping seeks (H6)
        if os.rename(tmp, dst) then
            return
        end
        os.remove(dst)
        if os.rename(tmp, dst) then
            return
        end
        os.remove(tmp)
    end
    local direct = io.open(dst, "wb")
    if direct then
        direct:write(payload)
        direct:close()
    end
end

local function cleanup_ipc_files(ipc_path, key_file_path)
    if key_file_path and key_file_path ~= "" then
        os.remove(key_file_path)
    end
    if not ipc_path or ipc_path == "" then return end
    os.remove(ipc_path)
    os.remove(ipc_path .. ".tmp")
    os.remove(ipc_path .. ".cancel")
    os.remove(ipc_path .. ".key")
    os.remove(ipc_path .. ".seek")
    os.remove(ipc_path .. ".seek.tmp")
end

local function sweep_stale_run_ipc_files(cache_dir, keep_ipc_path)
    if not cache_dir or cache_dir == "" or not dir_exists(cache_dir) then return end
    local files = utils.readdir(cache_dir, "files")
    if not files then return end
    local keep_norm = keep_ipc_path and normalize_path_for_compare(keep_ipc_path) or ""
    for _, name in ipairs(files) do
        if name:match("%.run_%d+%.progress") then
            local full = utils.join_path(cache_dir, name)
            local full_norm = normalize_path_for_compare(full)
            if keep_norm == "" or (full_norm ~= keep_norm and not full_norm:find(keep_norm .. ".", 1, true)) then
                os.remove(full)
            end
        end
    end
end

local function read_conf_api_key(conf_path)
    if not conf_path or conf_path == "" then return "" end
    local f = io.open(conf_path, "rb")
    if not f then return "" end
    local content = strip_utf8_bom(f:read("*a") or "")
    f:close()
    for line in content:gmatch("[^\r\n]+") do
        local trimmed = trim(line)
        if trimmed ~= "" and trimmed:sub(1, 1) ~= "#" then
            local k, v = trimmed:match("^([^=]+)=(.*)$")
            if k then
                local key_low = trim(k):lower()
                if key_low == "api_key" then
                    local cleaned = clean_secret(v)
                    if cleaned ~= "" then return cleaned end
                elseif key_low == "api_key_file" then
                    local from_f = read_key_from_file(clean_secret(v))
                    if from_f ~= "" then return from_f end
                end
            end
        end
    end
    return ""
end

-- ---------------------------------------------------------------------------
-- uosc Button & Menu Integration (Load-Order Independent & Clean Without uosc)
-- ---------------------------------------------------------------------------

local update_uosc_menu -- forward declaration

local function update_uosc_button()
    if not uosc_available then return end
    local m = get_model_info(options.model)
    local lang_code, _ = infer_target_lang_info()
    local cur_sid = tonumber(mp.get_property("sid"))
    local tr_sid = active_translated_path and find_loaded_track_by_file(active_translated_path) or nil

    local btn = {
        icon = "translate",
        active = false,
        badge = nil,
        tooltip = rtl_ui("ترجمة الحوار الذكية (" .. ltr_span(m.label) .. ") [" .. ltr_span("Ctrl+t") .. "]"),
        command = "script-binding " .. SCRIPT_NAME .. "/open_menu",
    }

    if running then
        btn.active = true
        btn.badge = (last_pct_str ~= "" and last_pct_str) or "..."
        btn.tooltip = rtl_ui(
            live_status_detail ~= "" and live_status_detail or ("جاري بث الترجمة (" .. ltr_span(m.label) .. ")")
        )
    elseif tr_sid and cur_sid == tr_sid then
        btn.active = true
        btn.badge = lang_code:upper()
    end

    mp.commandv("script-message-to", "uosc", "set-button", CONF_NAME, utils.format_json(btn))
end

-- ---------------------------------------------------------------------------
-- Main Streaming Translation Controller (Seek-Aware + Smart Resume + Live IPC)
-- ---------------------------------------------------------------------------

local function get_legacy_partial_paths(partial_path, raw_video_path)
    local legacy_partial_path = (partial_path or ""):gsub("%.[a-z]+%.partial$", ".partial")
    local raw_vid = resolve_local_path(raw_video_path or mp.get_property("path") or "")
    local legacy_base = (mp.get_property("filename/no-ext") or "translated"):gsub('[<>:"/\\|?*]', "_")
    local legacy_hash = short_hash(normalize_path_for_compare(raw_vid ~= "" and raw_vid or legacy_base))
    local legacy_v1_cache = utils.join_path(
        mp.command_native({ "expand-path", options.output_dir }),
        "." .. legacy_base .. "." .. legacy_hash .. ".partial"
    )
    return legacy_partial_path, legacy_v1_cache
end

local function has_incomplete_partial(out_path, partial_path, raw_video_path)
    if not out_path or not file_exists(out_path) then
        return false
    end
    local legacy_partial_path, legacy_v1_cache = get_legacy_partial_paths(partial_path, raw_video_path)
    return file_exists(partial_path) or file_exists(legacy_partial_path) or file_exists(legacy_v1_cache)
end

local function cancel_active_translation()
    if not running then return end
    if cancelling then
        osd_ar("جاري إيقاف البث...", 1.5)
        return
    end
    cancelling = true
    if active_timer ~= nil then
        active_timer:kill()
        active_timer = nil
    end
    if active_ipc_path then
        write_cancel_signal(active_ipc_path)
    end
    local handle_to_abort = py_handle
    if handle_to_abort ~= nil then
        msg.info("Cancelling subtrans.py")
        -- Brief 150ms cooperative window lets subtrans.py flush its latest checkpoint & stop ffmpeg cleanly
        -- before hard process abort (H3).
        mp.add_timeout(0.15, function()
            if py_handle == handle_to_abort and handle_to_abort ~= nil then
                mp.abort_async_command(handle_to_abort)
            end
        end)
    end
end

local function llm_subtrans_translate(opts_override)
    opts_override = opts_override or {}

    if running then
        cancel_active_translation()
        return
    end

    local raw_video_path = mp.get_property("path")
    if not raw_video_path or raw_video_path == "" then
        osd_ar("لا يوجد فيديو قيد التشغيل", 3)
        return
    end

    active_cfg = resolve_api_key_and_provider()
    options.model = active_cfg.model
    VERIFIED_MODELS = build_configured_models()

    local lang_code, lang_label = infer_target_lang_info()
    local track_display_title = lang_label .. " (" .. active_cfg.provider .. " AI)"

    local video_url = resolve_local_path(raw_video_path)
    local pre_track = select_source_sub_track(opts_override.preferred_sid)
    local pre_out_path, _, pre_partial_path = compute_target_paths(pre_track, nil)
    -- Also check legacy v1/v2 `.partial` filenames so upgrading mid-movie resumes smoothly
    local legacy_partial_path, legacy_v1_cache = get_legacy_partial_paths(pre_partial_path, raw_video_path)
    local is_incomplete_partial = has_incomplete_partial(pre_out_path, pre_partial_path, raw_video_path)
    local force_restart = opts_override.force_restart == true

    if not force_restart and not opts_override.resume and file_exists(pre_out_path) and not is_incomplete_partial then
        -- Make sure the pre-existing file isn't the exact external source track we're translating FROM!
        local same_as_source = false
        if pre_track and pre_track.external and pre_track["external-filename"] then
            local ext_p = resolve_local_path(pre_track["external-filename"])
            if not is_url(ext_p) and normalize_path_for_compare(ext_p) == normalize_path_for_compare(pre_out_path) then
                same_as_source = true
            end
        end

        if not same_as_source then
            local loaded_id = find_loaded_track_by_file(pre_out_path)
            local cur_sid = tonumber(mp.get_property("sid"))
            if not loaded_id then
                mp.commandv("sub-add", pre_out_path, "select", track_display_title, lang_code)
                active_translated_path = pre_out_path
                update_uosc_button()
                osd_ar("تم تفعيل الترجمة المكتملة مسبقاً ✓", 3.5)
                return
            elseif cur_sid ~= loaded_id then
                mp.set_property_number("sid", loaded_id)
                active_translated_path = pre_out_path
                update_uosc_button()
                osd_ar("تم التبديل إلى الترجمة المحفوظة ✓", 3.5)
                return
            end

            local now = mp.get_time()
            if now > retranslate_confirm_until then
                retranslate_confirm_until = now + 4.0
                local m = get_model_info(options.model)
                osd_ar(
                    "الترجمة مكتملة ومفعّلة — اضغط Ctrl+t مجدداً خلال 4 ثوانٍ لإعادة ترجمتها من الصفر عبر " .. m.label,
                    4.0
                )
                return
            end
            retranslate_confirm_until = 0
            force_restart = true
        end
    end

    active_run_id = active_run_id + 1
    local my_run_id = active_run_id

    local sub_track, note_or_err = select_source_sub_track(opts_override.preferred_sid)
    local out_path, ipc_path, partial_path, out_fmt = compute_target_paths(sub_track, my_run_id, true)

    msg.info(
        string.format(
            "Starting LLM subtitle stream v%s (provider=%s, model=%s, format=%s, force_restart=%s, resume=%s)",
            VERSION,
            active_cfg.provider,
            active_cfg.model,
            out_fmt,
            tostring(force_restart),
            tostring(is_incomplete_partial)
        )
    )
    running = true
    cancelling = false
    active_ipc_path = ipc_path
    active_key_file_path = nil
    last_pct_str = "..."
    live_status_detail = is_incomplete_partial and not force_restart and "جاري استئناف الترجمة المتوقفة..." or "جاري التحضير..."
    update_uosc_button()
    update_uosc_menu()

    local ov = mp.create_osd_overlay("ass-events")
    local m_info = get_model_info(options.model)
    local active_model_label = m_info.label

    local function show(status_msg, color_prefix)
        if my_run_id ~= active_run_id then return end
        local c = color_prefix or ""
        local safe_label = escape_ass_text(active_model_label)
        local safe_msg = escape_ass_text(status_msg)
        ov.data = "{\\an7}{\\b1}{\\fs28}LLM SubTrans (" .. safe_label .. "){\\b0} - " .. c .. rtl_ui(safe_msg)
        ov:update()
    end

    local function remove_ov(delay_secs)
        if not delay_secs or delay_secs == 0 then
            ov:remove()
        else
            mp.add_timeout(delay_secs, function() ov:remove() end)
        end
    end
    show(live_status_detail)

    local my_key_file = nil
    local function finish_run(err_text, quiet)
        cleanup_ipc_files(ipc_path, my_key_file)
        if my_run_id ~= active_run_id then
            ov:remove()
            return
        end
        if quiet then
            remove_ov(0)
        elseif err_text ~= nil then
            msg.warn("Translate abort:", err_text)
            show(err_text, ASS_COLOR_RED)
            remove_ov(7)
        else
            remove_ov(3.5)
        end
        running = false
        cancelling = false
        py_handle = nil
        active_ipc_path = nil
        active_key_file_path = nil
        last_pct_str = ""
        live_status_detail = ""
        if active_timer ~= nil then
            active_timer:kill()
            active_timer = nil
        end
        update_uosc_button()
        update_uosc_menu()
    end

    if active_cfg.api_key == "" then
        return finish_run(
            "مفتاح API غير مضبوط — أضف api_key في script-opts/llm_subtrans.conf أو عيّن متغير البيئة GEMINI_API_KEY"
        )
    end

    local py_args = get_python_exec_args()
    if py_args == nil then
        return finish_run("لم يتم العثور على Python 3.8+ (ثبّت Python أو حدّد python_bin في llm_subtrans.conf)")
    end

    if sub_track == nil then
        return finish_run(note_or_err or "لم يتم العثور على مسار ترجمة نصي")
    end
    source_sub_sid = sub_track.id
    msg.info("Selected source subtitle track #" .. tostring(sub_track.id), describe_track(sub_track))

    local ext_sub_url = ""
    if sub_track.external then
        ext_sub_url = resolve_local_path(sub_track["external-filename"] or "")
        if is_url(ext_sub_url) then
            if not ext_sub_url:lower():match("^https?://") then
                return finish_run("بروتوكول الترجمة الخارجية غير مدعوم — يُدعم الملف المحلي أو روابط HTTP/HTTPS فقط")
            end
            local codec = (sub_track.codec or ""):lower()
            local url_path = ext_sub_url:match("^[^?#]+") or ext_sub_url
            local ext = (url_path:match("%.([^%.\\/]+)$") or ""):lower()
            if codec ~= "" and not SUPPORTED_HTTP_SUB_CODECS[codec] and not SUPPORTED_EXT_SUBS[ext] then
                return finish_run("صيغة الترجمة الشبكية غير مدعومة: " .. codec)
            end
        else
            if normalize_path_for_compare(ext_sub_url) == normalize_path_for_compare(out_path) then
                return finish_run(
                    "لا يمكن حفظ الترجمة فوق ملف المصدر نفسه — اختر مسار مصدر مختلف أو غيّر لغة الهدف"
                )
            end
            local ext = (ext_sub_url:match("%.([^%.\\/]+)$") or ""):lower()
            if not SUPPORTED_EXT_SUBS[ext] then
                return finish_run("صيغة ملف الترجمة الخارجي غير مدعومة: ." .. tostring(ext))
            end
        end
    elseif video_url:match("^edl://") or video_url:match("^memory://") then
        return finish_run("بث edl/yt-dlp الداخلي لا يدعم استخراج مسار مدمج عبر ffmpeg — استخدم ملف فيديو محلي أو ملف ترجمة خارجي")
    end

    local script_dir = mp.get_script_directory()
    if script_dir == nil then
        return finish_run("يجب تثبيت السكربت داخل مجلد فرعي مثل scripts/llm-subtrans/")
    end
    local py_script = utils.join_path(script_dir, "subtrans.py")
    if not file_exists(py_script) then
        return finish_run("ملف subtrans.py غير موجود بجوار main.lua")
    end

    local cache_dir = mp.command_native({ "expand-path", options.output_dir })
    if cache_dir and cache_dir ~= "" then
        ensure_directory(cache_dir)
        sweep_stale_run_ipc_files(cache_dir, ipc_path)
    end
    cleanup_ipc_files(ipc_path)

    local function read_ipc_json()
        local f = io.open(ipc_path, "rb")
        if f == nil then return nil end
        local raw = f:read("*a")
        f:close()
        if not raw or raw == "" then return nil end
        return utils.parse_json(raw)
    end

    if note_or_err then
        show(note_or_err)
    end

    active_translated_path = out_path
    local ffmpeg_opt = trim(options.ffmpeg_bin)
    if ffmpeg_opt ~= "" then
        ffmpeg_opt = mp.command_native({ "expand-path", ffmpeg_opt }) or ffmpeg_opt
    end

    local cur_time_pos = tonumber(mp.get_property_native("time-pos")) or 0
    local start_time_ms = math.max(0, math.floor(cur_time_pos * 1000))
    local glossary_scope = trim(options.glossary_scope):lower()
    if glossary_scope ~= "folder" and glossary_scope ~= "file" and glossary_scope ~= "off" then
        glossary_scope = "folder"
    end

    local tail_args = {
        py_script,
        "--model=" .. active_cfg.model,
        "--fallback-models=" .. active_cfg.fallback_models,
        "--base-url=" .. active_cfg.base_url,
        "--ffmpeg-bin=" .. ffmpeg_opt,
        "--video-url=" .. video_url,
        "--subtitle-url=" .. ext_sub_url,
        "--sub-track-id=" .. tostring(sub_track._embedded_sub_idx >= 0 and sub_track._embedded_sub_idx or 0),
        "--ff-index=" .. tostring(sub_track["ff-index"] or -1),
        "--sub-codec=" .. tostring(sub_track.codec or ""),
        "--batch-size=" .. tostring(options.batch_size),
        "--first-batch-size=" .. tostring(options.first_batch_size),
        "--dest-lang=" .. options.dest_lang,
        "--extra-prompt=" .. tostring(options.extra_prompt or ""),
        "--output-path=" .. out_path,
        "--output-format=" .. out_fmt,
        "--ipc-path=" .. ipc_path,
        "--checkpoint-path=" .. partial_path,
        "--start-time-ms=" .. tostring(start_time_ms),
        "--glossary-scope=" .. glossary_scope,
        "--ass-arabic-font=" .. trim(options.ass_arabic_font),
        "--strip-sdh=" .. (options.strip_sdh and "yes" or "no"),
        "--polish-arabic=" .. (options.polish_arabic and "yes" or "no"),
    }
    if force_restart then
        tail_args[#tail_args + 1] = "--force-restart"
    end
    if options.debug_log and cache_dir and cache_dir ~= "" then
        tail_args[#tail_args + 1] = "--debug-log=" .. utils.join_path(cache_dir, "subtrans.debug.log")
    end

    local conf_path = mp.command_native({ "expand-path", "~~/script-opts/" .. CONF_NAME .. ".conf" })
    local conf_has_file = conf_path and file_exists(conf_path)
    if conf_has_file then
        tail_args[#tail_args + 1] = "--conf-path=" .. conf_path
    end

    local key_file_opt = trim(options.api_key_file)
    if key_file_opt ~= "" then
        local expanded_kf = mp.command_native({ "expand-path", key_file_opt }) or key_file_opt
        tail_args[#tail_args + 1] = "--api-key-file=" .. expanded_kf
    end

    -- Fallback ephemeral `--key-file` if `options.api_key` differs from `.conf`
    -- Prefer user-private `%TEMP%` on Windows so portable folders never hold temporary keys (M2)
    local opt_key = clean_secret(options.api_key)
    if opt_key ~= "" then
        local conf_key = conf_has_file and read_conf_api_key(conf_path) or ""
        if opt_key ~= conf_key then
            local key_file_path = ipc_path .. ".key"
            if IS_WINDOWS then
                local win_tmp = os.getenv("TEMP") or os.getenv("LOCALAPPDATA") or ""
                if win_tmp ~= "" and dir_exists(win_tmp) then
                    key_file_path = utils.join_path(
                        win_tmp,
                        string.format("mpv_subtrans_%d_%d.key", os.time(), my_run_id)
                    )
                end
            end
            local kf = io.open(key_file_path, "wb")
            if kf then
                kf:write(opt_key)
                kf:close()
                if not IS_WINDOWS then
                    pcall(function()
                        mp.command_native({
                            name = "subprocess",
                            args = { "chmod", "600", key_file_path },
                            playback_only = false,
                            capture_stdout = false,
                            capture_stderr = false,
                        })
                    end)
                end
                my_key_file = key_file_path
                active_key_file_path = key_file_path
                tail_args[#tail_args + 1] = "--key-file=" .. key_file_path
            end
        end
    end
    for _, v in ipairs(tail_args) do
        table.insert(py_args, v)
    end

    msg.debug("Execute", utils.format_json(py_args))

    py_handle = mp.command_native_async({
        name = "subprocess",
        args = py_args,
        playback_only = false,
        capture_stderr = true,
    }, function(success, result, err)
        if my_run_id ~= active_run_id then
            ov:remove()
            cleanup_ipc_files(ipc_path, my_key_file)
            return
        end
        if not success then
            return finish_run("تعذّر تشغيل المحرك: " .. tostring(err))
        end
        local was_cancelled = (result and result.killed_by_us) or file_exists(ipc_path .. ".cancel")
        if was_cancelled then
            show("تم إيقاف البث مؤقتاً (محفوظ للاستئناف لاحقاً بـ Ctrl+t)", ASS_COLOR_AMBER)
            return finish_run()
        end
        if not result or result.status ~= 0 then
            local st = read_ipc_json()
            local panic = st and st["panic"] or nil
            if panic then
                return finish_run(panic)
            end
            local stderr_tail = redact_secret_text((result and result.stderr or ""):match("([^\r\n]+)%s*$") or "")
            return finish_run("توقف المحرك (" .. tostring(result and result.status) .. ") " .. stderr_tail)
        end

        -- Clean up any legacy v1 `.partial` marker if present on 100% completion
        os.remove(legacy_partial_path)
        os.remove(legacy_v1_cache)

        local existing_id = find_loaded_track_by_file(out_path)
        if existing_id then
            if tonumber(mp.get_property("sid")) ~= existing_id then
                mp.set_property_number("sid", existing_id)
            end
            mp.commandv("sub-reload", tostring(existing_id))
        elseif file_exists(out_path) then
            mp.commandv("sub-add", out_path, "select", track_display_title, lang_code)
        end
        local final_state = read_ipc_json()
        local fb_count = final_state and tonumber(final_state["untranslated_fallback_count"]) or 0
        if fb_count > 0 then
            show("اكتملت الترجمة (" .. tostring(fb_count) .. " سطر بقي بنصه الأصلي للحفاظ على التزامن)", ASS_COLOR_AMBER)
        else
            show("اكتملت ترجمة الحوار بالكامل ✓", ASS_COLOR_GREEN)
        end
        finish_run()
    end)

    local FAST_CHECK_INTERVAL_SECS = 0.2
    local STEADY_CHECK_INTERVAL_SECS = 1.0
    local last_reload_done = 0
    local last_reload_time = mp.get_time()
    local relaxed_to_steady = false

    local function poll_ipc_progress()
        if my_run_id ~= active_run_id then return end
        local progress = read_ipc_json()
        if not progress or progress["panic"] then
            return
        end

        if progress["active_model"] and progress["active_model"] ~= "" then
            active_model_label = get_model_info(progress["active_model"]).label
        end

        local cur_seq = tonumber(progress["last_seq"]) or 0
        local done_count = tonumber(progress["done_count"]) or cur_seq
        local total_count = tonumber(progress["total_count"]) or 0
        local phase = progress["phase"] or "streaming"
        local status_ar = progress["status_ar"] or ""

        -- Reload monotonically based on `done_count` (or every 2s on slow models) so BOTH forward seek & backfill reload live!
        if done_count > last_reload_done then
            local now_t = mp.get_time()
            local loaded_id = find_loaded_track_by_file(out_path)
            if not loaded_id and file_exists(out_path) then
                msg.info("Activating streamed translated subtitle:", out_path)
                mp.commandv("sub-add", out_path, "select", track_display_title, lang_code)
                last_reload_done = done_count
                last_reload_time = now_t
            elseif loaded_id and ((done_count - last_reload_done >= 4) or ((now_t - last_reload_time) >= 2.0) or phase ~= "streaming") then
                mp.commandv("sub-reload", tostring(loaded_id))
                last_reload_done = done_count
                last_reload_time = now_t
            end

            -- Once first cue is loaded on screen, relax fast 0.2s TTFS polling to steady 1.0s
            if not relaxed_to_steady and last_reload_done > 0 and active_timer ~= nil then
                relaxed_to_steady = true
                active_timer:kill()
                active_timer = mp.add_periodic_timer(STEADY_CHECK_INTERVAL_SECS, poll_ipc_progress)
            end
        end

        local pct_prefix = ""
        if total_count > 0 and done_count > 0 then
            local pct = math.min(99, math.max(1, math.floor((done_count / total_count) * 100)))
            if phase == "done" then pct = 100 end
            last_pct_str = string.format("%d%%", pct)
            pct_prefix = last_pct_str .. " | "
        elseif cur_seq > 0 then
            local total_sec = mp.get_property_native("duration/full", nil) or mp.get_property_native("duration", nil)
            local ts_pair = progress["last_timestamp_millis"]
            local pos_sec = (type(ts_pair) == "table" and ts_pair[2]) and (ts_pair[2] / 1000) or 0
            if total_sec and total_sec > 0 and pos_sec > 0 then
                local pct = math.min(99, math.max(1, math.floor((pos_sec / total_sec) * 100)))
                last_pct_str = string.format("%d%%", pct)
                pct_prefix = last_pct_str .. " | "
            else
                last_pct_str = tostring(cur_seq)
                pct_prefix = "السطر " .. tostring(cur_seq) .. " | "
            end
        end

        local display_line = pct_prefix .. (status_ar ~= "" and status_ar or "جاري البث...")
        live_status_detail = display_line

        if phase == "done" then
            local fb = tonumber(progress["untranslated_fallback_count"]) or 0
            show(display_line, fb > 0 and ASS_COLOR_AMBER or ASS_COLOR_GREEN)
        elseif phase == "cooldown" or phase == "fallback" or phase == "patching" then
            show(display_line, ASS_COLOR_AMBER)
        else
            show(display_line)
        end

        update_uosc_button()
        update_uosc_menu()
    end

    active_timer = mp.add_periodic_timer(FAST_CHECK_INTERVAL_SECS, poll_ipc_progress)
end

-- ---------------------------------------------------------------------------
-- Dual Subtitles, SDH Filter Toggle & Model Switcher
-- ---------------------------------------------------------------------------

local function is_current_context_ass(sub_track)
    local cur_sub = mp.get_property_native("current-tracks/sub")
    if cur_sub and is_ass_source_track(cur_sub) then
        return true
    end
    if active_translated_path and active_translated_path:lower():match("%.ass$") then
        return true
    end
    local tr = sub_track or select_source_sub_track(nil)
    if tr and resolve_effective_output_format(tr) == "ass" then
        return true
    end
    return trim(options.output_format):lower() == "ass"
end

local function toggle_dual_subtitles()
    local sec = mp.get_property("secondary-sid")
    if sec and sec ~= "no" then
        mp.set_property("secondary-sid", "no")
        osd_ar("تم إيقاف الترجمة المزدوجة", 3)
        update_uosc_menu()
        return
    end

    local tr = select_source_sub_track(nil)
    if is_current_context_ass(tr) then
        osd_ar("الترجمة المزدوجة (Alt+t) غير مدعومة مع صيغة ASS لتجنّب تراكب النصوص — استعمل وضع SRT عند الحاجة", 4.5)
        update_uosc_menu()
        return
    end

    local src_id = source_sub_sid
    if not src_id or src_id < 0 then
        if tr and tr.id and tr.id > 0 then
            src_id = tr.id
        end
    end

    local cur_sid = tonumber(mp.get_property("sid"))
    if not src_id or src_id < 0 then
        osd_ar("لا يوجد مسار مصدر مدمج لتفعيله كترجمة ثانوية", 3.5)
        return
    end
    if src_id == cur_sid then
        osd_ar("مسار المصدر معروض حالياً؛ ابدأ الترجمة أولاً بـ Ctrl+t", 3.5)
        return
    end

    mp.set_property_number("secondary-sid", src_id)
    osd_ar("تم تفعيل الترجمة المزدوجة (المترجمة بالأسفل + المصدر بالأعلى)", 3.5)
    update_uosc_menu()
end

local function clear_current_glossary()
    local raw_video_path = mp.get_property("path") or ""
    if raw_video_path == "" then
        osd_ar("لا يوجد فيديو قيد التشغيل لتحديد مجلد المسرد", 3)
        return
    end
    local py_args = get_python_exec_args()
    if py_args == nil then
        osd_ar("تعذّر العثور على Python 3.8+ لمسح المسرد", 3.5)
        return
    end
    local script_dir = mp.get_script_directory()
    if not script_dir then return end
    local py_script = utils.join_path(script_dir, "subtrans.py")
    local tr = select_source_sub_track(nil)
    local out_path, ipc_path = compute_target_paths(tr, nil, false)
    local video_url = resolve_local_path(raw_video_path)
    local ext_sub_url = (tr and tr.external) and resolve_local_path(tr["external-filename"] or "") or ""
    local scope = trim(options.glossary_scope):lower()
    if scope ~= "folder" and scope ~= "file" and scope ~= "off" then
        scope = "folder"
    end
    if scope == "off" then
        osd_ar("المسرد التلقائي مطفأ حالياً (glossary_scope=off)", 3)
        return
    end
    local args = {}
    for _, v in ipairs(py_args) do args[#args + 1] = v end
    args[#args + 1] = py_script
    args[#args + 1] = "--clear-glossary"
    args[#args + 1] = "--video-url=" .. video_url
    args[#args + 1] = "--subtitle-url=" .. ext_sub_url
    args[#args + 1] = "--output-path=" .. (out_path or "")
    args[#args + 1] = "--ipc-path=" .. (ipc_path or "")
    args[#args + 1] = "--dest-lang=" .. options.dest_lang
    args[#args + 1] = "--glossary-scope=" .. scope

    mp.command_native_async({
        name = "subprocess",
        args = args,
        playback_only = false,
        capture_stdout = true,
        capture_stderr = true,
    }, function(ok, res)
        if not ok or not res or res.status ~= 0 then
            osd_ar("تعذّر مسح مسرد المجلد الحالي", 3.5)
            return
        end
        local out_txt = trim(res.stdout or "")
        if out_txt:find("CLEARED", 1, true) then
            osd_ar("تم مسح مسرد المجلد الحالي بنجاح ✓", 3.5)
        else
            osd_ar("لا يوجد مسرد محفوظ لهذا المجلد حالياً", 3)
        end
    end)
end

local function toggle_strip_sdh()
    options.strip_sdh = not options.strip_sdh
    persist_conf_key("strip_sdh", options.strip_sdh and "yes" or "no")
    osd_ar(
        options.strip_sdh
            and "تم تفعيل تنقية الحوار الصافي (إزالة [يتنهد] والمؤثرات SDH)"
            or "تم إيقاف تنقية SDH (ترجمة كافة الأوصاف الصوتية)",
        3.5
    )
    update_uosc_menu()
end

local function switch_model(new_model_id)
    options.model = new_model_id
    active_cfg = resolve_api_key_and_provider()
    VERIFIED_MODELS = build_configured_models()
    persist_conf_key("model", new_model_id)
    local m = get_model_info(new_model_id)
    osd_ar("تم اختيار نموذج " .. m.label .. " — " .. m.hint, 3.5)
    update_uosc_button()
    update_uosc_menu()
end

local function cycle_verified_model()
    VERIFIED_MODELS = build_configured_models()
    if #VERIFIED_MODELS == 0 then return end
    local _, idx = get_model_info(options.model)
    local next_idx = (idx % #VERIFIED_MODELS) + 1
    switch_model(VERIFIED_MODELS[next_idx].id)
end

-- ---------------------------------------------------------------------------
-- uosc Menu Builder & Callback (Clean & Minimalist Layout)
-- ---------------------------------------------------------------------------

local function build_uosc_menu()
    active_cfg = resolve_api_key_and_provider()
    VERIFIED_MODELS = build_configured_models()
    local m = get_model_info(options.model)
    local _, lang_label = infer_target_lang_info()
    local items = {}

    if running then
        items[#items + 1] = {
            title = rtl_ui("إيقاف البث مؤقتاً (" .. ltr_span("Ctrl+t") .. ")"),
            hint = rtl_ui(live_status_detail ~= "" and live_status_detail or "قيد العمل"),
            icon = "stop_circle",
            active = true,
            value = { "action", "cancel" },
        }
    else
        local tr = select_source_sub_track(nil)
        local out_path, _, partial_path, out_fmt = compute_target_paths(tr, nil)
        local has_out = out_path and file_exists(out_path)
        local is_partial = has_incomplete_partial(out_path, partial_path, mp.get_property("path"))
        local fmt_badge = (out_fmt == "ass") and "ASS" or "SRT"

        if is_partial then
            items[#items + 1] = {
                title = rtl_ui("استئناف الترجمة المتوقفة (" .. ltr_span("Smart Resume · " .. fmt_badge) .. ")"),
                hint = tr and describe_track(tr) or "Ctrl+t",
                icon = "play_circle_outline",
                bold = true,
                active = true,
                value = { "action", "resume" },
            }
            items[#items + 1] = {
                title = rtl_ui("إعادة الترجمة من الصفر (" .. ltr_span(m.label) .. ")"),
                hint = rtl_ui("مسح الجزء السابق"),
                icon = "refresh",
                value = { "action", "force_start" },
            }
        else
            items[#items + 1] = {
                title = rtl_ui("ترجمة الحوار إلى " .. lang_label .. " (" .. ltr_span("Live " .. fmt_badge) .. ")"),
                hint = tr and describe_track(tr) or "Ctrl+t",
                icon = "auto_awesome",
                bold = true,
                value = { "action", "start" },
            }
            if has_out then
                items[#items + 1] = {
                    title = rtl_ui("إعادة ترجمة الفيديو من الصفر (" .. ltr_span(m.label) .. ")"),
                    hint = rtl_ui("استبدال الترجمة المحفوظة"),
                    icon = "refresh",
                    value = { "action", "force_start" },
                }
            end
        end
    end

    local dual_active = (mp.get_property("secondary-sid") or "no") ~= "no"
    local ass_ctx = is_current_context_ass(nil)
    items[#items + 1] = {
        title = rtl_ui("الترجمة المزدوجة (المترجمة بالأسفل + المصدر بالأعلى)"),
        hint = rtl_ui(
            dual_active and ("مفعّلة (" .. ltr_span("Alt+t") .. ")")
                or (ass_ctx and ("غير متاح مع " .. ltr_span("ASS") .. " (" .. ltr_span("Alt+t") .. ")") or ("مطفأة (" .. ltr_span("Alt+t") .. ")"))
        ),
        icon = "subtitles",
        active = dual_active,
        muted = (not dual_active) and ass_ctx,
        keep_open = true,
        value = { "action", "dual" },
    }

    items[#items + 1] = {
        title = rtl_ui("الحوار الصافي فقط (إزالة [يتنهد] و(يهمس) ومؤثرات " .. ltr_span("SDH") .. ")"),
        hint = rtl_ui(options.strip_sdh and "مفعّل ✓" or "مطفأ"),
        icon = options.strip_sdh and "check_circle" or "radio_button_unchecked",
        active = options.strip_sdh,
        keep_open = true,
        separator = (trim(options.glossary_scope):lower() == "off") or running,
        value = { "action", "toggle_sdh" },
    }

    if trim(options.glossary_scope):lower() ~= "off" and not running then
        items[#items + 1] = {
            title = rtl_ui("مسح مسرد المجلد الحالي (" .. ltr_span("Glossary") .. ")"),
            hint = rtl_ui("إعادة ضبط أسماء الشخصيات"),
            icon = "delete_sweep",
            keep_open = true,
            separator = true,
            value = { "action", "clear_glossary" },
        }
    end

    items[#items + 1] = {
        title = rtl_ui("النماذج المتاحة (" .. ltr_span(active_cfg.provider) .. "):"),
        selectable = false,
        muted = true,
        italic = true,
    }

    for _, mod in ipairs(VERIFIED_MODELS) do
        local selected = (mod.id == active_cfg.model)
        items[#items + 1] = {
            title = mod.label,
            hint = rtl_ui(mod.hint),
            icon = selected and "radio_button_checked" or "radio_button_unchecked",
            active = selected,
            keep_open = true,
            value = { "model", mod.id },
        }
    end

    local candidates = {}
    for _, tr in ipairs(get_indexed_sub_tracks()) do
        if not is_target_lang_track(tr) and not is_image_sub(tr) then
            candidates[#candidates + 1] = tr
        end
    end
    if #candidates > 1 and not running then
        local sub_items = {}
        for _, tr in ipairs(candidates) do
            local tag = tr.external and "خارجي"
                or (is_sdh_track(tr) and ("مدمج " .. ltr_span("SDH")) or "مدمج حوار صافي")
            sub_items[#sub_items + 1] = {
                title = describe_track(tr),
                hint = rtl_ui(tag),
                icon = "translate",
                value = { "track", tr.id },
            }
        end
        items[#items + 1] = {
            title = rtl_ui("اختيار مسار مصدر محدد للترجمة منه"),
            hint = rtl_ui(tostring(#candidates) .. " مسارات"),
            separator = true,
            items = sub_items,
        }
    end

    return {
        type = "llm_subtrans_menu",
        title = rtl_ui("ترجمة الأفلام بالذكاء الاصطناعي (" .. ltr_span("mpv-live-subtrans v" .. VERSION) .. ")"),
        footnote = rtl_ui(
            ltr_span("Ctrl+t") .. " بدء/إيقاف  |  " .. ltr_span("Alt+t") .. " ترجمة مزدوجة  |  " .. ltr_span("Ctrl+Shift+t") .. " هذه القائمة"
        ),
        search_style = "disabled",
        callback = { SCRIPT_NAME, "uosc-callback" },
        on_close = { SCRIPT_NAME, "uosc-menu-closed" },
        items = items,
    }
end

update_uosc_menu = function()
    if not uosc_available or not uosc_menu_open then return end
    mp.commandv("script-message-to", "uosc", "update-menu", utils.format_json(build_uosc_menu()))
end

local function detect_uosc_on_disk()
    local uosc_dir = mp.command_native({ "expand-path", "~~/scripts/uosc" })
    if uosc_dir and dir_exists(uosc_dir) then
        return true
    end
    local uosc_file = mp.command_native({ "expand-path", "~~/scripts/uosc.lua" })
    if uosc_file and file_exists(uosc_file) then
        return true
    end
    return false
end

local function activate_uosc_integration()
    if not uosc_available then
        uosc_available = true
        update_uosc_button()
    end
end

local function ensure_uosc_detected()
    if not uosc_available and detect_uosc_on_disk() then
        activate_uosc_integration()
    end
end

local function open_uosc_menu()
    ensure_uosc_detected()
    if not uosc_available then
        cycle_verified_model()
        return
    end
    uosc_menu_open = true
    mp.commandv("script-message-to", "uosc", "open-menu", utils.format_json(build_uosc_menu()))
end

mp.register_script_message("uosc-menu-closed", function()
    uosc_menu_open = false
end)

mp.register_script_message("uosc-callback", function(raw_json)
    local ev = utils.parse_json(raw_json or "")
    if type(ev) ~= "table" then
        return
    end
    if ev.type == "close" then
        uosc_menu_open = false
        return
    end
    if ev.type ~= "activate" or type(ev.value) ~= "table" then
        return
    end
    local kind, val = ev.value[1], ev.value[2]
    if kind == "action" then
        if val == "start" then
            uosc_menu_open = false
            mp.commandv("script-message-to", "uosc", "close-menu", "llm_subtrans_menu")
            llm_subtrans_translate({ force_restart = false })
        elseif val == "resume" then
            uosc_menu_open = false
            mp.commandv("script-message-to", "uosc", "close-menu", "llm_subtrans_menu")
            llm_subtrans_translate({ resume = true })
        elseif val == "force_start" then
            uosc_menu_open = false
            mp.commandv("script-message-to", "uosc", "close-menu", "llm_subtrans_menu")
            llm_subtrans_translate({ force_restart = true })
        elseif val == "cancel" then
            llm_subtrans_translate()
        elseif val == "dual" then
            toggle_dual_subtitles()
        elseif val == "toggle_sdh" then
            toggle_strip_sdh()
        elseif val == "clear_glossary" then
            clear_current_glossary()
        end
    elseif kind == "model" and val then
        switch_model(val)
    elseif kind == "track" and val then
        uosc_menu_open = false
        mp.commandv("script-message-to", "uosc", "close-menu", "llm_subtrans_menu")
        llm_subtrans_translate({ force_restart = true, preferred_sid = tonumber(val) })
    end
end)

-- ---------------------------------------------------------------------------
-- Lifecycle Hooks (Seek-Aware Live Priority, Load-Order-Safe uosc & Cleanup)
-- ---------------------------------------------------------------------------

mp.register_script_message("uosc-version", function()
    activate_uosc_integration()
end)

mp.observe_property("user-data/uosc/version", "native", function(_, val)
    if val ~= nil then
        activate_uosc_integration()
    end
end)

-- uosc broadcasts `uosc-version` once during its own startup and does not set
-- `user-data/uosc/version`. If uosc loads before llm-subtrans, we miss that
-- one-shot broadcast; checking `~~/scripts/uosc` on disk guarantees the
-- managed toolbar button (`button:llm_subtrans`) still activates cleanly.
mp.add_timeout(0.4, ensure_uosc_detected)
mp.add_timeout(0.8, prewarm_python_probe)

mp.register_event("seek", function()
    if running and active_ipc_path then
        local pos = tonumber(mp.get_property_native("time-pos"))
        if pos and pos >= 0 then
            write_seek_signal(active_ipc_path, pos * 1000)
        end
    end
end)

mp.register_event("file-loaded", function()
    ensure_uosc_detected()
    source_sub_sid = nil
    retranslate_confirm_until = 0
    local tr = select_source_sub_track(nil)
    local out_path = compute_target_paths(tr, nil)
    active_translated_path = (out_path and file_exists(out_path)) and out_path or nil
    update_uosc_button()
end)

local last_stale_ipc = nil
local last_stale_key_file = nil

local function stop_active_run_on_exit(is_shutdown)
    if running then
        active_run_id = active_run_id + 1
        if active_timer ~= nil then
            active_timer:kill()
            active_timer = nil
        end
        local stale_ipc = active_ipc_path
        local stale_key = active_key_file_path
        active_ipc_path = nil
        active_key_file_path = nil
        last_stale_ipc = stale_ipc
        last_stale_key_file = stale_key
        if stale_ipc then
            write_cancel_signal(stale_ipc)
        end
        if py_handle ~= nil then
            mp.abort_async_command(py_handle)
            py_handle = nil
        end
        if is_shutdown then
            -- Preserve `.cancel` briefly during shutdown so exiting child can observe it if still tearing down;
            -- immediately delete sensitive `.key` and volatile IPC files (next startup sweeps any leftover `.cancel`) (H3).
            if stale_key and stale_key ~= "" then os.remove(stale_key) end
            if stale_ipc and stale_ipc ~= "" then
                os.remove(stale_ipc)
                os.remove(stale_ipc .. ".tmp")
                os.remove(stale_ipc .. ".key")
                os.remove(stale_ipc .. ".seek")
                os.remove(stale_ipc .. ".seek.tmp")
            end
            last_stale_ipc = nil
            last_stale_key_file = nil
        elseif stale_ipc then
            if stale_key then
                os.remove(stale_key)
            end
            mp.add_timeout(0.8, function()
                cleanup_ipc_files(stale_ipc, stale_key)
                if last_stale_ipc == stale_ipc then
                    last_stale_ipc = nil
                    last_stale_key_file = nil
                end
            end)
        end
        running = false
        cancelling = false
        last_pct_str = ""
        live_status_detail = ""
        if not is_shutdown then
            update_uosc_button()
            update_uosc_menu()
        end
    elseif is_shutdown and (last_stale_ipc or last_stale_key_file) then
        cleanup_ipc_files(last_stale_ipc, last_stale_key_file)
        last_stale_ipc = nil
        last_stale_key_file = nil
    end
end

mp.register_event("end-file", function()
    stop_active_run_on_exit(false)
end)

mp.register_event("shutdown", function()
    stop_active_run_on_exit(true)
end)

mp.observe_property("sid", "number", function()
    update_uosc_button()
end)

mp.add_key_binding("Ctrl+t", "subtrans", function() llm_subtrans_translate({ force_restart = false }) end)
mp.add_key_binding(nil, "subtrans_force", function() llm_subtrans_translate({ force_restart = true }) end)
mp.add_key_binding("Alt+t", "dual_sub", toggle_dual_subtitles)
mp.add_key_binding("Ctrl+T", "open_menu", open_uosc_menu)
mp.add_key_binding(nil, "cycle_model", cycle_verified_model)
mp.add_key_binding(nil, "clear_glossary", clear_current_glossary)

if rawget(_G, "_MPV_SUBTRANS_EXPORT_TESTS") then
    return {
        VERSION = VERSION,
        GEMINI_DEFAULT_BASE_URL = GEMINI_DEFAULT_BASE_URL,
        GEMINI_DEFAULT_MODEL = GEMINI_DEFAULT_MODEL,
        GEMINI_DEFAULT_FALLBACKS = GEMINI_DEFAULT_FALLBACKS,
        ENV_KEY_PRECEDENCE = ENV_KEY_PRECEDENCE,
        options = options,
        infer_target_lang_spec = infer_target_lang_spec,
        infer_target_lang_info = infer_target_lang_info,
        is_target_lang_track = is_target_lang_track,
        is_ass_source_track = is_ass_source_track,
        resolve_effective_output_format = resolve_effective_output_format,
        score_source_track = score_source_track,
        select_source_sub_track = select_source_sub_track,
        is_local_endpoint = is_local_endpoint,
        resolve_api_key_and_provider = resolve_api_key_and_provider,
        sort_python_dirs_desc = sort_python_dirs_desc,
        read_conf_api_key = read_conf_api_key,
        persist_conf_key = persist_conf_key,
        compute_target_paths = compute_target_paths,
        cleanup_ipc_files = cleanup_ipc_files,
        detect_uosc_on_disk = detect_uosc_on_disk,
        file_url_to_local_path = file_url_to_local_path,
        rtl_ui = rtl_ui,
        ltr_span = ltr_span,
        build_uosc_menu = build_uosc_menu,
        update_uosc_menu = update_uosc_menu,
        write_seek_signal = write_seek_signal,
        osd_ar = osd_ar,
        redact_secret_text = redact_secret_text,
        discover_sibling_folder_subtitle = discover_sibling_folder_subtitle,
        is_current_context_ass = is_current_context_ass,
        toggle_dual_subtitles = toggle_dual_subtitles,
        clear_current_glossary = clear_current_glossary,
    }
end
