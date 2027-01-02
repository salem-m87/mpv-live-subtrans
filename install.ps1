#Requires -Version 5.1
<#
  mpv-live-subtrans - Modern Windows WPF GUI Installer & Updater
  License: MIT | Zero external dependencies (uses built-in Windows .NET WPF)
  Usage: irm https://raw.githubusercontent.com/salem-m87/mpv-live-subtrans/main/install.ps1 | iex
#>

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ErrorActionPreference = "Stop"

function T([string]$s) {
    return [regex]::Replace($s, '\\u([0-9a-fA-F]{4})', { param($m) [char][int]("0x" + $m.Groups[1].Value) })
}

$RepoSlug = "salem-m87/mpv-live-subtrans"
$DefaultUoscControls = "menu,gap,<video,audio>subtitles,<video,audio>button:llm_subtrans,<has_many_audio>audio,<has_many_video>video,<has_many_edition>editions,<stream>stream-quality,gap,space,<video,audio>speed,space,shuffle,loop-playlist,loop-file,gap,prev,items,next,gap,fullscreen"
$LangData = @{
    ar = @{
    title = (T "mpv-live-subtrans - \u0645\u062B\u0628\u0651\u062A \u0648\u0645\u062D\u062F\u0651\u062B \u0627\u0644\u0625\u0636\u0627\u0641\u0629")
    header_sub = (T "\u062A\u0631\u062C\u0645\u0629 \u0641\u0648\u0631\u064A\u0629 \u062D\u064A\u0629 \u0644\u0644\u0623\u0641\u0644\u0627\u0645 \u0648\u0627\u0644\u0645\u0633\u0644\u0633\u0644\u0627\u062A \u0648\u0627\u0644\u0623\u0646\u0645\u064A \u062F\u0627\u062E\u0644 mpv \u0628\u062F\u0648\u0646 \u0645\u0643\u062A\u0628\u0627\u062A \u062E\u0627\u0631\u062C\u064A\u0629")
    badge_fresh = (T "\u062A\u062B\u0628\u064A\u062A \u062C\u062F\u064A\u062F")
    badge_uptodate = (T "\u0645\u062D\u062F\u0651\u062B \u0644\u0622\u062E\u0631 \u0625\u0635\u062F\u0627\u0631 \u2713 (v{0})")
    badge_update_avail = (T "\u062A\u062D\u062F\u064A\u062B \u0645\u062A\u0627\u062D: \u200Ev{0}\u200E \u200F\u2190\u200F \u200E{1}\u200E")
    badge_installed = (T "\u0645\u062B\u0628\u0651\u062A \u062D\u0627\u0644\u064A\u0627\u064B: v{0}")
    sec_dir = (T "1. \u0645\u062C\u0644\u062F \u0625\u0639\u062F\u0627\u062F\u0627\u062A mpv")
    browse = (T "\u0627\u0633\u062A\u0639\u0631\u0627\u0636...")
    sec_key = (T "2. \u0645\u0641\u062A\u0627\u062D Gemini API\u200F (\u0623\u0648 \u0623\u064A \u0645\u0632\u0648\u0651\u062F \u0645\u062A\u0648\u0627\u0641\u0642)")
    get_key = (T "\u0627\u062D\u0635\u0644 \u0639\u0644\u0649 \u0645\u0641\u062A\u0627\u062D \u0645\u062C\u0627\u0646\u064A \u2197")
    key_hint_new = (T "\u0627\u0644\u0635\u0642 \u0645\u0641\u062A\u0627\u062D\u0643 \u0647\u0646\u0627 (\u064A\u0645\u0643\u0646 \u062A\u0631\u0643\u0647 \u0641\u0627\u0631\u063A\u0627\u064B \u0648\u0636\u0628\u0637\u0647 \u0644\u0627\u062D\u0642\u0627\u064B \u0641\u064A llm_subtrans.conf\u200F)")
    key_hint_conf = (T "\u2713 \u064A\u0648\u062C\u062F \u0645\u0641\u062A\u0627\u062D \u0645\u062D\u0641\u0648\u0638 \u0641\u064A llm_subtrans.conf \u2014 \u0627\u062A\u0631\u0643 \u0627\u0644\u062E\u0627\u0646\u0629 \u0641\u0627\u0631\u063A\u0629 \u0644\u0644\u0625\u0628\u0642\u0627\u0621 \u0639\u0644\u064A\u0647 \u062F\u0648\u0646 \u062A\u063A\u064A\u064A\u0631")
    key_hint_mpvconf = (T "\u2713 \u064A\u0648\u062C\u062F \u0645\u0641\u062A\u0627\u062D \u0645\u062D\u0641\u0648\u0638 \u0641\u064A mpv.conf \u2014 \u0627\u062A\u0631\u0643 \u0627\u0644\u062E\u0627\u0646\u0629 \u0641\u0627\u0631\u063A\u0629 \u0644\u0644\u0625\u0628\u0642\u0627\u0621 \u0639\u0644\u064A\u0647 \u062F\u0648\u0646 \u062A\u063A\u064A\u064A\u0631")
    key_hint_env = (T "\u2713 \u062A\u0645 \u0627\u0643\u062A\u0634\u0627\u0641 \u0645\u0641\u062A\u0627\u062D \u0641\u064A \u0645\u062A\u063A\u064A\u0631 \u0627\u0644\u0628\u064A\u0626\u0629 ({0}) \u2014 \u0627\u062A\u0631\u0643 \u0627\u0644\u062E\u0627\u0646\u0629 \u0641\u0627\u0631\u063A\u0629 \u0644\u0627\u0633\u062A\u062E\u062F\u0627\u0645\u0647")
    sec_env = (T "3. \u0641\u062D\u0635 \u0627\u0644\u0645\u062A\u0637\u0644\u0628\u0627\u062A \u0627\u0644\u062A\u0644\u0642\u0627\u0626\u064A")
    install_py = (T "\u062A\u062B\u0628\u064A\u062A Python \u0639\u0628\u0631 winget")
    install_ff = (T "\u062A\u062B\u0628\u064A\u062A FFmpeg \u0639\u0628\u0631 winget")
    refresh = (T "\u062A\u062D\u062F\u064A\u062B \u0627\u0644\u0641\u062D\u0635")
    sec_opts = (T "4. \u0627\u0644\u0625\u0639\u062F\u0627\u062F\u0627\u062A (\u062A\u064F\u0642\u0631\u0623 \u062A\u0644\u0642\u0627\u0626\u064A\u0627\u064B \u0645\u0646 \u0645\u0644\u0641\u0643 \u0627\u0644\u062D\u0627\u0644\u064A)")
    opt_sdh = (T "\u062A\u0646\u0642\u064A\u0629 \u0627\u0644\u062D\u0648\u0627\u0631 \u0627\u0644\u0635\u0627\u0641\u064A \u0648\u0625\u0632\u0627\u0644\u0629 [\u064A\u062A\u0646\u0647\u062F] \u0648\u0627\u0644\u0645\u0624\u062B\u0631\u0627\u062A (strip_sdh)")
    opt_polish = (T "\u062A\u0646\u0639\u064A\u0645 \u0648\u062A\u0642\u0633\u064A\u0645 \u0627\u0644\u062A\u0631\u062C\u0645\u0629 \u0627\u0644\u0639\u0631\u0628\u064A\u0629 \u062A\u0644\u0642\u0627\u0626\u064A\u0627\u064B (polish_arabic)")
    opt_ass = (T "\u0625\u062E\u0631\u0627\u062C .ass \u0623\u0635\u064A\u0644 \u062A\u0644\u0642\u0627\u0626\u064A\u0627\u064B \u0644\u0645\u0644\u0641\u0627\u062A \u0627\u0644\u0623\u0646\u0645\u064A (output_format=auto)")
    opt_gloss = (T "\u0645\u0633\u0631\u062F \u0634\u062E\u0635\u064A\u0627\u062A \u062A\u0644\u0642\u0627\u0626\u064A \u0644\u062D\u0644\u0642\u0627\u062A \u0646\u0641\u0633 \u0627\u0644\u0645\u062C\u0644\u062F (glossary_scope=folder)")
    opt_uosc = (T "\u0625\u0636\u0627\u0641\u0629 \u0632\u0631 \u0627\u0644\u062A\u0631\u062C\u0645\u0629 \u0625\u0644\u0649 \u0634\u0631\u064A\u0637 uosc")
    uosc_already = (T "\u2713 \u0632\u0631 \u0627\u0644\u062A\u0631\u062C\u0645\u0629 \u0645\u0636\u0627\u0641 \u0628\u0627\u0644\u0641\u0639\u0644 \u0641\u064A uosc.conf")
    uosc_detected = (T "\u062A\u0645 \u0627\u0643\u062A\u0634\u0627\u0641 uosc \u2014 \u0633\u064A\u064F\u0636\u0627\u0641 \u0627\u0644\u0632\u0631 \u0628\u062C\u0627\u0646\u0628 \u0632\u0631 \u0627\u0644\u062A\u0631\u062C\u0645\u0627\u062A (\u0645\u0639 \u0646\u0633\u062E\u0629 \u0627\u062D\u062A\u064A\u0627\u0637\u064A\u0629 .bak\u200F)")
    uosc_missing = (T "\u0644\u0645 \u064A\u062A\u0645 \u0627\u0643\u062A\u0634\u0627\u0641 uosc \u0641\u064A \u0647\u0630\u0627 \u0627\u0644\u0645\u062C\u0644\u062F (\u0627\u062E\u062A\u064A\u0627\u0631\u064A \u2014 \u0627\u0644\u0625\u0636\u0627\u0641\u0629 \u062A\u0639\u0645\u0644 \u0628\u062F\u0648\u0646\u0647 \u0639\u0628\u0631 Ctrl+t\u200F)")
    btn_install = (T "\u062A\u062B\u0628\u064A\u062A \u0627\u0644\u0622\u0646")
    btn_update = (T "\u062A\u062D\u062F\u064A\u062B \u0627\u0644\u0622\u0646")
    btn_save = (T "\u062D\u0641\u0638 \u0627\u0644\u062A\u063A\u064A\u064A\u0631\u0627\u062A")
    btn_reinstall = (T "\u0625\u0639\u0627\u062F\u0629 \u062A\u062B\u0628\u064A\u062A / \u0625\u0635\u0644\u0627\u062D")
    btn_uninstall = (T "\u0625\u0632\u0627\u0644\u0629 \u0627\u0644\u0625\u0636\u0627\u0641\u0629")
    btn_close = (T "\u0625\u063A\u0644\u0627\u0642")
    btn_ok = (T "\u062D\u0633\u0646\u0627\u064B")
    btn_yes = (T "\u0646\u0639\u0645\u060C \u0623\u0632\u0644 \u0627\u0644\u0625\u0636\u0627\u0641\u0629")
    btn_no = (T "\u0625\u0644\u063A\u0627\u0621")
    ready_install = (T "\u062C\u0627\u0647\u0632 \u0644\u0644\u062A\u062B\u0628\u064A\u062A \u2014 \u062A\u062D\u0642\u0642 \u0645\u0646 \u0645\u062C\u0644\u062F mpv \u0648\u0627\u0636\u063A\u0637 \u00AB\u062A\u062B\u0628\u064A\u062A \u0627\u0644\u0622\u0646\u00BB.")
    ready_update = (T "\u064A\u062A\u0648\u0641\u0631 \u0625\u0635\u062F\u0627\u0631 \u0623\u062D\u062F\u062B ({1}) \u2014 \u0627\u0636\u063A\u0637 \u00AB\u062A\u062D\u062F\u064A\u062B \u0627\u0644\u0622\u0646\u00BB \u0645\u0639 \u0627\u0644\u062D\u0641\u0627\u0638 \u0639\u0644\u0649 \u0645\u0641\u062A\u0627\u062D\u0643 \u0648\u0625\u0639\u062F\u0627\u062F\u0627\u062A\u0643.")
    ready_uptodate = (T "\u0644\u062F\u064A\u0643 \u0623\u062D\u062F\u062B \u0625\u0635\u062F\u0627\u0631 (v{0}) \u2014 \u063A\u064A\u0651\u0631 \u0623\u064A \u062E\u064A\u0627\u0631 \u0644\u062D\u0641\u0638\u0647 \u0641\u0648\u0631\u0627\u064B\u060C \u0623\u0648 \u0627\u0636\u063A\u0637 \u00AB\u0625\u0639\u0627\u062F\u0629 \u062A\u062B\u0628\u064A\u062A\u00BB \u0639\u0646\u062F \u0627\u0644\u062D\u0627\u062C\u0629.")
    ready_dirty = (T "\u062A\u0645 \u062A\u0639\u062F\u064A\u0644 \u0627\u0644\u0625\u0639\u062F\u0627\u062F\u0627\u062A \u2014 \u0627\u0636\u063A\u0637 \u00AB\u062D\u0641\u0638 \u0627\u0644\u062A\u063A\u064A\u064A\u0631\u0627\u062A\u00BB \u0644\u062A\u0637\u0628\u064A\u0642\u0647\u0627 \u0641\u0648\u0631\u0627\u064B \u0628\u062F\u0648\u0646 \u0625\u0639\u0627\u062F\u0629 \u062A\u062D\u0645\u064A\u0644.")
    dir_portable = (T "\u062A\u0645 \u0627\u0643\u062A\u0634\u0627\u0641 \u0646\u0633\u062E\u0629 mpv \u0645\u062D\u0645\u0648\u0644\u0629 (portable_config) \u2713")
    dir_portable_auto = (T "\u062A\u0645 \u062A\u062D\u0648\u064A\u0644 \u0627\u0644\u0645\u0633\u0627\u0631 \u062A\u0644\u0642\u0627\u0626\u064A\u0627\u064B \u0625\u0644\u0649 \u0645\u062C\u0644\u062F portable_config \u0627\u0644\u062F\u0627\u062E\u0644\u064A \u2713")
    dir_standard = (T "\u062A\u0645 \u0627\u0643\u062A\u0634\u0627\u0641 \u0645\u062C\u0644\u062F \u0625\u0639\u062F\u0627\u062F\u0627\u062A mpv \u0627\u0644\u0642\u064A\u0627\u0633\u064A \u2713")
    dir_new = (T "\u0633\u064A\u062A\u0645 \u0625\u0646\u0634\u0627\u0621 \u0627\u0644\u0645\u062C\u0644\u062F \u062A\u0644\u0642\u0627\u0626\u064A\u0627\u064B \u0639\u0646\u062F \u0627\u0644\u062A\u062B\u0628\u064A\u062A")
    py_ok = (T "Python \u062C\u0627\u0647\u0632 \u2713")
    py_missing = (T "\u200EPython 3.8+\u200E \u063A\u064A\u0631 \u0645\u062B\u0628\u062A (\u0645\u0637\u0644\u0648\u0628 \u0644\u0644\u062A\u0634\u063A\u064A\u0644)")
    ff_ok = (T "FFmpeg \u062C\u0627\u0647\u0632 \u2713")
    ff_missing = (T "FFmpeg \u063A\u064A\u0631 \u0645\u062B\u0628\u062A (\u0645\u0637\u0644\u0648\u0628 \u0641\u0642\u0637 \u0644\u0644\u062A\u0631\u062C\u0645\u0627\u062A \u0627\u0644\u0645\u062F\u0645\u062C\u0629 \u062F\u0627\u062E\u0644 MKV/MP4\u200F)")
    downloading = (T "\u062C\u0627\u0631\u064A \u062C\u0644\u0628 \u0623\u062D\u062F\u062B \u0625\u0635\u062F\u0627\u0631 \u0645\u0646 GitHub Releases...")
    extracting = (T "\u062C\u0627\u0631\u064A \u062A\u062B\u0628\u064A\u062A \u0627\u0644\u0645\u0644\u0641\u0627\u062A \u0648\u062A\u062D\u062F\u064A\u062B \u0627\u0644\u0625\u0639\u062F\u0627\u062F\u0627\u062A...")
    done_title = (T "\u062A\u0645 \u0627\u0644\u062A\u062B\u0628\u064A\u062A \u0628\u0646\u062C\u0627\u062D")
    done_update_title = (T "\u062A\u0645 \u0627\u0644\u062A\u062D\u062F\u064A\u062B \u0628\u0646\u062C\u0627\u062D")
    done_save_title = (T "\u062A\u0645 \u062D\u0641\u0638 \u0627\u0644\u062A\u063A\u064A\u064A\u0631\u0627\u062A")
    done_msg = (T "\u062A\u0645 \u062A\u062B\u0628\u064A\u062A \u0625\u0636\u0627\u0641\u0629 mpv-live-subtrans\u200F (\u0627\u0644\u0625\u0635\u062F\u0627\u0631 {0})\u200F \u0628\u0646\u062C\u0627\u062D \u0641\u064A \u0645\u062C\u0644\u062F mpv.`n`n{1}\u0627\u0641\u062A\u062D \u0623\u064A \u0641\u064A\u0644\u0645 \u0623\u0648 \u062D\u0644\u0642\u0629 \u0623\u0646\u0645\u064A \u0641\u064A mpv \u0648\u0627\u0636\u063A\u0637 Ctrl+t \u0644\u0628\u062F\u0621 \u0627\u0644\u062A\u0631\u062C\u0645\u0629 \u0627\u0644\u0641\u0648\u0631\u064A\u0629.`nAlt+t \u0644\u0644\u062A\u0631\u062C\u0645\u0629 \u0627\u0644\u0645\u0632\u062F\u0648\u062C\u0629  |  Ctrl+Shift+t \u0644\u0644\u0642\u0627\u0626\u0645\u0629 \u0648\u062A\u0628\u062F\u064A\u0644 \u0627\u0644\u0646\u0645\u0627\u0630\u062C.")
    done_save_msg = (T "\u062A\u0645 \u062D\u0641\u0638 \u0625\u0639\u062F\u0627\u062F\u0627\u062A\u0643 \u0628\u0646\u062C\u0627\u062D \u0641\u064A llm_subtrans.conf.`n`n{0}\u0623\u0639\u062F \u062A\u0634\u063A\u064A\u0644 mpv \u0625\u0630\u0627 \u0643\u0627\u0646 \u0645\u0641\u062A\u0648\u062D\u0627\u064B \u0644\u062A\u0637\u0628\u064A\u0642 \u0627\u0644\u062A\u0639\u062F\u064A\u0644\u0627\u062A.")
    restart_mpv_note = (T "\u062A\u0646\u0628\u064A\u0647: \u0645\u0634\u063A\u0651\u0644 mpv \u0645\u0641\u062A\u0648\u062D \u062D\u0627\u0644\u064A\u0627\u064B \u2014 \u0623\u0639\u062F \u062A\u0634\u063A\u064A\u0644\u0647 \u0644\u062A\u0641\u0639\u064A\u0644 \u0627\u0644\u062A\u063A\u064A\u064A\u0631\u0627\u062A.`n`n")
    uosc_added_note = (T "\u062A\u0645\u062A \u0625\u0636\u0627\u0641\u0629 \u0632\u0631 \u0627\u0644\u062A\u0631\u062C\u0645\u0629 \u0625\u0644\u0649 uosc.conf \u0628\u0646\u062C\u0627\u062D \u2713`n")
    err_title = (T "\u062A\u0639\u0630\u0651\u0631 \u0625\u0643\u0645\u0627\u0644 \u0627\u0644\u0639\u0645\u0644\u064A\u0629")
    err_dir = (T "\u064A\u0631\u062C\u0649 \u062A\u062D\u062F\u064A\u062F \u0645\u0633\u0627\u0631 \u0645\u062C\u0644\u062F \u0625\u0639\u062F\u0627\u062F\u0627\u062A mpv \u0623\u0648\u0644\u0627\u064B.")
    winget_missing = (T "\u0623\u062F\u0627\u0629 winget \u063A\u064A\u0631 \u0645\u062A\u0648\u0641\u0631\u0629\u061B \u064A\u0631\u062C\u0649 \u0627\u0644\u062A\u062B\u0628\u064A\u062A \u0645\u0646 \u0627\u0644\u0645\u0648\u0642\u0639 \u0627\u0644\u0631\u0633\u0645\u064A.")
    winget_launched = (T "\u062A\u0645 \u0641\u062A\u062D \u0646\u0627\u0641\u0630\u0629 \u0627\u0644\u062A\u062B\u0628\u064A\u062A \u0639\u0628\u0631 winget \u2014 \u0627\u0636\u063A\u0637 \u00AB\u062A\u062D\u062F\u064A\u062B \u0627\u0644\u0641\u062D\u0635\u00BB \u0628\u0639\u062F \u0627\u0644\u0627\u0646\u062A\u0647\u0627\u0621.")
    uninst_confirm = (T "\u0647\u0644 \u062A\u0631\u064A\u062F \u0625\u0632\u0627\u0644\u0629 scripts\llm-subtrans \u0648\u0645\u0644\u0641\u0627\u062A \u0627\u0644\u0643\u0627\u0634 \u0645\u0646 \u0647\u0630\u0627 \u0627\u0644\u0645\u062C\u0644\u062F\u061F`n`n\u0645\u0644\u0627\u062D\u0638\u0629: \u0633\u062A\u0628\u0642\u0649 \u0645\u0644\u0641\u0627\u062A \u0627\u0644\u062A\u0631\u062C\u0645\u0629 \u0628\u062C\u0627\u0646\u0628 \u0623\u0641\u0644\u0627\u0645\u0643 \u0648\u0645\u0644\u0641 llm_subtrans.conf \u0633\u0644\u064A\u0645\u0629 \u0643\u0645\u0627 \u0647\u064A.")
    uninst_done = (T "\u062A\u0645\u062A \u0625\u0632\u0627\u0644\u0629 \u0627\u0644\u0625\u0636\u0627\u0641\u0629 \u0628\u0646\u062C\u0627\u062D. (\u0645\u0644\u0641 \u0625\u0639\u062F\u0627\u062F\u0627\u062A\u0643 llm_subtrans.conf \u0648\u062A\u0631\u062C\u0645\u0627\u062A \u0623\u0641\u0644\u0627\u0645\u0643 \u0644\u0645 \u062A\u064F\u0645\u0633\u0651).")
}
    en = @{
    title = (T "mpv-live-subtrans - Installer & Updater")
    header_sub = (T "Zero-Dependency Seek-Aware Live AI Subtitle Translator for mpv")
    badge_fresh = (T "Fresh Install")
    badge_uptodate = (T "Up to Date \u2713 (v{0})")
    badge_update_avail = (T "Update Available: v{0} -> {1}")
    badge_installed = (T "Installed: v{0}")
    sec_dir = (T "1. mpv Configuration Directory")
    browse = (T "Browse...")
    sec_key = (T "2. Gemini API Key (or OpenAI-Compatible Provider)")
    get_key = (T "Get Free Key \u2197")
    key_hint_new = (T "Paste your API key here (or leave empty to configure later in llm_subtrans.conf)")
    key_hint_conf = (T "\u2713 API key already saved in llm_subtrans.conf \u2014 leave empty to keep it unchanged")
    key_hint_mpvconf = (T "\u2713 API key already saved in mpv.conf \u2014 leave empty to keep it unchanged")
    key_hint_env = (T "\u2713 Detected API key in OS environment ({0}) \u2014 leave empty to keep using it")
    sec_env = (T "3. Requirements Check")
    install_py = (T "Install Python (winget)")
    install_ff = (T "Install FFmpeg (winget)")
    refresh = (T "Refresh")
    sec_opts = (T "4. Settings (auto-loaded from your existing config)")
    opt_sdh = (T "Pure-dialogue SDH filter \u2014 remove [sighs], (whispers), music (strip_sdh)")
    opt_polish = (T "Arabic punctuation polish & balanced 2-line wrap (polish_arabic)")
    opt_ass = (T "Auto native .ass output for anime ASS/SSA sources (output_format=auto)")
    opt_gloss = (T "Auto folder-scoped series character glossary (glossary_scope=folder)")
    opt_uosc = (T "Add translate button to uosc toolbar")
    uosc_already = (T "\u2713 Translate button is already configured in uosc.conf")
    uosc_detected = (T "Detected uosc \u2014 will add button next to Subtitles (creates uosc.conf.bak)")
    uosc_missing = (T "uosc not detected in this folder (optional \u2014 Ctrl+t works without uosc)")
    btn_install = (T "Install Now")
    btn_update = (T "Update Now")
    btn_save = (T "Save Changes")
    btn_reinstall = (T "Reinstall / Repair")
    btn_uninstall = (T "Uninstall")
    btn_close = (T "Close")
    btn_ok = (T "OK")
    btn_yes = (T "Yes, Uninstall")
    btn_no = (T "Cancel")
    ready_install = (T "Ready \u2014 verify your mpv folder and click 'Install Now'.")
    ready_update = (T "Newer release available ({1}) \u2014 click 'Update Now' while keeping your key and settings.")
    ready_uptodate = (T "You are on the latest version (v{0}) \u2014 tweak any option to save instantly, or click 'Reinstall / Repair'.")
    ready_dirty = (T "Settings modified \u2014 click 'Save Changes' to apply immediately without re-downloading.")
    dir_portable = (T "Detected portable mpv config (portable_config) \u2713")
    dir_portable_auto = (T "Automatically redirected to inner portable_config directory \u2713")
    dir_standard = (T "Detected standard mpv config directory \u2713")
    dir_new = (T "Folder will be created automatically on install")
    py_ok = (T "Python ready \u2713")
    py_missing = (T "Python 3.8+ not found (required)")
    ff_ok = (T "FFmpeg ready \u2713")
    ff_missing = (T "FFmpeg not found (only needed for embedded MKV/MP4 tracks)")
    downloading = (T "Fetching latest release from GitHub Releases...")
    extracting = (T "Installing plugin files and updating configuration...")
    done_title = (T "Installation Complete \u2713")
    done_update_title = (T "Update Complete \u2713")
    done_save_title = (T "Settings Saved \u2713")
    done_msg = (T "mpv-live-subtrans ({0}) installed successfully!`n`n{1}Open any movie or anime episode in mpv and press Ctrl+t to start live translation.`nAlt+t: Dual subtitles  |  Ctrl+Shift+t: Menu / Switch models.")
    done_save_msg = (T "Your settings were saved cleanly to llm_subtrans.conf.`n`n{0}Restart mpv if it is currently running.")
    restart_mpv_note = (T "Note: mpv is currently running \u2014 restart mpv to apply the changes.`n`n")
    uosc_added_note = (T "Added translate button to uosc.conf \u2713`n")
    err_title = (T "Operation Failed")
    err_dir = (T "Please choose a valid mpv configuration directory.")
    winget_missing = (T "winget is not available on this system; please install manually.")
    winget_launched = (T "Launched winget installer window \u2014 click 'Refresh' once finished.")
    uninst_confirm = (T "Remove scripts\llm-subtrans and plugin cache from this mpv folder?`n`nYour movie subtitles and llm_subtrans.conf will be kept safe.")
    uninst_done = (T "Plugin uninstalled cleanly. (Your llm_subtrans.conf and movie subtitles were left untouched).")
}
}

Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Windows.Forms, System.IO.Compression.FileSystem

function Find-AllMpvConfigDirs {
    $seen = @{}
    $scored = New-Object System.Collections.Generic.List[object]

    function Add-Candidate([string]$p, [int]$baseBonus) {
        if (-not $p) { return }
        $norm = $p.TrimEnd('\')
        $key = $norm.ToLower()
        if ($seen.ContainsKey($key)) { return }
        $seen[$key] = $true
        $exists = Test-Path $norm
        $score = $baseBonus
        if ($exists) { $score += 10 }
        if ($exists -and (Test-Path (Join-Path $norm "mpv.conf"))) { $score += 40 }
        if ($exists -and ((Test-Path (Join-Path $norm "scripts\uosc")) -or (Test-Path (Join-Path $norm "script-opts\uosc.conf")))) { $score += 30 }
        if ($exists -and (Test-Path (Join-Path $norm "script-opts\llm_subtrans.conf"))) { $score += 50 }
        if ($exists -and (Test-Path (Join-Path $norm "scripts\llm-subtrans\subtrans.py"))) { $score += 20 }
        $scored.Add([PSCustomObject]@{ Path = $norm; Score = $score; Exists = $exists })
    }

    # 1. Running mpv process (highest confidence!)
    try {
        $runningMpv = Get-Process "mpv" -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($runningMpv -and $runningMpv.Path) {
            $pDir = Join-Path (Split-Path -Parent $runningMpv.Path) "portable_config"
            if (Test-Path $pDir) { Add-Candidate $pDir 60 }
        }
    } catch {}

    # 2. mpv in PATH
    $mpvCmd = Get-Command "mpv.exe" -ErrorAction SilentlyContinue
    if (-not $mpvCmd) { $mpvCmd = Get-Command "mpv" -ErrorAction SilentlyContinue }
    if ($mpvCmd -and $mpvCmd.Source) {
        $pDir = Join-Path (Split-Path -Parent $mpvCmd.Source) "portable_config"
        if (Test-Path $pDir) { Add-Candidate $pDir 45 }
    }

    # 3. Windows Registry mpv.exe association
    foreach ($regPath in @(
        "HKCU:\Software\Classes\Applications\mpv.exe\shell\open\command",
        "HKLM:\Software\Classes\Applications\mpv.exe\shell\open\command"
    )) {
        try {
            if (Test-Path $regPath) {
                $cmdVal = (Get-ItemProperty -Path $regPath -ErrorAction SilentlyContinue).'(default)'
                if ($cmdVal -and ($cmdVal -match '"([^"]+mpv\.exe)"')) {
                    $pDir = Join-Path (Split-Path -Parent $Matches[1]) "portable_config"
                    if (Test-Path $pDir) { Add-Candidate $pDir 40 }
                }
            }
        } catch {}
    }

    # 4. Common portable locations
    foreach ($cand in @(
        "C:\Programs\mpv\portable_config",
        "C:\mpv\portable_config",
        "D:\Programs\mpv\portable_config",
        "D:\mpv\portable_config",
        (Join-Path $env:USERPROFILE "scoop\apps\mpv\current\portable_config"),
        (Join-Path $env:USERPROFILE "mpv\portable_config"),
        (Join-Path $env:LOCALAPPDATA "mpv\portable_config")
    )) {
        if (Test-Path $cand) { Add-Candidate $cand 25 }
    }

    # 5. Standard %APPDATA%\mpv (always included as fallback)
    $std = Join-Path $env:APPDATA "mpv"
    Add-Candidate $std 15

    return @($scored | Sort-Object Score -Descending)
}

function Resolve-MpvConfigDir([string]$rawPath) {
    $p = $rawPath.Trim().Trim('"')
    if (-not $p) { return @{ Path = ""; Redirected = $false } }
    $innerPortable = Join-Path $p "portable_config"
    if ((Test-Path $innerPortable) -and -not ($p -match '(?i)portable_config\\?$')) {
        return @{ Path = $innerPortable; Redirected = $true }
    }
    return @{ Path = $p; Redirected = $false }
}

function Get-InstalledPluginVersion([string]$dirPath) {
    if (-not $dirPath) { return $null }
    $pyPath = Join-Path $dirPath "scripts\llm-subtrans\subtrans.py"
    if (-not (Test-Path $pyPath)) { return $null }
    try {
        $head = Get-Content -Path $pyPath -TotalCount 65 -Encoding UTF8 -ErrorAction SilentlyContinue
        foreach ($ln in $head) {
            if ($ln -match '^\s*VERSION\s*=\s*"([^"]+)"') { return $Matches[1] }
        }
        return "1.0.x"
    } catch {
        return "installed"
    }
}

function Compare-SemVerStrings([string]$installedVer, [string]$latestTag) {
    if (-not $installedVer -or -not $latestTag) { return 0 }
    $a = $installedVer.Trim().TrimStart('v')
    $b = $latestTag.Trim().TrimStart('v')
    try {
        $va = [version]$a
        $vb = [version]$b
        return $va.CompareTo($vb)
    } catch {
        return [string]::Compare($a, $b, $true)
    }
}

function Test-PythonAvailable {
    foreach ($bin in @("python", "py", "python3")) {
        $cmd = Get-Command $bin -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -and ($cmd.Source -notlike "*\WindowsApps\*")) {
            try {
                $out = & $cmd.Source -c "import sys; assert sys.version_info >= (3,8); print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                if ($LASTEXITCODE -eq 0 -and $out) {
                    return ($out | Select-Object -First 1).Trim()
                }
            } catch {}
        }
    }
    $pyRoot = Join-Path $env:LOCALAPPDATA "Programs\Python"
    if (Test-Path $pyRoot) {
        $dirs = Get-ChildItem $pyRoot -Directory -ErrorAction SilentlyContinue | Sort-Object {
            if ($_.Name -match 'Python(\d)(\d+)') { ([int]$Matches[1] * 100) + [int]$Matches[2] } else { 0 }
        } -Descending
        foreach ($d in $dirs) {
            $exe = Join-Path $d.FullName "python.exe"
            if (Test-Path $exe) {
                try {
                    $out = & $exe -c "import sys; assert sys.version_info >= (3,8); print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
                    if ($LASTEXITCODE -eq 0 -and $out) { return ($out | Select-Object -First 1).Trim() }
                } catch {}
            }
        }
    }
    $scoopPy = Join-Path $env:USERPROFILE "scoop\shims\python.exe"
    if (Test-Path $scoopPy) {
        try {
            $out = & $scoopPy -c "import sys; assert sys.version_info >= (3,8); print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out) { return ($out | Select-Object -First 1).Trim() }
        } catch {}
    }
    return $null
}

function Test-FfmpegAvailable([string]$mpvConfigDir) {
    $cmd = Get-Command "ffmpeg" -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $extraCands = New-Object System.Collections.Generic.List[string]
    if ($mpvConfigDir) {
        $extraCands.Add((Join-Path $mpvConfigDir "ffmpeg.exe"))
        $extraCands.Add((Join-Path $mpvConfigDir "bin\ffmpeg.exe"))
        $parentDir = Split-Path -Parent $mpvConfigDir
        if ($parentDir) {
            $extraCands.Add((Join-Path $parentDir "ffmpeg.exe"))
            $extraCands.Add((Join-Path $parentDir "bin\ffmpeg.exe"))
        }
    }
    $extraCands.Add((Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\ffmpeg.exe"))
    $extraCands.Add((Join-Path $env:USERPROFILE "scoop\shims\ffmpeg.exe"))
    foreach ($c in $extraCands) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    $wingetPkg = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages"
    if (Test-Path $wingetPkg) {
        $found = Get-ChildItem $wingetPkg -Filter "ffmpeg.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($found) { return $found.FullName }
    }
    return $null
}

function Read-ExistingConfMap([string]$dirPath) {
    $map = @{}
    $confPath = Join-Path $dirPath "script-opts\llm_subtrans.conf"
    if (-not (Test-Path $confPath)) { return $map }
    try {
        $raw = [System.IO.File]::ReadAllText($confPath, [System.Text.Encoding]::UTF8).TrimStart([char]0xFEFF)
        foreach ($ln in ($raw -split "`r?`n")) {
            $tr = $ln.Trim()
            if ($tr -eq "" -or $tr.StartsWith("#")) { continue }
            if ($tr -match '^([^=]+)=(.*)$') {
                $k = $Matches[1].Trim().ToLower()
                $v = $Matches[2].Trim().Trim('"').Trim("'")
                $map[$k] = $v
            }
        }
    } catch {}
    return $map
}

function Find-EnvApiKeyName {
    foreach ($name in @("LLM_SUBTRANS_API_KEY","GEMINI_API_KEY","GOOGLE_API_KEY","OPENAI_API_KEY","OPENROUTER_API_KEY","DEEPSEEK_API_KEY","GROQ_API_KEY")) {
        foreach ($scope in @("Process", "User", "Machine")) {
            try {
                $val = [System.Environment]::GetEnvironmentVariable($name, $scope)
                if ($val -and $val.Trim() -ne "") { return $name }
            } catch {}
        }
    }
    return $null
}

function Test-MpvConfHasApiKey([string]$dirPath) {
    if (-not $dirPath) { return $false }
    $mpvConf = Join-Path $dirPath "mpv.conf"
    if (-not (Test-Path $mpvConf)) { return $false }
    try {
        $raw = [System.IO.File]::ReadAllText($mpvConf, [System.Text.Encoding]::UTF8).TrimStart([char]0xFEFF)
        foreach ($ln in ($raw -split "`r?`n")) {
            $tr = $ln.Trim()
            if ($tr -eq "" -or $tr.StartsWith("#")) { continue }
            if ($tr -match '(?i)llm_subtrans-api_key(?:_file)?\s*=\s*[^,\s#]+') { return $true }
        }
    } catch {}
    return $false
}

function Get-UoscState([string]$dirPath) {
    if (-not $dirPath) { return @{ Installed = $false; HasButton = $false } }
    $uoscConf = Join-Path $dirPath "script-opts\uosc.conf"
    $uoscInstalled = (Test-Path (Join-Path $dirPath "scripts\uosc")) -or (Test-Path (Join-Path $dirPath "scripts\uosc.lua")) -or (Test-Path $uoscConf)
    $hasButton = $false
    if (Test-Path $uoscConf) {
        try {
            $raw = [System.IO.File]::ReadAllText($uoscConf, [System.Text.Encoding]::UTF8).TrimStart([char]0xFEFF)
            $lastControls = $null
            foreach ($ln in ($raw -split "`r?`n")) {
                $tr = $ln.Trim()
                if ($tr -match '^(?i)controls\s*=(.*)$') {
                    $lastControls = $Matches[1]
                }
            }
            if ($null -ne $lastControls -and ($lastControls -match 'button:llm_subtrans')) {
                $hasButton = $true
            }
        } catch {}
    }
    return @{ Installed = $uoscInstalled; HasButton = $hasButton }
}

function Set-ConfOption([string]$confPath, [string]$key, [string]$val) {
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $raw = if (Test-Path $confPath) { [System.IO.File]::ReadAllText($confPath, [System.Text.Encoding]::UTF8) } else { "" }
    $raw = $raw.TrimStart([char]0xFEFF)
    $eol = if ($raw.Contains("`r`n")) { "`r`n" } else { "`n" }
    $lines = if ($raw -ne "") { $raw -split "`r?`n" } else { @() }
    $out = New-Object System.Collections.Generic.List[string]
    $replaced = $false
    $pat = "^\s*" + [regex]::Escape($key) + "\s*="
    foreach ($ln in $lines) {
        if (-not $replaced -and ($ln -match $pat)) {
            $out.Add("$key=$val")
            $replaced = $true
        } else {
            $out.Add($ln)
        }
    }
    while ($out.Count -gt 0 -and $out[$out.Count - 1] -eq "") { $out.RemoveAt($out.Count - 1) }
    if (-not $replaced) { $out.Add("$key=$val") }
    $parent = Split-Path -Parent $confPath
    if ($parent -and -not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    [System.IO.File]::WriteAllText($confPath, ($out -join $eol) + $eol, $utf8NoBom)
}

function Add-UoscButtonIfRequested([string]$dirPath) {
    $optsDir = Join-Path $dirPath "script-opts"
    if (-not (Test-Path $optsDir)) { New-Item -ItemType Directory -Path $optsDir -Force | Out-Null }
    $uoscConf = Join-Path $optsDir "uosc.conf"
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)

    if (-not (Test-Path $uoscConf)) {
        $content = "# Added by mpv-live-subtrans installer`r`ncontrols=$DefaultUoscControls`r`n"
        [System.IO.File]::WriteAllText($uoscConf, $content, $utf8NoBom)
        return $true
    }

    $raw = [System.IO.File]::ReadAllText($uoscConf, [System.Text.Encoding]::UTF8).TrimStart([char]0xFEFF)
    $eol = if ($raw.Contains("`r`n")) { "`r`n" } else { "`n" }
    $rawLines = $raw -split "`r?`n"
    $lines = New-Object System.Collections.Generic.List[string]
    $cleanedOrphan = $false
    # Clean any stray orphan `,button:llm_subtrans` line from legacy runs
    foreach ($rl in $rawLines) {
        if ($rl.Trim() -eq ",button:llm_subtrans") { $cleanedOrphan = $true; continue }
        $lines.Add($rl)
    }

    # Locate the LAST active `controls=` line (mpv script-opts uses last-key-wins)
    $lastControlsIdx = -1
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i].Trim() -match '^(?i)controls\s*=(.*)$') {
            $lastControlsIdx = $i
        }
    }

    $modified = $false
    if ($lastControlsIdx -ge 0) {
        $tr = $lines[$lastControlsIdx].Trim()
        if ($tr -match '^(?i)controls\s*=(.*)$') {
            $rhs = $Matches[1].Trim()
            if ($rhs -notmatch 'button:llm_subtrans') {
                if ($rhs -match '(<[^>]+>)?subtitles') {
                    $newRhs = [regex]::Replace($rhs, '((?:<[^>]+>)?subtitles)', '$1,<video,audio>button:llm_subtrans', 1)
                    $lines[$lastControlsIdx] = "controls=$newRhs"
                } else {
                    $sep = if ($rhs -ne "") { "," } else { "" }
                    $lines[$lastControlsIdx] = "controls=$rhs$sep<video,audio>button:llm_subtrans"
                }
                $modified = $true
            }
        }
    } else {
        while ($lines.Count -gt 0 -and $lines[$lines.Count - 1] -eq "") { $lines.RemoveAt($lines.Count - 1) }
        $lines.Add("# Added by mpv-live-subtrans installer")
        $lines.Add("controls=$DefaultUoscControls")
        $modified = $true
    }

    if (-not $modified -and -not $cleanedOrphan) { return $false }
    while ($lines.Count -gt 0 -and $lines[$lines.Count - 1] -eq "") { $lines.RemoveAt($lines.Count - 1) }
    Copy-Item $uoscConf "$uoscConf.bak" -Force
    [System.IO.File]::WriteAllText($uoscConf, ($lines -join $eol) + $eol, $utf8NoBom)
    return $modified
}

function Remove-UoscButtonIfPresent([string]$dirPath) {
    $uoscConf = Join-Path $dirPath "script-opts\uosc.conf"
    if (-not (Test-Path $uoscConf)) { return $false }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $raw = [System.IO.File]::ReadAllText($uoscConf, [System.Text.Encoding]::UTF8).TrimStart([char]0xFEFF)
    $eol = if ($raw.Contains("`r`n")) { "`r`n" } else { "`n" }
    $lines = New-Object System.Collections.Generic.List[string]
    $changed = $false
    foreach ($rl in ($raw -split "`r?`n")) {
        if ($rl.Trim() -eq ",button:llm_subtrans") { $changed = $true; continue }
        if ($rl.Trim() -match '^(?i)controls\s*=(.*)$') {
            $rhs = $Matches[1]
            if ($rhs -match 'button:llm_subtrans') {
                $newRhs = [regex]::Replace($rhs, ',?(?:<[^>]+>)?button:llm_subtrans', '')
                $newRhs = $newRhs.TrimStart(',') -replace ',,+', ','
                $lines.Add("controls=$newRhs")
                $changed = $true
                continue
            }
        }
        $lines.Add($rl)
    }
    if (-not $changed) { return $false }
    while ($lines.Count -gt 0 -and $lines[$lines.Count - 1] -eq "") { $lines.RemoveAt($lines.Count - 1) }
    Copy-Item $uoscConf "$uoscConf.bak" -Force
    [System.IO.File]::WriteAllText($uoscConf, ($lines -join $eol) + $eol, $utf8NoBom)
    return $true
}

function Resolve-LatestReleaseDownload {
    $headers = @{ "User-Agent" = "mpv-live-subtrans-installer" }
    try {
        $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/$RepoSlug/releases/latest" -Headers $headers -TimeoutSec 12
        $tag = $rel.tag_name
        $asset = $rel.assets | Where-Object { $_.name -like "mpv-live-subtrans-*.zip" } | Select-Object -First 1
        $shaAsset = $rel.assets | Where-Object { $_.name -like "mpv-live-subtrans-*.zip.sha256" } | Select-Object -First 1
        if ($tag -and $asset) {
            return @{
                Tag = $tag
                Url = $asset.browser_download_url
                ShaUrl = if ($shaAsset) { $shaAsset.browser_download_url } else { $null }
            }
        }
    } catch {}

    $req = [System.Net.HttpWebRequest]::Create("https://github.com/$RepoSlug/releases/latest")
    $req.UserAgent = "mpv-live-subtrans-installer"
    $req.AllowAutoRedirect = $false
    $req.Timeout = 12000
    $resp = $req.GetResponse()
    try {
        $loc = $resp.Headers["Location"]
        if ($loc -and ($loc -match '/releases/tag/(v[^/?#]+)')) {
            $tag = $Matches[1]
            $zipUrl = "https://github.com/$RepoSlug/releases/download/$tag/mpv-live-subtrans-$tag.zip"
            return @{ Tag = $tag; Url = $zipUrl; ShaUrl = "$zipUrl.sha256" }
        }
    } finally {
        $resp.Close()
    }
    throw "Could not resolve latest release archive from GitHub."
}

function Verify-ReleaseArchiveSha256([string]$zipPath, [string]$shaUrl) {
    if (-not $shaUrl) { return }
    $rawSha = $null
    try {
        $resp = Invoke-WebRequest -Uri $shaUrl -Headers @{ "User-Agent" = "mpv-live-subtrans-installer" } -UseBasicParsing -TimeoutSec 20
        $rawSha = $resp.Content
    } catch {
        $statusCode = $null
        if ($_.Exception.Response) {
            try { $statusCode = [int]$_.Exception.Response.StatusCode } catch {}
        }
        if ($statusCode -eq 404) { return }
        throw "Failed to fetch SHA-256 checksum ($shaUrl): $($_.Exception.Message)"
    }
    if (-not $rawSha) { return }
    $shaStr = if ($rawSha -is [byte[]]) { [System.Text.Encoding]::UTF8.GetString($rawSha) } else { [string]$rawSha }
    if ($shaStr -match '([0-9a-fA-F]{64})') {
        $expected = $Matches[1].ToLowerInvariant()
        $actual = (Get-FileHash -Path $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actual -ne $expected) {
            throw "SHA-256 checksum mismatch! Expected $expected, got $actual."
        }
    } else {
        throw "Invalid SHA-256 checksum format received from GitHub Releases."
    }
}

function Show-DarkDialog([string]$titleText, [string]$bodyText, [string]$kind = "info", [bool]$yesNo = $false) {
    $d = $LangData[$script:CurLang]
    $flow = if ($script:CurLang -eq "ar") { "RightToLeft" } else { "LeftToRight" }
    $accent = switch ($kind) {
        "success" { "#22C55E" }
        "warning" { "#FBBF24" }
        "error"   { "#F87171" }
        default   { "#38BDF8" }
    }
    $glyph = switch ($kind) {
        "success" { (T "\u2713") }
        "warning" { "!" }
        "error"   { (T "\u2715") }
        default   { "i" }
    }

    $dlgXaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Width="470" SizeToContent="Height" WindowStartupLocation="CenterOwner"
        Background="#0F172A" Foreground="#F1F5F9" FontFamily="Segoe UI, Tahoma"
        ResizeMode="NoResize" ShowInTaskbar="False">
    <Window.Resources>
        <Style TargetType="Button" x:Key="DlgBtn">
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="bd" Background="{TemplateBinding Background}" BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="{TemplateBinding BorderThickness}" CornerRadius="6" Padding="{TemplateBinding Padding}">
                            <ContentPresenter RecognizesAccessKey="False" HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="bd" Property="Opacity" Value="0.88"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
    </Window.Resources>
    <Grid x:Name="DlgGrid" Margin="20">
        <Grid.RowDefinitions>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="Auto"/>
        </Grid.RowDefinitions>
        <StackPanel Grid.Row="0" Orientation="Horizontal" Margin="0,0,0,12">
            <Border Width="28" Height="28" CornerRadius="14" Background="#1E293B" BorderBrush="$accent" BorderThickness="1.5" Margin="0,0,10,0">
                <TextBlock Text="$glyph" Foreground="$accent" FontWeight="Bold" FontSize="14" HorizontalAlignment="Center" VerticalAlignment="Center"/>
            </Border>
            <TextBlock x:Name="DlgTitle" FontSize="15.5" FontWeight="Bold" Foreground="#F8FAFC" VerticalAlignment="Center" TextWrapping="Wrap"/>
        </StackPanel>
        <Border Grid.Row="1" Background="#1E293B" CornerRadius="8" Padding="14,12" Margin="0,0,0,16" BorderBrush="#334155" BorderThickness="1">
            <TextBlock x:Name="DlgBody" FontSize="12.5" Foreground="#E2E8F0" TextWrapping="Wrap" LineHeight="21"/>
        </Border>
        <StackPanel Grid.Row="2" Orientation="Horizontal" HorizontalAlignment="Right">
            <Button x:Name="DlgBtnPrimary" Style="{StaticResource DlgBtn}" Padding="22,7" Margin="0,0,8,0" Background="#0EA5E9" Foreground="#FFFFFF" BorderBrush="#38BDF8" FontWeight="SemiBold"/>
            <Button x:Name="DlgBtnCancel" Style="{StaticResource DlgBtn}" Padding="16,7" Background="#1E293B" Foreground="#E2E8F0" BorderBrush="#334155" Visibility="Collapsed"/>
        </StackPanel>
    </Grid>
</Window>
"@
    $dr = New-Object System.Xml.XmlNodeReader ([xml]$dlgXaml)
    $dlg = [Windows.Markup.XamlReader]::Load($dr)
    if ($win -and $win.IsVisible) { $dlg.Owner = $win } else { $dlg.WindowStartupLocation = "CenterScreen" }
    $dlg.Title = $titleText
    $dlg.FindName("DlgGrid").FlowDirection = $flow
    $dlg.FindName("DlgTitle").Text = $titleText
    $dlg.FindName("DlgBody").Text = $bodyText
    $btnP = $dlg.FindName("DlgBtnPrimary")
    $btnC = $dlg.FindName("DlgBtnCancel")

    $script:DlgResult = $false
    if ($yesNo) {
        $btnP.Content = $d.btn_yes
        $btnP.Background = "#DC2626"
        $btnP.BorderBrush = "#F87171"
        $btnC.Content = $d.btn_no
        $btnC.Visibility = "Visible"
    } else {
        $btnP.Content = $d.btn_ok
    }
    $btnP.Add_Click({ $script:DlgResult = $true; $dlg.Close() })
    $btnC.Add_Click({ $script:DlgResult = $false; $dlg.Close() })
    $dlg.ShowDialog() | Out-Null
    return $script:DlgResult
}

$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="mpv-live-subtrans" Width="660" Height="720" MinWidth="560" MinHeight="560"
        WindowStartupLocation="CenterScreen" Background="#0F172A" Foreground="#F1F5F9"
        FontFamily="Segoe UI, Tahoma" ResizeMode="CanResizeWithGrip">
    <Window.Resources>
        <Style TargetType="Button" x:Key="SecondaryBtn">
            <Setter Property="Background" Value="#1E293B"/>
            <Setter Property="Foreground" Value="#E2E8F0"/>
            <Setter Property="BorderBrush" Value="#334155"/>
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="Padding" Value="12,5"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="bd" Background="{TemplateBinding Background}" BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="{TemplateBinding BorderThickness}" CornerRadius="6" Padding="{TemplateBinding Padding}">
                            <ContentPresenter RecognizesAccessKey="False" HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="bd" Property="Background" Value="#334155"/>
                            </Trigger>
                            <Trigger Property="IsEnabled" Value="False">
                                <Setter Property="Opacity" Value="0.45"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
        <Style TargetType="Button" x:Key="DangerBtn" BasedOn="{StaticResource SecondaryBtn}">
            <Setter Property="Foreground" Value="#FCA5A5"/>
            <Setter Property="BorderBrush" Value="#7F1D1D"/>
            <Setter Property="Background" Value="#2A1215"/>
        </Style>
        <Style TargetType="Button" x:Key="PrimaryBtn" BasedOn="{StaticResource SecondaryBtn}">
            <Setter Property="Background" Value="#0EA5E9"/>
            <Setter Property="Foreground" Value="#FFFFFF"/>
            <Setter Property="BorderBrush" Value="#38BDF8"/>
            <Setter Property="FontWeight" Value="Bold"/>
            <Setter Property="FontSize" Value="13.5"/>
            <Setter Property="Padding" Value="22,9"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="bd" Background="{TemplateBinding Background}" BorderBrush="{TemplateBinding BorderBrush}"
                                BorderThickness="1" CornerRadius="7" Padding="{TemplateBinding Padding}">
                            <ContentPresenter RecognizesAccessKey="False" HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="bd" Property="Background" Value="#0284C7"/>
                            </Trigger>
                            <Trigger Property="IsEnabled" Value="False">
                                <Setter Property="Opacity" Value="0.5"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
        <Style TargetType="TextBox">
            <Setter Property="Background" Value="#0B1220"/>
            <Setter Property="Foreground" Value="#F8FAFC"/>
            <Setter Property="CaretBrush" Value="#38BDF8"/>
            <Setter Property="BorderBrush" Value="#334155"/>
            <Setter Property="BorderThickness" Value="1"/>
            <Setter Property="Padding" Value="8,6"/>
            <Setter Property="FontSize" Value="12.5"/>
        </Style>
        <Style TargetType="CheckBox">
            <Setter Property="Foreground" Value="#E2E8F0"/>
            <Setter Property="FontSize" Value="12"/>
            <Setter Property="Margin" Value="0,2.5,0,2.5"/>
            <Setter Property="Cursor" Value="Hand"/>
        </Style>
    </Window.Resources>

    <Grid x:Name="RootGrid" Margin="18,14,18,14">
        <Grid.RowDefinitions>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="*"/>
            <RowDefinition Height="Auto"/>
        </Grid.RowDefinitions>

        <Grid Grid.Row="0" Margin="0,0,0,10">
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width="*"/>
                <ColumnDefinition Width="Auto"/>
            </Grid.ColumnDefinitions>
            <StackPanel Grid.Column="0">
                <StackPanel Orientation="Horizontal">
                    <TextBlock Text="mpv-live-subtrans" FontSize="20" FontWeight="Bold" Foreground="#38BDF8"/>
                    <Border Background="#1E293B" BorderBrush="#334155" BorderThickness="1" CornerRadius="10" Padding="9,2" Margin="10,2,10,0" VerticalAlignment="Center">
                        <TextBlock x:Name="LblInstallBadge" FontSize="11" Foreground="#38BDF8" FontWeight="SemiBold"/>
                    </Border>
                </StackPanel>
                <TextBlock x:Name="LblHeaderSub" FontSize="12" Foreground="#94A3B8" Margin="0,2,0,0"/>
            </StackPanel>
            <Button x:Name="BtnLang" Grid.Column="1" Content="English" Style="{StaticResource SecondaryBtn}" VerticalAlignment="Top"/>
        </Grid>

        <ScrollViewer Grid.Row="1" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled">
            <StackPanel Margin="0,0,2,0">
                <Border Background="#1E293B" CornerRadius="8" Padding="12,10" Margin="0,0,0,8" BorderBrush="#334155" BorderThickness="1">
                    <StackPanel>
                        <TextBlock x:Name="LblSecDir" FontWeight="SemiBold" FontSize="13" Foreground="#F8FAFC" Margin="0,0,0,6"/>
                        <Grid>
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="Auto"/>
                            </Grid.ColumnDefinitions>
                            <TextBox x:Name="TxtMpvDir" Grid.Column="0" FlowDirection="LeftToRight"/>
                            <Button x:Name="BtnBrowse" Grid.Column="1" Style="{StaticResource SecondaryBtn}" Margin="8,0,0,0"/>
                        </Grid>
                        <TextBlock x:Name="LblDirStatus" FontSize="11.5" Foreground="#4ADE80" Margin="0,5,0,0"/>
                    </StackPanel>
                </Border>

                <Border Background="#1E293B" CornerRadius="8" Padding="12,10" Margin="0,0,0,8" BorderBrush="#334155" BorderThickness="1">
                    <StackPanel>
                        <Grid Margin="0,0,0,6">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="Auto"/>
                            </Grid.ColumnDefinitions>
                            <TextBlock x:Name="LblSecKey" Grid.Column="0" FontWeight="SemiBold" FontSize="13" Foreground="#F8FAFC" VerticalAlignment="Center"/>
                            <Button x:Name="BtnGetKey" Grid.Column="1" Style="{StaticResource SecondaryBtn}" Padding="10,4" FontSize="11.5"/>
                        </Grid>
                        <TextBox x:Name="TxtApiKey" FlowDirection="LeftToRight"/>
                        <TextBlock x:Name="LblKeyHint" FontSize="11" Foreground="#94A3B8" Margin="0,5,0,0" TextWrapping="Wrap"/>
                    </StackPanel>
                </Border>

                <Border Background="#1E293B" CornerRadius="8" Padding="12,10" Margin="0,0,0,8" BorderBrush="#334155" BorderThickness="1">
                    <StackPanel>
                        <Grid Margin="0,0,0,6">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="Auto"/>
                            </Grid.ColumnDefinitions>
                            <TextBlock x:Name="LblSecEnv" Grid.Column="0" FontWeight="SemiBold" FontSize="13" Foreground="#F8FAFC" VerticalAlignment="Center"/>
                            <Button x:Name="BtnRefreshEnv" Grid.Column="1" Style="{StaticResource SecondaryBtn}" Padding="10,4" FontSize="11.5"/>
                        </Grid>
                        <Grid Margin="0,1,0,3">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="Auto"/>
                            </Grid.ColumnDefinitions>
                            <TextBlock x:Name="LblPyStatus" Grid.Column="0" FontSize="12" VerticalAlignment="Center"/>
                            <Button x:Name="BtnInstallPy" Grid.Column="1" Style="{StaticResource SecondaryBtn}" Padding="10,3" FontSize="11" Visibility="Collapsed"/>
                        </Grid>
                        <Grid Margin="0,1,0,0">
                            <Grid.ColumnDefinitions>
                                <ColumnDefinition Width="*"/>
                                <ColumnDefinition Width="Auto"/>
                            </Grid.ColumnDefinitions>
                            <TextBlock x:Name="LblFfStatus" Grid.Column="0" FontSize="12" VerticalAlignment="Center"/>
                            <Button x:Name="BtnInstallFf" Grid.Column="1" Style="{StaticResource SecondaryBtn}" Padding="10,3" FontSize="11" Visibility="Collapsed"/>
                        </Grid>
                    </StackPanel>
                </Border>

                <Border Background="#1E293B" CornerRadius="8" Padding="12,10" Margin="0,0,0,4" BorderBrush="#334155" BorderThickness="1">
                    <StackPanel>
                        <TextBlock x:Name="LblSecOpts" FontWeight="SemiBold" FontSize="13" Foreground="#F8FAFC" Margin="0,0,0,4"/>
                        <CheckBox x:Name="ChkSdh" IsChecked="True"><TextBlock x:Name="TxtChkSdh" TextWrapping="Wrap"/></CheckBox>
                        <CheckBox x:Name="ChkPolish" IsChecked="True"><TextBlock x:Name="TxtChkPolish" TextWrapping="Wrap"/></CheckBox>
                        <CheckBox x:Name="ChkAss" IsChecked="True"><TextBlock x:Name="TxtChkAss" TextWrapping="Wrap"/></CheckBox>
                        <CheckBox x:Name="ChkGloss" IsChecked="True"><TextBlock x:Name="TxtChkGloss" TextWrapping="Wrap"/></CheckBox>
                        <CheckBox x:Name="ChkUosc" IsChecked="False"><TextBlock x:Name="TxtChkUosc" TextWrapping="Wrap"/></CheckBox>
                        <TextBlock x:Name="LblUoscHint" FontSize="11" Foreground="#94A3B8" Margin="20,0,20,2" TextWrapping="Wrap"/>
                    </StackPanel>
                </Border>
            </StackPanel>
        </ScrollViewer>

        <Border Grid.Row="2" BorderBrush="#1E293B" BorderThickness="0,1,0,0" Padding="0,10,0,0" Margin="0,6,0,0">
            <StackPanel>
                <TextBlock x:Name="LblStatus" FontSize="11.5" Foreground="#CBD5E1" TextWrapping="Wrap"/>
                <ProgressBar x:Name="PrgBar" Height="6" Margin="0,6,0,10" Minimum="0" Maximum="100" Value="0"
                             Background="#1E293B" Foreground="#38BDF8" BorderThickness="0"/>
                <Grid>
                    <Grid.ColumnDefinitions>
                        <ColumnDefinition Width="Auto"/>
                        <ColumnDefinition Width="*"/>
                        <ColumnDefinition Width="Auto"/>
                        <ColumnDefinition Width="Auto"/>
                    </Grid.ColumnDefinitions>
                    <Button x:Name="BtnUninstall" Grid.Column="0" Style="{StaticResource DangerBtn}" Padding="14,9" Visibility="Collapsed"/>
                    <Button x:Name="BtnInstall" Grid.Column="2" Style="{StaticResource PrimaryBtn}" Margin="0,0,8,0"/>
                    <Button x:Name="BtnClose" Grid.Column="3" Style="{StaticResource SecondaryBtn}" Padding="18,9"/>
                </Grid>
            </StackPanel>
        </Border>
    </Grid>
</Window>
"@

$reader = New-Object System.Xml.XmlNodeReader ([xml]$xaml)
$win = [Windows.Markup.XamlReader]::Load($reader)

$ctrl = @{}
foreach ($name in @(
    "RootGrid","LblHeaderSub","LblInstallBadge","BtnLang","LblSecDir","TxtMpvDir","BtnBrowse","LblDirStatus",
    "LblSecKey","BtnGetKey","TxtApiKey","LblKeyHint","LblSecEnv","BtnRefreshEnv",
    "LblPyStatus","BtnInstallPy","LblFfStatus","BtnInstallFf","LblSecOpts",
    "ChkSdh","ChkPolish","ChkAss","ChkGloss","ChkUosc",
    "TxtChkSdh","TxtChkPolish","TxtChkAss","TxtChkGloss","TxtChkUosc",
    "LblUoscHint","LblStatus","PrgBar","BtnUninstall","BtnInstall","BtnClose"
)) {
    $ctrl[$name] = $win.FindName($name)
}

$script:CurLang = "ar"
$script:ExistingConf = @{}
$script:InstalledVersion = $null
$script:LatestRelease = $null
$script:LastAutoRedirected = $false
$script:SuppressDirtyEvents = $false
$script:InitialOptState = @{}
$script:ActionMode = "install"  # install | update | save | reinstall

function Test-OptionsDirty {
    if (-not $script:InstalledVersion) { return $false }
    if ($ctrl.TxtApiKey.Text.Trim() -ne "") { return $true }
    if ([bool]$ctrl.ChkSdh.IsChecked -ne [bool]$script:InitialOptState.Sdh) { return $true }
    if ([bool]$ctrl.ChkPolish.IsChecked -ne [bool]$script:InitialOptState.Polish) { return $true }
    if ([bool]$ctrl.ChkAss.IsChecked -ne [bool]$script:InitialOptState.Ass) { return $true }
    if ([bool]$ctrl.ChkGloss.IsChecked -ne [bool]$script:InitialOptState.Gloss) { return $true }
    if ([bool]$ctrl.ChkUosc.IsChecked -ne [bool]$script:InitialOptState.UoscHasBtn) { return $true }
    return $false
}

function Update-ActionButtonState {
    $d = $LangData[$script:CurLang]
    $latestTag = if ($script:LatestRelease) { $script:LatestRelease.Tag } else { $null }
    $isUpToDate = ($null -ne $script:InstalledVersion) -and ($null -ne $latestTag) -and ((Compare-SemVerStrings $script:InstalledVersion $latestTag) -ge 0)
    $isDirty = Test-OptionsDirty

    if (-not $script:InstalledVersion) {
        $script:ActionMode = "install"
        $ctrl.LblInstallBadge.Text = $d.badge_fresh
        $ctrl.LblInstallBadge.Foreground = "#38BDF8"
        $ctrl.BtnInstall.Content = if ($latestTag) { "$($d.btn_install) ($latestTag)" } else { $d.btn_install }
        $ctrl.BtnInstall.Background = "#0EA5E9"
        $ctrl.BtnUninstall.Visibility = "Collapsed"
        $ctrl.LblStatus.Text = $d.ready_install
    } elseif (-not $isUpToDate -and $latestTag) {
        $script:ActionMode = "update"
        $ctrl.LblInstallBadge.Text = [string]::Format($d.badge_update_avail, $script:InstalledVersion, $latestTag)
        $ctrl.LblInstallBadge.Foreground = "#FBBF24"
        $ctrl.BtnInstall.Content = "$($d.btn_update) ($latestTag)"
        $ctrl.BtnInstall.Background = "#0EA5E9"
        $ctrl.BtnUninstall.Visibility = "Visible"
        $ctrl.LblStatus.Text = [string]::Format($d.ready_update, $script:InstalledVersion, $latestTag)
    } elseif ($isUpToDate -and $isDirty) {
        $script:ActionMode = "save"
        $ctrl.LblInstallBadge.Text = [string]::Format($d.badge_uptodate, $script:InstalledVersion)
        $ctrl.LblInstallBadge.Foreground = "#4ADE80"
        $ctrl.BtnInstall.Content = $d.btn_save
        $ctrl.BtnInstall.Background = "#10B981"
        $ctrl.BtnUninstall.Visibility = "Visible"
        $ctrl.LblStatus.Text = $d.ready_dirty
    } elseif ($isUpToDate) {
        $script:ActionMode = "reinstall"
        $ctrl.LblInstallBadge.Text = [string]::Format($d.badge_uptodate, $script:InstalledVersion)
        $ctrl.LblInstallBadge.Foreground = "#4ADE80"
        $ctrl.BtnInstall.Content = "$($d.btn_reinstall) ($latestTag)"
        $ctrl.BtnInstall.Background = "#334155"
        $ctrl.BtnUninstall.Visibility = "Visible"
        $ctrl.LblStatus.Text = [string]::Format($d.ready_uptodate, $script:InstalledVersion)
    } else {
        $script:ActionMode = "update"
        $ctrl.LblInstallBadge.Text = [string]::Format($d.badge_installed, $script:InstalledVersion)
        $ctrl.LblInstallBadge.Foreground = "#4ADE80"
        $ctrl.BtnInstall.Content = $d.btn_update
        $ctrl.BtnInstall.Background = "#0EA5E9"
        $ctrl.BtnUninstall.Visibility = "Visible"
        $ctrl.LblStatus.Text = [string]::Format($d.ready_update, $script:InstalledVersion, "Latest")
    }
}

function Sync-StateFromSelectedDir([bool]$loadCheckboxes) {
    $d = $LangData[$script:CurLang]
    $p = $ctrl.TxtMpvDir.Text.Trim()

    if ($p -ne "" -and (Test-Path $p)) {
        if ($script:LastAutoRedirected) {
            $ctrl.LblDirStatus.Text = $d.dir_portable_auto
        } elseif ($p -match '(?i)portable_config') {
            $ctrl.LblDirStatus.Text = $d.dir_portable
        } else {
            $ctrl.LblDirStatus.Text = $d.dir_standard
        }
        $ctrl.LblDirStatus.Foreground = "#4ADE80"
    } else {
        $ctrl.LblDirStatus.Text = $d.dir_new
        $ctrl.LblDirStatus.Foreground = "#FBBF24"
    }

    $script:InstalledVersion = Get-InstalledPluginVersion $p
    $script:ExistingConf = if ($p -ne "") { Read-ExistingConfMap $p } else { @{} }

    $hasConfKey = ($script:ExistingConf.ContainsKey("api_key") -and $script:ExistingConf["api_key"] -ne "") -or
                  ($script:ExistingConf.ContainsKey("api_key_file") -and $script:ExistingConf["api_key_file"] -ne "")
    $hasMpvConfKey = Test-MpvConfHasApiKey $p
    $envKeyName = Find-EnvApiKeyName
    if ($hasConfKey) {
        $ctrl.LblKeyHint.Text = $d.key_hint_conf
        $ctrl.LblKeyHint.Foreground = "#4ADE80"
    } elseif ($hasMpvConfKey) {
        $ctrl.LblKeyHint.Text = $d.key_hint_mpvconf
        $ctrl.LblKeyHint.Foreground = "#4ADE80"
    } elseif ($envKeyName) {
        $ctrl.LblKeyHint.Text = [string]::Format($d.key_hint_env, $envKeyName)
        $ctrl.LblKeyHint.Foreground = "#4ADE80"
    } else {
        $ctrl.LblKeyHint.Text = $d.key_hint_new
        $ctrl.LblKeyHint.Foreground = "#94A3B8"
    }

    $uosc = Get-UoscState $p
    if ($loadCheckboxes) {
        $script:SuppressDirtyEvents = $true
        try {
            $sdhVal = (-not $script:ExistingConf.ContainsKey("strip_sdh")) -or ($script:ExistingConf["strip_sdh"].ToLower() -ne "no")
            $polVal = (-not $script:ExistingConf.ContainsKey("polish_arabic")) -or ($script:ExistingConf["polish_arabic"].ToLower() -ne "no")
            $assVal = (-not $script:ExistingConf.ContainsKey("output_format")) -or ($script:ExistingConf["output_format"].ToLower() -ne "srt")
            $gloVal = (-not $script:ExistingConf.ContainsKey("glossary_scope")) -or ($script:ExistingConf["glossary_scope"].ToLower() -eq "folder")
            $ctrl.ChkSdh.IsChecked = $sdhVal
            $ctrl.ChkPolish.IsChecked = $polVal
            $ctrl.ChkAss.IsChecked = $assVal
            $ctrl.ChkGloss.IsChecked = $gloVal
            $ctrl.ChkUosc.IsChecked = if ($script:InstalledVersion) { $uosc.HasButton } else { $uosc.Installed }
            $script:InitialOptState = @{
                Sdh = $sdhVal
                Polish = $polVal
                Ass = $assVal
                Gloss = $gloVal
                UoscHasBtn = $uosc.HasButton
            }
        } finally {
            $script:SuppressDirtyEvents = $false
        }
    }

    if ($uosc.HasButton) {
        $ctrl.LblUoscHint.Text = $d.uosc_already
        $ctrl.LblUoscHint.Foreground = "#4ADE80"
    } elseif ($uosc.Installed) {
        $ctrl.LblUoscHint.Text = $d.uosc_detected
        $ctrl.LblUoscHint.Foreground = "#38BDF8"
    } else {
        $ctrl.LblUoscHint.Text = $d.uosc_missing
        $ctrl.LblUoscHint.Foreground = "#94A3B8"
    }

    Update-ActionButtonState
}

function Update-EnvCheck {
    $d = $LangData[$script:CurLang]
    $pyVer = Test-PythonAvailable
    if ($pyVer) {
        $ctrl.LblPyStatus.Text = "$($d.py_ok) (v$pyVer)"
        $ctrl.LblPyStatus.Foreground = "#4ADE80"
        $ctrl.BtnInstallPy.Visibility = "Collapsed"
    } else {
        $ctrl.LblPyStatus.Text = $d.py_missing
        $ctrl.LblPyStatus.Foreground = "#F87171"
        $ctrl.BtnInstallPy.Visibility = "Visible"
    }
    $ffPath = Test-FfmpegAvailable $ctrl.TxtMpvDir.Text.Trim()
    if ($ffPath) {
        $ctrl.LblFfStatus.Text = $d.ff_ok
        $ctrl.LblFfStatus.Foreground = "#4ADE80"
        $ctrl.BtnInstallFf.Visibility = "Collapsed"
    } else {
        $ctrl.LblFfStatus.Text = $d.ff_missing
        $ctrl.LblFfStatus.Foreground = "#FBBF24"
        $ctrl.BtnInstallFf.Visibility = "Visible"
    }
}

function Apply-Language([string]$lang, [bool]$loadCheckboxes = $false) {
    $script:CurLang = $lang
    $d = $LangData[$lang]
    $win.Title = $d.title
    $ctrl.RootGrid.FlowDirection = if ($lang -eq "ar") { "RightToLeft" } else { "LeftToRight" }
    $ctrl.BtnLang.Content = if ($lang -eq "ar") { "English" } else { (T "\u0627\u0644\u0639\u0631\u0628\u064A\u0629") }
    $ctrl.LblHeaderSub.Text = $d.header_sub
    $ctrl.LblSecDir.Text = $d.sec_dir
    $ctrl.BtnBrowse.Content = $d.browse
    $ctrl.LblSecKey.Text = $d.sec_key
    $ctrl.BtnGetKey.Content = $d.get_key
    $ctrl.LblSecEnv.Text = $d.sec_env
    $ctrl.BtnInstallPy.Content = $d.install_py
    $ctrl.BtnInstallFf.Content = $d.install_ff
    $ctrl.BtnRefreshEnv.Content = $d.refresh
    $ctrl.LblSecOpts.Text = $d.sec_opts
    $ctrl.TxtChkSdh.Text = $d.opt_sdh
    $ctrl.TxtChkPolish.Text = $d.opt_polish
    $ctrl.TxtChkAss.Text = $d.opt_ass
    $ctrl.TxtChkGloss.Text = $d.opt_gloss
    $ctrl.TxtChkUosc.Text = $d.opt_uosc
    $ctrl.BtnUninstall.Content = $d.btn_uninstall
    $ctrl.BtnClose.Content = $d.btn_close
    Sync-StateFromSelectedDir $loadCheckboxes
    Update-EnvCheck
}

function Apply-ConfigChangesOnly([string]$targetDir) {
    $optsDir = Join-Path $targetDir "script-opts"
    $confPath = Join-Path $optsDir "llm_subtrans.conf"
    $examplePath = Join-Path $optsDir "llm_subtrans.conf.example"
    $isNewConf = -not (Test-Path $confPath)
    if ($isNewConf -and (Test-Path $examplePath)) {
        Copy-Item $examplePath $confPath -Force
    }

    $prevConf = Read-ExistingConfMap $targetDir
    $newKey = $ctrl.TxtApiKey.Text.Trim().Trim('"').Trim("'")
    if ($newKey -ne "") { Set-ConfOption $confPath "api_key" $newKey }

    $vSdh = if ($ctrl.ChkSdh.IsChecked) { "yes" } else { "no" }
    $vPol = if ($ctrl.ChkPolish.IsChecked) { "yes" } else { "no" }
    $prevFmt = if ($prevConf.ContainsKey("output_format")) { $prevConf["output_format"].ToLower() } else { "auto" }
    $vAss = if ($ctrl.ChkAss.IsChecked) { if ($prevFmt -eq "ass") { "ass" } else { "auto" } } else { "srt" }
    $prevGlo = if ($prevConf.ContainsKey("glossary_scope")) { $prevConf["glossary_scope"].ToLower() } else { "folder" }
    $vGlo = if ($ctrl.ChkGloss.IsChecked) { "folder" } else { if ($prevGlo -eq "off") { "off" } else { "file" } }

    if ($isNewConf -or ($prevConf["strip_sdh"] -ne $vSdh)) { Set-ConfOption $confPath "strip_sdh" $vSdh }
    if ($isNewConf -or ($prevConf["polish_arabic"] -ne $vPol)) { Set-ConfOption $confPath "polish_arabic" $vPol }
    if ($isNewConf -or ($prevConf["output_format"] -ne $vAss)) { Set-ConfOption $confPath "output_format" $vAss }
    if ($isNewConf -or ($prevConf["glossary_scope"] -ne $vGlo)) { Set-ConfOption $confPath "glossary_scope" $vGlo }

    $uoscAdded = $false
    if ($ctrl.ChkUosc.IsChecked) {
        $uoscAdded = Add-UoscButtonIfRequested $targetDir
    } elseif ($script:InitialOptState.UoscHasBtn) {
        Remove-UoscButtonIfPresent $targetDir | Out-Null
    }
    return $uoscAdded
}

# Best-effort fast version probe so UI immediately knows if user is already on the latest release
try { $script:LatestRelease = Resolve-LatestReleaseDownload } catch { $script:LatestRelease = $null }

$allDirs = Find-AllMpvConfigDirs
$ctrl.TxtMpvDir.Text = if ($allDirs.Count -gt 0) { $allDirs[0].Path } else { Join-Path $env:APPDATA "mpv" }
Apply-Language "ar" $true

$ctrl.BtnLang.Add_Click({
    $nextLang = if ($script:CurLang -eq "ar") { "en" } else { "ar" }
    Apply-Language $nextLang $false
})

$ctrl.TxtMpvDir.Add_TextChanged({
    $script:LastAutoRedirected = $false
    Sync-StateFromSelectedDir $true
    Update-EnvCheck
})

$ctrl.TxtApiKey.Add_TextChanged({
    if (-not $script:SuppressDirtyEvents) { Update-ActionButtonState }
})

foreach ($cb in @($ctrl.ChkSdh, $ctrl.ChkPolish, $ctrl.ChkAss, $ctrl.ChkGloss, $ctrl.ChkUosc)) {
    $cb.Add_Checked({ if (-not $script:SuppressDirtyEvents) { Update-ActionButtonState } })
    $cb.Add_Unchecked({ if (-not $script:SuppressDirtyEvents) { Update-ActionButtonState } })
}

$ctrl.BtnBrowse.Add_Click({
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    if ($ctrl.TxtMpvDir.Text -and (Test-Path $ctrl.TxtMpvDir.Text)) { $dlg.SelectedPath = $ctrl.TxtMpvDir.Text }
    if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        $res = Resolve-MpvConfigDir $dlg.SelectedPath
        $script:LastAutoRedirected = $res.Redirected
        $ctrl.TxtMpvDir.Text = $res.Path
        Sync-StateFromSelectedDir $true
        Update-EnvCheck
    }
})

$ctrl.BtnGetKey.Add_Click({ Start-Process "https://aistudio.google.com/apikey" })
$ctrl.BtnRefreshEnv.Add_Click({ Update-EnvCheck })

function Launch-WingetInstall([string]$pkgId) {
    $d = $LangData[$script:CurLang]
    if (-not (Get-Command "winget" -ErrorAction SilentlyContinue)) {
        Show-DarkDialog $d.title $d.winget_missing "warning" $false | Out-Null
        return
    }
    Start-Process "cmd.exe" -ArgumentList "/k winget install --id $pkgId -e --accept-source-agreements --accept-package-agreements"
    $ctrl.LblStatus.Text = $d.winget_launched
}

$ctrl.BtnInstallPy.Add_Click({ Launch-WingetInstall "Python.Python.3.12" })
$ctrl.BtnInstallFf.Add_Click({ Launch-WingetInstall "Gyan.FFmpeg.Essentials" })
$ctrl.BtnClose.Add_Click({ $win.Close() })

$ctrl.BtnUninstall.Add_Click({
    $d = $LangData[$script:CurLang]
    $resDir = Resolve-MpvConfigDir $ctrl.TxtMpvDir.Text
    $targetDir = $resDir.Path
    if (-not $targetDir) { return }
    $confirmed = Show-DarkDialog $d.btn_uninstall $d.uninst_confirm "warning" $true
    if (-not $confirmed) { return }
    $scriptSub = Join-Path $targetDir "scripts\llm-subtrans"
    $cacheSub = Join-Path $targetDir "cache\llm_subtrans_subtitles"
    if (Test-Path $scriptSub) { Remove-Item $scriptSub -Recurse -Force -ErrorAction SilentlyContinue }
    if (Test-Path $cacheSub) { Remove-Item $cacheSub -Recurse -Force -ErrorAction SilentlyContinue }
    Remove-UoscButtonIfPresent $targetDir | Out-Null
    Sync-StateFromSelectedDir $true
    $ctrl.LblStatus.Text = $d.uninst_done
    Show-DarkDialog $d.btn_uninstall $d.uninst_done "success" $false | Out-Null
})

$ctrl.BtnInstall.Add_Click({
    $d = $LangData[$script:CurLang]
    $resDir = Resolve-MpvConfigDir $ctrl.TxtMpvDir.Text
    $targetDir = $resDir.Path
    if ($resDir.Redirected) {
        $script:LastAutoRedirected = $true
        $ctrl.TxtMpvDir.Text = $targetDir
    }
    if (-not $targetDir) {
        Show-DarkDialog $d.err_title $d.err_dir "warning" $false | Out-Null
        return
    }

    # Instant Save-Only mode when already on the latest version and user tweaked settings/key/uosc!
    if ($script:ActionMode -eq "save") {
        try {
            $uoscAdded = Apply-ConfigChangesOnly $targetDir
            $notes = ""
            if ($uoscAdded) { $notes += $d.uosc_added_note }
            $ctrl.TxtApiKey.Text = ""
            $ctrl.PrgBar.Value = 100
            Sync-StateFromSelectedDir $true
            Show-DarkDialog $d.done_save_title ([string]::Format($d.done_save_msg, $notes)) "success" $false | Out-Null
        } catch {
            Show-DarkDialog $d.err_title $_.Exception.Message "error" $false | Out-Null
        }
        return
    }

    $wasUpdate = ($null -ne $script:InstalledVersion)
    $ctrl.BtnInstall.IsEnabled = $false
    $ctrl.BtnUninstall.IsEnabled = $false
    $ctrl.PrgBar.Value = 15
    $ctrl.LblStatus.Text = $d.downloading
    [System.Windows.Forms.Application]::DoEvents()

    $tmpZip = Join-Path $env:TEMP ("mpv-live-subtrans-" + [guid]::NewGuid().ToString("N") + ".zip")
    try {
        $relInfo = if ($script:LatestRelease) { $script:LatestRelease } else { Resolve-LatestReleaseDownload }
        $script:LatestRelease = $relInfo
        $tag = $relInfo.Tag
        $zipUrl = $relInfo.Url

        $ctrl.PrgBar.Value = 45
        [System.Windows.Forms.Application]::DoEvents()
        Invoke-WebRequest -Uri $zipUrl -OutFile $tmpZip -Headers @{ "User-Agent" = "mpv-live-subtrans-installer" } -UseBasicParsing -TimeoutSec 45
        Verify-ReleaseArchiveSha256 $tmpZip $relInfo.ShaUrl

        $ctrl.PrgBar.Value = 75
        $ctrl.LblStatus.Text = $d.extracting
        [System.Windows.Forms.Application]::DoEvents()

        New-Item -ItemType Directory -Path $targetDir -Force | Out-Null
        $fullTargetRoot = [System.IO.Path]::GetFullPath($targetDir).TrimEnd('\') + '\'
        $zip = [System.IO.Compression.ZipFile]::OpenRead($tmpZip)
        try {
            foreach ($entry in $zip.Entries) {
                if (-not $entry.FullName -or $entry.FullName.EndsWith("/")) { continue }
                $destPath = [System.IO.Path]::GetFullPath((Join-Path $targetDir ($entry.FullName -replace "/", "\")))
                if (-not $destPath.StartsWith($fullTargetRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
                    throw "Unsafe archive path: $($entry.FullName)"
                }
                $destParent = Split-Path -Parent $destPath
                if (-not (Test-Path $destParent)) { New-Item -ItemType Directory -Path $destParent -Force | Out-Null }
                [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $destPath, $true)
            }
        } finally {
            $zip.Dispose()
        }

        $uoscAdded = Apply-ConfigChangesOnly $targetDir

        $notes = ""
        if ($uoscAdded) { $notes += $d.uosc_added_note }
        if (Get-Process "mpv" -ErrorAction SilentlyContinue) { $notes += $d.restart_mpv_note }

        $ctrl.PrgBar.Value = 100
        $doneTitle = if ($wasUpdate) { $d.done_update_title } else { $d.done_title }
        $ctrl.LblStatus.Text = "$doneTitle ($tag)"
        $ctrl.TxtApiKey.Text = ""
        Sync-StateFromSelectedDir $true
        Show-DarkDialog $doneTitle ([string]::Format($d.done_msg, $tag, $notes)) "success" $false | Out-Null
    } catch {
        $ctrl.PrgBar.Value = 0
        $ctrl.LblStatus.Text = "$($d.err_title): $($_.Exception.Message)"
        Show-DarkDialog $d.err_title $_.Exception.Message "error" $false | Out-Null
    } finally {
        if (Test-Path $tmpZip) { Remove-Item $tmpZip -Force -ErrorAction SilentlyContinue }
        $ctrl.BtnInstall.IsEnabled = $true
        $ctrl.BtnUninstall.IsEnabled = $true
    }
})

$win.ShowDialog() | Out-Null
