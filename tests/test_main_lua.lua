-- Behavioral unit test suite for `scripts/llm-subtrans/main.lua`
-- Compatible with standalone `lua5.1` / `lua5.2` / `lua5.3` / `luajit` AND `mpv --no-config --idle=once --script=tests/test_main_lua.lua`

local running_inside_mpv = (package.loaded["mp"] ~= nil)
local real_mp = running_inside_mpv and require("mp") or nil

local mock_state = {
    props = {
        ["platform"] = "windows",
        ["working-directory"] = "C:/Movies",
        ["path"] = "C:/Movies/Anime/Episode01.mkv",
        ["filename/no-ext"] = "Episode01",
        ["sid"] = 1,
        ["secondary-sid"] = "no",
        ["time-pos"] = 0,
    },
    native_props = {
        ["track-list"] = {},
        ["current-tracks/sub"] = nil,
        ["time-pos"] = 0,
        ["duration"] = 1440,
    },
    env_list = {},
    files = {},
    dirs = {
        ["C:/Movies/Anime"] = true,
        ["C:/Cache"] = true,
    },
    last_osd = nil,
    observed = {},
    messages = {},
    events = {},
    bindings = {},
}

local function norm_slash(p)
    return tostring(p or ""):gsub("\\", "/")
end

local mock_utils = {
    join_path = function(a, b)
        if not a or a == "" then return b end
        local clean_a = a:gsub("[/\\]+$", "")
        local clean_b = b:gsub("^[/\\]+", "")
        return clean_a .. "/" .. clean_b
    end,
    split_path = function(p)
        local s = norm_slash(p)
        local dir, name = s:match("^(.*)/([^/]*)$")
        if not dir then return ".", s end
        return dir, name
    end,
    file_info = function(path)
        local np = norm_slash(path)
        if mock_state.dirs[np] then
            return { is_dir = true, is_file = false }
        end
        if mock_state.files[np] then
            return { is_dir = false, is_file = true }
        end
        local f = io.open(path, "rb")
        if f then
            f:close()
            return { is_dir = false, is_file = true }
        end
        return nil
    end,
    readdir = function()
        return {}
    end,
    get_env_list = function()
        return mock_state.env_list
    end,
    format_json = function()
        return "{}"
    end,
    parse_json = function()
        return nil
    end,
}

local mock_msg = {
    info = function() end,
    warn = function() end,
    error = function() end,
    debug = function() end,
}

local mock_options = {
    read_options = function() end,
}

local mock_mp = {
    get_script_name = function() return "llm_subtrans" end,
    get_script_directory = function() return "scripts/llm-subtrans" end,
    get_property = function(k, def)
        local v = mock_state.props[k]
        if v == nil then return def end
        return tostring(v)
    end,
    get_property_number = function(k, def)
        local v = mock_state.props[k]
        if v == nil then return def end
        return tonumber(v) or def
    end,
    get_property_native = function(k, def)
        local v = mock_state.native_props[k]
        if v == nil then v = mock_state.props[k] end
        if v == nil then return def end
        return v
    end,
    set_property = function(k, v) mock_state.props[k] = v end,
    set_property_number = function(k, v) mock_state.props[k] = tonumber(v) end,
    osd_message = function(text, dur)
        mock_state.last_osd = { text = text, duration = dur }
    end,
    command_native = function(cmd)
        if type(cmd) == "table" and cmd[1] == "expand-path" then
            local p = tostring(cmd[2] or "")
            return (p:gsub("^~~/", "C:/Cache/"))
        elseif type(cmd) == "table" and cmd[1] == "normalize-path" then
            return norm_slash(cmd[2])
        end
        return { status = 0, stdout = "" }
    end,
    command_native_async = function() return {} end,
    abort_async_command = function() end,
    commandv = function() end,
    create_osd_overlay = function()
        return { data = "", update = function() end, remove = function() end }
    end,
    add_timeout = function() end,
    add_periodic_timer = function()
        return { kill = function() end }
    end,
    get_time = function() return 100.0 end,
    register_script_message = function(name, fn) mock_state.messages[name] = fn end,
    register_event = function(name, fn) mock_state.events[name] = fn end,
    observe_property = function(name, _, fn) mock_state.observed[name] = fn end,
    add_key_binding = function(key, name, fn)
        mock_state.bindings[name] = { key = key, fn = fn }
    end,
}

-- Resolve repository root relative to this test file
local this_src = debug.getinfo(1, "S").source:gsub("^@", "")
local repo_root = norm_slash(this_src):match("^(.*)/tests/test_main_lua%.lua$") or "."
local main_lua_path = repo_root .. "/scripts/llm-subtrans/main.lua"

-- Install mocks into package.loaded inside an isolated load environment
local saved_loaded = {
    mp = package.loaded["mp"],
    ["mp.utils"] = package.loaded["mp.utils"],
    ["mp.msg"] = package.loaded["mp.msg"],
    ["mp.options"] = package.loaded["mp.options"],
}

package.loaded["mp"] = mock_mp
package.loaded["mp.utils"] = mock_utils
package.loaded["mp.msg"] = mock_msg
package.loaded["mp.options"] = mock_options
_G._MPV_SUBTRANS_EXPORT_TESTS = true

local chunk, load_err = loadfile(main_lua_path)
if not chunk then
    io.stderr:write("FAILED to load main.lua: " .. tostring(load_err) .. "\n")
    if running_inside_mpv then real_mp.commandv("quit", "1") else os.exit(1) end
end

local ok_exec, mod = pcall(chunk)
_G._MPV_SUBTRANS_EXPORT_TESTS = nil
for k, v in pairs(saved_loaded) do
    package.loaded[k] = v
end

if not ok_exec or type(mod) ~= "table" then
    io.stderr:write("FAILED to execute main.lua test export: " .. tostring(mod) .. "\n")
    if running_inside_mpv then real_mp.commandv("quit", "1") else os.exit(1) end
end

local tests_run = 0
local tests_failed = 0
local function assert_eq(actual, expected, label)
    if actual ~= expected then
        error(string.format("%s: expected %s, got %s", label or "assert_eq", tostring(expected), tostring(actual)), 2)
    end
end

local function assert_true(cond, label)
    if not cond then
        error(string.format("%s: expected truthy value", label or "assert_true"), 2)
    end
end

local function run_test(name, fn)
    tests_run = tests_run + 1
    local ok, err = pcall(fn)
    if not ok then
        tests_failed = tests_failed + 1
        io.stderr:write("[FAIL] " .. name .. ": " .. tostring(err) .. "\n")
    else
        io.stdout:write("[PASS] " .. name .. "\n")
    end
end

run_test("test_version_and_env_precedence", function()
    assert_eq(mod.VERSION, "2.1.2", "VERSION")
    assert_eq(#mod.ENV_KEY_PRECEDENCE, 7, "ENV_KEY_PRECEDENCE length")
    assert_eq(mod.ENV_KEY_PRECEDENCE[1], "LLM_SUBTRANS_API_KEY", "env[1]")
    assert_eq(mod.ENV_KEY_PRECEDENCE[2], "GEMINI_API_KEY", "env[2]")
    assert_eq(mod.ENV_KEY_PRECEDENCE[4], "OPENAI_API_KEY", "env[4]")
    assert_eq(mod.ENV_KEY_PRECEDENCE[6], "DEEPSEEK_API_KEY", "env[6]")
    assert_eq(mod.ENV_KEY_PRECEDENCE[7], "GROQ_API_KEY", "env[7]")
end)

run_test("test_multilingual_iso639_2_target_track_exclusion_H4", function()
    -- Case 1: Target Spanish -> #1 [spa] must NOT be chosen; #2 [fra] must win!
    mod.options.dest_lang = "Spanish"
    mod.options.target_lang_code = ""
    local tr_spa = { id = 1, type = "sub", lang = "spa", codec = "subrip", external = false }
    local tr_fra = { id = 2, type = "sub", lang = "fra", codec = "subrip", external = false }
    mock_state.native_props["track-list"] = { tr_spa, tr_fra }
    mock_state.native_props["current-tracks/sub"] = tr_spa

    assert_true(mod.is_target_lang_track(tr_spa), "spa must be recognized as Spanish target")
    assert_true(not mod.is_target_lang_track(tr_fra), "fra must not be recognized as Spanish target")
    local chosen = mod.select_source_sub_track(nil)
    assert_true(chosen ~= nil, "must pick a source track")
    assert_eq(chosen.id, 2, "must skip #1 [spa] and pick #2 [fra]")

    -- Case 2: Target French -> #1 [fre] excluded, #2 [ger] chosen
    mod.options.dest_lang = "French"
    local tr_fre = { id = 1, type = "sub", lang = "fre", codec = "subrip", external = false }
    local tr_ger = { id = 2, type = "sub", lang = "ger", codec = "subrip", external = false }
    mock_state.native_props["track-list"] = { tr_fre, tr_ger }
    mock_state.native_props["current-tracks/sub"] = tr_fre
    local chosen_fr = mod.select_source_sub_track(nil)
    assert_eq(chosen_fr.id, 2, "must skip #1 [fre] and pick #2 [ger]")

    -- Case 3: Title-based English name ("Spanish (Latin America)") without lang tag
    mod.options.dest_lang = "Spanish"
    local tr_latam = { id = 1, type = "sub", lang = "", title = "Spanish (Latin America)", codec = "subrip" }
    assert_true(mod.is_target_lang_track(tr_latam), "English title 'Spanish (Latin America)' must match Spanish")

    -- Restore default Arabic
    mod.options.dest_lang = "Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)"
end)

run_test("test_clean_dialogue_over_sdh_and_pgs", function()
    mod.options.strip_sdh = true
    local tr_pgs = { id = 1, type = "sub", lang = "eng", codec = "hdmv_pgs_subtitle", external = false }
    local tr_sdh = { id = 2, type = "sub", lang = "eng", title = "English SDH", codec = "subrip", external = false }
    local tr_clean = { id = 3, type = "sub", lang = "eng", title = "English", codec = "subrip", external = false }
    mock_state.native_props["track-list"] = { tr_pgs, tr_sdh, tr_clean }
    mock_state.native_props["current-tracks/sub"] = tr_pgs

    local chosen, note = mod.select_source_sub_track(nil)
    assert_eq(chosen.id, 3, "must pick clean dialogue track #3 over PGS and SDH")
    assert_true(note ~= nil and note:find("PGS", 1, true) ~= nil, "must return PGS bypass info note")
end)

run_test("test_auto_output_format_ass_vs_srt_and_per_run_ipc", function()
    mod.options.output_format = "auto"
    mod.options.save_next_to_video = false

    local tr_ass = { id = 1, type = "sub", lang = "eng", codec = "ass", external = false }
    local out_ass, ipc1, partial_ass, fmt_ass = mod.compute_target_paths(tr_ass, 1)
    local _, ipc2, partial_ass2, _ = mod.compute_target_paths(tr_ass, 2)

    assert_eq(fmt_ass, "ass", "auto format for ASS codec must be ass")
    assert_true(out_ass:match("%.ar%.ass$") ~= nil, "output path must end with .ar.ass")
    assert_true(partial_ass:match("%.ass%.partial$") ~= nil, "partial path must end with .ass.partial")
    assert_eq(partial_ass, partial_ass2, "partial checkpoint must stay shared across runs")
    assert_true(ipc1 ~= ipc2, "per-run ipc_path must be isolated between run 1 and run 2")
    assert_true(ipc1:find(".run_1.progress", 1, true) ~= nil, "run 1 tag")
    assert_true(ipc2:find(".run_2.progress", 1, true) ~= nil, "run 2 tag")

    local tr_srt = { id = 2, type = "sub", lang = "eng", codec = "subrip", external = false }
    local out_srt, _, _, fmt_srt = mod.compute_target_paths(tr_srt, 3)
    assert_eq(fmt_srt, "srt", "auto format for subrip codec must be srt")
    assert_true(out_srt:match("%.ar%.srt$") ~= nil, "output path must end with .ar.srt")
end)

run_test("test_local_endpoint_parity_M2", function()
    assert_true(mod.is_local_endpoint("http://localhost:11434/v1"), "localhost:11434")
    assert_true(mod.is_local_endpoint("http://127.0.0.1:8080/v1"), "127.0.0.1")
    assert_true(mod.is_local_endpoint("http://0.0.0.0:11434/v1"), "0.0.0.0 must be accepted as local")
    assert_true(mod.is_local_endpoint("http://[::1]:8000/v1"), "IPv6 loopback")
    assert_true(mod.is_local_endpoint("http://ollama.local"), "bare .local host without port")
    assert_true(mod.is_local_endpoint("http://ollama.local:11434/v1"), ".local host with port")
    assert_true(not mod.is_local_endpoint("https://api.openai.com/v1"), "openai remote")
    assert_true(not mod.is_local_endpoint("https://local.example.com/v1"), "subdomain starting with local")
end)

run_test("test_numeric_python_version_sort_L2", function()
    local dirs = { "Python38", "Python313", "Python39", "Python310", "Python312" }
    mod.sort_python_dirs_desc(dirs)
    assert_eq(dirs[1], "Python313", "Python313 must rank ahead of Python39")
    assert_eq(dirs[2], "Python312", "Python312 second")
    assert_eq(dirs[3], "Python310", "Python310 third")
    assert_eq(dirs[4], "Python39", "Python39 fourth")
    assert_eq(dirs[5], "Python38", "Python38 fifth")
end)

run_test("test_utf8_bom_conf_and_osd_rlm", function()
    local tmp_conf = os.tmpname()
    local f = io.open(tmp_conf, "wb")
    assert_true(f ~= nil, "open temp conf")
    f:write("\239\187\191# comment\napi_key = \"AIzaSyBomTestKey123\"\n")
    f:close()
    local parsed_key = mod.read_conf_api_key(tmp_conf)
    os.remove(tmp_conf)
    assert_eq(parsed_key, "AIzaSyBomTestKey123", "must strip UTF-8 BOM and quotes")

    mod.osd_ar("اكتملت الترجمة (اختبار) ✓", 4.0)
    assert_true(mock_state.last_osd ~= nil, "osd called")
    assert_true(mock_state.last_osd.text:find("\226\128\143", 1, true) ~= nil, "RLM mark present")
    assert_true(mock_state.observed["user-data/uosc/version"] ~= nil, "uosc property observer registered")
    assert_true(mock_state.events["seek"] ~= nil, "live seek listener registered")
end)

run_test("test_persist_conf_key_bom_and_spaces_N9", function()
    local tmp_base = os.tmpname()
    os.remove(tmp_base)
    local orig_cmd = mock_mp.command_native
    local tmp_dir = norm_slash(tmp_base):match("^(.*)/[^/]+$") or "."
    local conf_file = tmp_dir .. "/llm_subtrans.conf"
    mock_state.dirs[tmp_dir] = true
    mock_mp.command_native = function(cmd)
        if type(cmd) == "table" and cmd[1] == "expand-path" and cmd[2] == "~~/script-opts" then
            return tmp_dir
        end
        return orig_cmd(cmd)
    end
    local f = io.open(conf_file, "wb")
    assert_true(f ~= nil, "write temp conf")
    f:write("\239\187\191model = old-model\r\nstrip_sdh=yes\r\n")
    f:close()

    mod.persist_conf_key("model", "gemini-4-helium")
    mock_mp.command_native = orig_cmd

    local rf = io.open(conf_file, "rb")
    assert_true(rf ~= nil, "read updated conf")
    local updated = rf:read("*a") or ""
    rf:close()
    os.remove(conf_file)

    assert_true(updated:sub(1, 3) ~= "\239\187\191", "BOM must be stripped on persist")
    assert_true(updated:find("model=gemini-4-helium", 1, true) ~= nil, "new model written")
    assert_true(updated:find("old-model", 1, true) == nil, "old model must not be duplicated")
end)

run_test("test_uosc_disk_fallback_load_order", function()
    local orig_cmd = mock_mp.command_native
    local fake_uosc_dir = "/mock/mpv/scripts/uosc"
    local fake_uosc_lua = "/mock/mpv/scripts/uosc.lua"
    mock_state.dirs[fake_uosc_dir] = nil
    mock_state.files[fake_uosc_lua] = nil

    mock_mp.command_native = function(cmd)
        if type(cmd) == "table" and cmd[1] == "expand-path" then
            if cmd[2] == "~~/scripts/uosc" then return fake_uosc_dir end
            if cmd[2] == "~~/scripts/uosc.lua" then return fake_uosc_lua end
        end
        return orig_cmd(cmd)
    end

    assert_true(not mod.detect_uosc_on_disk(), "must be false when neither scripts/uosc nor uosc.lua exists")
    mock_state.dirs[fake_uosc_dir] = true
    assert_true(mod.detect_uosc_on_disk(), "must detect scripts/uosc directory")
    mock_state.dirs[fake_uosc_dir] = nil
    mock_state.files[fake_uosc_lua] = true
    assert_true(mod.detect_uosc_on_disk(), "must detect scripts/uosc.lua file")
    mock_state.files[fake_uosc_lua] = nil
    mock_mp.command_native = orig_cmd
end)

run_test("test_uosc_menu_arabic_bidi_wrapping", function()
    local rle = "\226\128\171"
    local lre = "\226\128\170"
    local pdf = "\226\128\172"
    mock_state.native_props["track-list"] = {
        { id = 1, type = "sub", lang = "eng", codec = "ass", external = false },
    }
    mock_state.native_props["current-tracks/sub"] = mock_state.native_props["track-list"][1]

    local menu = mod.build_uosc_menu()
    assert_true(menu.title:sub(1, #rle) == rle, "menu title must start with RLE for libass RTL")
    assert_true(menu.title:sub(-#pdf) == pdf, "menu title must end with PDF")
    assert_true(menu.title:find(lre .. "mpv-live-subtrans v" .. mod.VERSION .. pdf, 1, true) ~= nil, "Latin version must be isolated with LRE..PDF")
    assert_true(menu.footnote:sub(1, #rle) == rle, "footnote must start with RLE")

    local found_dual = false
    local found_sdh = false
    for _, item in ipairs(menu.items) do
        if item.value and item.value[1] == "action" and item.value[2] == "dual" then
            found_dual = true
            assert_true(item.title:sub(1, #rle) == rle and item.title:sub(-#pdf) == pdf, "dual title RLE..PDF")
            assert_true(item.hint:find(lre .. "Alt+t" .. pdf, 1, true) ~= nil, "Alt+t isolated in hint")
        elseif item.value and item.value[1] == "action" and item.value[2] == "toggle_sdh" then
            found_sdh = true
            assert_true(item.title:find(lre .. "SDH" .. pdf, 1, true) ~= nil, "SDH isolated before closing paren")
            assert_true(item.hint:sub(1, #rle) == rle and item.hint:sub(-#pdf) == pdf, "SDH hint RLE..PDF")
        end
    end
    assert_true(found_dual and found_sdh, "menu must include dual and SDH items")
    assert_true(type(menu.on_close) == "table" and menu.on_close[2] == "uosc-menu-closed", "menu must register on_close for M8")
end)

run_test("test_v210_ascii_ipc_readonly_dir_file_url_and_shutdown_H5_M2_M7_L3", function()
    -- M7: Short ASCII IPC & partial paths even for long Unicode video filenames
    mod.options.output_format = "auto"
    mod.options.save_next_to_video = false
    mock_state.props["path"] = "C:/Movies/Anime/進撃の巨人 - فيلم طويل جداً [1080p].mkv"
    mock_state.props["filename/no-ext"] = "進撃の巨人 - فيلم طويل جداً [1080p]"
    local tr_srt = { id = 1, type = "sub", lang = "eng", codec = "subrip", external = false }
    local _, ipc_p, partial_p = mod.compute_target_paths(tr_srt, 7, true)
    assert_true(ipc_p:match("/subtrans_[0-9a-f]+%.run_7%.progress$") ~= nil, "IPC path must use short ASCII hash stem: " .. ipc_p)
    assert_true(partial_p:match("/subtrans_[0-9a-f]+%.srt%.partial$") ~= nil, "Partial path must use short ASCII hash stem: " .. partial_p)

    -- H5: Read-only video dir with pre-existing .ar.srt must allow read (for_write=false) but redirect to cache on write (for_write=true)
    mod.options.save_next_to_video = true
    local ro_dir = "Z:/ReadOnlyDVD"
    local ro_vid = ro_dir .. "/Movie.mkv"
    local ro_sub = ro_dir .. "/Movie.ar.srt"
    mock_state.dirs[ro_dir] = true
    mock_state.files[ro_sub] = true
    mock_state.props["path"] = ro_vid
    mock_state.props["filename/no-ext"] = "Movie"
    local read_out = mod.compute_target_paths(tr_srt, nil, false)
    local write_out = mod.compute_target_paths(tr_srt, 8, true)
    assert_eq(norm_slash(read_out), ro_sub, "for_write=false should locate existing .ar.srt in read-only dir")
    assert_true(norm_slash(write_out):find("C:/Cache/", 1, true) == 1, "for_write=true must redirect read-only dir to cache: " .. write_out)
    mock_state.files[ro_sub] = nil
    mock_state.dirs[ro_dir] = nil

    -- L3: file://localhost/ and UNC file://server/share/ URL parsing
    assert_eq(mod.file_url_to_local_path("file://localhost/C:/Movies/ep%201.mkv"), "C:\\Movies\\ep 1.mkv", "file://localhost/C:/")
    assert_eq(mod.file_url_to_local_path("file://nas01/media/Anime/ep1.mkv"), "\\\\nas01\\media\\Anime\\ep1.mkv", "UNC file://")

    -- M2: shutdown event registered
    assert_true(mock_state.events["shutdown"] ~= nil, "shutdown cleanup event must be registered")

    -- H6: write_seek_signal writes valid ms payload cleanly
    local tmp_seek_base = os.tmpname()
    os.remove(tmp_seek_base)
    mod.write_seek_signal(tmp_seek_base, 123456.7)
    local sf = io.open(tmp_seek_base .. ".seek", "rb")
    assert_true(sf ~= nil, "seek file must be created")
    local seek_val = sf:read("*a")
    sf:close()
    os.remove(tmp_seek_base .. ".seek")
    assert_eq(seek_val, "123456", "seek payload must equal floored ms")

    -- Restore props
    mock_state.props["path"] = "C:/Movies/Anime/Episode01.mkv"
    mock_state.props["filename/no-ext"] = "Episode01"
end)

run_test("test_v212_dual_sub_disabled_on_ass_and_allowed_on_srt", function()
    -- 1. ASS active track -> Alt+t must NOT set secondary-sid and must show clear ASS OSD message
    mod.options.output_format = "auto"
    local tr_ass = { id = 1, type = "sub", lang = "eng", codec = "ass", external = false }
    local tr_ar_ass = { id = 2, type = "sub", lang = "ar", codec = "ass", external = true, ["external-filename"] = "C:/Movies/Anime/Episode01.ar.ass" }
    mock_state.native_props["track-list"] = { tr_ass, tr_ar_ass }
    mock_state.native_props["current-tracks/sub"] = tr_ar_ass
    mock_state.props["sid"] = 2
    mock_state.props["secondary-sid"] = "no"
    mock_state.last_osd = nil

    assert_true(mod.is_current_context_ass(tr_ass), "ASS context must be detected")
    mod.toggle_dual_subtitles()
    assert_eq(mock_state.props["secondary-sid"], "no", "Alt+t must stay disabled on ASS tracks")
    assert_true(mock_state.last_osd ~= nil and mock_state.last_osd.text:find("ASS", 1, true) ~= nil, "OSD must explain ASS dual-sub disable")

    local menu_ass = mod.build_uosc_menu()
    local dual_item = nil
    local gloss_item = nil
    for _, it in ipairs(menu_ass.items) do
        if it.value and it.value[1] == "action" and it.value[2] == "dual" then dual_item = it end
        if it.value and it.value[1] == "action" and it.value[2] == "clear_glossary" then gloss_item = it end
    end
    assert_true(dual_item ~= nil and dual_item.muted == true, "uosc dual item must be muted on ASS")
    assert_true(dual_item.hint:find("ASS", 1, true) ~= nil, "uosc dual hint must mention ASS")
    assert_true(gloss_item ~= nil, "uosc menu must include clear_glossary button when glossary_scope ~= off")

    -- 2. Turning dual subtitles OFF must still work even on ASS
    mock_state.props["secondary-sid"] = 1
    mod.toggle_dual_subtitles()
    assert_eq(mock_state.props["secondary-sid"], "no", "turning off already-active secondary-sid must still work")

    -- 3. SRT active track -> Alt+t must enable secondary-sid cleanly
    local tr_srt = { id = 1, type = "sub", lang = "eng", codec = "subrip", external = false }
    local tr_ar_srt = { id = 2, type = "sub", lang = "ar", codec = "subrip", external = true, ["external-filename"] = "C:/Movies/Anime/Episode01.ar.srt" }
    mock_state.native_props["track-list"] = { tr_srt, tr_ar_srt }
    mock_state.native_props["current-tracks/sub"] = tr_ar_srt
    mock_state.props["sid"] = 2
    mock_state.props["secondary-sid"] = "no"
    assert_true(not mod.is_current_context_ass(tr_srt), "SRT context must not be classified as ASS")
    mod.toggle_dual_subtitles()
    assert_eq(mock_state.props["secondary-sid"], 1, "Alt+t must enable secondary-sid on SRT tracks")
    mock_state.props["secondary-sid"] = "no"
end)

run_test("test_v212_auto_discover_sibling_subs_folder", function()
    local orig_readdir = mock_utils.readdir
    local subs_dir = "C:/Movies/Anime/Subs"
    mock_state.dirs[subs_dir] = true
    mock_utils.readdir = function(dir, filter)
        if norm_slash(dir) == subs_dir and filter == "files" then
            return { "1_Arabic.srt", "2_English_SDH.srt", "3_English.srt", "notes.txt" }
        end
        return {}
    end

    -- Case A: Blu-ray PGS-only MKV -> must auto-discover clean `3_English.srt` from `Subs/`!
    mod.options.strip_sdh = true
    mock_state.native_props["track-list"] = {
        { id = 1, type = "sub", lang = "eng", codec = "hdmv_pgs_subtitle", external = false },
    }
    mock_state.native_props["current-tracks/sub"] = mock_state.native_props["track-list"][1]
    local chosen, note = mod.select_source_sub_track(nil)
    assert_true(chosen ~= nil, "must discover external subtitle inside Subs/ folder")
    assert_true(chosen.external == true, "discovered subtitle must be marked external")
    assert_eq(norm_slash(chosen["external-filename"]), subs_dir .. "/3_English.srt", "must prefer clean English over SDH and skip Arabic")
    assert_true(note ~= nil and note:find("Subs/3_English.srt", 1, true) ~= nil, "must return discovery note")

    -- Case B: Zero embedded tracks -> also discovers from `Subs/`!
    mock_state.native_props["track-list"] = {}
    mock_state.native_props["current-tracks/sub"] = nil
    local chosen2 = mod.select_source_sub_track(nil)
    assert_true(chosen2 ~= nil and norm_slash(chosen2["external-filename"]) == subs_dir .. "/3_English.srt", "empty track-list must also scan Subs/")

    mock_utils.readdir = orig_readdir
    mock_state.dirs[subs_dir] = nil
end)

run_test("test_v212_readonly_cache_precedence_and_secret_redaction_M4_L5", function()
    -- M4: Read-only folder with stale .ar.srt AND fresh cached .ar.srt -> cache must win on read!
    mod.options.save_next_to_video = true
    mod.options.output_format = "srt"
    local ro_dir = "Z:/ReadOnlyNAS"
    local ro_vid = ro_dir .. "/Film.mkv"
    local ro_sub = ro_dir .. "/Film.ar.srt"
    mock_state.dirs[ro_dir] = true
    mock_state.files[ro_sub] = true
    mock_state.props["path"] = ro_vid
    mock_state.props["filename/no-ext"] = "Film"
    local tr_srt = { id = 1, type = "sub", lang = "eng", codec = "subrip", external = false }

    local write_out = mod.compute_target_paths(tr_srt, 1, true)
    assert_true(norm_slash(write_out):find("C:/Cache/", 1, true) == 1, "write target must be in cache")
    -- Before cached file exists, read returns read-only folder's file
    assert_eq(norm_slash(mod.compute_target_paths(tr_srt, nil, false)), ro_sub, "read without cache returns ro_sub")
    -- Once cached file exists, read prefers cached copy over stale read-only subtitle!
    mock_state.files[norm_slash(write_out)] = true
    assert_eq(norm_slash(mod.compute_target_paths(tr_srt, nil, false)), norm_slash(write_out), "cached retranslation must take precedence over stale read-only file")

    mock_state.files[norm_slash(write_out)] = nil
    mock_state.files[ro_sub] = nil
    mock_state.dirs[ro_dir] = nil
    mock_state.props["path"] = "C:/Movies/Anime/Episode01.mkv"
    mock_state.props["filename/no-ext"] = "Episode01"

    -- L5: redact_secret_text scrubs tokens in stderr fallback
    local scrubbed = mod.redact_secret_text("ERR Bearer mytok123 AIzaSySecret12345 sk-proj-9999 gsk_abc123 AQ.xyz.123")
    assert_true(scrubbed:find("mytok123", 1, true) == nil, "Bearer scrubbed")
    assert_true(scrubbed:find("AIzaSySecret", 1, true) == nil, "AIza scrubbed")
    assert_true(scrubbed:find("sk-proj-9999", 1, true) == nil, "sk- scrubbed")
    assert_true(scrubbed:find("gsk_abc123", 1, true) == nil, "gsk_ scrubbed")
    assert_true(scrubbed:find("AQ.xyz.123", 1, true) == nil, "AQ. scrubbed")

    -- Optional unbound script-binding `llm_subtrans/clear_glossary` registered with OSD feedback
    local cg_bind = mock_state.bindings["clear_glossary"]
    assert_true(cg_bind ~= nil and cg_bind.key == nil and type(cg_bind.fn) == "function", "clear_glossary must be registered as an unbound script-binding")
    local orig_async = mock_mp.command_native_async
    local orig_cmd = mock_mp.command_native
    mock_mp.command_native = function(cmd)
        if type(cmd) == "table" and cmd.name == "subprocess" then
            return { status = 0, stdout = "C:/Python/python.exe\n" }
        end
        return orig_cmd(cmd)
    end
    mock_mp.command_native_async = function(cmd, cb)
        local joined = table.concat(cmd.args or {}, " ")
        assert_true(joined:find("--clear-glossary", 1, true) ~= nil, "binding must invoke subtrans.py --clear-glossary")
        if cb then cb(true, { status = 0, stdout = "CLEARED\n" }) end
        return {}
    end
    mock_state.last_osd = nil
    cg_bind.fn()
    mock_mp.command_native_async = orig_async
    mock_mp.command_native = orig_cmd
    assert_true(mock_state.last_osd ~= nil and mock_state.last_osd.text:find("تم مسح مسرد المجلد الحالي", 1, true) ~= nil, "clear_glossary must emit OSD confirmation")
end)

if tests_failed > 0 then
    io.stderr:write(string.format("%d of %d Lua behavioral tests FAILED.\n", tests_failed, tests_run))
    if running_inside_mpv then
        real_mp.commandv("quit", "1")
    else
        os.exit(1)
    end
else
    io.stdout:write(string.format("All %d Lua behavioral tests PASSED.\n", tests_run))
    if running_inside_mpv then
        real_mp.commandv("quit", "0")
    end
end
