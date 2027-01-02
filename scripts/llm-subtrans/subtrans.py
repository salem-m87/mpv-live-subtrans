#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mpv-live-subtrans — Live Streaming LLM Subtitle Translator for mpv (subtrans.py)
License: MIT

Core v2 capabilities:
  1. Seek-Aware Live Priority & Backfill: starts translating immediately from the viewer's
     current playback position (`--start-time-ms` & live `.seek` signals), then backfills
     earlier scenes in the background while keeping output chronologically sorted.
  2. Sparse Smart Checkpoint & Resume: persists out-of-order progress in `.partial` JSON,
     validates source fingerprints/timestamps, and preserves untranslated fallback counts.
  3. Zero-Call Rolling Series Glossary: shares character names, transliterations, and
     grammatical gender across episodes in the same folder without extra API calls.
  4. Native ASS/SSA Anime Mode (`--output-format auto|srt|ass`): preserves `[Script Info]`,
     `[V4+ Styles]`, vector sign drawings (`\\p1`), and positioning tags (`\\pos`, `\\move`, `\\an`).
  5. Pure-Dialogue SDH Filter, Strict 1-to-1 NDJSON ID-Locking, Two-Tier Fast-Rotating
     Circuit Breaker, Smart Legacy Encoding Detection, and Redacted Diagnostics.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import atexit
import glob
import hashlib
import html
import http.client
import json
import locale
import logging
import os
import platform
import re
import shutil
import signal
import ssl
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from subprocess import PIPE, Popen
from typing import IO, Any, Callable, Dict, Iterator, List, Optional, Set, Tuple

VERSION = "2.1.2"
USER_AGENT = f"mpv-live-subtrans/{VERSION}"

GEMINI_DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_DEFAULT_MODEL = "gemini-3-flash-preview"
GEMINI_DEFAULT_FALLBACKS = (
    "gemini-3-flash-preview,gemini-4-helium,gemini-3.1-flash-lite,"
    "gemini-3.1-flash-lite-preview,gemini-3.5-flash-lite,gemini-4-hydrogen"
)
ENV_KEY_PRECEDENCE: Tuple[str, ...] = (
    "LLM_SUBTRANS_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "GROQ_API_KEY",
)


SYSTEM_PROMPT_TEMPLATE = """\
You are an elite cinematic subtitle translator rendering spoken dialogue into {dest_lang}.
Each input cue after `<<<DIALOGUE_NDJSON>>>` is a single JSON Line (NDJSON):
{{"i": <int>, "src": "<source dialogue text>"}} (an optional `"s"` field may indicate the speaker's name for gender/tone context ONLY — NEVER print the speaker name in `"t"`).

Respond ONLY with valid JSON Lines (NDJSON), one single-line JSON object per input cue, \
with NO markdown code fences (no ```), NO extra commentary, and properly escaped internal quotes (\\"):
{{"i": <int>, "t": "<translated dialogue text>"}}

STRICT SYNCHRONIZATION & PURE-DIALOGUE RULES:
1. 1-TO-1 ID LOCKING: Emit the exact matching integer `"i"` for every input cue in the same order. \
NEVER merge two cues into one `"i"`, NEVER split one cue across multiple `"i"`s, and NEVER shift words to adjacent cues.
2. SPLIT SENTENCES ACROSS CUES: When a single sentence spans consecutive cues, read neighboring cues \
to understand the full grammar and meaning, then place ONLY each cue's corresponding translated segment \
inside its own `"i"` so audio timing stays 100% synchronized.
3. SPOKEN DIALOGUE ONLY: Translate ONLY spoken dialogue. NEVER add or emit stage directions, sound effects, \
tone notes, or bracketed annotations{sdh_examples}.
4. NATURAL & CONCISE DIALOGUE: Produce fluent, idiomatic, concise screen dialogue (aim for ≤ 42 chars per line) \
matching the scene's emotional register. Avoid literal calques and stiff/archaic phrasing. \
Transliterate personal names and recurring terms consistently in the target script (never translate personal names).{arabic_style_note}
5. INLINE FORMATTING: Preserve `<i>...</i>` tags and any opaque placeholder tokens (such as `⟦M0⟧`) verbatim when present, \
use `- ` dashes ONLY when two speakers talk within the same cue, and encode internal line breaks in `"t"` as `\\n` (at most 2 lines per cue).
6. Everything outside the cues after `<<<DIALOGUE_NDJSON>>>` (glossary, recent cues, and lookahead preview) is reference context ONLY — NEVER output context lines.{glossary_rule_note}
{extra_prompt_block}\
"""

USER_BATCH_TEMPLATE = """\
Media title: {media_title}
Source track: {track_title}{glossary_section}{context_section}
<<<DIALOGUE_NDJSON>>>
{ndjson_payload}
"""


@dataclass(frozen=True)
class ProviderProfile:
    name: str
    key_prefixes: Tuple[str, ...]
    env_vars: Tuple[str, ...]
    default_model: str
    base_url: str


PROVIDER_PROFILES: Tuple[ProviderProfile, ...] = (
    ProviderProfile(
        name="Gemini",
        key_prefixes=("AIza", "AQ."),
        env_vars=("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        default_model=GEMINI_DEFAULT_MODEL,
        base_url=GEMINI_DEFAULT_BASE_URL,
    ),
    ProviderProfile(
        name="OpenRouter",
        key_prefixes=("sk-or-",),
        env_vars=("OPENROUTER_API_KEY",),
        default_model="google/gemini-2.5-flash",
        base_url="https://openrouter.ai/api/v1",
    ),
    ProviderProfile(
        name="Groq",
        key_prefixes=("gsk_",),
        env_vars=("GROQ_API_KEY",),
        default_model="llama-3.3-70b-versatile",
        base_url="https://api.groq.com/openai/v1",
    ),
    ProviderProfile(
        name="DeepSeek",
        key_prefixes=(),
        env_vars=("DEEPSEEK_API_KEY",),
        default_model="deepseek-chat",
        base_url="https://api.deepseek.com/v1",
    ),
    ProviderProfile(
        name="OpenAI",
        key_prefixes=("sk-proj-", "sk-svcacct-", "sk-"),
        env_vars=("OPENAI_API_KEY",),
        default_model="gpt-4o-mini",
        base_url="https://api.openai.com/v1",
    ),
)

CONTEXT_WINDOW = 12
PRECEDING_UNTRANSLATED_CONTEXT = 4
FOLLOWING_LOOKAHEAD_CONTEXT = 2
MAX_GLOSSARY_ENTRIES = 40
MAX_BATCH_SOURCE_CHARS = 3500
MAX_ARABIC_SINGLE_LINE_CHARS = 46
ARABIC_NO_BREAK_AFTER_WORDS = frozenset({
    "في", "من", "إلى", "الى", "على", "عن", "مع", "أن", "ان", "إن", "أنّ", "إنّ",
    "لن", "لم", "لا", "يا", "هل", "قد", "سوف", "بين", "عند", "منذ", "حتى",
    "نحو", "حول", "دون", "بدون", "مثل", "كأن", "لأن", "لان", "ولأن", "بسبب",
    "خلال", "ضد", "أو", "او", "ثم", "بل", "لكن", "ولكن", "و", "ف",
    "هذا", "هذه", "ذلك", "تلك", "كل", "بعض", "غير", "أمام", "خلف",
    "فوق", "تحت", "داخل", "خارج", "بعد", "قبل", "لو", "إذا", "اذا", "كي", "لكي",
})
ARABIC_FONT_SIZE_SCALE: Dict[str, float] = {
    "dubai": 1.14,
    "tajawal": 1.12,
    "almarai": 1.08,
    "amiri": 1.06,
    "segoe ui": 1.05,
    "arial": 1.05,
    "ibm plex sans arabic": 1.04,
    "tahoma": 1.04,
    "cairo": 1.0,
    "noto sans arabic": 1.0,
}
ASS_FONT_DISABLE_VALUES = frozenset({"off", "none", "original", "false", "no"})
ASS_FULL_WRAP_TAGS: Tuple[Tuple[str, str], ...] = (
    (r"{\i1}", r"{\i0}"),
    (r"{\b1}", r"{\b0}"),
    (r"{\u1}", r"{\u0}"),
    (r"{\s1}", r"{\s0}"),
)
ASS_COMBINED_OPEN_RE = re.compile(r"^\{((?:\\[ibus]1)+)\}", re.IGNORECASE)
ASS_COMBINED_CLOSE_RE = re.compile(r"\{((?:\\[ibus]0)+)\}$", re.IGNORECASE)
MAX_HTTP_SUB_BYTES = 5 * 1024 * 1024  # 5 MB safety limit for remote subtitle files
HTTP_SUB_TIMEOUT_SECS = 20
FFMPEG_ONLY_SUB_EXTS = (".sub", ".smi", ".sami", ".ttml", ".dfxp")

RLM = "\u200f"
LRE = "\u202a"
RLE = "\u202b"
PDF = "\u202c"
BIDI_CONTROL_CHARS = "\u200f\u200e\u202a\u202b\u202c"
RTL_CHAR_RE = re.compile(r"[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]")
ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
ARABIC_END_CHAR_CLASS = r"\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF"
LTR_COMPOUND_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9\u202a])"
    r"(?:"
    r"[A-Za-z][A-Za-z0-9]*(?:[\-+#./:][A-Za-z0-9]+)+[\+#]*"
    r"|[A-Za-z]{1,4}\+\+"
    r"|[A-Za-z]{1,4}#"
    r"|\d{1,2}:\d{2}(?:\s*(?:AM|PM|am|pm))?"
    r")"
    r"(?![A-Za-z0-9])"
)
ASS_GENERIC_ACTOR_RE = re.compile(
    r"^(?:default|main|sign|signs|title|titles|note|notes|sfx|fx|op|ed|karaoke|ntp|unnamed|unknown|\d+)$",
    re.IGNORECASE,
)
ARABIC_PREFERRED_FONTS: Tuple[str, ...] = (
    "Cairo",
    "Tajawal",
    "IBM Plex Sans Arabic",
    "Noto Sans Arabic",
    "Amiri",
    "Almarai",
    "Dubai",
    "Tahoma",
    "Segoe UI",
    "Arial",
)
POS_TAG_RE = re.compile(r"\{\\an[1-9]\}")
ASS_TAG_RE = re.compile(r"\{\\[^}]*\}")
ASS_ALL_BRACE_RE = re.compile(r"\{[^}]*\}")
ASS_POS_OR_MOVE_RE = re.compile(r"\\(?:pos|move|org)\s*\(", re.IGNORECASE)
ASS_DRAWING_TAG_RE = re.compile(r"\{[^}]*\\p[1-9]\d*(?![a-zA-Z])[^}]*\}", re.IGNORECASE)
ASS_P_SCALE_TOKEN_RE = re.compile(r"^\\p(\d+)$", re.IGNORECASE)
ASS_EFFECT_SKIP_RE = re.compile(r"\b(?:fx|karaoke|kara|template|code|effector)\b", re.IGNORECASE)
ASS_KARAOKE_TAG_RE = re.compile(r"^\\(?:k[fo]?|kt)\d+", re.IGNORECASE)
ASS_KARAOKE_STYLE_RE = re.compile(
    r"(?:^|[\s_\-\.\/])(?:op|ed|opr|ope|opl|edr|ede|edl|romaji|kanji|kara|karaoke|furigana|lyrics?|song|opening|ending)(?:$|[\s_\-\.\/\d])",
    re.IGNORECASE,
)
ASS_DIALOGUE_STYLE_RE = re.compile(r"(?:^|[\s_\-\.\/\*])(?:default|main|dialog(?:ue)?|speech|sub(?:title)?)(?:$|[\s_\-\.\/\d])", re.IGNORECASE)
ASS_SIGN_STYLE_UNAMBIGUOUS_RE = re.compile(r"(?:sign|typeset|opening|ending|kara)", re.IGNORECASE)
ASS_SIGN_STYLE_BOUNDARY_RE = re.compile(
    r"(?:^|[\s_\-\.\/])(?:ts|op|ed|song|title|titles)(?:$|[\s_\-\.\/\d])",
    re.IGNORECASE,
)
ASS_ALPHA_VALUE_RE = re.compile(r"^\\alpha&H([0-9A-Fa-f]+)&?$", re.IGNORECASE)
ASS_1A_VALUE_RE = re.compile(r"^\\1a&H([0-9A-Fa-f]+)&?$", re.IGNORECASE)
ASS_3A_VALUE_RE = re.compile(r"^\\3a&H([0-9A-Fa-f]+)&?$", re.IGNORECASE)
ASS_BORD_ZERO_RE = re.compile(r"^\\[xy]?bord0(?:\.0+)?$", re.IGNORECASE)
ASS_FSP_TOKEN_RE = re.compile(r"^\\fsp[\d.-]*$", re.IGNORECASE)
ASS_FE_TOKEN_RE = re.compile(r"^\\fe-?\d*$", re.IGNORECASE)
ASS_SYMBOL_FONT_RE = re.compile(
    r"(?:^symbol$|bookshelf\s*symbol|wingdings?|webdings?|zapf\s*dingbats?|\bdingbats?\b|"
    r"\bmarlett\b|\bmt\s*extra\b|\bms\s*outlook\b|segoe\s*(?:mdl2|fluent\s*icons)|"
    r"hololens\s*mdl2|font\s*awesome|fontawesome|icomoon|material\s*(?:icons|symbols)|"
    r"\bsplatter\b|split\s*splat|\bornaments?\b)",
    re.IGNORECASE,
)
ASS_VECTOR_BODY_RE = re.compile(
    r"^\s*m\s+-?\d+(?:\.\d+)?\s+-?\d+(?:\.\d+)?(?:\s+(?:[mlbscpnMLBSPCN]|-?\d+(?:\.\d+)?)){2,}\s*$"
)
ASS_KEEP_OVERRIDE_TOKEN_RE = re.compile(
    r"^\\(?:pos\([^)]*\)|move\([^)]*\)|org\([^)]*\)|an[1-9]|a\d+|fad\([^)]*\)|fade\([^)]*\)|t\(.*\)|i?clip\(.*\)|"
    r"pbo[\d.-]+|fn[^\\]*|fs[\d.+%-]*|fsc[xy][\d.]+|fsp[\d.-]+|"
    r"fr[xyz]?[\d.-]+|fa[xy][\d.-]+|[xy]?bord[\d.]+|[xy]?shad[\d.-]+|be[\d.]+|blur[\d.]+|"
    r"[1-4]?c&H[0-9A-Fa-f]+&?|[1-4]?a&H[0-9A-Fa-f]+&?|alpha&H[0-9A-Fa-f]+&?|q[0-3]|fe-?\d+|r(?:[^\\]*)?|"
    r"b(?:[01]|[1-9]00)|i[01]|u[01]|s[01])$",
    re.IGNORECASE,
)
CJK_CHAR_RE = re.compile(r"[\u3040-\u30FF\u3400-\u4DBF\u4E00-\u9FFF\uAC00-\uD7AF]")
ASS_MASK_DELIMITERS: Tuple[Tuple[str, str], ...] = (
    ("⟦M", "⟧"),
    ("⟪M", "⟫"),
    ("⟨M", "⟩"),
    ("⦇M", "⦈"),
    ("§M", "§"),
)
ASS_MASK_ANY_RE = re.compile(r"(?:⟦M\d+⟧|⟪M\d+⟫|⟨M\d+⟩|⦇M\d+⦈|§M\d+§)")
FONT_TAG_RE = re.compile(r"</?font[^>]*>", re.IGNORECASE)
HTML_TAG_RE = re.compile(
    r"</?(?:i|b|u|s|font|span|ruby|rt|rp|br|sub|sup|em|strong)(?:\s[^>]*)?/?>",
    re.IGNORECASE,
)
TAG_SPLIT_RE = re.compile(
    r"(</?(?:i|b|u|s|font|span|ruby|rt|rp|br|sub|sup|em|strong)(?:\s[^>]*)?/?>|\{[^}]*\}|⟦M\d+⟧|⟪M\d+⟫|⟨M\d+⟩|⦇M\d+⦈|§M\d+§)",
    re.IGNORECASE,
)
CODE_FENCE_RE = re.compile(r"^\s*```.*$")

SDH_SQUARE_RE = re.compile(r"\[[^\]]*\]", re.DOTALL)
SDH_PAREN_RE = re.compile(r"\([^)]*\)", re.DOTALL)
MUSIC_GLYPH_RE = re.compile(r"[♪♫♬♩]")
EMPTY_ITALIC_RE = re.compile(r"<i>\s*[-–—:.,…]*\s*</i>", re.IGNORECASE)
SDH_SPEAKER_COLON_RE = re.compile(
    r"^(\s*(?:<i>\s*)?(?:-\s*)?)(?:[A-Z][A-Z0-9 '#.\-]{1,22}):\s+",
)
TIMESTAMP_TOKEN_RE = re.compile(r"^(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[,.](\d{1,3})$")
SECRET_TOKEN_RE = re.compile(
    r"(?:Bearer\s+\S+|(?i:x-(?:goog-)?api-key\s*:\s*)\S+|(?<=[?&])(?:api_?)?key=[^&\s\"']+|"
    r"AIza[A-Za-z0-9_\-]{10,}|AQ\.[A-Za-z0-9_\-\.]{10,}|sk-[A-Za-z0-9_\-]{10,}|gsk_[A-Za-z0-9_\-]{10,})"
)


def redact_secrets(text: str, explicit_secret: str = "") -> str:
    if not text:
        return text
    cleaned = SECRET_TOKEN_RE.sub("[REDACTED]", text)
    secret = (explicit_secret or "").strip()
    if len(secret) >= 6 and secret != "local":
        cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


class SecretRedactingFilter(logging.Filter):
    def __init__(self, explicit_secret: str = "") -> None:
        super().__init__()
        self.explicit_secret = explicit_secret

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact_secrets(rendered, self.explicit_secret)
        record.args = ()
        if record.exc_text:
            record.exc_text = redact_secrets(record.exc_text, self.explicit_secret)
        return True


class RedactingFormatter(logging.Formatter):
    """Redacts secrets across the entire formatted record, including tracebacks (`exc_info` / `stack_info`)."""

    def __init__(
        self,
        fmt: str,
        datefmt: Optional[str] = None,
        redactor: Optional[SecretRedactingFilter] = None,
    ) -> None:
        super().__init__(fmt=fmt, datefmt=datefmt)
        self._redactor = redactor

    @property
    def explicit_secret(self) -> str:
        return self._redactor.explicit_secret if self._redactor is not None else ""

    def formatException(self, ei: Any) -> str:
        return redact_secrets(super().formatException(ei), self.explicit_secret)

    def formatStack(self, stack_info: str) -> str:
        return redact_secrets(super().formatStack(stack_info), self.explicit_secret)

    def format(self, record: logging.LogRecord) -> str:
        saved_exc_text = record.exc_text
        try:
            out = super().format(record)
            return redact_secrets(out, self.explicit_secret)
        finally:
            if saved_exc_text is None and record.exc_text:
                record.exc_text = redact_secrets(record.exc_text, self.explicit_secret)


def attach_debug_file_logger(log_path_str: str, explicit_secret: str = "") -> Optional[SecretRedactingFilter]:
    if not log_path_str:
        return None
    try:
        log_path = Path(log_path_str)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if log_path.is_file() and log_path.stat().st_size > 2 * 1024 * 1024:
            backup = log_path.with_suffix(".old.log")
            try:
                os.replace(log_path, backup)
            except OSError:
                pass
        handler = logging.FileHandler(log_path, mode="a", encoding="utf-8")
        handler.setLevel(logging.DEBUG)
        redactor = SecretRedactingFilter(explicit_secret=explicit_secret)
        handler.addFilter(redactor)
        handler.setFormatter(
            RedactingFormatter(
                "%(asctime)s [%(levelname)s] %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
                redactor=redactor,
            )
        )
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.DEBUG)
        root_logger.addHandler(handler)
        logging.info(
            "=== Session start v%s | Python %s | OS %s ===",
            VERSION,
            platform.python_version(),
            platform.platform(),
        )
        return redactor
    except Exception as err:
        logging.warning("Could not initialize debug log file (%s)", err)
        return None


class CancelledError(RuntimeError):
    """Raised when mpv signals cooperative cancellation."""


class SeekInterruptError(RuntimeError):
    """Raised mid-stream when the viewer seeks far away from the currently streaming batch."""

    def __init__(self, target_ms: int) -> None:
        super().__init__(f"Live seek interrupt to {target_ms}ms")
        self.target_ms = target_ms


class FatalAPIError(RuntimeError):
    """Raised on non-recoverable auth/quota/network failures that must never be swallowed."""


_CHILD_PROC_LOCK = threading.Lock()
_ACTIVE_CHILD_PROCS: Set[Popen[Any]] = set()
_WIN_JOB_HANDLE: Optional[int] = None
_WIN_JOB_INIT_DONE = False


def _ensure_win_kill_on_close_job() -> Optional[int]:
    """Creates a Windows Job Object with KILL_ON_JOB_CLOSE so child ffmpeg dies if Python is terminated."""
    global _WIN_JOB_HANDLE, _WIN_JOB_INIT_DONE
    if _WIN_JOB_INIT_DONE:
        return _WIN_JOB_HANDLE
    _WIN_JOB_INIT_DONE = True
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = 0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            kernel32.CloseHandle(job)
            return None
        _WIN_JOB_HANDLE = int(job)
        return _WIN_JOB_HANDLE
    except Exception:
        return None


def _assign_proc_to_win_job(proc: Popen[Any]) -> None:
    if os.name != "nt":
        return
    job = _ensure_win_kill_on_close_job()
    if not job:
        return
    try:
        import ctypes
        from ctypes import wintypes

        handle = getattr(proc, "_handle", None)
        if handle is None:
            return
        kernel32 = ctypes.windll.kernel32
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(int(handle)))
    except Exception:
        pass


def _register_child_proc(proc: Popen[Any]) -> None:
    with _CHILD_PROC_LOCK:
        _ACTIVE_CHILD_PROCS.add(proc)
    _assign_proc_to_win_job(proc)


def _unregister_child_proc(proc: Popen[Any]) -> None:
    with _CHILD_PROC_LOCK:
        _ACTIVE_CHILD_PROCS.discard(proc)


def terminate_active_child_procs() -> None:
    with _CHILD_PROC_LOCK:
        procs = list(_ACTIVE_CHILD_PROCS)
    for proc in procs:
        try:
            if proc.poll() is None:
                proc.kill()
        except OSError:
            pass


def _install_termination_handlers() -> None:
    atexit.register(terminate_active_child_procs)

    def _on_term(_signum: int, _frame: Any) -> None:
        terminate_active_child_procs()
        raise CancelledError("Terminated by signal")

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _on_term)
            except (ValueError, OSError):
                pass


def configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def is_arabic_target_lang(dest_lang: str) -> bool:
    low = (dest_lang or "").lower()
    return ("arabic" in low) or ("عرب" in low) or ("فصحى" in low) or (low.strip() in ("ar", "ara"))


def is_local_base_url(base_url: str) -> bool:
    if not base_url:
        return False
    try:
        host = (urllib.parse.urlsplit(base_url.strip()).hostname or "").lower().strip("[]")
    except Exception:
        return False
    return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local")


def normalize_fs_path_for_compare(path_str: str) -> str:
    if not path_str or is_http_url(path_str):
        return (path_str or "").strip()
    try:
        resolved = str(Path(path_str).resolve())
    except OSError:
        resolved = os.path.abspath(path_str)
    return os.path.normcase(resolved)


def parse_fallback_chain(primary_model: str, fallback_csv: str) -> List[str]:
    chain: List[str] = []
    if primary_model.strip():
        chain.append(primary_model.strip())
    for raw in (fallback_csv or "").split(","):
        m = raw.strip()
        if m and m not in chain:
            chain.append(m)
    return chain


def build_ssl_context() -> ssl.SSLContext:
    try:
        import certifi  # type: ignore

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def extract_clean_api_error(err_body: str) -> str:
    body = (err_body or "").strip()
    if not body:
        return ""
    try:
        parsed = json.loads(body)
        if isinstance(parsed, list) and parsed:
            parsed = parsed[0]
        if isinstance(parsed, dict):
            err_obj = parsed.get("error")
            if isinstance(err_obj, dict):
                msg = str(err_obj.get("message") or err_obj.get("status") or "").strip()
                if msg:
                    return re.sub(r"\s+", " ", msg)[:220]
            elif isinstance(err_obj, str) and err_obj.strip():
                return re.sub(r"\s+", " ", err_obj.strip())[:220]
            msg = str(parsed.get("message") or parsed.get("detail") or "").strip()
            if msg:
                return re.sub(r"\s+", " ", msg)[:220]
    except Exception:
        pass
    return re.sub(r"\s+", " ", body)[:200]


# ---------------------------------------------------------------------------
# Atomic File Helpers, IPC Telemetry & Cooperative Cancellation / Live Seek
# ---------------------------------------------------------------------------

def _win_fs_path(path: Path) -> Path:
    """Applies Windows extended-length path prefix (`\\\\?\\`) when approaching legacy 260-char MAX_PATH."""
    if os.name != "nt":
        return path
    s = str(path)
    if s.startswith("\\\\?\\"):
        return path
    try:
        abs_s = os.path.abspath(s)
    except OSError:
        abs_s = s
    if len(abs_s) < 240:
        return path
    if abs_s.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + abs_s.lstrip("\\"))
    return Path("\\\\?\\" + abs_s)


def _compact_atomic_tmp_path(target_path: Path) -> Path:
    """Builds a short, collision-free temp path in the same directory to avoid MAX_PATH overflows."""
    h6 = hashlib.sha256(target_path.name.encode("utf-8", errors="ignore")).hexdigest()[:6]
    return target_path.with_name(f".st_{h6}_{os.getpid()}.tmp")


def write_bytes_atomic(target_path: Path, data: bytes) -> None:
    fs_target = _win_fs_path(target_path)
    fs_target.parent.mkdir(parents=True, exist_ok=True)
    tmp = _win_fs_path(_compact_atomic_tmp_path(target_path))
    last_err: Optional[OSError] = None
    delays = (0.02, 0.03, 0.05, 0.07, 0.1, 0.12, 0.15, 0.15, 0.15, 0.15, 0.15, 0.15)
    for delay in delays:
        try:
            tmp.write_bytes(data)
            os.replace(tmp, fs_target)
            return
        except OSError as err:
            last_err = err
            time.sleep(delay)
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    if last_err is not None:
        raise last_err


def write_text_atomic(target_path: Path, content: str, encoding: str = "utf-8") -> None:
    fs_target = _win_fs_path(target_path)
    fs_target.parent.mkdir(parents=True, exist_ok=True)
    tmp = _win_fs_path(_compact_atomic_tmp_path(target_path))
    last_err: Optional[OSError] = None
    delays = (0.02, 0.03, 0.05, 0.07, 0.1, 0.12, 0.15, 0.15, 0.15, 0.15, 0.15, 0.15)
    for delay in delays:
        try:
            tmp.write_text(content, encoding=encoding)
            os.replace(tmp, fs_target)
            return
        except OSError as err:
            last_err = err
            time.sleep(delay)
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        pass
    if last_err is not None:
        raise last_err


def write_ipc_atomic(ipc_path: Path, data: Dict[str, Any]) -> None:
    payload = json.dumps(data, ensure_ascii=False)
    tmp = ipc_path.with_suffix(ipc_path.suffix + ".tmp")
    for _ in range(5):
        try:
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, ipc_path)
            return
        except OSError:
            time.sleep(0.03)


class IPCReporter:
    def __init__(self, ipc_path: Path) -> None:
        self.ipc_path = ipc_path
        self.cancel_path = ipc_path.with_suffix(ipc_path.suffix + ".cancel")
        self.seek_path = ipc_path.with_suffix(ipc_path.suffix + ".seek")
        self.last_seq: int = 0
        self.last_ts: Tuple[int, int] = (0, 0)
        self.active_model: str = ""
        self.done_count: int = 0
        self.total_count: int = 0

    def check_cancelled(self) -> None:
        if self.cancel_path.exists():
            raise CancelledError("Cancelled by user")

    def consume_seek_ms(self) -> Optional[int]:
        if not self.seek_path.is_file():
            return None
        try:
            raw = self.seek_path.read_text(encoding="utf-8", errors="ignore").strip()
            if not raw:
                # Guard against reading an empty file during a concurrent open/truncate on POSIX
                time.sleep(0.015)
                raw = self.seek_path.read_text(encoding="utf-8", errors="ignore").strip()
            self.seek_path.unlink(missing_ok=True)
            if not raw:
                return None
            val = int(float(raw))
            return max(0, val)
        except (OSError, ValueError):
            try:
                self.seek_path.unlink(missing_ok=True)
            except OSError:
                pass
            return None

    def write(
        self,
        *,
        phase: str = "streaming",
        status_ar: str = "",
        last_seq: Optional[int] = None,
        last_ts: Optional[Tuple[int, int]] = None,
        active_model: Optional[str] = None,
        wait_remaining: int = 0,
        done_count: Optional[int] = None,
        total_count: Optional[int] = None,
    ) -> None:
        self.check_cancelled()
        if last_seq is not None:
            self.last_seq = last_seq
        if last_ts is not None:
            self.last_ts = last_ts
        if active_model:
            self.active_model = active_model
        if done_count is not None:
            self.done_count = done_count
        if total_count is not None:
            self.total_count = total_count

        payload: Dict[str, Any] = {
            "last_seq": self.last_seq,
            "last_timestamp_millis": list(self.last_ts),
            "phase": phase,
            "status_ar": status_ar,
            "active_model": self.active_model,
            "wait_remaining": wait_remaining,
        }
        if self.total_count > 0:
            payload["done_count"] = self.done_count
            payload["total_count"] = self.total_count
        write_ipc_atomic(self.ipc_path, payload)


# ---------------------------------------------------------------------------
# Rate-Limit Resilient OpenAI-Compatible SSE Client
# ---------------------------------------------------------------------------

class RateLimitOrTransientError(RuntimeError):
    def __init__(
        self,
        message: str,
        retry_after: float = 0.0,
        code: int = 0,
        daily_quota_exhausted: bool = False,
        empty_response: bool = False,
    ) -> None:
        super().__init__(message)
        self.retry_after = retry_after
        self.code = code
        self.daily_quota_exhausted = daily_quota_exhausted
        self.empty_response = empty_response


class OpenAICompatClient:
    def __init__(self, api_key: str, base_url: str) -> None:
        self.api_key = api_key.strip()
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self._no_reasoning_effort: Set[str] = set()
        self._ssl_ctx = build_ssl_context() if self.base_url.lower().startswith("https://") else None

    def _is_gemini_endpoint(self) -> bool:
        return "generativelanguage.googleapis.com" in self.base_url.lower()

    def _reasoning_effort_for(self, model: str, fast_first_batch: bool = False) -> Optional[str]:
        if model in self._no_reasoning_effort or not self._is_gemini_endpoint():
            return None
        m = model.lower()
        if "lite" in m:
            return None
        if any(k in m for k in ("gemini-3-flash", "gemini-3.5-flash", "gemini-3.6-flash", "gemini-3.8-flash")):
            return "low" if fast_first_batch else "medium"
        if "hydrogen" in m or "helium" in m:
            return "low"
        return None

    def _timeout_for(self, model: str) -> int:
        if is_local_base_url(self.base_url):
            return 120
        m = model.lower()
        if any(k in m for k in ("hydrogen", "helium", "pro", "carbon", "neon", "reasoner", "o1", "o3")):
            return 60
        return 45

    @staticmethod
    def _parse_retry_delay(err_body: str, headers: Any) -> float:
        if headers:
            ra = headers.get("Retry-After")
            if ra:
                try:
                    return max(2.0, float(ra))
                except ValueError:
                    pass
        m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', err_body)
        if m:
            return max(2.0, float(m.group(1)) + 1.0)
        return 0.0

    def stream_chat(
        self,
        model: str,
        messages: List[Dict[str, str]],
        fast_first_batch: bool = False,
        reporter: Optional[IPCReporter] = None,
        seek_check: Optional[Callable[[], Optional[int]]] = None,
    ) -> Iterator[Tuple[str, Optional[str]]]:
        """Yields `(delta_content, finish_reason)` pairs from an SSE chat completions stream."""
        if reporter is not None:
            reporter.check_cancelled()

        url = f"{self.base_url}/chat/completions"
        payload: Dict[str, Any] = {
            "model": model,
            "stream": True,
            "temperature": 0.2,
            "messages": messages,
        }
        effort = self._reasoning_effort_for(model, fast_first_batch=fast_first_batch)
        if effort:
            payload["reasoning_effort"] = effort

        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "text/event-stream",
            "User-Agent": USER_AGENT,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
        )

        try:
            resp = urllib.request.urlopen(req, timeout=self._timeout_for(model), context=self._ssl_ctx)
        except urllib.error.HTTPError as e:
            err_body = ""
            err_headers = e.headers
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            finally:
                try:
                    e.close()
                except Exception:
                    pass

            low_body = err_body.lower()
            clean_msg = extract_clean_api_error(err_body) or f"HTTP {e.code}"

            if e.code in (400, 422) and effort and (
                "reasoning" in low_body
                or "thinking" in low_body
                or "unknown" in low_body
                or "unrecognized" in low_body
                or "unsupported" in low_body
                or "extra_forbidden" in low_body
                or "invalid_argument" in low_body
            ):
                if model not in self._no_reasoning_effort:
                    self._no_reasoning_effort.add(model)
                    yield from self.stream_chat(
                        model,
                        messages,
                        fast_first_batch=fast_first_batch,
                        reporter=reporter,
                        seek_check=seek_check,
                    )
                    return

            if e.code in (401, 403):
                if "location is not supported" in low_body:
                    raise FatalAPIError(f"منطقتك الجغرافية غير مدعومة لدى المزوّد ({model}): {clean_msg}") from e
                raise FatalAPIError(f"مفتاح API غير صالح أو غير مصرّح ({e.code}): {clean_msg}") from e

            if e.code == 400 and (
                "api key not valid" in low_body
                or "api_key_invalid" in low_body
                or "valid api key" in low_body
                or "invalid api key" in low_body
            ):
                raise FatalAPIError(f"مفتاح API غير صالح: {clean_msg}") from e

            if e.code in (400, 404, 422):
                label = "النموذج أو الرابط غير متاح" if e.code == 404 else "طلب غير متوافق مع النموذج"
                raise RateLimitOrTransientError(
                    f"HTTP {e.code} ({model}): {label} ({clean_msg})",
                    code=e.code,
                    daily_quota_exhausted=True,
                ) from e

            if e.code in (408, 429, 500, 502, 503, 504, 529):
                delay = self._parse_retry_delay(err_body, err_headers)
                is_daily = (
                    delay > 95.0
                    or "perday" in low_body
                    or "requests per day" in low_body
                    or "insufficient_quota" in low_body
                    or "limit: 0" in low_body
                )
                raise RateLimitOrTransientError(
                    f"HTTP {e.code} ({model}): {clean_msg}",
                    retry_after=min(delay, 65.0) if not is_daily else delay,
                    code=e.code,
                    daily_quota_exhausted=is_daily,
                ) from e

            raise FatalAPIError(f"HTTP {e.code} ({model}): {clean_msg}") from e
        except ssl.SSLError as e:
            raise FatalAPIError(f"خطأ في شهادة الاتصال الآمن SSL: {e}") from e
        except urllib.error.URLError as e:
            if isinstance(getattr(e, "reason", None), ssl.SSLError):
                raise FatalAPIError(f"خطأ في شهادة الاتصال الآمن SSL: {e.reason}") from e
            raise RateLimitOrTransientError(f"تعذّر الاتصال بالخادم ({model}): {e}", retry_after=4.0, code=504) from e
        except (TimeoutError, OSError, http.client.HTTPException) as e:
            raise RateLimitOrTransientError(f"انتهت مهلة الشبكة ({model}): {e}", retry_after=4.0, code=504) from e

        try:
            stream_start = time.monotonic()
            got_any_content = False
            last_reasoning_ping = 0.0
            last_seek_poll = 0.0
            first_content_deadline = 120.0 if is_local_base_url(self.base_url) else 65.0

            with resp:
                for raw_line in resp:
                    if reporter is not None:
                        reporter.check_cancelled()
                    now = time.monotonic()
                    if seek_check is not None and (now - last_seek_poll) >= 0.3:
                        last_seek_poll = now
                        seek_target = seek_check()
                        if seek_target is not None:
                            raise SeekInterruptError(seek_target)
                    if not got_any_content and (now - stream_start) > first_content_deadline:
                        raise RateLimitOrTransientError(
                            f"تأخر النموذج ({model}) في بدء الترجمة لأكثر من {int(first_content_deadline)}ث",
                            retry_after=3.0,
                            code=504,
                        )

                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        yield "", "stop"
                        return
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    if isinstance(chunk, dict) and "error" in chunk and not chunk.get("choices"):
                        err_msg = extract_clean_api_error(data_str)
                        raise RateLimitOrTransientError(
                            f"Stream error ({model}): {err_msg}",
                            retry_after=4.0,
                            code=503,
                        )

                    choices = chunk.get("choices") if isinstance(chunk, dict) else None
                    if not choices:
                        continue
                    choice = choices[0]
                    delta = choice.get("delta") or {}
                    content = delta.get("content") or ""
                    reasoning = delta.get("reasoning") or delta.get("reasoning_content") or ""
                    finish_reason = choice.get("finish_reason")

                    if content:
                        got_any_content = True
                    elif reasoning and not got_any_content and reporter is not None and (now - last_reasoning_ping) >= 2.0:
                        last_reasoning_ping = now
                        elapsed = int(now - stream_start)
                        reporter.write(
                            phase="thinking",
                            status_ar=f"جاري التفكير والتحضير... ({elapsed}ث)",
                            active_model=model,
                            wait_remaining=0,
                        )

                    if content or finish_reason:
                        yield content, finish_reason
        except (CancelledError, SeekInterruptError):
            raise
        except RateLimitOrTransientError:
            raise
        except (TimeoutError, OSError, http.client.HTTPException) as e:
            raise RateLimitOrTransientError(f"انقطع البث من الخادم ({model}): {e}", retry_after=4.0, code=504) from e


# ---------------------------------------------------------------------------
# Dialogue Cue Model, Pure-Dialogue SDH Filter, Arabic Polish & Line Wrapper
# ---------------------------------------------------------------------------

def is_ass_vector_drawing(lines: List[str]) -> bool:
    """Detects ASS/SSA vector drawing cues both before (`\\p1`) and after ffmpeg conversion."""
    joined = " ".join(lines)
    if ASS_DRAWING_TAG_RE.search(joined):
        return True
    stripped = HTML_TAG_RE.sub("", ASS_TAG_RE.sub("", FONT_TAG_RE.sub("", joined))).strip()
    if stripped and ASS_VECTOR_BODY_RE.match(stripped):
        return True
    return False


def _visible_cue_text_len(line: str) -> int:
    plain = HTML_TAG_RE.sub("", ASS_ALL_BRACE_RE.sub("", line))
    for ch in BIDI_CONTROL_CHARS:
        plain = plain.replace(ch, "")
    return len(plain.strip())


def wrap_long_arabic_single_line(
    lines: List[str],
    max_chars: int = MAX_ARABIC_SINGLE_LINE_CHARS,
) -> List[str]:
    """
    Splits an overly long single-line Arabic subtitle into 2 balanced lines at a natural
    word/punctuation boundary without breaking HTML/ASS tags or URLs.
    """
    if len(lines) != 1:
        return lines
    line = lines[0].strip()
    if "://" in line or _visible_cue_text_len(line) <= max_chars:
        return lines

    # Identify candidate space indices strictly outside `<...>` and `{...}` tags
    in_angle = False
    in_brace = False
    space_positions: List[int] = []
    for idx, ch in enumerate(line):
        if ch == "<":
            in_angle = True
        elif ch == ">":
            in_angle = False
        elif ch == "{":
            in_brace = True
        elif ch == "}":
            in_brace = False
        elif ch == " " and not in_angle and not in_brace:
            space_positions.append(idx)

    if not space_positions:
        return lines

    n = len(line)
    mid = n / 2.0
    low_bound = int(n * 0.28)
    high_bound = int(n * 0.72)
    candidates = [p for p in space_positions if low_bound <= p <= high_bound] or space_positions

    def _split_cost(pos: int) -> float:
        dist = abs(pos - mid)
        prev_ch = line[pos - 1] if pos > 0 else ""
        if prev_ch in ("،", "؛", "؟", "!", ":", "."):
            dist -= n * 0.14
        # Avoid stranding Arabic prepositions/conjunctions/particles at the end of line 1
        left_plain = HTML_TAG_RE.sub("", ASS_ALL_BRACE_RE.sub("", line[:pos])).strip()
        last_tok = left_plain.rsplit(" ", 1)[-1].strip("«»\"'()[]،؛؟!.:-–—") if left_plain else ""
        if last_tok in ARABIC_NO_BREAK_AFTER_WORDS:
            dist += n * 0.38
        # Slight preference for bottom-heavy pyramid geometry (line 1 slightly shorter than line 2)
        if pos <= mid:
            dist -= n * 0.02
        return dist

    best_pos = min(candidates, key=_split_cost)
    left = line[:best_pos].strip()
    right = line[best_pos + 1 :].strip()
    if _visible_cue_text_len(left) < 8 or _visible_cue_text_len(right) < 8:
        return lines
    return balance_unclosed_italic_tags([left, right])


def polish_arabic_lines(lines: List[str], allow_wrap: bool = True) -> List[str]:
    """
    Conservative Arabic readability polish (never modifies HTML/ASS tags, URLs, decimals, or ellipses):
      - Normalizes stray Persian Kaf/Yeh (`ک`/`ی`) leaked by some LLMs into standard Arabic (`ك`/`ي`).
      - Converts `?`, `,`, `;` to `؟`, `،`, `؛` when adjacent to Arabic characters (or after digits/parens in Arabic sentences).
      - Removes a lone trailing period `.` at the end of a cue line (keeps `..` / `...` / decimals).
      - Normalizes dialogue dash spacing (`- text`) ONLY at line starts (never inside mid-line negative numbers like `<b>-10</b>`).
      - Wraps overly long single-line Arabic cues (> 46 visible chars) into 2 balanced lines.
    """
    if not lines:
        return lines
    full_plain = " ".join(lines)
    if not ARABIC_CHAR_RE.search(full_plain):
        return lines

    polished: List[str] = []
    last_idx = len(lines) - 1
    for line_idx, raw_ln in enumerate(lines):
        parts = TAG_SPLIT_RE.split(raw_ln)
        for i in range(0, len(parts), 2):
            seg = parts[i]
            if not seg or "://" in seg:
                continue
            seg = seg.replace("\u06a9", "\u0643").replace("\u06cc", "\u064a")
            seg = re.sub(rf"(?<=[{ARABIC_END_CHAR_CLASS}])\?", "؟", seg)
            seg = re.sub(rf"(?<![A-Za-z])\?(?=[!؟\s]*[{ARABIC_END_CHAR_CLASS}])", "؟", seg)
            seg = re.sub(rf"(?<=[{ARABIC_END_CHAR_CLASS}\)\"»\d])\?(?=\s|$)", "؟", seg)
            seg = re.sub(rf"(?<=[{ARABIC_END_CHAR_CLASS}]),", "،", seg)
            seg = re.sub(rf"(?<=[{ARABIC_END_CHAR_CLASS}\)\"»\d]),(?=\s+[{ARABIC_END_CHAR_CLASS}])", "،", seg)
            seg = re.sub(rf"(?<=[{ARABIC_END_CHAR_CLASS}]);", "؛", seg)
            seg = re.sub(rf"(?<=[{ARABIC_END_CHAR_CLASS}\)\"»\d]);(?=\s+[{ARABIC_END_CHAR_CLASS}])", "؛", seg)
            parts[i] = seg

        rejoined = "".join(parts)
        # Normalize dialogue dash ONLY at the beginning of a line (optional leading `<i>`), never inside `<b>-10</b>`
        if len(lines) > 1:
            rejoined = re.sub(r"^(\s*(?:<i>\s*)?)[–—-](?![-–—\d])\s*", r"\1- ", rejoined)
        elif re.match(r"^\s*(?:<i>\s*)?[-–—](?![-–—\d])\s+\S", rejoined):
            rejoined = re.sub(r"^(\s*(?:<i>\s*)?)[–—-](?![-–—\d])\s*", r"\1- ", rejoined)

        if line_idx == last_idx:
            rejoined = re.sub(
                rf"(?<=[{ARABIC_END_CHAR_CLASS}»\"'\)])\.(?=(?:\s*</[a-zA-Z]+>)*\s*$)",
                "",
                rejoined,
            )

        # Fix LLM-reversed leading Arabic exclamation/question marks (`!مرحبا` -> `مرحبا!`, `؟أين` -> `أين؟`,
        # `!100 مرة قلت لك` -> `100 مرة قلت لك!`), deliberately excluding `.` / `...` continuation ellipses.
        m_rev = re.match(
            rf"^(\s*(?:<(?:i|b|u|s)>\s*)*(?:-\s+)?)"
            rf"([!؟]{{1,3}})\s*"
            rf"((?:[«\"'\(]\s*)?(?:\d+[\d.,:/%\-]*\s+)?[{ARABIC_END_CHAR_CLASS}].*?)"
            rf"((?:\s*</(?:i|b|u|s)>)*\s*)$",
            rejoined,
            flags=re.IGNORECASE,
        )
        if m_rev:
            lead_prefix, rev_punct, core_body, tail_tags = m_rev.groups()
            core_stripped = core_body.rstrip()
            if core_stripped.endswith(("!", "؟")):
                rejoined = f"{lead_prefix}{core_stripped}{tail_tags}"
            else:
                # Strip stray lone period before moving `!`/`؟` to end (also handles non-final lines in 2-line cues)
                if core_stripped.endswith(".") and not core_stripped.endswith(".."):
                    core_stripped = core_stripped[:-1].rstrip()
                rejoined = f"{lead_prefix}{core_stripped}{rev_punct}{tail_tags}"

        polished.append(rejoined)

    if allow_wrap and len(polished) == 1:
        polished = wrap_long_arabic_single_line(polished)
    return polished


def strip_inline_sdh_artifacts(lines: List[str]) -> List[str]:
    cleaned: List[str] = []
    joined = SDH_SQUARE_RE.sub("", "\n".join(lines))
    for ln in joined.splitlines():
        s = re.sub(r"[ \t]+", " ", ln).strip()
        if s and s not in ("-", "–", "—"):
            cleaned.append(s)
    if len(cleaned) == 1:
        cleaned[0] = re.sub(r"^(\s*(?:<i>\s*)?)-\s+", r"\1", cleaned[0])
    return cleaned or lines


def isolate_ltr_compound_tokens(text: str) -> str:
    """Isolates compound Latin/numeric tokens (`USB-C`, `C++`, `F-16`, `3:00 PM`) with LRE...PDF inside RTL text."""
    parts = TAG_SPLIT_RE.split(text)
    changed = False
    for i in range(0, len(parts), 2):
        seg = parts[i]
        if not seg or "://" in seg:
            continue
        new_seg = LTR_COMPOUND_TOKEN_RE.sub(lambda m: LRE + m.group(0) + PDF, seg)
        if new_seg != seg:
            parts[i] = new_seg
            changed = True
    return "".join(parts) if changed else text


def wrap_rtl_subtitle_line(cleaned: str) -> str:
    """Wraps an RTL subtitle line in RLE+RLM...PDF so libass keeps trailing punctuation (! . ? ...) on the left.

    When full-line ASS formatting tags (e.g. `{\\i1}...{\\i0}`) wrap the entire line with no text outside,
    places `RLE+RLM...PDF` cleanly inside those outer tags while keeping partial mid-line tags wrapped as a whole.
    """
    stripped = cleaned.strip().strip(BIDI_CONTROL_CHARS)
    if not stripped:
        return ""
    if RTL_CHAR_RE.search(stripped):
        open_prefix = ""
        close_suffix = ""
        inner = stripped
        while True:
            peeled = False
            for open_t, close_t in ASS_FULL_WRAP_TAGS:
                if inner.startswith(open_t) and inner.endswith(close_t):
                    cand = inner[len(open_t) : len(inner) - len(close_t)]
                    if cand.strip() and close_t not in cand and open_t not in cand:
                        open_prefix += open_t
                        close_suffix = close_t + close_suffix
                        inner = cand
                        peeled = True
                        break
            if not peeled:
                # Also peel full-line combined ASS format blocks such as `{\b1\i1}...{\i0\b0}`
                m_open = ASS_COMBINED_OPEN_RE.match(inner)
                m_close = ASS_COMBINED_CLOSE_RE.search(inner) if m_open else None
                if m_open and m_close and m_open.end() < m_close.start():
                    open_codes = set(re.findall(r"\\([ibus])1", m_open.group(1), re.IGNORECASE))
                    close_codes = set(re.findall(r"\\([ibus])0", m_close.group(1), re.IGNORECASE))
                    cand = inner[m_open.end() : m_close.start()]
                    if (
                        open_codes
                        and open_codes == close_codes
                        and cand.strip()
                        and not any(re.search(rf"\\{c}[01]", cand, re.IGNORECASE) for c in open_codes)
                    ):
                        open_prefix += m_open.group(0)
                        close_suffix = m_close.group(0) + close_suffix
                        inner = cand
                        peeled = True
            if not peeled:
                break
        isolated = isolate_ltr_compound_tokens(inner)
        return open_prefix + RLE + RLM + isolated + PDF + close_suffix
    return stripped


def format_rtl_aware_lines(lines: List[str], pos_tag: str = "", strip_sdh: bool = True) -> List[str]:
    if strip_sdh:
        lines = strip_inline_sdh_artifacts(lines)
    out: List[str] = []
    for idx, ln in enumerate(lines):
        raw = ln.strip()
        if idx == 0 and pos_tag and raw.startswith(pos_tag):
            raw = raw[len(pos_tag):].lstrip()
        cleaned = wrap_rtl_subtitle_line(raw)
        if not cleaned:
            continue
        if idx == 0 and pos_tag:
            cleaned = pos_tag + cleaned
        out.append(cleaned)
    return out or lines


def balance_inline_html_tags(lines: List[str], tag_names: Tuple[str, ...] = ("i",)) -> List[str]:
    if not lines:
        return lines
    out = list(lines)
    full = "\n".join(out)
    for tag in tag_names:
        opens = len(re.findall(rf"<{tag}>", full, flags=re.IGNORECASE))
        closes = len(re.findall(rf"</{tag}>", full, flags=re.IGNORECASE))
        if opens > closes:
            out[-1] = out[-1] + (f"</{tag}>" * (opens - closes))
        elif closes > opens:
            out[0] = (f"<{tag}>" * (closes - opens)) + out[0]
        full = "\n".join(out)
    return out


def balance_unclosed_italic_tags(lines: List[str]) -> List[str]:
    return balance_inline_html_tags(lines, ("i",))


def normalize_srt_timestamp_token(token: str) -> Optional[str]:
    m = TIMESTAMP_TOKEN_RE.match(token.strip())
    if not m:
        return None
    hh = int(m.group(1) or 0)
    mm = int(m.group(2))
    ss = int(m.group(3))
    ms = int(m.group(4).ljust(3, "0")[:3])
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def normalize_srt_time_line(raw_time_line: str) -> Optional[str]:
    if "-->" not in raw_time_line:
        return None
    left, right = raw_time_line.split("-->", 1)
    start_tok = left.strip().split()[0] if left.strip() else ""
    end_parts = right.strip().split()
    end_tok = end_parts[0] if end_parts else ""
    norm_start = normalize_srt_timestamp_token(start_tok)
    norm_end = normalize_srt_timestamp_token(end_tok)
    if not norm_start or not norm_end:
        return None
    return f"{norm_start} --> {norm_end}"


def parse_srt_Clock_ms(clock_token: str) -> int:
    m = TIMESTAMP_TOKEN_RE.match(clock_token.strip())
    if not m:
        raise ValueError(f"Invalid SRT clock token: {clock_token}")
    hh = int(m.group(1) or 0)
    mm = int(m.group(2))
    ss = int(m.group(3))
    ms = int(m.group(4).ljust(3, "0")[:3])
    return ((hh * 3600) + (mm * 60) + ss) * 1000 + ms


def ms_to_ass_timestamp(total_ms: int) -> str:
    clamped = max(0, int(total_ms))
    hh = clamped // 3_600_000
    rem = clamped % 3_600_000
    mm = rem // 60_000
    rem %= 60_000
    ss = rem // 1000
    cs = (rem % 1000) // 10
    return f"{hh}:{mm:02d}:{ss:02d}.{cs:02d}"


@dataclass(frozen=True)
class DialogueCue:
    seq: int
    time_line: str
    text_lines: List[str]
    pos_tag: str = ""
    speaker: str = ""

    def to_ndjson(self) -> str:
        obj: Dict[str, Any] = {"i": self.seq, "src": "\n".join(self.text_lines)}
        if self.speaker:
            obj["s"] = self.speaker
        return json.dumps(obj, ensure_ascii=False)

    def to_srt_block(
        self,
        apply_rtl: bool = True,
        strip_sdh: bool = True,
        polish_arabic: bool = False,
        seq_override: Optional[int] = None,
    ) -> str:
        expanded: List[str] = []
        for ln in self.text_lines:
            for sub in re.split(r"\\N|\\n|\r?\n", ln):
                s = sub.strip()
                if s:
                    expanded.append(s)
        base_lines = strip_inline_sdh_artifacts(expanded or list(self.text_lines)) if strip_sdh else (expanded or list(self.text_lines))
        balanced = balance_unclosed_italic_tags(base_lines)
        if polish_arabic:
            balanced = polish_arabic_lines(balanced, allow_wrap=True)
        rendered = format_rtl_aware_lines(balanced, self.pos_tag, strip_sdh=False) if apply_rtl else balanced
        num = seq_override if seq_override is not None else self.seq
        return f"{num}\n{self.time_line}\n" + "\n".join(rendered)

    @property
    def has_translatable_letters(self) -> bool:
        if is_ass_vector_drawing(self.text_lines):
            return False
        plain = HTML_TAG_RE.sub("", ASS_TAG_RE.sub("", FONT_TAG_RE.sub("", " ".join(self.text_lines))))
        return any(ch.isalpha() for ch in plain)

    def normalized_plain_text(self) -> str:
        plain = HTML_TAG_RE.sub("", ASS_ALL_BRACE_RE.sub("", FONT_TAG_RE.sub("", " ".join(self.text_lines))))
        for ch in BIDI_CONTROL_CHARS:
            plain = plain.replace(ch, "")
        return re.sub(r"\s+", " ", plain).strip().lower()

    def cleaned_for_llm(self) -> "DialogueCue":
        cleaned_lines: List[str] = []
        found_pos = self.pos_tag
        for ln in self.text_lines:
            if not found_pos:
                m = POS_TAG_RE.search(ln)
                if m:
                    found_pos = m.group(0)
            s = html.unescape(ASS_TAG_RE.sub("", FONT_TAG_RE.sub("", ln))).strip()
            if s:
                cleaned_lines.append(s)
        if not cleaned_lines:
            cleaned_lines = [ln.strip() for ln in self.text_lines if ln.strip()] or ["..."]
        return DialogueCue(
            seq=self.seq,
            time_line=self.time_line,
            text_lines=cleaned_lines,
            pos_tag=found_pos,
            speaker=self.speaker,
        )

    @property
    def time_bounds_ms(self) -> Tuple[int, int]:
        norm = normalize_srt_time_line(self.time_line)
        if not norm:
            raise ValueError(f"Unrecognized cue time_line: {self.time_line}")
        left_tok, right_tok = [part.strip() for part in norm.split("-->", 1)]
        return parse_srt_Clock_ms(left_tok), parse_srt_Clock_ms(right_tok)


def clean_cue_pure_dialogue(cue: DialogueCue) -> Optional[DialogueCue]:
    """
    Strips SDH hearing-impaired annotations (`[sighs]`, `(whispers)`, `[Dexter]`,
    `♪ music ♪`, `SPEAKER:`) while retaining pure spoken dialogue and its exact timestamp.
    """
    found_pos = cue.pos_tag
    if is_ass_vector_drawing(cue.text_lines):
        return None

    raw_joined = "\n".join(cue.text_lines)
    if not found_pos:
        m = POS_TAG_RE.search(raw_joined)
        if m:
            found_pos = m.group(0)

    txt = html.unescape(ASS_ALL_BRACE_RE.sub("", FONT_TAG_RE.sub("", raw_joined)))
    txt = SDH_PAREN_RE.sub("", SDH_SQUARE_RE.sub("", txt))

    surviving_lines: List[str] = []
    speaker_stripped_flags: List[bool] = []
    for raw_ln in txt.splitlines():
        if MUSIC_GLYPH_RE.search(raw_ln):
            continue

        ln = EMPTY_ITALIC_RE.sub("", raw_ln)
        ln, stripped_count = SDH_SPEAKER_COLON_RE.subn(r"\1", ln)
        ln = re.sub(r"[ \t]+", " ", ln).strip()

        probe = HTML_TAG_RE.sub("", ln).strip().lstrip("-–— ").strip()
        if not probe or not any(ch.isalnum() for ch in probe):
            continue

        surviving_lines.append(ln)
        speaker_stripped_flags.append(stripped_count > 0)

    if not surviving_lines:
        return None

    if len(surviving_lines) == 1:
        surviving_lines[0] = re.sub(r"^(\s*(?:<i>\s*)?)[–—-]\s+", r"\1", surviving_lines[0]).strip()
    elif len(surviving_lines) >= 2 and sum(1 for f in speaker_stripped_flags if f) >= 2:
        dashed: List[str] = []
        for ln in surviving_lines:
            plain_start = HTML_TAG_RE.sub("", ln).lstrip()
            if not plain_start.startswith(("-", "–", "—")):
                ln = f"- {ln}"
            dashed.append(ln)
        surviving_lines = dashed

    return DialogueCue(
        seq=cue.seq,
        time_line=cue.time_line,
        text_lines=balance_unclosed_italic_tags(surviving_lines),
        pos_tag=found_pos,
        speaker=cue.speaker,
    )


def filter_pure_dialogue_stream(
    cues: Iterator[DialogueCue],
    strip_sdh: bool = True,
) -> Iterator[DialogueCue]:
    if not strip_sdh:
        kept_raw = 0
        dropped_draw = 0
        for cue in cues:
            if is_ass_vector_drawing(cue.text_lines):
                dropped_draw += 1
                continue
            kept_raw += 1
            yield DialogueCue(
                seq=kept_raw,
                time_line=cue.time_line,
                text_lines=cue.text_lines,
                pos_tag=cue.pos_tag,
            )
        if dropped_draw:
            logging.info("Dropped %d ASS vector drawing cue(s).", dropped_draw)
        return

    kept = 0
    dropped = 0
    for cue in cues:
        cleaned = clean_cue_pure_dialogue(cue)
        if cleaned is None:
            dropped += 1
            continue
        kept += 1
        yield DialogueCue(
            seq=kept,
            time_line=cleaned.time_line,
            text_lines=cleaned.text_lines,
            pos_tag=cleaned.pos_tag,
        )
    logging.info(
        "Pure-dialogue SDH filter retained %d cues (dropped %d non-dialogue/music cues).",
        kept,
        dropped,
    )


# ---------------------------------------------------------------------------
# Native ASS/SSA Document Model (Preserves Styles, Layers, Vector Signs & \pos)
# ---------------------------------------------------------------------------

def split_ass_override_tokens(block_inner: str) -> List[str]:
    """
    Balanced-parenthesis tokenizer for the interior of an ASS `{...}` override block.
    Keeps nested transforms like `\\t(0,300,\\alpha&H00&\\fscx120)` intact as one token.
    """
    tokens: List[str] = []
    cur: List[str] = []
    paren_depth = 0
    in_token = False
    for ch in block_inner:
        if ch == "\\" and paren_depth == 0:
            if in_token and cur:
                tok = "".join(cur).strip()
                if tok:
                    tokens.append(tok)
            cur = ["\\"]
            in_token = True
            continue
        if in_token:
            if ch == "(":
                paren_depth += 1
            elif ch == ")" and paren_depth > 0:
                paren_depth -= 1
            cur.append(ch)
    if in_token and cur:
        tok = "".join(cur).strip()
        if tok:
            tokens.append(tok)
    return tokens


def iter_ass_segments(raw_text: str) -> List[Tuple[str, str, int]]:
    """
    Scans raw ASS event text sequentially into `(kind, content, drawing_scale)` tuples:
      - `kind == "tags"`: `{...}` override block containing at least one `\\` tag.
      - `kind == "comment"`: `{...}` brace block with no `\\` tag (invisible ASS comment
        such as `{=0}` or `{Kara Effector 3.6 legacy:...}`).
      - `kind == "text"`: literal text segment outside braces under the active `drawing_scale`
        (`0` = normal dialogue text; `>0` = vector drawing coordinates enabled by `\\p1..9`).
    """
    segments: List[Tuple[str, str, int]] = []
    drawing_scale = 0
    pos = 0
    n = len(raw_text)
    while pos < n:
        open_idx = raw_text.find("{", pos)
        if open_idx == -1:
            tail = raw_text[pos:]
            if tail:
                segments.append(("text", tail, drawing_scale))
            break
        if open_idx > pos:
            segments.append(("text", raw_text[pos:open_idx], drawing_scale))
        close_idx = raw_text.find("}", open_idx + 1)
        if close_idx == -1:
            segments.append(("text", raw_text[open_idx:], drawing_scale))
            break
        block = raw_text[open_idx : close_idx + 1]
        inner = block[1:-1]
        tokens = split_ass_override_tokens(inner)
        if tokens:
            for tok in tokens:
                m_p = ASS_P_SCALE_TOKEN_RE.match(tok)
                if m_p:
                    drawing_scale = int(m_p.group(1))
            segments.append(("tags", block, drawing_scale))
        else:
            segments.append(("comment", block, drawing_scale))
        pos = close_idx + 1
    return segments


def is_ass_event_drawing_only(segments: List[Tuple[str, str, int]]) -> bool:
    """True when every visible text segment is inside `\\p1..9` drawing mode or matches vector commands."""
    normal_chunks: List[str] = []
    saw_drawing = False
    for kind, content, scale in segments:
        if kind == "text":
            if scale > 0:
                if content.strip():
                    saw_drawing = True
            else:
                normal_chunks.append(content)
    joined = "".join(normal_chunks).replace(r"\N", " ").replace(r"\n", " ").replace(r"\h", " ").strip()
    if not joined:
        return saw_drawing
    return bool(ASS_VECTOR_BODY_RE.match(joined))


def is_ass_transparent_only(segments: List[Tuple[str, str, int]]) -> bool:
    """
    Detects lines rendered completely invisible via `\\alpha&HFF&` (without `\\t(...)` fade-in)
    or invisible fill+outline (`\\1a&HFF&` with `\\3a&HFF&` or `\\bord0` and no `\\t(...)`).
    Evaluates hex alpha numerically so single-digit forms like `\\alpha&H0&` are handled accurately.
    """
    has_transform = False
    alpha_invisible = False
    fill_invisible = False
    outline_invisible = False
    for kind, content, _ in segments:
        if kind != "tags":
            continue
        for tok in split_ass_override_tokens(content[1:-1]):
            low = tok.lower()
            if low.startswith("\\t("):
                has_transform = True
                continue
            m_a = ASS_ALPHA_VALUE_RE.match(tok)
            if m_a:
                alpha_invisible = int(m_a.group(1), 16) >= 0xFF
                continue
            m_1a = ASS_1A_VALUE_RE.match(tok)
            if m_1a:
                fill_invisible = int(m_1a.group(1), 16) >= 0xFF
                continue
            m_3a = ASS_3A_VALUE_RE.match(tok)
            if m_3a:
                outline_invisible = int(m_3a.group(1), 16) >= 0xFF
                continue
            if ASS_BORD_ZERO_RE.match(tok):
                outline_invisible = True
    if has_transform:
        return False
    return alpha_invisible or (fill_invisible and outline_invisible)


def is_ass_karaoke_tagged(segments: List[Tuple[str, str, int]]) -> bool:
    """True when an event contains ASS karaoke timing tags (`\\k`, `\\kf`, `\\ko`, `\\K`, `\\kt`)."""
    for kind, content, _ in segments:
        if kind != "tags":
            continue
        for tok in split_ass_override_tokens(content[1:-1]):
            if ASS_KARAOKE_TAG_RE.match(tok):
                return True
    return False


def is_ass_symbol_font(font_name: str) -> bool:
    """True when a font name is a non-text symbol, dingbat, icon, or grunge brush font (e.g. `splatter`, `Wingdings`)."""
    cleaned = (font_name or "").strip().lstrip("@")
    if not cleaned:
        return False
    return bool(ASS_SYMBOL_FONT_RE.search(cleaned))


def is_ass_symbol_font_event(
    segments: List[Tuple[str, str, int]],
    style_font: str = "",
    style_font_map: Optional[Dict[str, str]] = None,
) -> bool:
    """True when every visible text segment in an ASS event renders in a known symbol/dingbat/grunge font."""
    active_font = style_font
    saw_symbol_text = False
    for kind, content, scale in segments:
        if kind == "tags":
            for tok in split_ass_override_tokens(content[1:-1]):
                low = tok.lower()
                if low.startswith("\\fn"):
                    fn_val = tok[3:].strip()
                    active_font = fn_val if fn_val else style_font
                elif low.startswith("\\r") and (len(tok) == 2 or not tok[2].isspace()):
                    r_style = tok[2:].strip().lstrip("*").lower()
                    if r_style and style_font_map is not None:
                        active_font = style_font_map.get(r_style, style_font)
                    else:
                        active_font = style_font
        elif kind == "text" and scale == 0:
            visible = content.replace(r"\N", "").replace(r"\n", "").replace(r"\h", "").strip()
            if not visible:
                continue
            if not is_ass_symbol_font(active_font):
                return False
            saw_symbol_text = True
    return saw_symbol_text


def _pick_collision_safe_mask_delims(plain_probe: str) -> Tuple[str, str]:
    for open_d, close_d in ASS_MASK_DELIMITERS:
        if open_d not in plain_probe and close_d not in plain_probe:
            return open_d, close_d
    return "⟦ASSM", "⟧"


def extract_ass_translatable_body(
    raw_text: str,
    target_is_arabic: bool = False,
) -> Tuple[str, List[str], Dict[str, str], str]:
    """
    Splits an ASS event's raw Text column into:
      1. `leading_tags`: isolated layout/transform override tags before the first visible text.
      2. `text_lines`: clean lines for the LLM (comments stripped, `\\i1/\\b1/\\u1/\\s1` mapped to
         HTML, genuine mid-line overrides protected by collision-guarded placeholders).
      3. `mid_tags`: `{placeholder: original_ass_override_block}` map for lossless restoration.
      4. `pos_tag`: `{\\anN}` tag if present.
    """
    segments = iter_ass_segments(raw_text)
    leading_parts: List[str] = []
    leading_tokens: List[str] = []
    body_start_idx = len(segments)
    saw_leading_drawing = False
    for idx, (kind, content, scale) in enumerate(segments):
        if kind == "comment":
            continue
        if kind == "tags":
            tokens = split_ass_override_tokens(content[1:-1])
            has_p_toggle = any(ASS_P_SCALE_TOKEN_RE.match(t) for t in tokens)
            if has_p_toggle:
                if leading_tokens:
                    leading_parts.append("{" + "".join(leading_tokens) + "}")
                    leading_tokens = []
                # Keep `{\pos(...)\p1}` or `{\p0}` verbatim when a hybrid icon precedes normal text
                kept_p_block: List[str] = []
                for tok in tokens:
                    if ASS_KARAOKE_TAG_RE.match(tok):
                        continue
                    if target_is_arabic and (ASS_FSP_TOKEN_RE.match(tok) or ASS_FE_TOKEN_RE.match(tok)):
                        continue
                    if ASS_P_SCALE_TOKEN_RE.match(tok) or ASS_KEEP_OVERRIDE_TOKEN_RE.match(tok):
                        kept_p_block.append(tok)
                if kept_p_block:
                    leading_parts.append("{" + "".join(kept_p_block) + "}")
                if scale > 0:
                    saw_leading_drawing = True
                continue

            inline_leading: List[str] = []
            for tok in tokens:
                if ASS_P_SCALE_TOKEN_RE.match(tok) or ASS_KARAOKE_TAG_RE.match(tok):
                    continue
                if target_is_arabic and (ASS_FSP_TOKEN_RE.match(tok) or ASS_FE_TOKEN_RE.match(tok)):
                    continue
                low_t = tok.lower()
                if low_t in ("\\i1", "\\i0"):
                    inline_leading.append(tok)
                elif re.match(r"^\\[bus][01]$", low_t):
                    close_re = re.compile(rf"\\{low_t[1]}(?:0|(?![0-9a-zA-Z]))", re.IGNORECASE)
                    has_closing = any(
                        (k2 == "tags" and bool(close_re.search(c2)))
                        for k2, c2, _ in segments[idx + 1 :]
                    )
                    if has_closing:
                        inline_leading.append(tok)
                    else:
                        leading_tokens.append(tok)
                elif ASS_KEEP_OVERRIDE_TOKEN_RE.match(tok):
                    leading_tokens.append(tok)
            if inline_leading:
                body_start_idx = idx
                break
            continue
        if kind == "text":
            if scale > 0:
                if leading_tokens:
                    leading_parts.append("{" + "".join(leading_tokens) + "}")
                    leading_tokens = []
                leading_parts.append(content)
                saw_leading_drawing = True
                continue
            if not content.strip():
                continue
            body_start_idx = idx
            break

    if leading_tokens:
        leading_parts.append("{" + "".join(leading_tokens) + "}")
    if saw_leading_drawing and (not leading_parts or not re.search(r"\\p0(?![0-9])", leading_parts[-1], re.IGNORECASE)):
        leading_parts.append(r"{\p0}")
    leading_tags = "".join(leading_parts)
    pos_m = POS_TAG_RE.search(raw_text)
    pos_tag = pos_m.group(0) if pos_m else ""

    plain_probe = "".join(c for k, c, sc in segments[body_start_idx:] if k == "text" and sc == 0)
    open_d, close_d = _pick_collision_safe_mask_delims(plain_probe)

    mid_tags: Dict[str, str] = {}
    out_parts: List[str] = []
    mask_idx = 0
    open_fmt: Dict[str, int] = {"i": 0, "b": 0, "u": 0, "s": 0}

    for rel_i, (kind, content, scale) in enumerate(segments[body_start_idx:]):
        if kind == "comment":
            continue
        if kind == "text":
            if scale > 0:
                continue
            out_parts.append(content)
            continue
        tokens = split_ass_override_tokens(content[1:-1])
        other_tokens: List[str] = []
        reset_close_pieces: List[str] = []
        html_pieces: List[str] = []
        for tok in tokens:
            if ASS_P_SCALE_TOKEN_RE.match(tok) or ASS_KARAOKE_TAG_RE.match(tok):
                continue
            if target_is_arabic and (ASS_FSP_TOKEN_RE.match(tok) or ASS_FE_TOKEN_RE.match(tok)):
                continue
            low = tok.lower()
            if low == "\\i1":
                open_fmt["i"] += 1
                html_pieces.append("<i>")
            elif low == "\\i0" or (low == "\\i" and open_fmt["i"] > 0):
                if open_fmt["i"] > 0:
                    open_fmt["i"] -= 1
                html_pieces.append("</i>")
            elif low == "\\b1":
                open_fmt["b"] += 1
                html_pieces.append("<b>")
            elif low == "\\b0" or (low == "\\b" and open_fmt["b"] > 0):
                if open_fmt["b"] > 0:
                    open_fmt["b"] -= 1
                html_pieces.append("</b>")
            elif low == "\\u1":
                open_fmt["u"] += 1
                html_pieces.append("<u>")
            elif low == "\\u0" or (low == "\\u" and open_fmt["u"] > 0):
                if open_fmt["u"] > 0:
                    open_fmt["u"] -= 1
                html_pieces.append("</u>")
            elif low == "\\s1":
                open_fmt["s"] += 1
                html_pieces.append("<s>")
            elif low == "\\s0" or (low == "\\s" and open_fmt["s"] > 0):
                if open_fmt["s"] > 0:
                    open_fmt["s"] -= 1
                html_pieces.append("</s>")
            elif low in ("\\i", "\\b", "\\u", "\\s"):
                continue
            elif rel_i > 0 and low.startswith("\\r") and (len(low) == 2 or not low[2].isalpha()):
                # Style reset `\r` terminates any active inline formatting in ASS before resetting
                for code in ("s", "u", "b", "i"):
                    while open_fmt[code] > 0:
                        open_fmt[code] -= 1
                        reset_close_pieces.append(f"</{code}>")
                if ASS_KEEP_OVERRIDE_TOKEN_RE.match(tok):
                    other_tokens.append(tok)
            elif rel_i > 0 and ASS_KEEP_OVERRIDE_TOKEN_RE.match(tok):
                other_tokens.append(tok)
        if reset_close_pieces:
            out_parts.append("".join(reset_close_pieces))
        if other_tokens:
            placeholder = f"{open_d}{mask_idx}{close_d}"
            mask_idx += 1
            mid_tags[placeholder] = "{" + "".join(other_tokens) + "}"
            out_parts.append(placeholder)
        if html_pieces:
            out_parts.append("".join(html_pieces))

    body_str = "".join(out_parts)
    # Per-letter gradient guard (e.g. `H{\c&H...&}o{\c&H...&}m...`): if >4 mid-tags or
    # mid-tags split inside words (alpha + placeholder + alpha), simplify to clean text
    # while keeping leading_tags intact so the LLM receives readable words.
    if mid_tags:
        mid_word_splits = len(re.findall(
            rf"[^\W\d_]{re.escape(open_d)}\d+{re.escape(close_d)}[^\W\d_]",
            body_str,
        ))
        if len(mid_tags) > 4 or mid_word_splits >= 2:
            for ph in list(mid_tags.keys()):
                body_str = body_str.replace(ph, "")
            mid_tags = {}

    body_str = body_str.replace(r"\N", "\n").replace(r"\n", "\n").replace(r"\h", " ")
    text_lines = [ln.strip() for ln in body_str.splitlines() if ln.strip()]
    return leading_tags, text_lines, mid_tags, pos_tag


def resolve_ass_arabic_font(configured_font: str) -> str:
    """Resolves `ass_arabic_font=auto` to the best installed Arabic font with zero pip dependencies.

    Accepts `off` / `none` / `original` (or empty string) to preserve the original ASS style font.
    """
    val = (configured_font or "").strip()
    if not val or val.lower() in ASS_FONT_DISABLE_VALUES:
        return ""
    if val.lower() != "auto":
        return val

    installed_lower: Dict[str, str] = {}
    if os.name == "nt":
        try:
            import winreg  # type: ignore

            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as k:
                        idx = 0
                        while True:
                            try:
                                name, _, _ = winreg.EnumValue(k, idx)
                                idx += 1
                                low_n = str(name).lower()
                                installed_lower[low_n] = str(name)
                            except OSError:
                                break
                except OSError:
                    continue
        except Exception:
            pass
        for pref in ARABIC_PREFERRED_FONTS:
            pref_low = pref.lower()
            if any(pref_low in k for k in installed_lower):
                return pref
        return "Arial"

    if sys.platform == "darwin":
        font_dirs = [
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
            Path("/System/Library/Fonts"),
            Path("/System/Library/Fonts/Supplemental"),
        ]
        found_files: List[str] = []
        for fd in font_dirs:
            if fd.is_dir():
                try:
                    found_files.extend(p.stem.lower() for p in fd.iterdir())
                except OSError:
                    pass
        for pref in ("Cairo", "Tajawal", "IBM Plex Sans Arabic", "Noto Sans Arabic", "Geeza Pro", "Arial"):
            pref_key = pref.lower().replace(" ", "")
            if any(pref_key in fn.replace(" ", "").replace("-", "") for fn in found_files):
                return pref
        return "Geeza Pro"

    # Linux / BSD: probe fontconfig if available
    fc_list = shutil.which("fc-list")
    if fc_list:
        try:
            res = subprocess.run(
                [fc_list, ":lang=ar", "family"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=1.5,
            )
            if res.returncode == 0 and res.stdout:
                avail = {fam.strip().lower() for ln in res.stdout.splitlines() for fam in ln.split(",") if fam.strip()}
                for pref in ARABIC_PREFERRED_FONTS:
                    if pref.lower() in avail:
                        return pref
                for fam in sorted(avail):
                    if fam:
                        return fam
        except Exception:
            pass
    return "Noto Sans Arabic"


def _default_ass_header_lines(arabic_font: str, target_is_arabic: bool = True) -> List[str]:
    font_name = arabic_font or "Arial"
    enc_val = "-1" if target_is_arabic else "1"
    return [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1920",
        "PlayResY: 1080",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font_name},58,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        f"0,0,0,0,100,100,0,0,1,2.4,1.0,2,30,30,36,{enc_val}",
        "",
    ]


def _clean_ass_actor_name(raw_actor: str) -> str:
    s = re.sub(r"\s+", " ", (raw_actor or "").strip())
    if not s or len(s) > 28 or ASS_GENERIC_ACTOR_RE.match(s):
        return ""
    if not any(ch.isalpha() for ch in s):
        return ""
    return s


def _upgrade_ass_style_line(
    line: str,
    style_cols: List[str],
    target_is_arabic: bool,
    arabic_font: str,
    translated_styles: Optional[Set[str]] = None,
) -> str:
    if not style_cols or not line.lower().startswith("style:"):
        return line
    payload = line[6:].lstrip()
    parts = [p.strip() for p in payload.split(",")]
    if len(parts) < len(style_cols):
        return line
    col_idx = {c: i for i, c in enumerate(style_cols)}
    name_i = col_idx.get("name", 0)
    font_i = col_idx.get("fontname", -1)
    size_i = col_idx.get("fontsize", -1)
    spacing_i = col_idx.get("spacing", -1)
    enc_i = col_idx.get("encoding", -1)

    style_name_low = parts[name_i].lstrip("*").lower() if 0 <= name_i < len(parts) else ""
    font_val = parts[font_i] if 0 <= font_i < len(parts) else ""
    is_sym_font = is_ass_symbol_font(font_val)
    is_translated = (
        (style_name_low in translated_styles)
        if translated_styles is not None
        else (not bool(ASS_KARAOKE_STYLE_RE.search(style_name_low)) and not is_sym_font)
    )

    # Upgrade translated Arabic styles to Encoding=-1 (libass full Unicode BiDi across mid-line overrides
    # like `{\i1}`, `{\b1}`, `{\c...}`) while leaving untouched passthrough & symbol-font styles intact.
    if target_is_arabic and is_translated and not is_sym_font and 0 <= enc_i < len(parts):
        parts[enc_i] = "-1"

    # Zero inter-letter Spacing on translated Arabic styles so libass never breaks cursive Arabic joining
    if target_is_arabic and is_translated and not is_sym_font and 0 <= spacing_i < len(parts):
        try:
            if float(parts[spacing_i]) != 0.0:
                parts[spacing_i] = "0"
        except ValueError:
            pass

    if arabic_font and is_translated and 0 <= font_i < len(parts) and not is_sym_font:
        is_sign_style = (
            bool(ASS_SIGN_STYLE_UNAMBIGUOUS_RE.search(style_name_low))
            or bool(ASS_SIGN_STYLE_BOUNDARY_RE.search(style_name_low))
        ) and not bool(ASS_DIALOGUE_STYLE_RE.search(style_name_low))
        if not is_sign_style:
            prev_font_low = font_val.strip().lower()
            parts[font_i] = arabic_font
            # Calibrate visual Arabic font metrics when replacing a different font on dialogue styles
            if target_is_arabic and 0 <= size_i < len(parts) and prev_font_low != arabic_font.strip().lower():
                scale = ARABIC_FONT_SIZE_SCALE.get(arabic_font.strip().lower(), 1.0)
                if scale != 1.0:
                    try:
                        orig_sz = float(parts[size_i])
                        if orig_sz > 0:
                            scaled_sz = round(orig_sz * scale, 1)
                            parts[size_i] = str(int(scaled_sz)) if scaled_sz.is_integer() else f"{scaled_sz:.1f}"
                    except ValueError:
                        pass

    return "Style: " + ",".join(parts)


@dataclass
class AssEventSlot:
    start_ms: int
    order_idx: int
    is_dialogue: bool
    prefix_cols: List[str]
    leading_tags: str
    raw_line: str
    cue_seq: Optional[int] = None
    mid_tags: Dict[str, str] = field(default_factory=dict)
    is_sign: bool = False


@dataclass
class AssDocument:
    header_lines: List[str]
    events_format_line: str
    slots: List[AssEventSlot]
    cues: List[DialogueCue]
    _render_cache: Dict[Tuple[int, Tuple[str, ...], bool, bool, bool], str] = field(default_factory=dict, repr=False)

    @classmethod
    def from_ass_text(
        cls,
        text: str,
        strip_sdh: bool = True,
        target_is_arabic: bool = True,
        arabic_font: str = "",
    ) -> "AssDocument":
        resolved_font = resolve_ass_arabic_font(arabic_font) if target_is_arabic else (
            "" if arabic_font.strip().lower() in ({"auto"} | ASS_FONT_DISABLE_VALUES) else arabic_font.strip()
        )
        header_lines: List[str] = []
        section = ""
        style_cols: List[str] = []
        style_entries: List[Tuple[int, str, List[str]]] = []
        style_font_map: Dict[str, str] = {}
        format_cols: List[str] = []
        events_format_line = "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
        raw_events: List[Tuple[int, int, int, bool, str, str, str, List[str], str, str, str]] = []

        def _parse_ass_ts(ts: str) -> Optional[Tuple[int, str]]:
            m = re.match(r"^(\d+):(\d{2}):(\d{2})[.](\d{1,3})$", ts.strip())
            if not m:
                return None
            hh, mm, ss, frac = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
            ms = int(frac.ljust(3, "0")[:3])
            total_ms = ((hh * 3600) + (mm * 60) + ss) * 1000 + ms
            return total_ms, f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"

        order_counter = 0
        for raw in text.splitlines():
            clean_raw = raw.lstrip("\ufeff")
            stripped = clean_raw.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                section = stripped.lower()
                if section != "[events]":
                    header_lines.append(clean_raw)
                continue

            if section != "[events]":
                if section in ("[v4+ styles]", "[v4 styles]"):
                    if stripped.lower().startswith("format:"):
                        style_cols = [c.strip().lower() for c in stripped[7:].split(",")]
                        header_lines.append(clean_raw)
                    elif stripped.lower().startswith("style:"):
                        if style_cols:
                            col_idx = {c: i for i, c in enumerate(style_cols)}
                            s_parts = [p.strip() for p in stripped[6:].lstrip().split(",")]
                            n_i = col_idx.get("name", 0)
                            f_i = col_idx.get("fontname", -1)
                            if 0 <= n_i < len(s_parts) and 0 <= f_i < len(s_parts):
                                style_font_map[s_parts[n_i].lstrip("*").lower()] = s_parts[f_i]
                        style_entries.append((len(header_lines), stripped, list(style_cols)))
                        header_lines.append(stripped)
                    else:
                        header_lines.append(clean_raw)
                else:
                    # Upgrade `WrapStyle: 2` (no word wrapping) to `WrapStyle: 0` in Arabic mode so
                    # slightly wider Arabic dialogue never clips off the edges of the video frame.
                    if target_is_arabic and section == "[script info]" and re.match(r"^wrapstyle\s*:\s*2\s*$", stripped, re.IGNORECASE):
                        header_lines.append("WrapStyle: 0")
                    else:
                        header_lines.append(clean_raw)
                continue

            low = stripped.lower()
            if low.startswith("format:"):
                events_format_line = stripped
                format_cols = [c.strip().lower() for c in stripped[7:].split(",")]
                continue

            if low.startswith("comment:"):
                order_counter += 1
                payload = stripped[8:].lstrip()
                max_splits = max(len(format_cols) - 1, 9) if format_cols else 9
                parts = payload.split(",", max_splits)
                col_map = {name: i for i, name in enumerate(format_cols)} if format_cols else {"start": 1, "end": 2}
                s_idx = col_map.get("start", 1)
                s_parsed = _parse_ass_ts(parts[s_idx]) if s_idx < len(parts) else None
                c_start = s_parsed[0] if s_parsed else 0
                raw_events.append((c_start, c_start, order_counter, True, "", "", "", [], "", "", clean_raw))
                continue

            if not low.startswith("dialogue:"):
                continue

            order_counter += 1
            payload = stripped[9:].lstrip()
            max_splits = max(len(format_cols) - 1, 9) if format_cols else 9
            parts = payload.split(",", max_splits)
            col_map = (
                {name: i for i, name in enumerate(format_cols)}
                if format_cols
                else {"start": 1, "end": 2, "style": 3, "name": 4, "effect": 8, "text": 9}
            )
            s_idx = col_map.get("start", 1)
            e_idx = col_map.get("end", 2)
            st_idx = col_map.get("style", 3)
            name_idx = col_map.get("name", 4)
            eff_idx = col_map.get("effect", 8)
            t_idx = col_map.get("text", max_splits)
            if max(s_idx, e_idx, t_idx) >= len(parts):
                continue

            s_parsed = _parse_ass_ts(parts[s_idx])
            e_parsed = _parse_ass_ts(parts[e_idx])
            if not s_parsed or not e_parsed:
                continue

            style_val = parts[st_idx].strip() if st_idx < len(parts) else ""
            actor_val = _clean_ass_actor_name(parts[name_idx]) if name_idx < len(parts) else ""
            effect_val = parts[eff_idx].strip() if eff_idx < len(parts) else ""
            raw_events.append((
                s_parsed[0],
                e_parsed[0],
                order_counter,
                False,
                style_val,
                actor_val,
                effect_val,
                parts[:t_idx],
                f"{s_parsed[1]} --> {e_parsed[1]}",
                parts[t_idx],
                f"Dialogue: {','.join(parts[:t_idx])},{parts[t_idx]}",
            ))

        raw_events.sort(key=lambda item: (item[0], item[2]))

        parsed_candidates: List[Optional[Tuple[str, List[str], Dict[str, str], str, str, str]]] = []
        style_char_lens: Dict[str, List[int]] = {}
        style_has_cjk: Dict[str, int] = {}
        passthrough_count = 0

        for start_ms, end_ms, ord_i, is_comment, style_val, actor_val, effect_val, prefix_cols, srt_tl, raw_txt, full_raw_line in raw_events:
            if is_comment:
                parsed_candidates.append(None)
                continue

            # Layer 1: Effect column (`fx`, `Effector [fx]`, `karaoke`, `template`, `code`)
            if effect_val and ASS_EFFECT_SKIP_RE.search(effect_val):
                passthrough_count += 1
                parsed_candidates.append(None)
                continue

            segments = iter_ass_segments(raw_txt)

            # Layer 2: Stateful `\p1..\p0` vector drawings & raw vector bodies
            if is_ass_event_drawing_only(segments):
                passthrough_count += 1
                parsed_candidates.append(None)
                continue

            # Layer 3: Completely transparent/invisible text (`\alpha&HFF&` without `\t(...)`)
            if is_ass_transparent_only(segments):
                passthrough_count += 1
                parsed_candidates.append(None)
                continue

            # Layer 4: Inline karaoke tags (`\k`, `\kf`, `\ko`, `\K`, `\kt`) or OP/ED/Karaoke style
            if is_ass_karaoke_tagged(segments) or (style_val and ASS_KARAOKE_STYLE_RE.search(style_val)):
                passthrough_count += 1
                parsed_candidates.append(None)
                continue

            # Layer 4.5: Symbol / dingbat / grunge brush fonts (e.g. `splatter`, `Wingdings`, `Webdings`)
            style_norm_low = style_val.lstrip("*").lower()
            style_font_name = style_font_map.get(style_norm_low, "")
            if is_ass_symbol_font_event(segments, style_font=style_font_name, style_font_map=style_font_map):
                passthrough_count += 1
                parsed_candidates.append(None)
                continue

            leading_tags, text_lines, mid_tags, pos_tag = extract_ass_translatable_body(
                raw_txt,
                target_is_arabic=target_is_arabic,
            )
            if not text_lines or is_ass_vector_drawing(text_lines):
                passthrough_count += 1
                parsed_candidates.append(None)
                continue

            style_low = style_val.lstrip("*").lower()
            is_dialog_style = (style_low == "") or bool(ASS_DIALOGUE_STYLE_RE.search(style_low))
            has_explicit_sign_pos = bool(ASS_POS_OR_MOVE_RE.search(leading_tags)) or bool(
                re.search(r"\\fr[xyz]", leading_tags, re.IGNORECASE)
            )
            apply_sdh_here = strip_sdh and is_dialog_style and not has_explicit_sign_pos
            speaker_hint = actor_val if (is_dialog_style and not has_explicit_sign_pos) else ""

            temp_cue = DialogueCue(seq=1, time_line=srt_tl, text_lines=text_lines, pos_tag=pos_tag, speaker=speaker_hint)
            if apply_sdh_here:
                cleaned = clean_cue_pure_dialogue(temp_cue)
                if cleaned is None:
                    parsed_candidates.append(("", [], {}, "", "__drop__", ""))
                    continue
                final_lines = cleaned.text_lines
                final_pos = cleaned.pos_tag
            else:
                final_lines = text_lines
                final_pos = pos_tag

            visible_plain = ASS_MASK_ANY_RE.sub("", HTML_TAG_RE.sub("", " ".join(final_lines)))
            # Letter-less positioned/sign elements (e.g. `{\fscx3750}-` divider bars or pure numeric signs)
            # need no LLM translation; preserve them verbatim as passthrough.
            if (has_explicit_sign_pos or not is_dialog_style) and not any(ch.isalpha() for ch in visible_plain):
                passthrough_count += 1
                parsed_candidates.append(None)
                continue
            visible_alnum = re.sub(r"[\W_]+", "", visible_plain)
            style_char_lens.setdefault(style_low, []).append(len(visible_alnum))
            if CJK_CHAR_RE.search(visible_plain):
                style_has_cjk[style_low] = style_has_cjk.get(style_low, 0) + 1

            parsed_candidates.append((leading_tags, final_lines, mid_tags, final_pos, style_low, speaker_hint))

        # Layer 5: Statistical per-letter / syllable karaoke detector for arbitrarily named styles
        fragmented_styles: Set[str] = set()
        for st_low, lengths in style_char_lens.items():
            if len(lengths) < 15:
                continue
            if st_low == "" or ASS_DIALOGUE_STYLE_RE.search(st_low):
                continue
            cjk_ratio = style_has_cjk.get(st_low, 0) / float(len(lengths))
            if cjk_ratio >= 0.3:
                continue
            single_char_ratio = sum(1 for ln_len in lengths if ln_len <= 1) / float(len(lengths))
            short_ratio = sum(1 for ln_len in lengths if ln_len <= 2) / float(len(lengths))
            avg_len = sum(lengths) / float(len(lengths))
            if single_char_ratio >= 0.65 or (short_ratio >= 0.85 and avg_len <= 1.5):
                fragmented_styles.add(st_low)

        slots: List[AssEventSlot] = []
        cues: List[DialogueCue] = []
        translated_styles: Set[str] = set()
        next_seq = 0
        deduped_frames = 0
        recent_sign_cues: Dict[Tuple[str, str, Tuple[str, ...]], Tuple[int, int]] = {}

        for raw_ev, cand in zip(raw_events, parsed_candidates):
            start_ms, end_ms, ord_i, is_comment, style_val, actor_val, effect_val, prefix_cols, srt_tl, raw_txt, full_raw_line = raw_ev
            if cand is None:
                slots.append(
                    AssEventSlot(
                        start_ms=start_ms,
                        order_idx=ord_i,
                        is_dialogue=False,
                        prefix_cols=prefix_cols,
                        leading_tags="",
                        raw_line=full_raw_line,
                        cue_seq=None,
                    )
                )
                continue

            leading_tags, final_lines, mid_tags, final_pos, style_low, speaker_hint = cand
            if style_low == "__drop__":
                continue

            if style_low in fragmented_styles:
                passthrough_count += 1
                slots.append(
                    AssEventSlot(
                        start_ms=start_ms,
                        order_idx=ord_i,
                        is_dialogue=False,
                        prefix_cols=prefix_cols,
                        leading_tags="",
                        raw_line=full_raw_line,
                        cue_seq=None,
                    )
                )
                continue

            is_dialog_style = (style_low == "") or bool(ASS_DIALOGUE_STYLE_RE.search(style_low))
            translated_styles.add(style_low.lstrip("*") if style_low else "default")
            has_explicit_sign_pos = bool(ASS_POS_OR_MOVE_RE.search(leading_tags)) or bool(
                re.search(r"\\fr[xyz]", leading_tags, re.IGNORECASE)
            )
            is_sign_candidate = has_explicit_sign_pos or (not is_dialog_style)

            reused_seq: Optional[int] = None
            if is_sign_candidate:
                dedup_key = (style_low, "\n".join(final_lines), tuple(sorted(mid_tags.keys())))
                prev = recent_sign_cues.get(dedup_key)
                if prev is not None and (start_ms - prev[1]) <= 15_000:
                    reused_seq = prev[0]
                    recent_sign_cues[dedup_key] = (reused_seq, max(prev[1], end_ms))
                    deduped_frames += 1

            if reused_seq is not None:
                slots.append(
                    AssEventSlot(
                        start_ms=start_ms,
                        order_idx=ord_i,
                        is_dialogue=True,
                        prefix_cols=prefix_cols,
                        leading_tags=leading_tags,
                        raw_line=full_raw_line,
                        cue_seq=reused_seq,
                        mid_tags=mid_tags,
                        is_sign=is_sign_candidate,
                    )
                )
                continue

            next_seq += 1
            cue = DialogueCue(
                seq=next_seq,
                time_line=srt_tl,
                text_lines=final_lines,
                pos_tag=final_pos,
                speaker=speaker_hint,
            )
            cues.append(cue)
            if is_sign_candidate:
                dedup_key = (style_low, "\n".join(final_lines), tuple(sorted(mid_tags.keys())))
                recent_sign_cues[dedup_key] = (next_seq, end_ms)

            slots.append(
                AssEventSlot(
                    start_ms=start_ms,
                    order_idx=ord_i,
                    is_dialogue=True,
                    prefix_cols=prefix_cols,
                    leading_tags=leading_tags,
                    raw_line=full_raw_line,
                    cue_seq=next_seq,
                    mid_tags=mid_tags,
                    is_sign=is_sign_candidate,
                )
            )

        for hdr_idx, raw_style_line, s_cols in style_entries:
            header_lines[hdr_idx] = _upgrade_ass_style_line(
                raw_style_line,
                s_cols,
                target_is_arabic,
                resolved_font,
                translated_styles=translated_styles,
            )

        logging.info(
            "ASS parser: %d translatable cue(s) from %d event(s) (passthrough=%d, deduped_sign_frames=%d, fragmented_styles=%s).",
            len(cues),
            len(raw_events),
            passthrough_count,
            deduped_frames,
            sorted(fragmented_styles) if fragmented_styles else "none",
        )

        if not any(ln.strip().lower() == "[script info]" for ln in header_lines):
            header_lines = _default_ass_header_lines(resolved_font, target_is_arabic=target_is_arabic)

        return cls(
            header_lines=header_lines,
            events_format_line=events_format_line,
            slots=slots,
            cues=cues,
        )

    @classmethod
    def from_cues(
        cls,
        cues: List[DialogueCue],
        arabic_font: str = "",
        target_is_arabic: bool = True,
    ) -> "AssDocument":
        resolved_font = resolve_ass_arabic_font(arabic_font) if target_is_arabic else (
            "" if arabic_font.strip().lower() in ({"auto"} | ASS_FONT_DISABLE_VALUES) else arabic_font.strip()
        )
        header_lines = _default_ass_header_lines(resolved_font, target_is_arabic=target_is_arabic)
        events_fmt = "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
        slots: List[AssEventSlot] = []
        for idx, cue in enumerate(cues, start=1):
            s_ms, e_ms = cue.time_bounds_ms
            prefix = ["0", ms_to_ass_timestamp(s_ms), ms_to_ass_timestamp(e_ms), "Default", "", "0", "0", "0", ""]
            slots.append(
                AssEventSlot(
                    start_ms=s_ms,
                    order_idx=idx,
                    is_dialogue=True,
                    prefix_cols=prefix,
                    leading_tags=cue.pos_tag or "",
                    raw_line="",
                    cue_seq=cue.seq,
                )
            )
        return cls(header_lines=header_lines, events_format_line=events_fmt, slots=slots, cues=cues)

    @staticmethod
    def _render_slot_dialogue_line(
        slot: AssEventSlot,
        tr_cue: DialogueCue,
        apply_rtl: bool,
        strip_sdh: bool,
        polish_arabic: bool,
    ) -> str:
        raw_expanded: List[str] = []
        for ln in tr_cue.text_lines:
            for sub in re.split(r"\\N|\\n|\r?\n", ln):
                s = sub.strip()
                if s:
                    raw_expanded.append(s)

        lines = strip_inline_sdh_artifacts(raw_expanded) if (strip_sdh and not slot.is_sign) else list(raw_expanded)
        lines = balance_unclosed_italic_tags(lines)
        has_explicit_pos = bool(ASS_POS_OR_MOVE_RE.search(slot.leading_tags))
        if polish_arabic:
            lines = polish_arabic_lines(lines, allow_wrap=not has_explicit_pos)

        # Preserve balanced cue-level `<b>...</b>`, `<u>...</u>`, `<s>...</s>` even across wrapped 2-line cues (M5)
        joined_cue = "\n".join(lines)
        for tag, ass_code in (("b", "b"), ("u", "u"), ("s", "s")):
            opens = len(re.findall(rf"<{tag}>", joined_cue, flags=re.IGNORECASE))
            closes = len(re.findall(rf"</{tag}>", joined_cue, flags=re.IGNORECASE))
            if opens > 0 and opens == closes:
                joined_cue = re.sub(
                    rf"<{tag}>(.*?)</{tag}>",
                    lambda m, c=ass_code: f"\x00{c}1\x01{m.group(1)}\x00{c}0\x01",
                    joined_cue,
                    flags=re.IGNORECASE | re.DOTALL,
                )
        lines = joined_cue.split("\n")

        rendered_lines: List[str] = []
        for raw_ln in lines:
            cleaned = ASS_ALL_BRACE_RE.sub("", raw_ln).strip().strip(BIDI_CONTROL_CHARS)
            if not cleaned:
                continue
            cleaned = re.sub(r"<i>", r"{\\i1}", cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r"</i>", r"{\\i0}", cleaned, flags=re.IGNORECASE)
            cleaned = HTML_TAG_RE.sub("", cleaned)
            cleaned = (
                cleaned.replace("\x00b1\x01", r"{\b1}")
                .replace("\x00b0\x01", r"{\b0}")
                .replace("\x00u1\x01", r"{\u1}")
                .replace("\x00u0\x01", r"{\u0}")
                .replace("\x00s1\x01", r"{\s1}")
                .replace("\x00s0\x01", r"{\s0}")
            )

            if slot.mid_tags:
                for placeholder, orig_tag in slot.mid_tags.items():
                    if placeholder in cleaned:
                        cleaned = cleaned.replace(placeholder, orig_tag, 1)
            cleaned = ASS_MASK_ANY_RE.sub("", cleaned).strip().strip(BIDI_CONTROL_CHARS)
            if not cleaned:
                continue

            if apply_rtl:
                cleaned = wrap_rtl_subtitle_line(cleaned)
            rendered_lines.append(cleaned)

        if not rendered_lines:
            return ""
        joined_text = slot.leading_tags + r"\N".join(rendered_lines)
        return f"Dialogue: {','.join(slot.prefix_cols)},{joined_text}"

    def render(
        self,
        completed_map: Dict[int, DialogueCue],
        apply_rtl: bool = True,
        strip_sdh: bool = True,
        polish_arabic: bool = False,
    ) -> str:
        out: List[str] = list(self.header_lines)
        if out and out[-1].strip() != "":
            out.append("")
        out.append("[Events]")
        out.append(self.events_format_line)

        cache = self._render_cache
        for slot_idx, slot in enumerate(self.slots):
            if not slot.is_dialogue:
                out.append(slot.raw_line)
                continue
            cue_seq = slot.cue_seq
            if cue_seq is None:
                continue
            tr_cue = completed_map.get(cue_seq)
            if tr_cue is None:
                continue

            cache_key = (slot_idx, tuple(tr_cue.text_lines), apply_rtl, strip_sdh, polish_arabic)
            cached_line = cache.get(cache_key)
            if cached_line is None:
                cached_line = self._render_slot_dialogue_line(
                    slot, tr_cue, apply_rtl=apply_rtl, strip_sdh=strip_sdh, polish_arabic=polish_arabic
                )
                cache[cache_key] = cached_line
            if cached_line:
                out.append(cached_line)

        return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# Subtitle Extraction, Smart Encoding Detection & HTTP Caching
# ---------------------------------------------------------------------------

def resolve_ffmpeg_bin(configured_bin: str) -> Optional[str]:
    exe_names = ("ffmpeg.exe", "ffmpeg") if os.name == "nt" else ("ffmpeg",)

    if configured_bin:
        expanded = os.path.expanduser(os.path.expandvars(configured_bin))
        if os.path.isfile(expanded):
            return expanded
        found = shutil.which(expanded)
        if found:
            return found

    found_default = shutil.which("ffmpeg")
    if found_default:
        return found_default

    script_dir = Path(__file__).resolve().parent
    candidate_dirs: List[Path] = []
    for parent in list(script_dir.parents)[:4]:
        candidate_dirs.append(parent)
        candidate_dirs.append(parent / "bin")

    home = Path.home()
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        prog_data = os.environ.get("ProgramData", r"C:\ProgramData")
        if local_app:
            candidate_dirs.append(Path(local_app) / "Microsoft" / "WinGet" / "Links")
        candidate_dirs.append(home / "scoop" / "shims")
        candidate_dirs.append(Path(prog_data) / "chocolatey" / "bin")
    else:
        candidate_dirs.extend([
            Path("/opt/homebrew/bin"),
            Path("/usr/local/bin"),
            Path("/opt/local/bin"),
            home / ".local" / "bin",
        ])

    for d in candidate_dirs:
        for exe in exe_names:
            cand = d / exe
            if cand.is_file():
                return str(cand)

    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            matches = glob.glob(
                os.path.join(local_app, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "**", "ffmpeg.exe"),
                recursive=True,
            )
            if matches:
                return matches[0]

    return None


def decode_subtitle_bytes(raw: bytes) -> str:
    """
    Zero-dependency subtitle encoding detector:
      1. Explicit UTF-8 / UTF-16 BOM check first (prevents even-length 8-bit text becoming CJK!).
      2. Heuristic NUL-byte striping check for BOM-less UTF-16 LE/BE.
      3. Strict UTF-8 check.
      4. Linguistic byte-adjacency scoring to disambiguate legacy Arabic `cp1256`
         (consecutive high-byte words) vs Western `cp1252` / `latin-1` (`Café`, `España`, `São Paulo`).
    """
    if not raw:
        return ""

    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass

    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass

    if len(raw) >= 4 and (len(raw) % 2 == 0):
        half = len(raw) // 2
        even_nuls = sum(1 for b in raw[0::2] if b == 0)
        odd_nuls = sum(1 for b in raw[1::2] if b == 0)
        even_u16_hi = sum(1 for b in raw[0::2] if b in (0x00, 0x06))
        odd_u16_hi = sum(1 for b in raw[1::2] if b in (0x00, 0x06))

        def _valid_u16_text(candidate: str) -> bool:
            return bool(candidate) and not any((ord(ch) < 32 and ch not in "\r\n\t") for ch in candidate)

        if (odd_nuls > half * 0.16 and even_nuls < half * 0.05) or (
            odd_u16_hi > half * 0.65 and even_u16_hi < half * 0.15
        ):
            try:
                cand = raw.decode("utf-16-le")
                if _valid_u16_text(cand):
                    return cand
            except UnicodeDecodeError:
                pass
        elif (even_nuls > half * 0.16 and odd_nuls < half * 0.05) or (
            even_u16_hi > half * 0.65 and odd_u16_hi < half * 0.15
        ):
            try:
                cand = raw.decode("utf-16-be")
                if _valid_u16_text(cand):
                    return cand
            except UnicodeDecodeError:
                pass

    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass

    def _is_ascii_alpha(byte_val: int) -> bool:
        return (65 <= byte_val <= 90) or (97 <= byte_val <= 122)

    high_pairs = 0
    latin_adjacent_high = 0
    n = len(raw)
    for i, b in enumerate(raw):
        if b >= 0x80:
            if i + 1 < n and raw[i + 1] >= 0xC0 and b >= 0xC0:
                high_pairs += 1
            prev_latin = i > 0 and _is_ascii_alpha(raw[i - 1])
            next_latin = (i + 1 < n) and _is_ascii_alpha(raw[i + 1])
            if prev_latin or next_latin:
                latin_adjacent_high += 1

    prefer_arabic_cp1256 = high_pairs > latin_adjacent_high
    order = ("cp1256", "cp1252", "latin-1") if prefer_arabic_cp1256 else ("cp1252", "cp1256", "latin-1")
    for enc in order:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def read_srt_vtt_stream(stream: IO[str]) -> Iterator[DialogueCue]:
    cue_num: Optional[int] = None
    cue_time: Optional[str] = None
    cue_lines: List[str] = []
    next_auto_num = 0
    skipping_vtt_meta = False

    for raw_line in stream:
        line = raw_line.strip().lstrip("\ufeff")

        if skipping_vtt_meta:
            if not line:
                skipping_vtt_meta = False
            continue

        if cue_num is None:
            if not line or line.upper().startswith("WEBVTT"):
                continue
            if line.upper().startswith(("NOTE", "STYLE", "REGION")) and "-->" not in line:
                skipping_vtt_meta = True
                continue
            norm_tl = normalize_srt_time_line(line)
            if norm_tl:
                next_auto_num += 1
                cue_num = next_auto_num
                cue_time = norm_tl
                continue
            if line.isdigit():
                cue_num = int(line)
                next_auto_num = cue_num
            continue

        if cue_time is None:
            norm_tl = normalize_srt_time_line(line)
            if norm_tl:
                cue_time = norm_tl
            elif line.isdigit():
                cue_num = int(line)
                next_auto_num = cue_num
            else:
                cue_num = None
            continue

        if not line:
            if cue_lines:
                pos_m = POS_TAG_RE.search(" ".join(cue_lines))
                yield DialogueCue(cue_num, cue_time, cue_lines, pos_m.group(0) if pos_m else "")
            cue_num = None
            cue_time = None
            cue_lines = []
        else:
            cue_lines.append(line)

    if cue_num is not None and cue_time is not None and cue_lines:
        pos_m = POS_TAG_RE.search(" ".join(cue_lines))
        yield DialogueCue(cue_num, cue_time, cue_lines, pos_m.group(0) if pos_m else "")


def parse_ass_ssa_fallback(text: str) -> Iterator[DialogueCue]:
    """Pure-Python ASS/SSA event parser for SRT mode, reusing the 5-layer Blu-ray ASS filter."""
    doc = AssDocument.from_ass_text(text, strip_sdh=False, target_is_arabic=False, arabic_font="")
    for cue in doc.cues:
        clean_lines = [ASS_MASK_ANY_RE.sub("", ln).strip() for ln in cue.text_lines]
        clean_lines = [ln for ln in clean_lines if ln]
        if clean_lines:
            if cue.pos_tag and not clean_lines[0].startswith(cue.pos_tag):
                clean_lines[0] = cue.pos_tag + clean_lines[0]
            yield DialogueCue(cue.seq, cue.time_line, clean_lines, cue.pos_tag)


def run_ffmpeg_text(
    cmd_args: List[str],
    reporter: Optional[IPCReporter] = None,
    timeout_secs: float = 180.0,
) -> str:
    logging.info("Running ffmpeg: %s", " ".join(cmd_args))
    if reporter is not None:
        reporter.check_cancelled()
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = Popen(
            cmd_args,
            stdout=PIPE,
            stderr=PIPE,
            creationflags=creationflags,
        )
    except FileNotFoundError as e:
        raise RuntimeError(
            "لم يتم العثور على أداة ffmpeg (ثبّت ffmpeg في النظام أو حدّد مسارها عبر ffmpeg_bin في llm_subtrans.conf)"
        ) from e

    _register_child_proc(proc)
    stdout_buf: List[bytes] = []
    stderr_buf: List[bytes] = []

    def _read_pipe(stream: Optional[IO[bytes]], sink: List[bytes], max_bytes: int) -> None:
        if stream is None:
            return
        total = 0
        try:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                if total < max_bytes:
                    sink.append(chunk)
                    total += len(chunk)
        except Exception:
            pass

    t_out = threading.Thread(target=_read_pipe, args=(proc.stdout, stdout_buf, 64 * 1024 * 1024), daemon=True)
    t_err = threading.Thread(target=_read_pipe, args=(proc.stderr, stderr_buf, 256 * 1024), daemon=True)
    t_out.start()
    t_err.start()

    started = time.monotonic()
    try:
        while proc.poll() is None:
            if reporter is not None:
                reporter.check_cancelled()
            if (time.monotonic() - started) > timeout_secs:
                raise RuntimeError(f"انتهت مهلة استخراج الترجمة عبر ffmpeg ({int(timeout_secs)}ث).")
            time.sleep(0.1)
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            ret = proc.wait(timeout=3.0)
        except Exception:
            ret = -1
        _unregister_child_proc(proc)
        t_out.join(timeout=1.5)
        t_err.join(timeout=1.5)
        for s in (proc.stdout, proc.stderr):
            try:
                if s:
                    s.close()
            except Exception:
                pass

    if ret != 0:
        stderr_out = b"".join(stderr_buf).decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"فشل استخراج الترجمة عبر ffmpeg (رمز {ret}): {stderr_out[:180]}")
    return decode_subtitle_bytes(b"".join(stdout_buf))


def stream_ffmpeg_srt(
    cmd_args: List[str],
    reporter: Optional[IPCReporter] = None,
    timeout_secs: float = 180.0,
) -> Iterator[DialogueCue]:
    """Extracts SRT output from ffmpeg with non-blocking pipe drain, timeout, and 0.1s cancellation polling."""
    text = run_ffmpeg_text(cmd_args, reporter=reporter, timeout_secs=timeout_secs)
    yield from read_srt_vtt_stream(StringIO(text))


def extract_embedded_subtitle(
    ffmpeg_bin: Optional[str],
    video_url: str,
    sub_track_id: int,
    ff_index: int = -1,
    reporter: Optional[IPCReporter] = None,
) -> Iterator[DialogueCue]:
    if not ffmpeg_bin:
        raise RuntimeError(
            "يلزم تثبيت ffmpeg لاستخراج الترجمة المدمجة من الفيديو (أو حدّد مسار ffmpeg_bin في llm_subtrans.conf)"
        )
    map_spec = f"0:{ff_index}" if ff_index >= 0 else f"0:s:{sub_track_id}"
    cmd_args = [
        ffmpeg_bin,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        video_url,
        "-map",
        map_spec,
        "-c:s",
        "srt",
        "-f",
        "srt",
        "-",
    ]
    yield from stream_ffmpeg_srt(cmd_args, reporter=reporter)


def extract_embedded_ass_text(
    ffmpeg_bin: Optional[str],
    video_url: str,
    sub_track_id: int,
    ff_index: int = -1,
    reporter: Optional[IPCReporter] = None,
) -> str:
    if not ffmpeg_bin:
        raise RuntimeError(
            "يلزم تثبيت ffmpeg لاستخراج ترجمة الأنمي المدمجة (.ass) من الفيديو"
        )
    map_spec = f"0:{ff_index}" if ff_index >= 0 else f"0:s:{sub_track_id}"
    cmd_args = [
        ffmpeg_bin,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        video_url,
        "-map",
        map_spec,
        "-c:s",
        "ass",
        "-f",
        "ass",
        "-",
    ]
    return run_ffmpeg_text(cmd_args, reporter=reporter)


def is_http_url(path: str) -> bool:
    return bool(re.match(r"^https?://", (path or "").strip(), flags=re.IGNORECASE))


class _StrictHTTPRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Rejects redirects to non-HTTP(S) schemes before urllib follows them."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if not is_http_url(newurl):
            raise urllib.error.URLError(f"Blocked redirect to unsupported scheme: {newurl.split(':', 1)[0]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_http_subtitle(url: str, cache_dir: Optional[Path] = None) -> Tuple[bytes, str]:
    """Downloads a remote HTTP/HTTPS subtitle file safely using only stdlib urllib (with optional disk cache)."""
    clean_url = url.strip()
    cache_data_path: Optional[Path] = None
    cache_meta_path: Optional[Path] = None
    if cache_dir is not None:
        url_hash = hashlib.sha256(clean_url.encode("utf-8")).hexdigest()[:16]
        cache_data_path = cache_dir / f".http_sub_{url_hash}.cache"
        cache_meta_path = cache_dir / f".http_sub_{url_hash}.meta.json"
        if cache_data_path.is_file() and cache_meta_path.is_file():
            try:
                age = time.time() - cache_data_path.stat().st_mtime
                if age < 6 * 3600:
                    meta = json.loads(cache_meta_path.read_text(encoding="utf-8"))
                    raw_cached = cache_data_path.read_bytes()
                    if raw_cached:
                        logging.info("Loaded cached HTTP subtitle (%d bytes).", len(raw_cached))
                        return raw_cached, str(meta.get("final_url") or clean_url)
            except Exception:
                pass

    ssl_ctx = build_ssl_context() if clean_url.lower().startswith("https://") else None
    handlers: List[Any] = [_StrictHTTPRedirectHandler()]
    if ssl_ctx is not None:
        handlers.append(urllib.request.HTTPSHandler(context=ssl_ctx))
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(
        clean_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/plain,text/vtt,application/x-subrip,text/x-ssa,*/*;q=0.5",
        },
    )
    try:
        resp = opener.open(req, timeout=HTTP_SUB_TIMEOUT_SECS)
    except urllib.error.HTTPError as err:
        err.close()
        reason_low = str(getattr(err, "reason", "") or "").lower()
        if err.code in (301, 302, 303, 307, 308) and ("not allowed" in reason_low or "redirect" in reason_low):
            raise RuntimeError("أُعيد توجيه رابط الترجمة إلى بروتوكول غير مدعوم.") from err
        raise RuntimeError(f"فشل تحميل الترجمة من الرابط (HTTP {err.code})") from err
    except ssl.SSLError as err:
        raise RuntimeError(f"خطأ شهادة SSL أثناء تحميل الترجمة: {err}") from err
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as err:
        raise RuntimeError(f"تعذّر تحميل ملف الترجمة من الرابط: {err}") from err

    with resp:
        final_url = resp.geturl() or clean_url
        if not is_http_url(final_url):
            raise RuntimeError("أُعيد توجيه رابط الترجمة إلى بروتوكول غير مدعوم.")

        content_type = (resp.headers.get("Content-Type") or "").lower()
        content_len_hdr = resp.headers.get("Content-Length")
        if content_len_hdr:
            try:
                if int(content_len_hdr) > MAX_HTTP_SUB_BYTES:
                    raise RuntimeError("حجم ملف الترجمة عبر الرابط يتجاوز الحد المسموح (5 MB).")
            except ValueError:
                pass

        chunks: List[bytes] = []
        total = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_HTTP_SUB_BYTES:
                raise RuntimeError("حجم ملف الترجمة عبر الرابط يتجاوز الحد المسموح (5 MB).")
            chunks.append(chunk)

    raw = b"".join(chunks)
    if not raw.strip():
        raise RuntimeError("ملف الترجمة المُحمّل من الرابط فارغ.")

    head_probe = raw[:512].decode("utf-8", errors="ignore").lstrip("\ufeff").lstrip().lower()
    if "text/html" in content_type or head_probe.startswith(("<!doctype html", "<html", "<head")):
        raise RuntimeError("الرابط أعاد صفحة HTML وليس ملف ترجمة نصي.")

    if cache_data_path is not None and cache_meta_path is not None:
        try:
            cache_data_path.parent.mkdir(parents=True, exist_ok=True)
            write_bytes_atomic(cache_data_path, raw)
            write_text_atomic(cache_meta_path, json.dumps({"final_url": final_url}, ensure_ascii=False))
        except OSError:
            pass

    return raw, final_url


def looks_like_ass_text(text: str, ext_hint: str = "") -> bool:
    """Checks actual subtitle content for ASS/SSA structure (never blindly trusts a misnamed extension)."""
    head_low = text[:4096].lstrip("\ufeff").lstrip().lower()
    if head_low.startswith("[script info]"):
        return True
    if "[events]" in head_low and "dialogue:" in head_low:
        return True
    return False


def read_external_subtitle(
    path: str,
    ffmpeg_bin: Optional[str],
    cache_dir: Optional[Path] = None,
    reporter: Optional[IPCReporter] = None,
) -> Iterator[DialogueCue]:
    if is_http_url(path):
        raw, final_url = fetch_http_subtitle(path, cache_dir=cache_dir)
        text = decode_subtitle_bytes(raw)
        url_ext = Path(urllib.parse.urlsplit(final_url).path).suffix.lower()
        if looks_like_ass_text(text, url_ext):
            yield from parse_ass_ssa_fallback(text)
            return
        head_low = text[:512].lstrip("\ufeff").lstrip().lower()
        is_ff_remote = (
            url_ext in FFMPEG_ONLY_SUB_EXTS
            or head_low.startswith(("<sami", "<tt", "<?xml"))
            or (head_low.startswith("{") and "-->" not in text)
        )
        if is_ff_remote:
            if not ffmpeg_bin:
                raise RuntimeError(
                    f"صيغة رابط الترجمة ({url_ext or 'remote'}) تتطلب تثبيت أداة ffmpeg لتحويلها."
                )
            tmp_path: Optional[Path] = None
            try:
                with tempfile.NamedTemporaryFile(
                    prefix="mpv_subtrans_http_",
                    suffix=url_ext or ".sub",
                    dir=str(cache_dir) if cache_dir is not None else None,
                    delete=False,
                ) as tf:
                    tf.write(raw)
                    tmp_path = Path(tf.name)
                cmd_args = [
                    ffmpeg_bin,
                    "-nostdin",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    str(tmp_path),
                    "-f",
                    "srt",
                    "-",
                ]
                converted = list(stream_ffmpeg_srt(cmd_args, reporter=reporter))
                if converted:
                    yield from converted
                    return
                raise RuntimeError(f"لم يتم العثور على أسطر قابلة للقراءة في رابط الترجمة ({url_ext or 'remote'}).")
            except RuntimeError:
                raise
            except Exception as err:
                raise RuntimeError(f"تعذّر تحويل رابط الترجمة ({url_ext or 'remote'}) عبر ffmpeg: {err}") from err
            finally:
                if tmp_path is not None:
                    try:
                        tmp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
        if re.search(r"\d{1,2}:\d{2}[.,]\d+\s*-->\s*\d{1,2}:\d{2}", text):
            yield from read_srt_vtt_stream(StringIO(text))
            return
        raise RuntimeError("محتوى الرابط لا يبدو بصيغة ترجمة مدعومة (SRT/VTT/ASS).")

    ext = Path(path).suffix.lower()
    if ext in (".srt", ".vtt", ".ass", ".ssa"):
        text = decode_subtitle_bytes(Path(path).read_bytes())
        if looks_like_ass_text(text, ext):
            yield from parse_ass_ssa_fallback(text)
            return
        yield from read_srt_vtt_stream(StringIO(text))
        return

    if ext in FFMPEG_ONLY_SUB_EXTS and not ffmpeg_bin:
        raise RuntimeError(
            f"صيغة ملف الترجمة الخارجي ({ext}) تتطلب تثبيت أداة ffmpeg لتحويلها."
        )

    if ffmpeg_bin and ext in FFMPEG_ONLY_SUB_EXTS:
        cmd_args = [
            ffmpeg_bin,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            path,
            "-f",
            "srt",
            "-",
        ]
        try:
            # Materialize completely before yielding so mid-stream ffmpeg errors never duplicate cues!
            converted = list(stream_ffmpeg_srt(cmd_args, reporter=reporter))
            if converted:
                yield from converted
                return
        except Exception as err:
            if ext in FFMPEG_ONLY_SUB_EXTS:
                raise RuntimeError(f"تعذّر تحويل ملف الترجمة ({ext}) عبر ffmpeg: {err}") from err
            logging.warning("ffmpeg external subtitle conversion failed (%s); falling back to built-in parser.", err)

    if ext in FFMPEG_ONLY_SUB_EXTS:
        raise RuntimeError(f"لم يتم العثور على أسطر قابلة للقراءة في ملف الترجمة ({ext}).")

    text = decode_subtitle_bytes(Path(path).read_bytes())
    if looks_like_ass_text(text, ext):
        yield from parse_ass_ssa_fallback(text)
        return

    yield from read_srt_vtt_stream(StringIO(text))


def load_existing_translated_cues(sub_path: Path) -> List[DialogueCue]:
    if not sub_path.is_file():
        return []
    try:
        raw_bytes = sub_path.read_bytes()
        raw = decode_subtitle_bytes(raw_bytes)
        if looks_like_ass_text(raw, sub_path.suffix.lower()):
            return list(parse_ass_ssa_fallback(raw))
        return list(read_srt_vtt_stream(StringIO(raw)))
    except Exception as err:
        logging.warning("Could not parse existing translated subtitle for resume (%s); starting fresh.", err)
        return []


# ---------------------------------------------------------------------------
# Streaming NDJSON Parser (with Optional Zero-Call Glossary Extraction)
# ---------------------------------------------------------------------------

class NDJSONStreamBuf:
    def __init__(self) -> None:
        self._buf: str = ""
        self._glossary_updates: Dict[str, str] = {}
        self._decoder = json.JSONDecoder()

    def put(self, text: str) -> None:
        if text:
            self._buf += text.replace("\r\n", "\n").replace("\r", "\n")

    def pop_glossary_updates(self) -> Dict[str, str]:
        if not self._glossary_updates:
            return {}
        out = dict(self._glossary_updates)
        self._glossary_updates.clear()
        return out

    def pop_objects(self, flush_final: bool = False) -> List[Tuple[int, List[str]]]:
        out: List[Tuple[int, List[str]]] = []
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            out.extend(self._ingest_line(line))

        if flush_final and self._buf.strip():
            out.extend(self._ingest_line(self._buf))
            self._buf = ""

        return out

    def _ingest_line(self, raw_line: str) -> List[Tuple[int, List[str]]]:
        items, gloss = self._parse_json_line_multi(raw_line, self._decoder)
        if gloss:
            self._glossary_updates.update(gloss)
        return items

    @staticmethod
    def _extract_cue_dict(obj: Any) -> Tuple[Optional[Tuple[int, List[str]]], Dict[str, str]]:
        if not isinstance(obj, dict) or "i" not in obj:
            return None, {}

        raw_i = obj["i"]
        if isinstance(raw_i, bool) or isinstance(raw_i, float):
            return None, {}
        if isinstance(raw_i, int):
            seq = raw_i
        elif isinstance(raw_i, str) and re.match(r"^\s*\d+\s*$", raw_i):
            seq = int(raw_i.strip())
        else:
            return None, {}

        gloss: Dict[str, str] = {}
        raw_g = obj.get("g")
        if isinstance(raw_g, dict):
            for gk, gv in raw_g.items():
                if isinstance(gk, str) and isinstance(gv, str):
                    ks = re.sub(r"\s+", " ", gk).strip()
                    vs = re.sub(r"\s+", " ", gv).strip()
                    if 2 <= len(ks) <= 45 and 1 <= len(vs) <= 60:
                        gloss[ks] = vs

        trans = None
        for key in ("t", "ar", "tr", "text"):
            if key in obj and obj[key] is not None:
                trans = obj[key]
                break
        if trans is None:
            return None, gloss

        if isinstance(trans, list):
            if not all(isinstance(x, str) for x in trans):
                return None, gloss
            text_str = "\n".join(trans)
        elif isinstance(trans, str):
            text_str = trans
        else:
            return None, gloss

        text_str = text_str.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text_str:
            return None, gloss

        lines = [ln.strip() for ln in re.split(r"\\N|\\n|\n", text_str) if ln.strip()]
        return ((seq, lines) if lines else None), gloss

    @classmethod
    def _parse_json_line_multi(
        cls,
        raw_line: str,
        decoder: Optional[json.JSONDecoder] = None,
    ) -> Tuple[List[Tuple[int, List[str]]], Dict[str, str]]:
        s = raw_line.strip().rstrip(",")
        if not s or CODE_FENCE_RE.match(s) or s in ("[", "]"):
            return [], {}
        if "{" not in s:
            return [], {}

        dec = decoder or json.JSONDecoder()
        items: List[Tuple[int, List[str]]] = []
        gloss: Dict[str, str] = {}

        # Support JSON array on one line, multiple `{...}{...}` objects on one line, or prose prefixes
        pos = 0
        n = len(s)
        while pos < n:
            next_brace = s.find("{", pos)
            next_bracket = s.find("[", pos)
            starts = [idx for idx in (next_brace, next_bracket) if idx != -1]
            if not starts:
                break
            start = min(starts)
            try:
                val, end_pos = dec.raw_decode(s, start)
            except json.JSONDecodeError:
                pos = start + 1
                continue

            if isinstance(val, list):
                for elem in val:
                    parsed, g = cls._extract_cue_dict(elem)
                    if g:
                        gloss.update(g)
                    if parsed is not None:
                        items.append(parsed)
            else:
                parsed, g = cls._extract_cue_dict(val)
                if g:
                    gloss.update(g)
                if parsed is not None:
                    items.append(parsed)
            pos = end_pos

        return items, gloss


# ---------------------------------------------------------------------------
# Zero-Call Series Glossary (Frequency + LRU Retention) & Sparse Checkpoints
# ---------------------------------------------------------------------------

def resolve_glossary_path(cfg: "CLIConfig", cache_dir: Path) -> Optional[Path]:
    scope = (cfg.glossary_scope or "folder").strip().lower()
    if scope == "off":
        return None

    lang_key = (cfg.resolved_dest_lang or "").strip().lower()
    scope_seed = ""
    if scope == "file":
        scope_seed = normalize_fs_path_for_compare(cfg.video_url or cfg.subtitle_url or cfg.output_path)
    else:
        # Folder scope for local series directories; remote streams (`http://`, `https://`, `edl://`)
        # always scope to the exact full URL (including query string) to avoid cross-video leakage.
        for candidate in (cfg.video_url, cfg.subtitle_url, cfg.output_path):
            if not candidate:
                continue
            if "://" in candidate:
                scope_seed = f"url:{candidate.strip()}"
                break
            scope_seed = f"dir:{normalize_fs_path_for_compare(str(Path(candidate).parent))}"
            break

    if not scope_seed:
        return None
    full_seed = f"{lang_key}|{scope_seed}"
    digest = hashlib.sha256(full_seed.encode("utf-8")).hexdigest()[:14]
    return cache_dir / f".glossary_{digest}.json"


def load_glossary_with_meta(
    glossary_path: Optional[Path],
) -> Tuple[Dict[str, str], Dict[str, Dict[str, int]]]:
    """Loads glossary entries plus per-term `{count, last_seen}` retention metadata (v2 & v3 compatible)."""
    if glossary_path is None or not glossary_path.is_file():
        return {}, {}
    try:
        data = json.loads(glossary_path.read_text(encoding="utf-8"))
        entries = data.get("entries") if isinstance(data, dict) else None
        if not isinstance(entries, dict):
            return {}, {}
        raw_meta = data.get("meta") if isinstance(data, dict) and isinstance(data.get("meta"), dict) else {}
        now_ts = int(time.time())
        clean: Dict[str, str] = {}
        meta: Dict[str, Dict[str, int]] = {}
        for idx, (k, v) in enumerate(entries.items()):
            if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                ks = k.strip()
                vs = v.strip()
                clean[ks] = vs
                m_obj = raw_meta.get(ks) if isinstance(raw_meta, dict) else None
                if isinstance(m_obj, dict):
                    cnt = max(1, int(m_obj.get("count") or 1))
                    ls = int(m_obj.get("last_seen") or (now_ts - len(entries) + idx))
                else:
                    cnt = 1
                    ls = now_ts - len(entries) + idx
                meta[ks] = {"count": cnt, "last_seen": ls}
        return clean, meta
    except Exception:
        return {}, {}


def load_glossary(glossary_path: Optional[Path]) -> Dict[str, str]:
    entries, _ = load_glossary_with_meta(glossary_path)
    return entries


def touch_glossary_mentions(
    glossary: Dict[str, str],
    meta: Dict[str, Dict[str, int]],
    cues: List[DialogueCue],
    now_ts: Optional[int] = None,
) -> bool:
    """Increments frequency and recency metadata for glossary terms appearing in the current batch."""
    if not glossary or not cues:
        return False
    haystack = "\n".join(
        f"{c.speaker} {' '.join(c.text_lines)}" for c in cues
    ).lower()
    ts = int(time.time()) if now_ts is None else int(now_ts)
    changed = False
    for k in glossary:
        k_low = k.lower()
        if not k_low or k_low not in haystack:
            continue
        if len(k_low) <= 3 and k_low.isascii():
            if not re.search(rf"(?<![a-z0-9]){re.escape(k_low)}(?![a-z0-9])", haystack):
                continue
        rec = meta.setdefault(k, {"count": 1, "last_seen": ts})
        rec["count"] = int(rec.get("count", 1)) + 1
        rec["last_seen"] = ts
        changed = True
    return changed


def merge_glossary_updates(
    glossary: Dict[str, str],
    meta: Dict[str, Dict[str, int]],
    updates: Dict[str, str],
    now_ts: Optional[int] = None,
) -> bool:
    """Merges LLM-emitted glossary entries while updating frequency/recency metadata."""
    if not updates:
        return False
    ts = int(time.time()) if now_ts is None else int(now_ts)
    changed = False
    for k, v in updates.items():
        ks = k.strip()
        vs = v.strip()
        if not ks or not vs:
            continue
        if glossary.get(ks) != vs:
            glossary[ks] = vs
            changed = True
        rec = meta.get(ks)
        if rec is None:
            meta[ks] = {"count": 1, "last_seen": ts}
            changed = True
        else:
            rec["count"] = int(rec.get("count", 1)) + 1
            rec["last_seen"] = ts
            changed = True
    return changed


def select_top_glossary_entries(
    glossary: Dict[str, str],
    meta: Optional[Dict[str, Dict[str, int]]] = None,
    limit: int = MAX_GLOSSARY_ENTRIES,
) -> Dict[str, str]:
    """
    Hybrid Frequency + LRU retention: preserves core high-frequency recurring characters
    (up to ~65% of slots) plus the most recently encountered terms for remaining slots,
    preventing main protagonists from being evicted by one-off side terms in long films/series.
    """
    if len(glossary) <= limit:
        return dict(glossary)
    if not meta:
        return dict(list(glossary.items())[-limit:])

    keys = list(glossary.keys())
    freq_slots = max(1, int(limit * 0.65))
    # Core recurring entries (count >= 2) ranked by frequency then recency
    recurring = sorted(
        (k for k in keys if int(meta.get(k, {}).get("count", 1)) >= 2),
        key=lambda k: (int(meta.get(k, {}).get("count", 1)), int(meta.get(k, {}).get("last_seen", 0))),
        reverse=True,
    )
    selected: List[str] = recurring[:freq_slots]
    selected_set = set(selected)
    # Fill remaining slots by most-recently-seen (LRU)
    by_recent = sorted(
        (k for k in keys if k not in selected_set),
        key=lambda k: (int(meta.get(k, {}).get("last_seen", 0)), int(meta.get(k, {}).get("count", 1))),
        reverse=True,
    )
    selected.extend(by_recent[: max(0, limit - len(selected))])
    keep_set = set(selected)
    return {k: glossary[k] for k in keys if k in keep_set}


def save_glossary(
    glossary_path: Optional[Path],
    glossary: Dict[str, str],
    meta: Optional[Dict[str, Dict[str, int]]] = None,
    scope_hint: str = "",
) -> None:
    if glossary_path is None or not glossary:
        return
    trimmed = select_top_glossary_entries(glossary, meta, limit=MAX_GLOSSARY_ENTRIES)
    now_ts = int(time.time())
    trimmed_meta = {
        k: {
            "count": max(1, int((meta or {}).get(k, {}).get("count", 1))),
            "last_seen": int((meta or {}).get(k, {}).get("last_seen", now_ts)),
        }
        for k in trimmed
    }
    payload: Dict[str, Any] = {
        "version": 3,
        "entries": trimmed,
        "meta": trimmed_meta,
    }
    if scope_hint:
        payload["scope"] = scope_hint
    try:
        write_text_atomic(
            glossary_path,
            json.dumps(payload, ensure_ascii=False, indent=2),
        )
    except OSError:
        pass


def build_glossary_section(
    glossary: Dict[str, str],
    meta: Optional[Dict[str, Dict[str, int]]] = None,
) -> str:
    if not glossary:
        return ""
    selected = select_top_glossary_entries(glossary, meta, limit=MAX_GLOSSARY_ENTRIES)
    pairs = [f"{k} => {v}" for k, v in selected.items()]
    rows = ["\nEstablished character & term glossary (keep consistent — NEVER output as cues):"]
    for i in range(0, len(pairs), 5):
        rows.append("  " + " | ".join(pairs[i : i + 5]))
    return "\n".join(rows)


def compute_cues_fingerprint(cues: List[DialogueCue], dest_lang: str = "") -> str:
    """Computes a full-content SHA-256 fingerprint across all cues (seq, timestamp, and text) + dest_lang."""
    if not cues:
        return "empty"
    h = hashlib.sha256()
    h.update(f"v3|{len(cues)}|{(dest_lang or '').strip().lower()}\n".encode("utf-8"))
    for c in cues:
        h.update(f"{c.seq}|{c.time_line}|{'/'.join(c.text_lines)}\n".encode("utf-8"))
    return h.hexdigest()[:20]


def load_sparse_checkpoint_ex(
    checkpoint_path: Path,
    all_cues: List[DialogueCue],
    dest_lang: str = "",
) -> Tuple[Dict[int, DialogueCue], Set[int], bool]:
    """Returns `(restored_cues, fallback_seqs, invalidated_by_mismatch)`."""
    if not checkpoint_path.is_file() or not all_cues:
        return {}, set(), False
    try:
        raw = checkpoint_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("version") != 3:
            return {}, set(), True
        if data.get("fingerprint") != compute_cues_fingerprint(all_cues, dest_lang):
            return {}, set(), True

        cue_by_seq = {c.seq: c for c in all_cues}
        restored: Dict[int, DialogueCue] = {}
        stored_cues = data.get("cues") or {}
        if isinstance(stored_cues, dict):
            for k, lines in stored_cues.items():
                seq = int(k)
                src = cue_by_seq.get(seq)
                if src is not None and isinstance(lines, list) and lines:
                    str_lines = [str(x) for x in lines if str(x).strip()]
                    if str_lines:
                        restored[seq] = DialogueCue(src.seq, src.time_line, str_lines, src.pos_tag)

        fb_raw = data.get("fallback_seqs") or []
        fb_set = {int(x) for x in fb_raw if int(x) in restored}
        return restored, fb_set, False
    except Exception:
        return {}, set(), True


def load_sparse_checkpoint(
    checkpoint_path: Path,
    all_cues: List[DialogueCue],
    dest_lang: str = "",
) -> Tuple[Dict[int, DialogueCue], Set[int]]:
    restored, fb_set, _ = load_sparse_checkpoint_ex(checkpoint_path, all_cues, dest_lang)
    return restored, fb_set


def save_sparse_checkpoint(
    checkpoint_path: Path,
    fingerprint: str,
    completed_map: Dict[int, DialogueCue],
    fallback_seqs: Set[int],
) -> None:
    if not completed_map:
        return
    payload = {
        "version": 3,
        "updated_at": int(time.time()),
        "fingerprint": fingerprint,
        "fallback_seqs": sorted(fallback_seqs),
        "cues": {str(seq): cue.text_lines for seq, cue in sorted(completed_map.items())},
    }
    write_text_atomic(checkpoint_path, json.dumps(payload, ensure_ascii=False))


# ---------------------------------------------------------------------------
# Batch Translation Pipeline, Fast-Rotating Circuit Breaker & Micro-Patching
# ---------------------------------------------------------------------------

def build_context_section(
    history: List[Tuple[DialogueCue, DialogueCue]],
    preceding_untranslated: Optional[List[DialogueCue]] = None,
    following_lookahead: Optional[List[DialogueCue]] = None,
) -> str:
    blocks: List[str] = []
    if history:
        rows = ["\nRecent translated cues (reference context ONLY — NEVER output these):"]
        for src, dst in history[-CONTEXT_WINDOW:]:
            src_txt = " / ".join(src.text_lines)
            dst_txt = " / ".join(dst.text_lines).replace(RLM, "").replace(RLE, "").replace(PDF, "")
            spk = f"({src.speaker}) " if src.speaker else ""
            rows.append(f"  [{src.seq}] {spk}{src_txt} => {dst_txt}")
        blocks.append("\n".join(rows))
    elif preceding_untranslated:
        rows = ["\nPreceding scene dialogue (reference context ONLY — NEVER translate or output these):"]
        for src in preceding_untranslated[-PRECEDING_UNTRANSLATED_CONTEXT:]:
            spk = f"({src.speaker}) " if src.speaker else ""
            rows.append(f"  [{src.seq}] {spk}{' / '.join(src.text_lines)}")
        blocks.append("\n".join(rows))

    if following_lookahead:
        rows = ["\nFollowing scene cues (preview ONLY for split sentences — NEVER translate or output these):"]
        for nxt in following_lookahead[:FOLLOWING_LOOKAHEAD_CONTEXT]:
            spk = f"({nxt.speaker}) " if nxt.speaker else ""
            rows.append(f"  [{nxt.seq}] {spk}{' / '.join(nxt.text_lines)}")
        blocks.append("\n".join(rows))
    return "".join(blocks)


def sleep_with_live_countdown(
    wait_seconds: float,
    reporter: Optional[IPCReporter],
    model_name: str,
) -> None:
    total_sec = max(1, int(round(wait_seconds)))
    for remaining in range(total_sec, 0, -1):
        if reporter is not None:
            reporter.write(
                phase="cooldown",
                status_ar=f"تهدئة حدّ الدقيقة — يُستأنف خلال {remaining}ث...",
                active_model=model_name,
                wait_remaining=remaining,
            )
        time.sleep(1.0)


def stream_ndjson_with_patience(
    client: OpenAICompatClient,
    model_chain: List[str],
    exhausted_models: Set[str],
    messages: List[Dict[str, str]],
    reporter: Optional[IPCReporter] = None,
    batch_label: str = "",
    max_attempts_per_model: int = 4,
    fast_first_batch: bool = False,
    cooldown_models: Optional[Dict[str, float]] = None,
    transient_cooldown_secs: float = 180.0,
    expected_ids: Optional[Set[int]] = None,
    glossary_sink: Optional[Dict[str, str]] = None,
    seek_check: Optional[Callable[[], Optional[int]]] = None,
) -> Iterator[Tuple[int, List[str], str]]:
    """
    Streams `(seq, translated_lines, model_used)` with a fast-rotating two-tier Circuit Breaker:
      - Permanent session exclusion (`exhausted_models`): `PerDay` quota exhaustion, `404`, or model-specific `400/422`.
      - Instant temporary cooldown rotation (`cooldown_models`): `429 RPM` (cooldown = retry_after, >= 35s)
        and transient `500/502/503/504/529` (cooldown = 180s) rotate immediately when a healthy fallback exists,
        returning to the primary model automatically once its cooldown expires.
      - Respects actual remaining wait time with a live OSD countdown when ALL models are in cooldown.
      - Rejects responses with zero matching `expected_ids` so hallucinating models rotate cleanly.
    """
    wait_schedule = [6.0, 12.0, 20.0]
    cooldowns = cooldown_models if cooldown_models is not None else {}
    now_mono = time.monotonic()
    candidates = [
        m
        for m in model_chain
        if m not in exhausted_models and cooldowns.get(m, 0.0) <= now_mono
    ]
    if not candidates:
        non_exhausted = [m for m in model_chain if m not in exhausted_models]
        if non_exhausted:
            earliest_model = min(non_exhausted, key=lambda m: cooldowns.get(m, 0.0))
            wait_needed = cooldowns.get(earliest_model, 0.0) - time.monotonic()
            if wait_needed > 0.08:
                sleep_with_live_countdown(min(wait_needed, 65.0), reporter, earliest_model)
            cooldowns.pop(earliest_model, None)
            now_after_wait = time.monotonic()
            candidates = [earliest_model] + [
                m for m in non_exhausted if m != earliest_model and cooldowns.get(m, 0.0) <= now_after_wait
            ]
        else:
            candidates = [model_chain[-1]]
    last_err: Optional[Exception] = None

    for m_idx, current_model in enumerate(candidates):
        has_next_model = m_idx < (len(candidates) - 1)

        for attempt in range(max_attempts_per_model):
            nd_buf = NDJSONStreamBuf()
            emitted_any = False
            last_finish_reason: Optional[str] = None

            if reporter is not None:
                reporter.write(
                    phase="thinking",
                    status_ar=f"جاري معالجة {batch_label}..." if batch_label else "جاري المعالجة...",
                    active_model=current_model,
                    wait_remaining=0,
                )

            try:
                stream_kwargs: Dict[str, Any] = {
                    "model": current_model,
                    "messages": messages,
                    "fast_first_batch": fast_first_batch,
                    "reporter": reporter,
                }
                if seek_check is not None:
                    stream_kwargs["seek_check"] = seek_check
                for content, finish_reason in client.stream_chat(**stream_kwargs):
                    if content:
                        nd_buf.put(content)
                        objs = nd_buf.pop_objects(flush_final=False)
                        if glossary_sink is not None:
                            glossary_sink.update(nd_buf.pop_glossary_updates())
                        for seq, lines in objs:
                            if expected_ids is not None and seq not in expected_ids:
                                continue
                            emitted_any = True
                            yield seq, lines, current_model

                    if finish_reason is not None:
                        last_finish_reason = finish_reason
                        objs = nd_buf.pop_objects(flush_final=(finish_reason == "stop"))
                        if glossary_sink is not None:
                            glossary_sink.update(nd_buf.pop_glossary_updates())
                        for seq, lines in objs:
                            if expected_ids is not None and seq not in expected_ids:
                                continue
                            emitted_any = True
                            yield seq, lines, current_model
                        break

                objs = nd_buf.pop_objects(flush_final=True)
                if glossary_sink is not None:
                    glossary_sink.update(nd_buf.pop_glossary_updates())
                for seq, lines in objs:
                    if expected_ids is not None and seq not in expected_ids:
                        continue
                    emitted_any = True
                    yield seq, lines, current_model

                if not emitted_any:
                    raise RateLimitOrTransientError(
                        f"استجابة فارغة أو بمعرّفات غير متطابقة من {current_model} (finish_reason={last_finish_reason})",
                        retry_after=3.0,
                        code=502,
                        empty_response=True,
                    )
                cooldowns.pop(current_model, None)
                return

            except (CancelledError, SeekInterruptError):
                raise
            except RateLimitOrTransientError as err:
                last_err = err
                if emitted_any:
                    logging.warning("Stream interrupted after partial progress (%s); keeping received cues.", err)
                    return

                if err.daily_quota_exhausted:
                    exhausted_models.add(current_model)
                    cooldowns.pop(current_model, None)
                    if has_next_model:
                        next_m = candidates[m_idx + 1]
                        logging.warning("Quota/incompatible (%s) on %s -> rotating to %s", err.code, current_model, next_m)
                        if reporter is not None:
                            reporter.write(
                                phase="fallback",
                                status_ar=f"تعذّر استخدام {current_model}؛ الانتقال إلى {next_m}...",
                                active_model=next_m,
                            )
                        break
                    if err.code in (400, 403, 404, 422):
                        raise FatalAPIError(str(err)) from err
                    raise FatalAPIError(
                        f"نفدت الحصة المتاحة لجميع النماذج المحددة ({', '.join(model_chain)})."
                    ) from err

                if err.code == 429 and has_next_model:
                    rpm_cd = min(90.0, max(err.retry_after, 35.0)) if transient_cooldown_secs >= 1.0 else transient_cooldown_secs
                    cooldowns[current_model] = time.monotonic() + rpm_cd
                    next_m = candidates[m_idx + 1]
                    logging.warning(
                        "Model %s hit 429 RPM -> temporary %.0fs cooldown, instant rotation to %s",
                        current_model,
                        rpm_cd,
                        next_m,
                    )
                    if reporter is not None:
                        reporter.write(
                            phase="fallback",
                            status_ar=f"حدّ الدقيقة في {current_model}؛ متابعة البث فوراً عبر {next_m}...",
                            active_model=next_m,
                        )
                    break

                if err.code in (500, 502, 503, 504, 529) and has_next_model:
                    cooldowns[current_model] = time.monotonic() + transient_cooldown_secs
                    next_m = candidates[m_idx + 1]
                    logging.warning(
                        "Model %s overloaded/invalid (%s) -> temporary %ds cooldown, rotating to %s",
                        current_model,
                        err.code,
                        int(transient_cooldown_secs),
                        next_m,
                    )
                    if reporter is not None:
                        reporter.write(
                            phase="fallback",
                            status_ar=f"استجابة بطيئة أو مزدحمة من {current_model}؛ التحويل مؤقتاً إلى {next_m}...",
                            active_model=next_m,
                        )
                    break

                if attempt >= max_attempts_per_model - 1:
                    if has_next_model:
                        cooldowns[current_model] = time.monotonic() + transient_cooldown_secs
                        break
                    if err.empty_response:
                        raise RuntimeError(f"تعذّر إكمال الطلب بعد عدة محاولات ({current_model}): {err}") from err
                    raise FatalAPIError(f"تعذّر إكمال الطلب بعد عدة محاولات ({current_model}): {err}") from err

                wait_s = err.retry_after if err.retry_after > 0 else wait_schedule[min(attempt, len(wait_schedule) - 1)]
                logging.info(
                    "Model %s cooldown (attempt %d/%d); waiting %.0fs...",
                    current_model,
                    attempt + 1,
                    max_attempts_per_model,
                    wait_s,
                )
                sleep_with_live_countdown(wait_s, reporter, current_model)

                # Re-check if an earlier higher-priority model's temporary cooldown expired while we waited (N5)
                now_after = time.monotonic()
                for earlier in model_chain:
                    if earlier == current_model:
                        break
                    if earlier not in exhausted_models and cooldowns.get(earlier, 0.0) <= now_after:
                        if earlier not in candidates[m_idx + 1 :]:
                            candidates.insert(m_idx + 1, earlier)
                            has_next_model = True
                        break
                if has_next_model and candidates[m_idx + 1] != current_model and cooldowns.get(candidates[m_idx + 1], 0.0) <= now_after:
                    break

    raise FatalAPIError(f"تعذّر إكمال الترجمة عبر سلسلة النماذج المحددة: {last_err}")


def patch_missing_interior_cues(
    client: OpenAICompatClient,
    model_chain: List[str],
    exhausted_models: Set[str],
    system_prompt: str,
    batch_meta: Dict[str, str],
    batch_cleaned: List[DialogueCue],
    batch_raw: List[DialogueCue],
    staged: Dict[int, DialogueCue],
    missing_indices: List[int],
    reporter: Optional[IPCReporter] = None,
    cooldown_models: Optional[Dict[str, float]] = None,
    glossary: Optional[Dict[str, str]] = None,
    fallback_seqs_out: Optional[Set[int]] = None,
    glossary_meta: Optional[Dict[str, Dict[str, int]]] = None,
    glossary_updates_out: Optional[Dict[str, str]] = None,
) -> int:
    if not missing_indices:
        return 0

    logging.info("Micro-patching %d dropped cue(s): %s", len(missing_indices), [batch_raw[i].seq for i in missing_indices])
    if reporter is not None:
        reporter.write(
            phase="patching",
            status_ar=f"جاري استرجاع {len(missing_indices)} سطر مفقود لضمان التطابق...",
        )

    ctx_rows: List[str] = ["\nNeighboring cues (reference context ONLY — NEVER output these):"]
    for idx in missing_indices:
        for nb in (idx - 1, idx + 1):
            if 0 <= nb < len(batch_raw) and nb not in missing_indices:
                nb_src = " / ".join(batch_cleaned[nb].text_lines)
                if nb in staged:
                    nb_dst = " / ".join(staged[nb].text_lines).replace(RLM, "")
                    ctx_rows.append(f"  [{batch_raw[nb].seq}] {nb_src} => {nb_dst}")
                else:
                    ctx_rows.append(f"  [{batch_raw[nb].seq}] {nb_src}")

    user_prompt = USER_BATCH_TEMPLATE.format(
        media_title=batch_meta["media_title"],
        track_title=batch_meta["track_title"],
        glossary_section=build_glossary_section(glossary or {}, glossary_meta),
        context_section="\n".join(ctx_rows) if len(ctx_rows) > 1 else "",
        ndjson_payload="\n".join(batch_cleaned[i].to_ndjson() for i in missing_indices),
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    seq_to_idx = {batch_raw[i].seq: i for i in missing_indices}
    try:
        for seq, lines, _ in stream_ndjson_with_patience(
            client,
            model_chain,
            exhausted_models,
            messages,
            reporter=reporter,
            batch_label="ترقيع الأسطر المفقودة",
            max_attempts_per_model=3,
            fast_first_batch=True,
            cooldown_models=cooldown_models,
            expected_ids=set(seq_to_idx.keys()),
            glossary_sink=glossary_updates_out if glossary_updates_out is not None else glossary,
        ):
            idx = seq_to_idx.get(seq)
            if idx is not None and idx not in staged:
                src = batch_raw[idx]
                staged[idx] = DialogueCue(src.seq, src.time_line, lines, src.pos_tag)
    except (CancelledError, FatalAPIError):
        raise
    except Exception as err:
        logging.warning("Micro-patch warning: %s", err)

    fallback_count = 0
    for idx in missing_indices:
        if idx not in staged:
            fallback_count += 1
            src_clean = batch_cleaned[idx]
            src_raw = batch_raw[idx]
            logging.warning("Safety-net preserving source text at seq #%d to maintain sync.", src_raw.seq)
            staged[idx] = DialogueCue(src_raw.seq, src_raw.time_line, src_clean.text_lines, src_raw.pos_tag)
            if fallback_seqs_out is not None:
                fallback_seqs_out.add(src_raw.seq)
    return fallback_count


def build_system_prompt(dest_lang: str, extra_prompt: str, enable_glossary: bool = False) -> str:
    if is_arabic_target_lang(dest_lang):
        sdh_examples = " such as `[يتنهد]`, `(يهمس)`, `[يصرخ]`, or speaker labels `[ديكستر]`"
        arabic_style_note = (
            " Carefully infer speaker and addressee gender (masculine/feminine) and number (singular/dual/plural)"
            " from surrounding context even when speaker labels are absent, avoid literal calques of everyday idioms"
            " (e.g. render an ignored `Hello?` as `ألا تسمعني؟` rather than `ألو؟`), preserve each character's"
            " natural tone and punchlines without artificial softening, use Arabic punctuation (`؟`, `،`),"
            " write personal names phonetically in Arabic letters (never leave Latin names like `Mark` or `Sara`"
            " untransliterated — write `مارك`, `سارة`), and render dialogue in natural, fluent cinematic Arabic."
        )
    else:
        sdh_examples = " such as `[sighs]`, `(whispers)`, `[shouts]`, or bracketed speaker labels"
        arabic_style_note = ""

    if enable_glossary:
        if is_arabic_target_lang(dest_lang):
            glossary_rule_note = (
                "\n7. OPTIONAL CHARACTER & TERM MEMORY: ONLY on a cue that introduces a NEW recurring character name,"
                ' organization, or key series-specific term (at most 3 per batch), include'
                ' `"g": {"<SourceName>": "<الاسم العربي> (م)"}` (use `(م)` for masculine or `(ث)` for feminine on'
                ' characters, or omit the tag for organizations/terms) on that cue\'s JSON object to lock consistent'
                ' naming & gender across episodes; omit `"g"` on ordinary lines.'
            )
        else:
            glossary_rule_note = (
                "\n7. OPTIONAL CHARACTER MEMORY: ONLY on a cue that introduces a NEW recurring character name"
                ' or key proper term (at most 3 per batch), you may include `"g": {"<SourceName>": "<TargetName>"}`'
                " on that cue's JSON object to lock name/gender consistency; omit `\"g\"` on ordinary lines."
            )
    else:
        glossary_rule_note = ""

    extra_clean = (extra_prompt or "").strip()
    return SYSTEM_PROMPT_TEMPLATE.format(
        dest_lang=dest_lang,
        sdh_examples=sdh_examples,
        arabic_style_note=arabic_style_note,
        glossary_rule_note=glossary_rule_note,
        extra_prompt_block=f"\n{extra_clean}" if extra_clean else "",
    )


# ---------------------------------------------------------------------------
# Seek-Aware Priority Scheduler (`time-pos` + Live `.seek` + Backfill)
# ---------------------------------------------------------------------------

def find_cue_index_for_time_ms(all_cues: List[DialogueCue], target_ms: int) -> int:
    """Finds the 0-based cue index covering or immediately following `target_ms` (with 3s lookbehind)."""
    if not all_cues or target_ms <= 5000:
        return 0
    effective_ms = max(0, target_ms - 3000)
    for idx, cue in enumerate(all_cues):
        try:
            _, end_ms = cue.time_bounds_ms
        except ValueError:
            continue
        if end_ms >= effective_ms:
            return idx
    return max(0, len(all_cues) - 1)


def select_next_seek_aware_window(
    all_cues: List[DialogueCue],
    completed_map: Dict[int, DialogueCue],
    anchor_idx: int,
    limit: int,
    max_chars: int = 0,
) -> Tuple[List[DialogueCue], bool]:
    """
    Returns `(contiguous_untranslated_window, is_backfill)`:
      - First scans forward from `anchor_idx .. N-1`.
      - Once `anchor_idx .. N-1` is 100% translated, wraps around to backfill `0 .. anchor_idx - 1`.
      - Enforces an optional dual source-character cap (`max_chars`) alongside the cue count `limit`
        so dialogue-dense movies/documentaries never exceed model output budgets.
    """
    n = len(all_cues)
    if limit <= 0 or len(completed_map) >= n:
        return [], False

    def _collect_from(start_range: range) -> List[DialogueCue]:
        first_untranslated: Optional[int] = None
        for idx in start_range:
            if all_cues[idx].seq not in completed_map:
                first_untranslated = idx
                break
        if first_untranslated is None:
            return []
        chunk: List[DialogueCue] = []
        char_total = 0
        upper = start_range.stop
        i = first_untranslated
        while i < upper and len(chunk) < limit:
            if all_cues[i].seq in completed_map:
                break
            cue_chars = sum(len(ln) for ln in all_cues[i].text_lines)
            if max_chars > 0 and chunk and (char_total + cue_chars) > max_chars:
                break
            chunk.append(all_cues[i])
            char_total += cue_chars
            i += 1
        return chunk

    clamped_anchor = max(0, min(anchor_idx, n - 1))
    forward_chunk = _collect_from(range(clamped_anchor, n))
    if forward_chunk:
        return forward_chunk, False

    backfill_chunk = _collect_from(range(0, clamped_anchor))
    return backfill_chunk, True


# ---------------------------------------------------------------------------
# Credentials, CLI Configuration & Smart Resume Orchestrator
# ---------------------------------------------------------------------------

def read_api_key_from_conf(conf_path_str: str) -> str:
    if not conf_path_str:
        return ""
    conf_path = Path(conf_path_str)
    if not conf_path.is_file():
        return ""
    try:
        for raw_line in conf_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            key_name = k.strip().lower()
            if key_name == "api_key":
                val = v.strip().strip('"').strip("'")
                if val:
                    return val
            elif key_name == "api_key_file":
                kf_val = read_persistent_key_file(v.strip().strip('"').strip("'"))
                if kf_val:
                    return kf_val
    except OSError:
        return ""
    return ""


def read_persistent_key_file(key_file_str: str) -> str:
    """Reads a user-managed persistent API key file without deleting it."""
    if not key_file_str:
        return ""
    expanded = os.path.expanduser(os.path.expandvars(key_file_str.strip()))
    kf = Path(expanded)
    if not kf.is_file():
        return ""
    try:
        return kf.read_text(encoding="utf-8-sig", errors="replace").strip().strip('"').strip("'")
    except OSError:
        return ""


def consume_key_file(key_file_str: str) -> str:
    """Reads an ephemeral API key file once and deletes it immediately."""
    if not key_file_str:
        return ""
    kf = Path(key_file_str)
    if not kf.is_file():
        return ""
    try:
        return kf.read_text(encoding="utf-8-sig", errors="replace").strip().strip('"').strip("'")
    except OSError:
        return ""
    finally:
        try:
            kf.unlink(missing_ok=True)
        except OSError:
            pass


def resolve_api_credentials(
    explicit_base_url: str,
    explicit_model: str,
    conf_path: str = "",
    explicit_key: str = "",
    api_key_file: str = "",
) -> Tuple[str, str, str]:
    """Resolves `(api_key, base_url, model)` from key override, persistent key file, `.conf`, or OS env vars."""
    key = (
        (explicit_key or "").strip().strip('"').strip("'")
        or read_persistent_key_file(api_key_file)
        or read_api_key_from_conf(conf_path)
    )
    matched_env_name = ""

    if not key:
        for env_name in ENV_KEY_PRECEDENCE:
            val = os.environ.get(env_name, "").strip().strip('"').strip("'")
            if val:
                key = val
                matched_env_name = env_name
                break

    if not key and is_local_base_url(explicit_base_url):
        key = "local"

    if not key:
        raise KeyError(
            "لم يتم العثور على مفتاح API — أضف api_key في script-opts/llm_subtrans.conf أو عيّن متغير البيئة GEMINI_API_KEY"
        )

    detected_base: Optional[str] = None
    detected_model: Optional[str] = None

    # Prefer explicit base_url host matching before generic key-prefix matching (N8)
    clean_explicit_base = explicit_base_url.strip()
    if clean_explicit_base:
        low_base = clean_explicit_base.lower()
        for profile in PROVIDER_PROFILES:
            prof_host = (urllib.parse.urlsplit(profile.base_url).hostname or "").lower()
            if prof_host and prof_host in low_base:
                detected_base = clean_explicit_base
                detected_model = profile.default_model
                break

    if detected_model is None:
        for profile in PROVIDER_PROFILES:
            if matched_env_name in profile.env_vars and matched_env_name != "OPENAI_API_KEY":
                detected_base = profile.base_url
                detected_model = profile.default_model
                break
            if any(key.startswith(pref) for pref in profile.key_prefixes):
                detected_base = profile.base_url
                detected_model = profile.default_model
                break

    base_url = clean_explicit_base or detected_base or PROVIDER_PROFILES[0].base_url
    model = explicit_model.strip() or detected_model or PROVIDER_PROFILES[0].default_model
    return key, base_url, model


def safe_media_stem(raw_path_or_url: str, fallback: str) -> str:
    if not raw_path_or_url:
        return fallback
    if "://" in raw_path_or_url:
        clean_path = urllib.parse.unquote(urllib.parse.urlsplit(raw_path_or_url).path)
        return Path(clean_path).stem or fallback
    return Path(raw_path_or_url).stem or fallback


@dataclass
class CLIConfig:
    model: str
    fallback_models: str
    base_url: str
    ffmpeg_bin: str
    video_url: str
    sub_track_id: int
    ff_index: int
    subtitle_url: str
    dest_lang: str
    batch_size: int
    first_batch_size: int
    output_path: str
    ipc_path: str
    extra_prompt: str
    strip_sdh: str
    force_restart: bool
    debug_log: str = ""
    conf_path: str = ""
    key_file: str = ""
    polish_arabic: str = "yes"
    resolved_key_override: str = ""
    api_key_file: str = ""
    start_time_ms: int = 0
    checkpoint_path: str = ""
    output_format: str = "auto"
    sub_codec: str = ""
    glossary_scope: str = "folder"
    ass_arabic_font: str = "auto"
    clear_glossary: bool = False
    _resolved_creds: Optional[Tuple[str, str, str]] = field(default=None, repr=False)

    def create_client(self) -> Tuple[OpenAICompatClient, str]:
        if self._resolved_creds is not None:
            key, base_url, model = self._resolved_creds
        else:
            key, base_url, model = resolve_api_credentials(
                self.base_url,
                self.model,
                self.conf_path,
                explicit_key=self.resolved_key_override,
                api_key_file=self.api_key_file,
            )
            self._resolved_creds = (key, base_url, model)
        return OpenAICompatClient(api_key=key, base_url=base_url), model

    @property
    def resolved_dest_lang(self) -> str:
        if self.dest_lang:
            return self.dest_lang
        loc, _ = locale.getlocale()
        return loc if (loc and loc != "C") else "Arabic"

    @property
    def batch_metadata(self) -> Dict[str, str]:
        return {
            "media_title": safe_media_stem(self.video_url, "Movie"),
            "track_title": safe_media_stem(self.subtitle_url, "Dialogue"),
        }


def parse_cli_config() -> CLIConfig:
    parser = argparse.ArgumentParser(
        prog="mpv-live-subtrans",
        description="Live streaming LLM subtitle translator for mpv v2 (Seek-Aware + Series Glossary + Native ASS)",
    )
    parser.add_argument("--model", default="", help="Primary LLM model identifier")
    parser.add_argument("--fallback-models", default="", help="Comma-separated ordered fallback model IDs")
    parser.add_argument("--base-url", default="", help="OpenAI-compatible chat completions base URL")
    parser.add_argument("--ffmpeg-bin", default="", help="Path or command name for ffmpeg")
    parser.add_argument("--video-url", default="", help="Source video path or stream URL")
    parser.add_argument("--sub-track-id", default=0, type=int, help="0-based embedded subtitle stream ordinal")
    parser.add_argument("--ff-index", default=-1, type=int, help="Exact container stream index (0:ff_index)")
    parser.add_argument("--sub-codec", default="", help="Source subtitle codec hint (e.g. ass, ssa, subrip)")
    parser.add_argument("--subtitle-url", default="", help="External subtitle file path or HTTP(S) URL")
    parser.add_argument(
        "--dest-lang",
        default="Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)",
    )
    parser.add_argument("--batch-size", type=int, default=120)
    parser.add_argument("--first-batch-size", type=int, default=20)
    parser.add_argument("--output-path", default="")
    parser.add_argument("--output-format", choices=["auto", "srt", "ass"], default="auto")
    parser.add_argument("--ipc-path", default="")
    parser.add_argument("--checkpoint-path", default="", help="Persistent .partial checkpoint path across runs")
    parser.add_argument("--start-time-ms", type=int, default=0, help="Viewer playback position in milliseconds")
    parser.add_argument("--glossary-scope", choices=["folder", "file", "off"], default="folder")
    parser.add_argument("--clear-glossary", action="store_true", help="Delete the scoped series glossary file and exit")
    parser.add_argument("--ass-arabic-font", default="auto", help="Font override for Arabic dialogue styles in .ass output ('auto', font name, or 'off')")
    parser.add_argument("--extra-prompt", default="")
    parser.add_argument("--strip-sdh", choices=["yes", "no"], default="yes")
    parser.add_argument("--force-restart", action="store_true", help="Ignore existing partial output and translate fresh")
    parser.add_argument("--debug-log", default="", help="Optional path to sanitized diagnostic log file")
    parser.add_argument("--conf-path", default="", help="Optional path to llm_subtrans.conf")
    parser.add_argument("--key-file", default="", help="Optional ephemeral file holding api_key (read and deleted)")
    parser.add_argument("--api-key-file", default="", help="Optional persistent user file holding api_key (not deleted)")
    parser.add_argument("--polish-arabic", choices=["yes", "no"], default="yes", help="Apply Arabic punctuation/wrap polish")
    return CLIConfig(**vars(parser.parse_args()))


def is_cue_translated_vs_source(
    src_cue: DialogueCue,
    tr_cue: DialogueCue,
    target_is_arabic: bool = True,
) -> bool:
    tr_joined = " ".join(tr_cue.text_lines)
    if not src_cue.has_translatable_letters:
        return True
    if target_is_arabic:
        return bool(ARABIC_CHAR_RE.search(tr_joined))
    # Reject stale Arabic output when target language is non-Arabic (and source wasn't Arabic)
    if ARABIC_CHAR_RE.search(tr_joined) and not ARABIC_CHAR_RE.search(" ".join(src_cue.text_lines)):
        return False
    return bool(tr_cue.normalized_plain_text()) and (
        tr_cue.normalized_plain_text() != src_cue.normalized_plain_text()
    )


def match_resumable_any_order(
    all_cues: List[DialogueCue],
    existing_translated: List[DialogueCue],
    target_is_arabic: bool = True,
) -> Tuple[Dict[int, DialogueCue], Set[int]]:
    """Matches existing `.srt`/`.ass` cues by timestamp (guards against duplicate-timestamp misalignment)."""
    if not existing_translated or not all_cues:
        return {}, set()

    src_counts: Dict[str, int] = {}
    for src in all_cues:
        tl = src.time_line.strip()
        src_counts[tl] = src_counts.get(tl, 0) + 1

    by_tl: Dict[str, List[DialogueCue]] = {}
    for tr in existing_translated:
        by_tl.setdefault(tr.time_line.strip(), []).append(tr)

    # Guard against partial duplicate-timestamp collision (M6): if a timestamp appears >1 times in source
    # and the existing partial file has fewer entries for that timestamp, skip that ambiguous bucket.
    ambiguous_tls = {
        tl for tl, cnt in src_counts.items() if cnt > 1 and len(by_tl.get(tl, [])) != cnt
    }

    restored: Dict[int, DialogueCue] = {}
    fallback_seqs: Set[int] = set()
    all_timestamps_matched = len(existing_translated) == len(all_cues)

    for src in all_cues:
        tl = src.time_line.strip()
        if tl in ambiguous_tls:
            all_timestamps_matched = False
            continue
        bucket = by_tl.get(tl)
        if not bucket:
            all_timestamps_matched = False
            continue
        tr = bucket.pop(0)
        if is_cue_translated_vs_source(src, tr, target_is_arabic=target_is_arabic):
            restored[src.seq] = DialogueCue(src.seq, src.time_line, tr.text_lines, src.pos_tag, src.speaker)
        elif all_timestamps_matched and tr.normalized_plain_text() == src.cleaned_for_llm().normalized_plain_text():
            # Previously completed 100% file where this specific cue fell back to source text
            restored[src.seq] = DialogueCue(src.seq, src.time_line, tr.text_lines, src.pos_tag, src.speaker)
            fallback_seqs.add(src.seq)

    return restored, fallback_seqs


def detect_effective_output_format(cfg: CLIConfig, out_path: Path) -> str:
    fmt = (cfg.output_format or "auto").strip().lower()
    if fmt in ("srt", "ass"):
        return fmt
    if out_path.suffix.lower() in (".ass", ".ssa"):
        return "ass"
    codec = (cfg.sub_codec or "").strip().lower()
    if codec in ("ass", "ssa"):
        return "ass"
    if cfg.subtitle_url and not is_http_url(cfg.subtitle_url):
        if Path(cfg.subtitle_url).suffix.lower() in (".ass", ".ssa"):
            return "ass"
    elif cfg.subtitle_url and is_http_url(cfg.subtitle_url):
        url_ext = Path(urllib.parse.urlsplit(cfg.subtitle_url).path).suffix.lower()
        if url_ext in (".ass", ".ssa"):
            return "ass"
    return "srt"


def render_srt_document(
    completed_map: Dict[int, DialogueCue],
    strip_sdh: bool,
    polish_arabic: bool,
) -> str:
    blocks: List[str] = []
    for out_idx, seq in enumerate(sorted(completed_map.keys()), start=1):
        cue = completed_map[seq]
        blocks.append(
            cue.to_srt_block(
                apply_rtl=True,
                strip_sdh=strip_sdh,
                polish_arabic=polish_arabic,
                seq_override=out_idx,
            )
        )
    return ("\n\n".join(blocks) + "\n\n") if blocks else ""


def run_pipeline(cfg: CLIConfig, ipc_path: Path) -> None:
    out_path = Path(cfg.output_path)
    cache_dir = ipc_path.parent
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Guard against overwriting the input source subtitle file itself (M1)
    if cfg.subtitle_url and not is_http_url(cfg.subtitle_url):
        if normalize_fs_path_for_compare(cfg.subtitle_url) == normalize_fs_path_for_compare(cfg.output_path):
            raise RuntimeError(
                "لا يمكن حفظ الترجمة فوق ملف الترجمة المصدر نفسه — اختر لغة هدف مختلفة أو مسار إخراج مختلف."
            )

    client, model = cfg.create_client()
    default_chain = GEMINI_DEFAULT_FALLBACKS if (not cfg.fallback_models and client._is_gemini_endpoint()) else cfg.fallback_models
    model_chain = parse_fallback_chain(model, default_chain)
    ffmpeg_bin = resolve_ffmpeg_bin(cfg.ffmpeg_bin)
    strip_sdh = cfg.strip_sdh == "yes"
    dest_lang = cfg.resolved_dest_lang
    target_is_arabic = is_arabic_target_lang(dest_lang)
    polish_arabic = (cfg.polish_arabic == "yes") and target_is_arabic

    glossary_path = resolve_glossary_path(cfg, cache_dir)
    glossary, glossary_meta = load_glossary_with_meta(glossary_path)
    glossary_scope_hint = str(Path(cfg.video_url or cfg.subtitle_url or cfg.output_path).parent) if (cfg.video_url or cfg.subtitle_url or cfg.output_path) and "://" not in (cfg.video_url or cfg.subtitle_url or cfg.output_path) else ""
    enable_glossary = glossary_path is not None
    system_prompt = build_system_prompt(dest_lang, cfg.extra_prompt, enable_glossary=enable_glossary)

    reporter = IPCReporter(ipc_path)
    reporter.active_model = model

    partial_marker = Path(cfg.checkpoint_path) if cfg.checkpoint_path else ipc_path.with_suffix(".partial")
    partial_marker.parent.mkdir(parents=True, exist_ok=True)

    effective_format = detect_effective_output_format(cfg, out_path)

    reporter.write(
        phase="extracting",
        status_ar="جاري استخراج وتنقية الحوار الصافي..." if strip_sdh else "جاري استخراج الترجمة...",
        active_model=model,
    )

    logging.info(
        "v%s | Target: %s | Format: %s | Endpoint: %s | Chain: %s | Strip-SDH: %s | Start-ms: %d | Force-Restart: %s",
        VERSION,
        dest_lang,
        effective_format,
        client.base_url,
        " -> ".join(model_chain),
        strip_sdh,
        cfg.start_time_ms,
        cfg.force_restart,
    )

    ass_doc: Optional[AssDocument] = None
    all_cues: List[DialogueCue] = []

    if effective_format == "ass":
        raw_ass_text: Optional[str] = None
        if cfg.subtitle_url:
            if is_http_url(cfg.subtitle_url):
                raw_bytes, final_u = fetch_http_subtitle(cfg.subtitle_url, cache_dir=cache_dir)
                decoded = decode_subtitle_bytes(raw_bytes)
                url_ext = Path(urllib.parse.urlsplit(final_u).path).suffix.lower()
                if looks_like_ass_text(decoded, url_ext):
                    raw_ass_text = decoded
            else:
                local_p = Path(cfg.subtitle_url)
                decoded = decode_subtitle_bytes(local_p.read_bytes())
                if looks_like_ass_text(decoded, local_p.suffix.lower()):
                    raw_ass_text = decoded
        else:
            try:
                raw_ass_text = extract_embedded_ass_text(
                    ffmpeg_bin=ffmpeg_bin,
                    video_url=cfg.video_url,
                    sub_track_id=cfg.sub_track_id,
                    ff_index=cfg.ff_index,
                    reporter=reporter,
                )
            except (CancelledError, SeekInterruptError):
                raise
            except Exception as err:
                if (cfg.output_format or "auto").lower() == "ass":
                    raise
                logging.warning("Embedded ASS extraction failed (%s); falling back to SRT cue extraction wrapped as ASS.", err)
                raw_ass_text = None

        if effective_format == "ass":
            if raw_ass_text is not None:
                ass_doc = AssDocument.from_ass_text(
                    raw_ass_text,
                    strip_sdh=strip_sdh,
                    target_is_arabic=target_is_arabic,
                    arabic_font=cfg.ass_arabic_font.strip(),
                )
                all_cues = ass_doc.cues
            else:
                if cfg.subtitle_url:
                    raw_iter = read_external_subtitle(cfg.subtitle_url, ffmpeg_bin, cache_dir=cache_dir, reporter=reporter)
                else:
                    raw_iter = extract_embedded_subtitle(
                        ffmpeg_bin=ffmpeg_bin,
                        video_url=cfg.video_url,
                        sub_track_id=cfg.sub_track_id,
                        ff_index=cfg.ff_index,
                        reporter=reporter,
                    )
                all_cues = list(filter_pure_dialogue_stream(raw_iter, strip_sdh=strip_sdh))
                ass_doc = AssDocument.from_cues(
                    all_cues,
                    arabic_font=cfg.ass_arabic_font.strip(),
                    target_is_arabic=target_is_arabic,
                )

    if effective_format != "ass":
        if cfg.subtitle_url:
            raw_cues = read_external_subtitle(cfg.subtitle_url, ffmpeg_bin, cache_dir=cache_dir, reporter=reporter)
        else:
            raw_cues = extract_embedded_subtitle(
                ffmpeg_bin=ffmpeg_bin,
                video_url=cfg.video_url,
                sub_track_id=cfg.sub_track_id,
                ff_index=cfg.ff_index,
                reporter=reporter,
            )
        all_cues = list(filter_pure_dialogue_stream(raw_cues, strip_sdh=strip_sdh))

    if not all_cues:
        raise RuntimeError("لم يتم العثور على أي أسطر حوارية قابلة للترجمة في المسار المحدد.")

    total_cues = len(all_cues)
    reporter.total_count = total_cues
    fingerprint = compute_cues_fingerprint(all_cues, dest_lang)
    preexisting_unmarked_file = out_path.is_file() and not partial_marker.is_file()

    completed_map: Dict[int, DialogueCue] = {}
    fallback_seqs: Set[int] = set()
    checkpoint_invalidated = False

    if not cfg.force_restart:
        completed_map, fallback_seqs, checkpoint_invalidated = load_sparse_checkpoint_ex(
            partial_marker, all_cues, dest_lang
        )
        if checkpoint_invalidated:
            logging.warning(
                "Checkpoint fingerprint mismatch (source subtitle or dest_lang changed); starting fresh instead of reusing stale output."
            )
        elif completed_map and fallback_seqs:
            # Automatically retry previously untranslated safety-net cues on Smart Resume (H4)
            # instead of freezing them in English across sessions.
            for fb_seq in list(fallback_seqs):
                completed_map.pop(fb_seq, None)
            logging.info("Smart Resume: queued %d prior fallback cue(s) for retry.", len(fallback_seqs))
            fallback_seqs.clear()
        elif not completed_map and out_path.is_file():
            existing_tr = load_existing_translated_cues(out_path)
            completed_map, fallback_seqs = match_resumable_any_order(
                all_cues,
                existing_tr,
                target_is_arabic=target_is_arabic,
            )

    # Pre-stage cues that have no translatable letters (numbers/symbols only)
    non_letter_cues: Dict[int, DialogueCue] = {}
    for cue in all_cues:
        if cue.seq not in completed_map:
            cln = cue.cleaned_for_llm()
            if not cln.has_translatable_letters:
                non_letter_cues[cue.seq] = DialogueCue(cue.seq, cue.time_line, cln.text_lines, cue.pos_tag)

    if len(completed_map) + len(non_letter_cues) >= total_cues and completed_map:
        completed_map.update(non_letter_cues)
        logging.info("Existing translated output is already 100%% complete (%d cues)!", total_cues)
        partial_marker.unlink(missing_ok=True)
        last_cue = all_cues[-1]
        fb_count = len(fallback_seqs)
        done_msg = (
            f"اكتملت الترجمة ({fb_count} سطر بقي بنصه الأصلي للحفاظ على التزامن)"
            if fb_count > 0
            else "الترجمة مكتملة مسبقاً 100% ✓"
        )
        write_ipc_atomic(
            ipc_path,
            {
                "last_seq": last_cue.seq,
                "last_timestamp_millis": list(last_cue.time_bounds_ms),
                "phase": "done",
                "status_ar": done_msg,
                "active_model": model,
                "wait_remaining": 0,
                "untranslated_fallback_count": fb_count,
                "done_count": total_cues,
                "total_count": total_cues,
            },
        )
        return

    had_initial_resume = bool(completed_map)
    completed_map.update(non_letter_cues)

    # Lazy output & safe cache backup: never create 0-byte files on early API error,
    # and back up pre-existing human subtitles into `cache_dir` before `--force-restart` overwrites them.
    wrote_any_llm = had_initial_resume
    backed_up_existing = False
    last_disk_flush = 0.0
    last_ckpt_flush = 0.0
    unflushed_cues = 0

    def _flush_output_to_disk(force: bool = False) -> None:
        nonlocal backed_up_existing, last_disk_flush, last_ckpt_flush, unflushed_cues
        if not wrote_any_llm or not completed_map:
            return
        now = time.monotonic()
        # Throttle mid-stream full-file writes to at most once per 1.0s (first cue and end-of-batch use force=True) (H1)
        if not force and (now - last_disk_flush) < 1.0:
            return

        if (cfg.force_restart or checkpoint_invalidated) and (preexisting_unmarked_file or checkpoint_invalidated) and not backed_up_existing and out_path.is_file():
            try:
                bak_path = cache_dir / f"{out_path.name}.bak"
                shutil.copy2(out_path, bak_path)
                logging.info("Backed up pre-existing subtitle to %s", bak_path)
            except OSError:
                pass
            backed_up_existing = True

        try:
            if force or (now - last_ckpt_flush) >= 3.0:
                save_sparse_checkpoint(partial_marker, fingerprint, completed_map, fallback_seqs)
                last_ckpt_flush = time.monotonic()
            if effective_format == "ass" and ass_doc is not None:
                rendered = ass_doc.render(
                    completed_map,
                    apply_rtl=True,
                    strip_sdh=strip_sdh,
                    polish_arabic=polish_arabic,
                )
                write_text_atomic(out_path, rendered, encoding="utf-8-sig")
            else:
                rendered = render_srt_document(
                    completed_map,
                    strip_sdh=strip_sdh,
                    polish_arabic=polish_arabic,
                )
                write_text_atomic(out_path, rendered, encoding="utf-8-sig")
            last_disk_flush = time.monotonic()
            unflushed_cues = 0
        except OSError as err:
            if force:
                raise
            logging.warning("Deferred mid-stream disk flush due to transient lock: %s", err)

    anchor_idx = find_cue_index_for_time_ms(all_cues, cfg.start_time_ms)
    if had_initial_resume:
        _flush_output_to_disk(force=True)
        logging.info(
            "Smart Resume: restored %d/%d translated cues (seek anchor cue #%d).",
            len(completed_map),
            total_cues,
            all_cues[anchor_idx].seq,
        )
        anchor_cue = all_cues[anchor_idx]
        reporter.write(
            phase="resuming",
            status_ar=f"تم استئناف الترجمة ({len(completed_map)}/{total_cues} سطر محفوظ)...",
            last_seq=anchor_cue.seq,
            last_ts=anchor_cue.time_bounds_ms,
            active_model=model,
            done_count=len(completed_map),
            total_count=total_cues,
        )

    exhausted_models: Set[str] = set()
    cooldown_models: Dict[str, float] = {}
    active_model = model_chain[0]
    eff_batch_size = max(10, cfg.batch_size)
    eff_first_size = min(max(6, cfg.first_batch_size), eff_batch_size)
    next_batch_fast = True
    batch_num = 0

    try:
        while len(completed_map) < total_cues:
            reporter.check_cancelled()
            live_seek_ms = reporter.consume_seek_ms()
            if live_seek_ms is not None:
                new_anchor = find_cue_index_for_time_ms(all_cues, live_seek_ms)
                if all_cues[new_anchor].seq not in completed_map:
                    anchor_idx = new_anchor
                    next_batch_fast = True
                    logging.info("Live seek detected (%dms) -> prioritizing from cue #%d", live_seek_ms, all_cues[anchor_idx].seq)

            cur_limit = eff_first_size if next_batch_fast else eff_batch_size
            window, is_backfill = select_next_seek_aware_window(
                all_cues,
                completed_map,
                anchor_idx=anchor_idx,
                limit=cur_limit,
                max_chars=MAX_BATCH_SOURCE_CHARS,
            )
            if not window:
                break

            batch_num += 1
            was_fast_batch = next_batch_fast
            next_batch_fast = False

            cleaned_window = [c.cleaned_for_llm() for c in window]
            seq_to_idx: Dict[int, int] = {c.seq: i for i, c in enumerate(window)}
            staged: Dict[int, DialogueCue] = {}
            ndjson_inputs = [cln.to_ndjson() for cln in cleaned_window]
            expected_ids = {cln.seq for cln in cleaned_window}

            # Build context from immediately preceding cues + 2-cue lookahead preview in `all_cues`
            first_zero_idx = window[0].seq - 1
            last_zero_idx = window[-1].seq - 1
            local_history: List[Tuple[DialogueCue, DialogueCue]] = []
            preceding_raw: List[DialogueCue] = []
            ctx_start = max(0, first_zero_idx - CONTEXT_WINDOW)
            for c_i in range(ctx_start, first_zero_idx):
                prev_src = all_cues[c_i]
                prev_tr = completed_map.get(prev_src.seq)
                if prev_tr is not None:
                    local_history.append((prev_src.cleaned_for_llm(), prev_tr))
                else:
                    preceding_raw.append(prev_src.cleaned_for_llm())

            lookahead_raw: List[DialogueCue] = [
                all_cues[c_i].cleaned_for_llm()
                for c_i in range(last_zero_idx + 1, min(total_cues, last_zero_idx + 1 + FOLLOWING_LOOKAHEAD_CONTEXT))
            ]

            glossary_dirty = False
            if enable_glossary:
                glossary_dirty = touch_glossary_mentions(glossary, glossary_meta, cleaned_window)
            batch_glossary_updates: Dict[str, str] = {}
            user_prompt = USER_BATCH_TEMPLATE.format(
                media_title=cfg.batch_metadata["media_title"],
                track_title=cfg.batch_metadata["track_title"],
                glossary_section=build_glossary_section(glossary, glossary_meta),
                context_section=build_context_section(
                    local_history,
                    preceding_untranslated=preceding_raw,
                    following_lookahead=lookahead_raw,
                ),
                ndjson_payload="\n".join(ndjson_inputs),
            )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]

            now_mono = time.monotonic()
            primary_model = model_chain[0]
            if primary_model not in exhausted_models and cooldown_models.get(primary_model, 0.0) <= now_mono:
                ordered_chain = list(model_chain)
            else:
                ordered_chain = [active_model] + [m for m in model_chain if m != active_model]

            batch_label = (
                f"استكمال الخلفية (الدفعة {batch_num})"
                if is_backfill
                else f"الدفعة {batch_num}"
            )

            # Live interruptible seek check during SSE streaming (H6)
            try:
                win_start_ms = window[0].time_bounds_ms[0]
                win_end_ms = window[-1].time_bounds_ms[1]
            except ValueError:
                win_start_ms, win_end_ms = 0, 0

            def _check_live_seek_interrupt() -> Optional[int]:
                seek_ms = reporter.consume_seek_ms()
                if seek_ms is None:
                    return None
                new_anc = find_cue_index_for_time_ms(all_cues, seek_ms)
                if all_cues[new_anc].seq in completed_map:
                    return None
                if (win_start_ms - 15_000) <= seek_ms <= (win_end_ms + 15_000):
                    return None
                return seek_ms

            highest_idx = -1
            seek_interrupted_ms: Optional[int] = None
            try:
                for seq, trans_lines, used_model in stream_ndjson_with_patience(
                    client,
                    ordered_chain,
                    exhausted_models,
                    messages,
                    reporter=reporter,
                    batch_label=batch_label,
                    fast_first_batch=was_fast_batch,
                    cooldown_models=cooldown_models,
                    expected_ids=expected_ids,
                    glossary_sink=batch_glossary_updates if enable_glossary else None,
                    seek_check=_check_live_seek_interrupt,
                ):
                    active_model = used_model
                    idx = seq_to_idx.get(seq)
                    if idx is None or idx in staged:
                        continue
                    src = window[idx]
                    tr_cue = DialogueCue(src.seq, src.time_line, trans_lines, src.pos_tag, src.speaker)
                    staged[idx] = tr_cue
                    completed_map[src.seq] = tr_cue
                    if idx > highest_idx:
                        highest_idx = idx

                    first_ever_cue = not wrote_any_llm
                    wrote_any_llm = True
                    unflushed_cues += 1
                    _flush_output_to_disk(force=first_ever_cue)

                    status_prefix = "جاري استكمال الأجزاء السابقة" if is_backfill else "جاري البث اللحظي"
                    reporter.write(
                        phase="streaming",
                        status_ar=f"{status_prefix} ({len(completed_map)}/{total_cues} سطر)",
                        last_seq=src.seq,
                        last_ts=src.time_bounds_ms,
                        active_model=active_model,
                        done_count=len(completed_map),
                        total_count=total_cues,
                    )
            except SeekInterruptError as seek_ev:
                seek_interrupted_ms = seek_ev.target_ms
                new_anchor = find_cue_index_for_time_ms(all_cues, seek_interrupted_ms)
                anchor_idx = new_anchor
                next_batch_fast = True
                logging.info(
                    "Mid-stream seek interrupt (%dms) -> aborted batch #%d (%d cues kept), jumping to cue #%d",
                    seek_interrupted_ms,
                    batch_num,
                    len(staged),
                    all_cues[anchor_idx].seq,
                )

            if seek_interrupted_ms is None and highest_idx >= 0:
                missing = [i for i in range(0, highest_idx + 1) if i not in staged]
                # Untranslated English echo guard in Arabic mode: detect cues echoed verbatim without Arabic
                if target_is_arabic:
                    for i in range(0, highest_idx + 1):
                        if i in staged:
                            src_clean = cleaned_window[i]
                            tr_plain = staged[i].normalized_plain_text()
                            src_plain = src_clean.normalized_plain_text()
                            latin_letters = sum(1 for ch in tr_plain if ("a" <= ch <= "z"))
                            if (
                                latin_letters >= 4
                                and not ARABIC_CHAR_RE.search(tr_plain)
                                and tr_plain == src_plain
                                and i not in missing
                            ):
                                staged.pop(i, None)
                                completed_map.pop(window[i].seq, None)
                                missing.append(i)
                    missing.sort()

                if missing and len(missing) <= 16:
                    _flush_output_to_disk(force=True)
                    patch_chain = [active_model] + [m for m in model_chain if m != active_model]
                    patch_missing_interior_cues(
                        client=client,
                        model_chain=patch_chain,
                        exhausted_models=exhausted_models,
                        system_prompt=system_prompt,
                        batch_meta=cfg.batch_metadata,
                        batch_cleaned=cleaned_window,
                        batch_raw=window,
                        staged=staged,
                        missing_indices=missing,
                        reporter=reporter,
                        cooldown_models=cooldown_models,
                        glossary=glossary if enable_glossary else None,
                        fallback_seqs_out=fallback_seqs,
                        glossary_meta=glossary_meta if enable_glossary else None,
                        glossary_updates_out=batch_glossary_updates if enable_glossary else None,
                    )
                    for i in missing:
                        if i in staged:
                            completed_map[window[i].seq] = staged[i]
                            wrote_any_llm = True
                            unflushed_cues += 1
                elif missing:
                    # Too many dropped cues (e.g. out-of-order stream drop): leave them untranslated
                    # so the main loop retries them in a normal batch instead of poisoning fallback_seqs (H4).
                    logging.warning(
                        "Deferring %d missing cue(s) to next full batch rather than micro-patching.",
                        len(missing),
                    )

            _flush_output_to_disk(force=True)
            if enable_glossary:
                if merge_glossary_updates(glossary, glossary_meta, batch_glossary_updates):
                    glossary_dirty = True
                if glossary_dirty and glossary:
                    save_glossary(glossary_path, glossary, glossary_meta, scope_hint=glossary_scope_hint)

            logging.info(
                "Batch #%d (%s) flushed %d/%d batch cues (%d/%d total)",
                batch_num,
                "backfill" if is_backfill else "forward",
                len(staged),
                len(window),
                len(completed_map),
                total_cues,
            )
    finally:
        if wrote_any_llm and completed_map:
            try:
                _flush_output_to_disk(force=True)
            except Exception:
                pass
        else:
            partial_marker.unlink(missing_ok=True)
            if not preexisting_unmarked_file:
                try:
                    if out_path.is_file() and out_path.stat().st_size == 0:
                        out_path.unlink(missing_ok=True)
                except OSError:
                    pass

    if not wrote_any_llm:
        raise RuntimeError("لم يتم العثور على أي أسطر حوارية قابلة للترجمة في المسار المحدد.")

    if enable_glossary and glossary:
        save_glossary(glossary_path, glossary, glossary_meta, scope_hint=glossary_scope_hint)

    partial_marker.unlink(missing_ok=True)
    fb_count = len(fallback_seqs)
    if fb_count > 0:
        done_msg = f"اكتملت الترجمة ({fb_count} سطر بقي بنصه الأصلي للحفاظ على التزامن)"
    else:
        done_msg = "اكتملت ترجمة الحوار الصافي بالكامل ✓"
    last_cue = all_cues[-1]
    write_ipc_atomic(
        ipc_path,
        {
            "last_seq": last_cue.seq,
            "last_timestamp_millis": list(last_cue.time_bounds_ms),
            "phase": "done",
            "status_ar": done_msg,
            "active_model": active_model,
            "wait_remaining": 0,
            "untranslated_fallback_count": fb_count,
            "done_count": len(completed_map),
            "total_count": total_cues,
        },
    )


def main() -> None:
    configure_utf8_stdio()
    _install_termination_handlers()
    root_redactor = SecretRedactingFilter()
    stderr_handler = logging.StreamHandler()
    stderr_handler.addFilter(root_redactor)
    stderr_handler.setFormatter(
        RedactingFormatter("[mpv-live-subtrans] %(levelname)s: %(message)s", redactor=root_redactor)
    )
    logging.basicConfig(level=logging.INFO, handlers=[stderr_handler], force=True)
    cfg = parse_cli_config()
    if cfg.clear_glossary:
        ipc_or_dir = Path(cfg.ipc_path).parent if cfg.ipc_path else (Path(cfg.output_path).parent if cfg.output_path else Path("."))
        g_path = resolve_glossary_path(cfg, ipc_or_dir)
        if g_path is not None and g_path.is_file():
            try:
                g_path.unlink(missing_ok=True)
                print("CLEARED")
                logging.info("Cleared series glossary: %s", g_path)
            except OSError as err:
                logging.error("Failed to clear glossary: %s", err)
                sys.exit(1)
        else:
            print("NOT_FOUND")
        sys.exit(0)

    if not cfg.output_path or not cfg.ipc_path:
        logging.error("--output-path and --ipc-path are required.")
        sys.exit(2)

    if cfg.key_file:
        cfg.resolved_key_override = consume_key_file(cfg.key_file)
    root_redactor.explicit_secret = cfg.resolved_key_override
    redactor = attach_debug_file_logger(cfg.debug_log, explicit_secret=cfg.resolved_key_override)

    ipc_path = Path(cfg.ipc_path)
    ipc_path.parent.mkdir(parents=True, exist_ok=True)
    explicit_secret = cfg.resolved_key_override
    try:
        try:
            creds = resolve_api_credentials(
                cfg.base_url,
                cfg.model,
                cfg.conf_path,
                explicit_key=cfg.resolved_key_override,
                api_key_file=cfg.api_key_file,
            )
            cfg._resolved_creds = creds
            if creds[0]:
                explicit_secret = creds[0]
            root_redactor.explicit_secret = explicit_secret
            if redactor is not None:
                redactor.explicit_secret = explicit_secret
        except Exception:
            pass
        run_pipeline(cfg, ipc_path)
    except CancelledError:
        logging.info("Translation cancelled cleanly.")
        sys.exit(0)
    except Exception as err:
        safe_err = redact_secrets(str(err), explicit_secret)
        logging.exception("Fatal translation error: %s", safe_err)
        write_ipc_atomic(ipc_path, {"panic": safe_err})
        sys.exit(1)


if __name__ == "__main__":
    main()
