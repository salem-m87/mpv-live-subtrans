-- mpv-live-subtrans — Live Streaming AI Subtitle Translator for mpv (main.lua)
-- License: MIT
--
-- Key features:
--   1. Pure-Dialogue Track Scoring & SDH Filter: prefers clean dialogue tracks over SDH/CC and PGS,
--      and strips `[sighs]`, `(whispers)`, speaker prefixes, and music cues while keeping exact sync.
--   2. Smart Checkpoint & Resume: detects interrupted `.partial` runs and resumes from the exact stopped cue.
--   3. Live IPC OSD & Optional uosc Integration: displays real-time progress, cooldown countdowns,
--      thinking indicators, and model fallback notices without freezing playback.
--   4. Portable Out-of-the-Box Setup: built-in shortcuts (`Ctrl+t`, `Alt+t`, `Ctrl+Shift+t`), cross-platform
--      Python/uv resolution, read-only directory fallback, Windows UTF-8 safety, and multi-provider detection.

local mp = require("mp")
local utils = require("mp.utils")
local msg = require("mp.msg")
local mp_options = require("mp.options")

local SCRIPT_NAME = mp.get_script_name() or "llm_subtrans"
local CONF_NAME = "llm_subtrans"

local GEMINI_DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
local GEMINI_DEFAULT_MODEL = "gemini-3-flash-preview"
local GEMINI_DEFAULT_FALLBACKS = "gemini-3-flash-preview,gemini-4-helium,gemini-3.1-flash-lite,gemini-3.1-flash-lite-preview,gemini-3.5-flash-lite,gemini-4-hydrogen"

local options = {
    dest_lang = "Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)",
    target_lang_code = "",
    api_key = "",
    model = "",
    fallback_models = "",
    base_url = "",
    python_bin = "",
    ffmpeg_bin = "",
    batch_size = 120,
    first_batch_size = 20,
    output_dir = "~~/cache/llm_subtrans_subtitles",
    save_next_to_video = true,
    strip_sdh = true,
    polish_arabic = true,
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
    ttml = true,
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

local function osd_ar(msg_text, duration)
    mp.osd_message("LLM SubTrans: " .. RLM_UTF8 .. tostring(msg_text) .. RLM_UTF8, duration or 3.5)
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
local active_run_id = 0
local py_handle = nil
local active_timer = nil
local active_ipc_path = nil
local uosc_available = false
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
    if IS_WINDOWS then
        rest = rest:gsub("^/+([A-Za-z]:)", "%1")
        rest = rest:gsub("/", "\\")
    elseif not rest:match("^/") then
        rest = "/" .. rest
    end
    rest = rest:gsub("%%(%x%x)", function(hex)
        return string.char(tonumber(hex, 16))
    end)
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
    local args
    if IS_WINDOWS then
        local win_dir = dir_path:gsub("/", "\\")
        args = { "cmd", "/d", "/c", "mkdir", win_dir }
    else
        args = { "mkdir", "-p", dir_path }
    end
    mp.command_native({
        name = "subprocess",
        args = args,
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

-- ---------------------------------------------------------------------------
-- Language & Provider Auto-Detection
-- ---------------------------------------------------------------------------

local function infer_target_lang_info()
    local explicit = trim(options.target_lang_code):lower()
    local d = (options.dest_lang or ""):lower()
    local map = {
        { code = "ar", label = "العربية", patterns = { "arabic", "عرب", "فصحى" } },
        { code = "en", label = "English", patterns = { "english" } },
        { code = "es", label = "Español", patterns = { "spanish", "español", "espanol" } },
        { code = "fr", label = "Français", patterns = { "french", "français", "francais" } },
        { code = "de", label = "Deutsch", patterns = { "german", "deutsch" } },
        { code = "tr", label = "Türkçe", patterns = { "turkish", "türkçe", "turkce" } },
        { code = "ru", label = "Русский", patterns = { "russian" } },
        { code = "pt", label = "Português", patterns = { "portuguese", "português" } },
        { code = "it", label = "Italiano", patterns = { "italian", "italiano" } },
        { code = "ja", label = "日本語", patterns = { "japanese" } },
        { code = "ko", label = "한국어", patterns = { "korean" } },
        { code = "zh", label = "中文", patterns = { "chinese", "mandarin" } },
        { code = "fa", label = "فارسی", patterns = { "persian", "farsi", "فارس" } },
    }
    if explicit ~= "" then
        for _, entry in ipairs(map) do
            if entry.code == explicit then
                return entry.code, entry.label
            end
        end
        return explicit, explicit:upper()
    end
    for _, entry in ipairs(map) do
        for _, pat in ipairs(entry.patterns) do
            if d:find(pat, 1, true) then
                return entry.code, entry.label
            end
        end
    end
    return "ar", "العربية"
end

local function is_local_endpoint(url)
    local u = (url or ""):lower()
    return u:match("^https?://localhost[:/]") ~= nil
        or u:match("^https?://localhost$") ~= nil
        or u:match("^https?://127%.0%.0%.1[:/]") ~= nil
        or u:match("^https?://127%.0%.0%.1$") ~= nil
        or u:match("^https?://%[::1%][:/]") ~= nil
        or u:match("^https?://[^/]+%.local[:/]") ~= nil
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
    local matched_env = ""
    if key == "" then
        local env_order = {
            "LLM_SUBTRANS_API_KEY",
            "GEMINI_API_KEY",
            "GOOGLE_API_KEY",
            "OPENAI_API_KEY",
            "OPENROUTER_API_KEY",
            "DEEPSEEK_API_KEY",
            "GROQ_API_KEY",
        }
        for _, name in ipairs(env_order) do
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
    local content = ""
    local f = io.open(conf_path, "rb")
    if f then
        content = f:read("*a") or ""
        f:close()
    end

    local safe_key = escape_lua_pattern(key_name)
    local safe_val = tostring(new_val):gsub("%%", "%%%%")

    local updated, count = content:gsub("(\n" .. safe_key .. "=)[^\r\n]*", "%1" .. safe_val, 1)
    if count == 0 then
        updated, count = content:gsub("(^" .. safe_key .. "=)[^\r\n]*", "%1" .. safe_val, 1)
    end
    if count == 0 then
        local sep = (content ~= "" and not content:match("[\r\n]$")) and "\n" or ""
        updated = content .. sep .. key_name .. "=" .. tostring(new_val) .. "\n"
    end

    local out = io.open(conf_path, "wb")
    if out then
        out:write(updated)
        out:close()
    end
end

-- ---------------------------------------------------------------------------
-- Cross-Platform Python / uv & Environment Resolution
-- ---------------------------------------------------------------------------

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
                table.sort(entries, function(a, b) return a > b end)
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

-- Note: `api_key` is read directly by `subtrans.py` via `--conf-path` or inherited OS env vars,
-- so `env` is intentionally omitted from `subprocess` calls to prevent mpv `--log-file` leaks.

-- ---------------------------------------------------------------------------
-- Track Discovery (Prefers Clean Dialogue Over SDH + PGS Protection)
-- ---------------------------------------------------------------------------

local function is_target_lang_track(tr)
    local lang_code, lang_label = infer_target_lang_info()
    local l = (tr.lang or ""):lower()
    local t = (tr.title or ""):lower()
    local fn = (tr["external-filename"] or ""):lower()

    if l == lang_code then return true end
    if lang_code == "ar" then
        if l == "ara" or l == "arabic" then return true end
        if t:find("arabic", 1, true) or t:find("العربية", 1, true) then return true end
        if fn:match("%.ar%.srt$") or fn:match("%.ara%.srt$") then return true end
    end
    if t:find(lang_label:lower(), 1, true) then return true end
    if fn:match("%." .. escape_lua_pattern(lang_code) .. "%.srt$") then return true end
    return false
end

local function is_image_sub(tr)
    return IMAGE_SUB_CODECS[(tr.codec or ""):lower()] == true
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

local function select_source_sub_track(preferred_sid)
    local subs = get_indexed_sub_tracks()
    if #subs == 0 then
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

    if saw_pgs then
        return nil, "الفيلم يحتوي على ترجمة صورية فقط (Blu-ray PGS/VobSub) — أضف ملف .srt خارجي"
    end
    return nil, "لم يتم العثور على مسار ترجمة نصي مناسب للترجمة منه"
end

local function compute_target_paths()
    local cache_dir = mp.command_native({ "expand-path", options.output_dir })
    local base_no_ext = mp.get_property("filename/no-ext") or "translated"
    local safe_base = base_no_ext:gsub('[<>:"/\\|?*]', "_")
    local lang_code, _ = infer_target_lang_info()
    local ext_suffix = "." .. lang_code .. ".srt"

    local raw_video_path = mp.get_property("path") or ""
    local resolved_video = resolve_local_path(raw_video_path)
    local path_hash = short_hash(normalize_path_for_compare(resolved_video ~= "" and resolved_video or base_no_ext))

    local cache_stem = "." .. safe_base .. "." .. path_hash
    local ipc_path = utils.join_path(cache_dir, cache_stem .. ".progress")
    local partial_path = utils.join_path(cache_dir, cache_stem .. ".partial")

    local srt_path
    if options.save_next_to_video and resolved_video ~= "" and not is_url(resolved_video) then
        local dir, _ = utils.split_path(resolved_video)
        local candidate_srt = utils.join_path(dir, base_no_ext .. ext_suffix)
        if file_exists(candidate_srt) or is_dir_writable(dir) then
            srt_path = candidate_srt
        else
            msg.warn("Video directory is read-only; saving translated subtitle in cache:", cache_dir)
            srt_path = utils.join_path(cache_dir, safe_base .. "." .. path_hash .. ext_suffix)
        end
    else
        srt_path = utils.join_path(cache_dir, safe_base .. "." .. path_hash .. ext_suffix)
    end
    return srt_path, ipc_path, partial_path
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

local function cleanup_ipc_files(ipc_path)
    if not ipc_path or ipc_path == "" then return end
    os.remove(ipc_path)
    os.remove(ipc_path .. ".tmp")
    os.remove(ipc_path .. ".cancel")
    os.remove(ipc_path .. ".key")
end

local function read_conf_api_key(conf_path)
    if not conf_path or conf_path == "" then return "" end
    local f = io.open(conf_path, "rb")
    if not f then return "" end
    local content = f:read("*a") or ""
    f:close()
    -- Strip UTF-8 BOM if present so key comparison matches Python's utf-8-sig
    if content:sub(1, 3) == "\239\187\191" then
        content = content:sub(4)
    end
    for line in content:gmatch("[^\r\n]+") do
        local trimmed = trim(line)
        if trimmed ~= "" and trimmed:sub(1, 1) ~= "#" then
            local k, v = trimmed:match("^([^=]+)=(.*)$")
            if k and trim(k):lower() == "api_key" then
                return clean_secret(v)
            end
        end
    end
    return ""
end

-- ---------------------------------------------------------------------------
-- uosc Button & Menu Integration (Optional — Degrades Cleanly Without uosc)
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
        tooltip = "ترجمة الحوار الذكية (" .. m.label .. ") [Ctrl+t]",
        command = "script-binding " .. SCRIPT_NAME .. "/open_menu",
    }

    if running then
        btn.active = true
        btn.badge = (last_pct_str ~= "" and last_pct_str) or "..."
        btn.tooltip = live_status_detail ~= "" and live_status_detail or ("جاري بث الترجمة (" .. m.label .. ")")
    elseif tr_sid and cur_sid == tr_sid then
        btn.active = true
        btn.badge = lang_code:upper()
    end

    mp.commandv("script-message-to", "uosc", "set-button", CONF_NAME, utils.format_json(btn))
end

-- ---------------------------------------------------------------------------
-- Main Streaming Translation Controller (with Smart Resume & Live IPC Status)
-- ---------------------------------------------------------------------------

local function cancel_active_translation()
    if not running then return end
    if active_timer ~= nil then
        active_timer:kill()
        active_timer = nil
    end
    if active_ipc_path then
        write_cancel_signal(active_ipc_path)
    end
    if py_handle ~= nil then
        msg.info("Cancelling subtrans.py")
        mp.abort_async_command(py_handle)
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
    local srt_path, ipc_path, partial_path = compute_target_paths()
    local is_incomplete_partial = file_exists(srt_path) and file_exists(partial_path)
    local force_restart = opts_override.force_restart == true

    if not force_restart and not opts_override.resume and file_exists(srt_path) and not is_incomplete_partial then
        local loaded_id = find_loaded_track_by_file(srt_path)
        local cur_sid = tonumber(mp.get_property("sid"))
        if not loaded_id then
            mp.commandv("sub-add", srt_path, "select", track_display_title, lang_code)
            active_translated_path = srt_path
            update_uosc_button()
            osd_ar("تم تفعيل الترجمة المكتملة مسبقاً ✓", 3.5)
            return
        elseif cur_sid ~= loaded_id then
            mp.set_property_number("sid", loaded_id)
            active_translated_path = srt_path
            update_uosc_button()
            osd_ar("تم التبديل إلى الترجمة المحفوظة ✓", 3.5)
            return
        end

        local now = mp.get_time()
        if now > retranslate_confirm_until then
            retranslate_confirm_until = now + 4.5
            local m = get_model_info(options.model)
            osd_ar(
                "الترجمة مكتملة ومفعّلة — اضغط Ctrl+t مجدداً خلال 4 ثوانٍ لإعادة ترجمتها من الصفر عبر " .. m.label,
                4.5
            )
            return
        end
        retranslate_confirm_until = 0
        force_restart = true
    end

    active_run_id = active_run_id + 1
    local my_run_id = active_run_id

    msg.info(
        string.format(
            "Starting LLM subtitle stream translation (provider=%s, model=%s, force_restart=%s, resume=%s)",
            active_cfg.provider,
            active_cfg.model,
            tostring(force_restart),
            tostring(is_incomplete_partial)
        )
    )
    running = true
    active_ipc_path = ipc_path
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
        ov.data = "{\\an7}{\\b1}{\\fs28}LLM SubTrans (" .. safe_label .. "){\\b0} - " .. c .. RLM_UTF8 .. safe_msg .. RLM_UTF8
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

    local function finish_run(err_text, quiet)
        if my_run_id ~= active_run_id then
            ov:remove()
            cleanup_ipc_files(ipc_path)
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
        py_handle = nil
        active_ipc_path = nil
        last_pct_str = ""
        live_status_detail = ""
        if active_timer ~= nil then
            active_timer:kill()
            active_timer = nil
        end
        cleanup_ipc_files(ipc_path)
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

    local sub_track, note_or_err = select_source_sub_track(opts_override.preferred_sid)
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

    active_translated_path = srt_path
    local ffmpeg_opt = trim(options.ffmpeg_bin)
    if ffmpeg_opt ~= "" then
        ffmpeg_opt = mp.command_native({ "expand-path", ffmpeg_opt }) or ffmpeg_opt
    end

    local tail_args = {
        py_script,
        "--model", active_cfg.model,
        "--fallback-models", active_cfg.fallback_models,
        "--base-url", active_cfg.base_url,
        "--ffmpeg-bin", ffmpeg_opt,
        "--video-url", video_url,
        "--subtitle-url", ext_sub_url,
        "--sub-track-id", tostring(sub_track._embedded_sub_idx >= 0 and sub_track._embedded_sub_idx or 0),
        "--ff-index", tostring(sub_track["ff-index"] or -1),
        "--batch-size", tostring(options.batch_size),
        "--first-batch-size", tostring(options.first_batch_size),
        "--dest-lang", options.dest_lang,
        "--extra-prompt", options.extra_prompt,
        "--output-path", srt_path,
        "--ipc-path", ipc_path,
        "--strip-sdh", options.strip_sdh and "yes" or "no",
        "--polish-arabic", options.polish_arabic and "yes" or "no",
    }
    if force_restart then
        tail_args[#tail_args + 1] = "--force-restart"
    end
    if options.debug_log then
        local cache_dir = mp.command_native({ "expand-path", options.output_dir })
        if cache_dir and cache_dir ~= "" then
            tail_args[#tail_args + 1] = "--debug-log"
            tail_args[#tail_args + 1] = utils.join_path(cache_dir, "subtrans.debug.log")
        end
    end
    local conf_path = mp.command_native({ "expand-path", "~~/script-opts/" .. CONF_NAME .. ".conf" })
    local conf_has_file = conf_path and file_exists(conf_path)
    if conf_has_file then
        tail_args[#tail_args + 1] = "--conf-path"
        tail_args[#tail_args + 1] = conf_path
    end
    -- Support `--script-opts=llm_subtrans-api_key=...` safely without leaking into `args` or `env`
    local opt_key = clean_secret(options.api_key)
    if opt_key ~= "" then
        local conf_key = conf_has_file and read_conf_api_key(conf_path) or ""
        if opt_key ~= conf_key then
            local key_file_path = ipc_path .. ".key"
            local cache_dir = mp.command_native({ "expand-path", options.output_dir })
            if cache_dir and cache_dir ~= "" then
                ensure_directory(cache_dir)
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
                tail_args[#tail_args + 1] = "--key-file"
                tail_args[#tail_args + 1] = key_file_path
            end
        end
    end
    for _, v in ipairs(tail_args) do
        table.insert(py_args, v)
    end

    msg.debug("Execute", utils.format_json(py_args))

    -- Intentionally omit `env` so mpv never dumps `OPENAI_API_KEY` or OS env vars into `--log-file`.
    -- `subtrans.py` reads `api_key` directly from `--conf-path` or inherits OS environment variables.
    py_handle = mp.command_native_async({
        name = "subprocess",
        args = py_args,
        playback_only = false,
        capture_stderr = true,
    }, function(success, result, err)
        if my_run_id ~= active_run_id then
            ov:remove()
            cleanup_ipc_files(ipc_path)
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
            local stderr_tail = (result and result.stderr or ""):match("([^\r\n]+)%s*$") or ""
            return finish_run("توقف المحرك (" .. tostring(result and result.status) .. ") " .. stderr_tail)
        end

        local existing_id = find_loaded_track_by_file(srt_path)
        if existing_id then
            if tonumber(mp.get_property("sid")) ~= existing_id then
                mp.set_property_number("sid", existing_id)
            end
            mp.commandv("sub-reload", tostring(existing_id))
        elseif file_exists(srt_path) then
            mp.commandv("sub-add", srt_path, "select", track_display_title, lang_code)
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

    local CHECK_INTERVAL_SECS = 1.0
    local last_seq = 0
    local last_reload_seq = 0

    active_timer = mp.add_periodic_timer(CHECK_INTERVAL_SECS, function()
        if my_run_id ~= active_run_id then return end
        local progress = read_ipc_json()
        if not progress or progress["panic"] then
            return
        end

        if progress["active_model"] and progress["active_model"] ~= "" then
            active_model_label = get_model_info(progress["active_model"]).label
        end

        local cur_seq = tonumber(progress["last_seq"]) or 0
        local phase = progress["phase"] or "streaming"
        local status_ar = progress["status_ar"] or ""

        if cur_seq > last_seq then
            last_seq = cur_seq
        end

        -- Activate track immediately on first cue; batch reloads every 4 cues during streaming,
        -- and flush any pending lines immediately when entering cooldown/thinking/done!
        if cur_seq > last_reload_seq then
            local loaded_id = find_loaded_track_by_file(srt_path)
            if not loaded_id and file_exists(srt_path) then
                msg.info("Activating streamed translated subtitle:", srt_path)
                mp.commandv("sub-add", srt_path, "select", track_display_title, lang_code)
                last_reload_seq = cur_seq
            elseif loaded_id and ((cur_seq - last_reload_seq >= 4) or phase ~= "streaming") then
                mp.commandv("sub-reload", tostring(loaded_id))
                last_reload_seq = cur_seq
            end
        end

        local total_sec = mp.get_property_native("duration/full", nil) or mp.get_property_native("duration", nil)
        local ts_pair = progress["last_timestamp_millis"]
        local pos_sec = (type(ts_pair) == "table" and ts_pair[2]) and (ts_pair[2] / 1000) or 0

        local pct_prefix = ""
        if cur_seq > 0 then
            if total_sec and total_sec > 0 then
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
    end)
end

-- ---------------------------------------------------------------------------
-- Dual Subtitles, SDH Filter Toggle & Model Switcher
-- ---------------------------------------------------------------------------

local function toggle_dual_subtitles()
    local sec = mp.get_property("secondary-sid")
    if sec and sec ~= "no" then
        mp.set_property("secondary-sid", "no")
        osd_ar("تم إيقاف الترجمة المزدوجة", 3)
        update_uosc_menu()
        return
    end

    local src_id = source_sub_sid
    if not src_id then
        local tr = select_source_sub_track(nil)
        if tr then src_id = tr.id end
    end

    local cur_sid = tonumber(mp.get_property("sid"))
    if not src_id then
        osd_ar("لا يوجد مسار مصدر لتفعيله كترجمة ثانوية", 3.5)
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
-- uosc Menu Builder & Callback
-- ---------------------------------------------------------------------------

local function build_uosc_menu()
    active_cfg = resolve_api_key_and_provider()
    VERIFIED_MODELS = build_configured_models()
    local m = get_model_info(options.model)
    local _, lang_label = infer_target_lang_info()
    local items = {}

    if running then
        items[#items + 1] = {
            title = "إيقاف البث مؤقتاً (يمكن استئنافه لاحقاً بـ Ctrl+t)",
            hint = live_status_detail ~= "" and live_status_detail or "قيد العمل",
            icon = "stop_circle",
            active = true,
            value = { "action", "cancel" },
        }
    else
        local srt_path, _, partial_path = compute_target_paths()
        local has_srt = srt_path and file_exists(srt_path)
        local is_partial = has_srt and partial_path and file_exists(partial_path)
        local tr = select_source_sub_track(nil)

        if is_partial then
            items[#items + 1] = {
                title = "استئناف الترجمة المتوقفة من آخر سطر (Smart Resume)",
                hint = tr and describe_track(tr) or "Ctrl+t",
                icon = "play_circle_outline",
                bold = true,
                active = true,
                value = { "action", "resume" },
            }
            items[#items + 1] = {
                title = "إعادة الترجمة من الصفر (" .. m.label .. ")",
                hint = "مسح الجزء السابق",
                icon = "refresh",
                value = { "action", "force_start" },
            }
        else
            items[#items + 1] = {
                title = "ترجمة الحوار إلى " .. lang_label .. " (Streaming)",
                hint = tr and describe_track(tr) or "Ctrl+t",
                icon = "auto_awesome",
                bold = true,
                value = { "action", "start" },
            }
            if has_srt then
                items[#items + 1] = {
                    title = "إعادة ترجمة الفيديو من الصفر (" .. m.label .. ")",
                    hint = "استبدال الترجمة المحفوظة",
                    icon = "refresh",
                    value = { "action", "force_start" },
                }
            end
        end
    end

    local dual_active = (mp.get_property("secondary-sid") or "no") ~= "no"
    items[#items + 1] = {
        title = "الترجمة المزدوجة (المترجمة بالأسفل + المصدر بالأعلى)",
        hint = dual_active and "مفعّلة (Alt+t)" or "مطفأة (Alt+t)",
        icon = "subtitles",
        active = dual_active,
        keep_open = true,
        value = { "action", "dual" },
    }

    items[#items + 1] = {
        title = "الحوار الصافي فقط (إزالة [يتنهد] و(يهمس) ومؤثرات SDH)",
        hint = options.strip_sdh and "مفعّل ✓" or "مطفأ",
        icon = options.strip_sdh and "check_circle" or "radio_button_unchecked",
        active = options.strip_sdh,
        keep_open = true,
        separator = true,
        value = { "action", "toggle_sdh" },
    }

    items[#items + 1] = {
        title = "النماذج المتاحة (" .. active_cfg.provider .. "):",
        selectable = false,
        muted = true,
        italic = true,
    }

    for _, mod in ipairs(VERIFIED_MODELS) do
        local selected = (mod.id == active_cfg.model)
        items[#items + 1] = {
            title = mod.label,
            hint = mod.hint,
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
            local tag = tr.external and "خارجي" or (is_sdh_track(tr) and "مدمج SDH" or "مدمج حوار صافي")
            sub_items[#sub_items + 1] = {
                title = describe_track(tr),
                hint = tag,
                icon = "translate",
                value = { "track", tr.id },
            }
        end
        items[#items + 1] = {
            title = "اختيار مسار مصدر محدد للترجمة منه",
            hint = tostring(#candidates) .. " مسارات",
            separator = true,
            items = sub_items,
        }
    end

    return {
        type = "llm_subtrans_menu",
        title = "ترجمة الأفلام بالذكاء الاصطناعي (mpv-live-subtrans)",
        footnote = "Ctrl+t بدء/استئناف/إيقاف  |  Alt+t الترجمة المزدوجة  |  Ctrl+Shift+t هذه القائمة",
        search_style = "disabled",
        callback = { SCRIPT_NAME, "uosc-callback" },
        items = items,
    }
end

update_uosc_menu = function()
    if not uosc_available then return end
    mp.commandv("script-message-to", "uosc", "update-menu", utils.format_json(build_uosc_menu()))
end

local function open_uosc_menu()
    if not uosc_available then
        cycle_verified_model()
        return
    end
    mp.commandv("script-message-to", "uosc", "open-menu", utils.format_json(build_uosc_menu()))
end

mp.register_script_message("uosc-callback", function(raw_json)
    local ev = utils.parse_json(raw_json or "")
    if type(ev) ~= "table" or ev.type ~= "activate" or type(ev.value) ~= "table" then
        return
    end
    local kind, val = ev.value[1], ev.value[2]
    if kind == "action" then
        if val == "start" then
            mp.commandv("script-message-to", "uosc", "close-menu", "llm_subtrans_menu")
            llm_subtrans_translate({ force_restart = false })
        elseif val == "resume" then
            mp.commandv("script-message-to", "uosc", "close-menu", "llm_subtrans_menu")
            llm_subtrans_translate({ resume = true })
        elseif val == "force_start" then
            mp.commandv("script-message-to", "uosc", "close-menu", "llm_subtrans_menu")
            llm_subtrans_translate({ force_restart = true })
        elseif val == "cancel" then
            llm_subtrans_translate()
        elseif val == "dual" then
            toggle_dual_subtitles()
        elseif val == "toggle_sdh" then
            toggle_strip_sdh()
        end
    elseif kind == "model" and val then
        switch_model(val)
    elseif kind == "track" and val then
        mp.commandv("script-message-to", "uosc", "close-menu", "llm_subtrans_menu")
        llm_subtrans_translate({ force_restart = true, preferred_sid = tonumber(val) })
    end
end)

-- ---------------------------------------------------------------------------
-- Lifecycle Hooks & Default Keybindings
-- ---------------------------------------------------------------------------

mp.register_script_message("uosc-version", function()
    uosc_available = true
    update_uosc_button()
end)

mp.register_event("file-loaded", function()
    source_sub_sid = nil
    retranslate_confirm_until = 0
    local srt_path = compute_target_paths()
    active_translated_path = (srt_path and file_exists(srt_path)) and srt_path or nil
    update_uosc_button()
end)

mp.register_event("end-file", function()
    if running then
        active_run_id = active_run_id + 1
        if active_timer ~= nil then
            active_timer:kill()
            active_timer = nil
        end
        if active_ipc_path then
            write_cancel_signal(active_ipc_path)
            active_ipc_path = nil
        end
        if py_handle ~= nil then
            mp.abort_async_command(py_handle)
            py_handle = nil
        end
        running = false
        last_pct_str = ""
        live_status_detail = ""
        update_uosc_button()
    end
end)

mp.observe_property("sid", "number", function()
    update_uosc_button()
end)

mp.add_key_binding("Ctrl+t", "subtrans", function() llm_subtrans_translate({ force_restart = false }) end)
mp.add_key_binding(nil, "subtrans_force", function() llm_subtrans_translate({ force_restart = true }) end)
mp.add_key_binding("Alt+t", "dual_sub", toggle_dual_subtitles)
mp.add_key_binding("Ctrl+T", "open_menu", open_uosc_menu)
mp.add_key_binding(nil, "cycle_model", cycle_verified_model)
