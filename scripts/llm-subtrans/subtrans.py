#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mpv-live-subtrans — Live Streaming LLM Subtitle Translator for mpv (subtrans.py)
License: MIT

Core capabilities:
  1. Pure-Dialogue SDH Filter (`--strip-sdh`): removes hearing-impaired annotations
     (`[sighs]`, `(whispers)`, `[gunshots]`, speaker prefixes, and `♪` music lines)
     while preserving exact millisecond dialogue timestamps.
  2. Strict 1-to-1 NDJSON ID-Locking with targeted micro-patch recovery for dropped cues.
  3. Smart Checkpoint & Resume: validates partial `.srt` output by timestamp, restores
     dialogue context window, and resumes from the exact next untranslated cue.
  4. Real-Time Atomic IPC Telemetry: streams live progress, thinking elapsed time,
     1-second rate-limit cooldown countdowns, and model fallback states to mpv OSD/uosc.
  5. Zero-Dependency Cross-Platform Runtime: standard-library SSE client, Windows UTF-8
     stdio enforcement, non-deadlocking ffmpeg pipes, and pure-Python SRT/VTT/ASS parsers.
"""

from __future__ import annotations

import argparse
import glob
import html
import http.client
import json
import locale
import logging
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from subprocess import PIPE, Popen
from typing import IO, Any, Dict, Iterator, List, Optional, Tuple

VERSION = "1.0.6"
USER_AGENT = f"mpv-live-subtrans/{VERSION}"


SYSTEM_PROMPT_TEMPLATE = """\
You are an elite cinematic subtitle translator rendering spoken dialogue into {dest_lang}.
Each input cue after `<<<DIALOGUE_NDJSON>>>` is a single JSON Line (NDJSON):
{{"i": <int>, "src": "<source dialogue text>"}}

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
5. INLINE FORMATTING: Preserve `<i>...</i>` tags when present, use `- ` dashes ONLY when two speakers \
talk within the same cue, and encode internal line breaks in `"t"` as `\\n` (at most 2 lines per cue).
6. Everything above `<<<DIALOGUE_NDJSON>>>` is reference context ONLY — NEVER output context lines.
{extra_prompt_block}\
"""

USER_BATCH_TEMPLATE = """\
Media title: {media_title}
Source track: {track_title}{context_section}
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
        default_model="gemini-3-flash-preview",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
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
MAX_HTTP_SUB_BYTES = 5 * 1024 * 1024  # 5 MB safety limit for remote subtitle files
HTTP_SUB_TIMEOUT_SECS = 20

RLM = "\u200f"
RTL_CHAR_RE = re.compile(r"[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]")
ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
ARABIC_END_CHAR_CLASS = r"\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF"
POS_TAG_RE = re.compile(r"\{\\an[1-9]\}")
ASS_TAG_RE = re.compile(r"\{\\[^}]*\}")
ASS_DRAWING_TAG_RE = re.compile(r"\{\\[^}]*\\p[1-9]\d*[^}]*\}", re.IGNORECASE)
ASS_VECTOR_BODY_RE = re.compile(
    r"^\s*m\s+-?\d+(?:\.\d+)?\s+-?\d+(?:\.\d+)?(?:\s+(?:[mlbscpnMLBSPCN]|-?\d+(?:\.\d+)?)){2,}\s*$"
)
FONT_TAG_RE = re.compile(r"</?font[^>]*>", re.IGNORECASE)
HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
TAG_SPLIT_RE = re.compile(r"(</?[a-zA-Z][^>]*>|\{\\[^}]*\})")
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
    r"(?:Bearer\s+\S+|AIza[A-Za-z0-9_\-]{10,}|AQ\.[A-Za-z0-9_\-\.]{10,}|sk-[A-Za-z0-9_\-]{10,}|gsk_[A-Za-z0-9_\-]{10,})"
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
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
        )
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.DEBUG)
        root_logger.addHandler(handler)
        logging.info(
            "=== Session start | Python %s | OS %s ===",
            platform.python_version(),
            platform.platform(),
        )
        return redactor
    except Exception as err:
        logging.warning("Could not initialize debug log file (%s)", err)
        return None


class CancelledError(RuntimeError):
    """Raised when mpv signals cooperative cancellation."""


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
        host = (urllib.parse.urlsplit(base_url).hostname or "").lower()
    except Exception:
        return False
    return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local")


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
# Atomic IPC Telemetry & Cooperative Cancellation
# ---------------------------------------------------------------------------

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
        self.last_seq: int = 0
        self.last_ts: Tuple[int, int] = (0, 0)
        self.active_model: str = ""

    def check_cancelled(self) -> None:
        if self.cancel_path.exists():
            raise CancelledError("Cancelled by user")

    def write(
        self,
        *,
        phase: str = "streaming",
        status_ar: str = "",
        last_seq: Optional[int] = None,
        last_ts: Optional[Tuple[int, int]] = None,
        active_model: Optional[str] = None,
        wait_remaining: int = 0,
    ) -> None:
        self.check_cancelled()
        if last_seq is not None:
            self.last_seq = last_seq
        if last_ts is not None:
            self.last_ts = last_ts
        if active_model:
            self.active_model = active_model

        write_ipc_atomic(
            self.ipc_path,
            {
                "last_seq": self.last_seq,
                "last_timestamp_millis": list(self.last_ts),
                "phase": phase,
                "status_ar": status_ar,
                "active_model": self.active_model,
                "wait_remaining": wait_remaining,
            },
        )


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
    ) -> None:
        super().__init__(message)
        self.retry_after = retry_after
        self.code = code
        self.daily_quota_exhausted = daily_quota_exhausted


class OpenAICompatClient:
    def __init__(self, api_key: str, base_url: str) -> None:
        self.api_key = api_key.strip()
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self._no_reasoning_effort: set[str] = set()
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
            try:
                err_body = e.read().decode("utf-8", errors="replace")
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
            ):
                if model not in self._no_reasoning_effort:
                    self._no_reasoning_effort.add(model)
                    yield from self.stream_chat(
                        model,
                        messages,
                        fast_first_batch=fast_first_batch,
                        reporter=reporter,
                    )
                    return

            if e.code in (401, 403):
                if "location is not supported" in low_body:
                    raise RuntimeError(f"منطقتك الجغرافية غير مدعومة لدى المزوّد ({model}): {clean_msg}") from e
                raise RuntimeError(f"مفتاح API غير صالح أو غير مصرّح ({e.code}): {clean_msg}") from e

            if e.code == 400 and ("api key not valid" in low_body or "api_key_invalid" in low_body):
                raise RuntimeError(f"مفتاح API غير صالح: {clean_msg}") from e

            if e.code == 404:
                raise RateLimitOrTransientError(
                    f"HTTP 404 ({model}): النموذج أو الرابط غير متاح ({clean_msg})",
                    code=404,
                    daily_quota_exhausted=True,
                ) from e

            if e.code in (408, 429, 500, 502, 503, 504, 529):
                delay = self._parse_retry_delay(err_body, e.headers)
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

            raise RuntimeError(f"HTTP {e.code} ({model}): {clean_msg}") from e
        except ssl.SSLError as e:
            raise RuntimeError(f"خطأ في شهادة الاتصال الآمن SSL: {e}") from e
        except urllib.error.URLError as e:
            if isinstance(getattr(e, "reason", None), ssl.SSLError):
                raise RuntimeError(f"خطأ في شهادة الاتصال الآمن SSL: {e.reason}") from e
            raise RateLimitOrTransientError(f"تعذّر الاتصال بالخادم ({model}): {e}", retry_after=4.0, code=504) from e
        except (TimeoutError, OSError, http.client.HTTPException) as e:
            raise RateLimitOrTransientError(f"انتهت مهلة الشبكة ({model}): {e}", retry_after=4.0, code=504) from e

        try:
            stream_start = time.monotonic()
            got_any_content = False
            last_reasoning_ping = 0.0
            first_content_deadline = 120.0 if is_local_base_url(self.base_url) else 65.0

            with resp:
                for raw_line in resp:
                    if reporter is not None:
                        reporter.check_cancelled()
                    now = time.monotonic()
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
        except CancelledError:
            raise
        except RateLimitOrTransientError:
            raise
        except (TimeoutError, OSError, http.client.HTTPException) as e:
            raise RateLimitOrTransientError(f"انقطع البث من الخادم ({model}): {e}", retry_after=4.0, code=504) from e


# ---------------------------------------------------------------------------
# Dialogue Cue Model, Pure-Dialogue SDH Filter & RTL Formatting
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


def polish_arabic_lines(lines: List[str]) -> List[str]:
    """
    Conservative Arabic readability polish (never modifies HTML/ASS tags, URLs, decimals, or ellipses):
      - Converts `?`, `,`, `;` to `؟`, `،`, `؛` only when adjacent to Arabic characters.
      - Removes a lone trailing period `.` at the end of a cue line (keeps `..` / `...` / decimals).
      - Normalizes dialogue dash spacing (`- text`).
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
            seg = re.sub(rf"(?<=[{ARABIC_END_CHAR_CLASS}])\?", "؟", seg)
            seg = re.sub(rf"\?(?=\s*[{ARABIC_END_CHAR_CLASS}])", "؟", seg)
            seg = re.sub(rf"(?<=[{ARABIC_END_CHAR_CLASS}]),", "،", seg)
            seg = re.sub(rf"(?<=[{ARABIC_END_CHAR_CLASS}]);", "؛", seg)
            seg = re.sub(r"^(\s*)[–—-](?![-–—])\s*", r"\1- ", seg) if len(lines) > 1 or re.match(r"^\s*[-–—](?![-–—])\s+\S", seg) else seg
            parts[i] = seg

        # Normalize leading dash right after an opening tag such as `<i>-text`
        rejoined = "".join(parts)
        if len(lines) > 1:
            rejoined = re.sub(r"^(\s*(?:<i>\s*)?)[–—-](?![-–—])\s*", r"\1- ", rejoined)

        # Strip lone trailing period `.` only on the final line of the cue (never `..` / `...` / decimals)
        if line_idx == last_idx:
            rejoined = re.sub(
                rf"(?<=[{ARABIC_END_CHAR_CLASS}»\"'\)])\.(?=(?:\s*</[a-zA-Z]+>)*\s*$)",
                "",
                rejoined,
            )
        polished.append(rejoined)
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


def format_rtl_aware_lines(lines: List[str], pos_tag: str = "", strip_sdh: bool = True) -> List[str]:
    if strip_sdh:
        lines = strip_inline_sdh_artifacts(lines)
    out: List[str] = []
    for idx, ln in enumerate(lines):
        cleaned = ln.strip().lstrip("\u200f\u200e")
        if not cleaned:
            continue
        if RTL_CHAR_RE.search(cleaned):
            cleaned = RLM + cleaned
        if idx == 0 and pos_tag and not cleaned.startswith(pos_tag):
            cleaned = pos_tag + cleaned
        out.append(cleaned)
    return out or lines


def balance_unclosed_italic_tags(lines: List[str]) -> List[str]:
    full = "\n".join(lines)
    opens = len(re.findall(r"<i>", full, flags=re.IGNORECASE))
    closes = len(re.findall(r"</i>", full, flags=re.IGNORECASE))
    if opens > closes and lines:
        lines = list(lines)
        lines[-1] = lines[-1] + ("</i>" * (opens - closes))
    elif closes > opens and lines:
        lines = list(lines)
        lines[0] = ("<i>" * (closes - opens)) + lines[0]
    return lines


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


@dataclass(frozen=True)
class DialogueCue:
    seq: int
    time_line: str
    text_lines: List[str]
    pos_tag: str = ""

    def to_ndjson(self) -> str:
        return json.dumps({"i": self.seq, "src": "\n".join(self.text_lines)}, ensure_ascii=False)

    def to_srt_block(
        self,
        apply_rtl: bool = True,
        strip_sdh: bool = True,
        polish_arabic: bool = False,
    ) -> str:
        base_lines = strip_inline_sdh_artifacts(self.text_lines) if strip_sdh else list(self.text_lines)
        balanced = balance_unclosed_italic_tags(base_lines)
        if polish_arabic:
            balanced = polish_arabic_lines(balanced)
        rendered = format_rtl_aware_lines(balanced, self.pos_tag, strip_sdh=False) if apply_rtl else balanced
        return f"{self.seq}\n{self.time_line}\n" + "\n".join(rendered)

    @property
    def has_translatable_letters(self) -> bool:
        if is_ass_vector_drawing(self.text_lines):
            return False
        plain = HTML_TAG_RE.sub("", ASS_TAG_RE.sub("", FONT_TAG_RE.sub("", " ".join(self.text_lines))))
        return any(ch.isalpha() for ch in plain)

    def normalized_plain_text(self) -> str:
        plain = HTML_TAG_RE.sub("", ASS_TAG_RE.sub("", FONT_TAG_RE.sub("", " ".join(self.text_lines))))
        plain = plain.replace("\u200f", "").replace("\u200e", "")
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

    txt = html.unescape(ASS_TAG_RE.sub("", FONT_TAG_RE.sub("", raw_joined)))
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
# Subtitle Extraction & Parsing (FFmpeg Streaming + Pure-Python Fallbacks)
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
    for enc in ("utf-8-sig", "utf-8", "utf-16", "cp1256", "cp1252", "latin-1"):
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
    """Pure-Python ASS/SSA event parser when standalone ffmpeg is absent."""
    in_events = False
    format_cols: List[str] = []
    cues: List[Tuple[int, str, List[str], str]] = []

    def ass_ts_to_srt(ts: str) -> Optional[Tuple[int, str]]:
        m = re.match(r"^(\d+):(\d{2}):(\d{2})[.](\d{1,3})$", ts.strip())
        if not m:
            return None
        hh, mm, ss, frac = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
        ms = int(frac.ljust(3, "0")[:3])
        total_ms = ((hh * 3600) + (mm * 60) + ss) * 1000 + ms
        return total_ms, f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"

    for raw in text.splitlines():
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_events = line.lower() == "[events]"
            continue
        if not in_events:
            continue
        low = line.lower()
        if low.startswith("format:"):
            format_cols = [c.strip().lower() for c in line[7:].split(",")]
            continue
        if not low.startswith("dialogue:"):
            continue

        payload = line[9:].lstrip()
        max_splits = max(len(format_cols) - 1, 9) if format_cols else 9
        parts = payload.split(",", max_splits)
        col_map = {name: i for i, name in enumerate(format_cols)} if format_cols else {"start": 1, "end": 2, "text": 9}
        s_idx, e_idx, t_idx = col_map.get("start", 1), col_map.get("end", 2), col_map.get("text", 9)
        if max(s_idx, e_idx, t_idx) >= len(parts):
            continue

        start_parsed = ass_ts_to_srt(parts[s_idx])
        end_parsed = ass_ts_to_srt(parts[e_idx])
        if not start_parsed or not end_parsed:
            continue

        raw_txt = parts[t_idx]
        if ASS_DRAWING_TAG_RE.search(raw_txt):
            continue
        pos_m = POS_TAG_RE.search(raw_txt)
        pos_tag = pos_m.group(0) if pos_m else ""
        raw_txt = re.sub(r"\{\\i1\}", "<i>", raw_txt)
        raw_txt = re.sub(r"\{\\i0\}", "</i>", raw_txt)
        raw_txt = raw_txt.replace(r"\N", "\n").replace(r"\n", "\n").replace(r"\h", " ")
        text_lines = [ln.strip() for ln in raw_txt.splitlines() if ln.strip()]
        if text_lines and not is_ass_vector_drawing(text_lines):
            cues.append((start_parsed[0], f"{start_parsed[1]} --> {end_parsed[1]}", text_lines, pos_tag))

    cues.sort(key=lambda item: item[0])
    for idx, (_, tl, tlines, ptag) in enumerate(cues, start=1):
        yield DialogueCue(idx, tl, tlines, ptag)


def stream_ffmpeg_srt(cmd_args: List[str]) -> Iterator[DialogueCue]:
    logging.info("Running ffmpeg: %s", " ".join(cmd_args))
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = Popen(
            cmd_args,
            stdout=PIPE,
            stderr=PIPE,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
    except FileNotFoundError as e:
        raise RuntimeError(
            "لم يتم العثور على أداة ffmpeg (ثبّت ffmpeg في النظام أو حدّد مسارها عبر ffmpeg_bin في llm_subtrans.conf)"
        ) from e

    stderr_chunks: List[str] = []

    def _drain_stderr() -> None:
        if proc.stderr is None:
            return
        try:
            for chunk in proc.stderr:
                if len(stderr_chunks) < 40:
                    stderr_chunks.append(chunk)
        except Exception:
            pass

    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stderr_thread.start()

    completed_stdout = False
    try:
        assert proc.stdout is not None
        yield from read_srt_vtt_stream(proc.stdout)
        completed_stdout = True
    finally:
        if not completed_stdout and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            if proc.stdout:
                proc.stdout.close()
        except Exception:
            pass
        ret = proc.wait()
        stderr_thread.join(timeout=1.0)

    if completed_stdout and ret != 0:
        stderr_out = "".join(stderr_chunks).strip()
        raise RuntimeError(f"فشل استخراج الترجمة عبر ffmpeg (رمز {ret}): {stderr_out[:180]}")


def extract_embedded_subtitle(
    ffmpeg_bin: Optional[str],
    video_url: str,
    sub_track_id: int,
    ff_index: int = -1,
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
    yield from stream_ffmpeg_srt(cmd_args)


def is_http_url(path: str) -> bool:
    return bool(re.match(r"^https?://", (path or "").strip(), flags=re.IGNORECASE))


class _StrictHTTPRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Rejects redirects to non-HTTP(S) schemes before urllib follows them."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        if not is_http_url(newurl):
            raise urllib.error.URLError(f"Blocked redirect to unsupported scheme: {newurl.split(':', 1)[0]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_http_subtitle(url: str) -> Tuple[bytes, str]:
    """Downloads a remote HTTP/HTTPS subtitle file safely using only stdlib urllib."""
    clean_url = url.strip()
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
    return raw, final_url


def read_external_subtitle(path: str, ffmpeg_bin: Optional[str]) -> Iterator[DialogueCue]:
    if is_http_url(path):
        raw, final_url = fetch_http_subtitle(path)
        text = decode_subtitle_bytes(raw)
        url_ext = Path(urllib.parse.urlsplit(final_url).path).suffix.lower()
        head_low = text[:1024].lstrip("\ufeff").lstrip().lower()
        if url_ext in (".ass", ".ssa") or head_low.startswith("[script info]") or "\n[events]" in head_low:
            yield from parse_ass_ssa_fallback(text)
            return
        if "-->" not in text:
            raise RuntimeError("محتوى الرابط لا يبدو بصيغة ترجمة مدعومة (SRT/VTT/ASS).")
        yield from read_srt_vtt_stream(StringIO(text))
        return

    ext = Path(path).suffix.lower()
    if ext in (".srt", ".vtt"):
        text = decode_subtitle_bytes(Path(path).read_bytes())
        yield from read_srt_vtt_stream(StringIO(text))
        return

    if ffmpeg_bin and ext in (".ass", ".ssa", ".sub", ".smi", ".ttml"):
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
            yielded = False
            for cue in stream_ffmpeg_srt(cmd_args):
                yielded = True
                yield cue
            if yielded:
                return
        except Exception as err:
            logging.warning("ffmpeg external subtitle conversion failed (%s); falling back to built-in parser.", err)

    text = decode_subtitle_bytes(Path(path).read_bytes())
    if ext in (".ass", ".ssa"):
        yield from parse_ass_ssa_fallback(text)
        return

    yield from read_srt_vtt_stream(StringIO(text))


def load_existing_translated_cues(srt_path: Path) -> List[DialogueCue]:
    if not srt_path.is_file():
        return []
    try:
        raw = srt_path.read_text(encoding="utf-8-sig", errors="replace")
        return list(read_srt_vtt_stream(StringIO(raw)))
    except Exception as err:
        logging.warning("Could not parse existing translated .srt for resume (%s); starting fresh.", err)
        return []


# ---------------------------------------------------------------------------
# Streaming NDJSON Parser
# ---------------------------------------------------------------------------

class NDJSONStreamBuf:
    def __init__(self) -> None:
        self._buf: str = ""

    def put(self, text: str) -> None:
        if text:
            self._buf += text.replace("\r\n", "\n").replace("\r", "\n")

    def pop_objects(self, flush_final: bool = False) -> List[Tuple[int, List[str]]]:
        out: List[Tuple[int, List[str]]] = []
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            parsed = self._parse_json_line(line)
            if parsed is not None:
                out.append(parsed)

        if flush_final and self._buf.strip():
            parsed = self._parse_json_line(self._buf)
            if parsed is not None:
                out.append(parsed)
            self._buf = ""

        return out

    @staticmethod
    def _parse_json_line(raw_line: str) -> Optional[Tuple[int, List[str]]]:
        s = raw_line.strip().rstrip(",")
        if not s or CODE_FENCE_RE.match(s) or s in ("[", "]"):
            return None
        if not (s.startswith("{") and s.endswith("}")):
            return None
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            return None

        if not isinstance(obj, dict) or "i" not in obj:
            return None
        trans = None
        for key in ("t", "ar", "tr", "text"):
            if key in obj and obj[key] is not None:
                trans = obj[key]
                break
        if trans is None:
            return None

        try:
            seq = int(obj["i"])
        except (ValueError, TypeError):
            return None

        text_str = str(trans).replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text_str:
            return None

        lines = [ln.strip() for ln in text_str.split("\n") if ln.strip()]
        return (seq, lines) if lines else None


# ---------------------------------------------------------------------------
# Batch Translation Pipeline, Circuit Breaker & Missing-Cue Micro-Patching
# ---------------------------------------------------------------------------

def take_cues(iterator: Iterator[DialogueCue], limit: int) -> List[DialogueCue]:
    chunk: List[DialogueCue] = []
    if limit <= 0:
        return chunk
    for item in iterator:
        chunk.append(item)
        if len(chunk) >= limit:
            break
    return chunk


def build_context_section(history: List[Tuple[DialogueCue, DialogueCue]]) -> str:
    if not history:
        return ""
    rows: List[str] = ["\nRecent translated cues (reference context ONLY — NEVER output these):"]
    for src, dst in history[-CONTEXT_WINDOW:]:
        src_txt = " / ".join(src.text_lines)
        dst_txt = " / ".join(dst.text_lines).replace(RLM, "")
        rows.append(f"  [{src.seq}] {src_txt} => {dst_txt}")
    return "\n".join(rows)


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
    exhausted_models: set[str],
    messages: List[Dict[str, str]],
    reporter: Optional[IPCReporter] = None,
    batch_label: str = "",
    max_attempts_per_model: int = 4,
    fast_first_batch: bool = False,
    cooldown_models: Optional[Dict[str, float]] = None,
    transient_cooldown_secs: float = 180.0,
) -> Iterator[Tuple[int, List[str], str]]:
    """
    Streams `(seq, translated_lines, model_used)` with a two-tier Circuit Breaker:
      - Permanent session exclusion (`exhausted_models`): `PerDay` quota exhaustion or `404`.
      - Temporary cooldown (`cooldown_models`, default 180s): transient `500/502/503/504/529`,
        allowing the primary model to be retried on later batches of a long film.
      - Per-minute rate limits (`429 RPM`) pause with a 1-second live OSD countdown.
      - Empty or safety-filtered responses retry/rotate automatically.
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
        # All models are either permanently exhausted or in temporary cooldown:
        # pick non-exhausted models sorted by earliest cooldown expiry.
        non_exhausted = [m for m in model_chain if m not in exhausted_models]
        if non_exhausted:
            candidates = sorted(non_exhausted, key=lambda m: cooldowns.get(m, 0.0))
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
                for content, finish_reason in client.stream_chat(
                    model=current_model,
                    messages=messages,
                    fast_first_batch=fast_first_batch,
                    reporter=reporter,
                ):
                    if content:
                        nd_buf.put(content)
                        for seq, lines in nd_buf.pop_objects(flush_final=False):
                            emitted_any = True
                            yield seq, lines, current_model

                    if finish_reason is not None:
                        last_finish_reason = finish_reason
                        for seq, lines in nd_buf.pop_objects(flush_final=(finish_reason == "stop")):
                            emitted_any = True
                            yield seq, lines, current_model
                        break

                for seq, lines in nd_buf.pop_objects(flush_final=True):
                    emitted_any = True
                    yield seq, lines, current_model

                if not emitted_any:
                    raise RateLimitOrTransientError(
                        f"استجابة فارغة أو محجوبة من {current_model} (finish_reason={last_finish_reason})",
                        retry_after=3.0,
                        code=502,
                    )
                cooldowns.pop(current_model, None)
                return

            except CancelledError:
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
                        logging.warning("Quota/404 on %s -> rotating to %s", current_model, next_m)
                        if reporter is not None:
                            reporter.write(
                                phase="fallback",
                                status_ar=f"تعذّر استخدام {current_model}؛ الانتقال إلى {next_m}...",
                                active_model=next_m,
                            )
                        break
                    if err.code == 404:
                        raise RuntimeError(str(err)) from err
                    raise RuntimeError(
                        f"نفدت الحصة المتاحة لجميع النماذج المحددة ({', '.join(model_chain)})."
                    ) from err

                if err.code in (500, 502, 503, 504, 529) and has_next_model:
                    cooldowns[current_model] = time.monotonic() + transient_cooldown_secs
                    next_m = candidates[m_idx + 1]
                    logging.warning(
                        "Model %s overloaded/timed out (%s) -> temporary %ds cooldown, rotating to %s",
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
                    raise RuntimeError(f"تعذّر إكمال الطلب بعد عدة محاولات ({current_model}): {err}") from err

                wait_s = err.retry_after if err.retry_after > 0 else wait_schedule[min(attempt, len(wait_schedule) - 1)]
                logging.info("Model %s cooldown (attempt %d/%d); waiting %.0fs...", current_model, attempt + 1, max_attempts_per_model, wait_s)
                sleep_with_live_countdown(wait_s, reporter, current_model)

    raise RuntimeError(f"تعذّر إكمال الترجمة عبر سلسلة النماذج المحددة: {last_err}")


def patch_missing_interior_cues(
    client: OpenAICompatClient,
    model_chain: List[str],
    exhausted_models: set[str],
    system_prompt: str,
    batch_meta: Dict[str, str],
    batch_cleaned: List[DialogueCue],
    batch_raw: List[DialogueCue],
    staged: Dict[int, DialogueCue],
    missing_indices: List[int],
    reporter: Optional[IPCReporter] = None,
    cooldown_models: Optional[Dict[str, float]] = None,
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
        ):
            idx = seq_to_idx.get(seq)
            if idx is not None and idx not in staged:
                src = batch_raw[idx]
                staged[idx] = DialogueCue(src.seq, src.time_line, lines, src.pos_tag)
    except CancelledError:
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
    return fallback_count


def build_system_prompt(dest_lang: str, extra_prompt: str) -> str:
    if is_arabic_target_lang(dest_lang):
        sdh_examples = " such as `[يتنهد]`, `(يهمس)`, `[يصرخ]`, or speaker labels `[ديكستر]`"
        arabic_style_note = (
            " Verify speaker and addressee gender (masculine/feminine) and dramatic register from context,"
            " use Arabic punctuation (`؟`, `،`), write personal names phonetically in Arabic letters"
            " (never leave Latin names like `Mark` or `Sara` untransliterated — write `مارك`, `سارة`),"
            " and render dialogue in natural, fluent cinematic Arabic."
        )
    else:
        sdh_examples = " such as `[sighs]`, `(whispers)`, `[shouts]`, or bracketed speaker labels"
        arabic_style_note = ""

    extra_clean = (extra_prompt or "").strip()
    return SYSTEM_PROMPT_TEMPLATE.format(
        dest_lang=dest_lang,
        sdh_examples=sdh_examples,
        arabic_style_note=arabic_style_note,
        extra_prompt_block=f"\n{extra_clean}" if extra_clean else "",
    )


def run_translation_batches(
    client: OpenAICompatClient,
    model_chain: List[str],
    batch_size: int,
    first_batch_size: int,
    system_prompt: str,
    batch_meta: Dict[str, str],
    cues: Iterator[DialogueCue],
    initial_history: Optional[List[Tuple[DialogueCue, DialogueCue]]] = None,
    reporter: Optional[IPCReporter] = None,
    stats: Optional[Dict[str, int]] = None,
) -> Iterator[DialogueCue]:
    history: List[Tuple[DialogueCue, DialogueCue]] = list(initial_history or [])[-CONTEXT_WINDOW:]
    exhausted_models: set[str] = set()
    cooldown_models: Dict[str, float] = {}
    active_model = model_chain[0]

    batch_num = 0
    first_limit = min(first_batch_size, batch_size) if first_batch_size > 0 else batch_size
    window = take_cues(cues, first_limit)

    while window:
        if reporter is not None:
            reporter.check_cancelled()
        batch_num += 1
        cleaned_window = [c.cleaned_for_llm() for c in window]
        seq_to_idx: Dict[int, int] = {c.seq: i for i, c in enumerate(window)}
        staged: Dict[int, DialogueCue] = {}

        ndjson_inputs: List[str] = []
        for i, cln in enumerate(cleaned_window):
            if not cln.has_translatable_letters:
                raw = window[i]
                staged[i] = DialogueCue(raw.seq, raw.time_line, cln.text_lines, raw.pos_tag)
            else:
                ndjson_inputs.append(cln.to_ndjson())

        emitted_ptr = 0
        while emitted_ptr in staged:
            ready = staged.pop(emitted_ptr)
            emitted_ptr += 1
            yield ready

        if ndjson_inputs:
            pre_llm_ptr = emitted_ptr
            user_prompt = USER_BATCH_TEMPLATE.format(
                media_title=batch_meta["media_title"],
                track_title=batch_meta["track_title"],
                context_section=build_context_section(history),
                ndjson_payload="\n".join(ndjson_inputs),
            )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]

            highest_idx = emitted_ptr - 1
            # Prefer active model unless its temporary cooldown is active; once the primary model's
            # cooldown expires, put the primary model first again so long films recover full quality.
            now_mono = time.monotonic()
            primary_model = model_chain[0]
            if primary_model not in exhausted_models and cooldown_models.get(primary_model, 0.0) <= now_mono:
                ordered_chain = list(model_chain)
            else:
                ordered_chain = [active_model] + [m for m in model_chain if m != active_model]

            for seq, trans_lines, used_model in stream_ndjson_with_patience(
                client,
                ordered_chain,
                exhausted_models,
                messages,
                reporter=reporter,
                batch_label=f"الدفعة {batch_num}",
                fast_first_batch=(batch_num == 1),
                cooldown_models=cooldown_models,
            ):
                active_model = used_model
                idx = seq_to_idx.get(seq)
                if idx is None or idx < emitted_ptr or idx in staged:
                    continue
                src = window[idx]
                staged[idx] = DialogueCue(src.seq, src.time_line, trans_lines, src.pos_tag)
                if idx > highest_idx:
                    highest_idx = idx

                while emitted_ptr in staged:
                    ready = staged.pop(emitted_ptr)
                    history.append((cleaned_window[emitted_ptr], ready))
                    if len(history) > CONTEXT_WINDOW:
                        history.pop(0)
                    emitted_ptr += 1
                    yield ready

            if highest_idx >= emitted_ptr:
                missing = [i for i in range(emitted_ptr, highest_idx + 1) if i not in staged]
                if missing:
                    patch_chain = [active_model] + [m for m in model_chain if m != active_model]
                    fallback_added = patch_missing_interior_cues(
                        client=client,
                        model_chain=patch_chain,
                        exhausted_models=exhausted_models,
                        system_prompt=system_prompt,
                        batch_meta=batch_meta,
                        batch_cleaned=cleaned_window,
                        batch_raw=window,
                        staged=staged,
                        missing_indices=missing,
                        reporter=reporter,
                        cooldown_models=cooldown_models,
                    )
                    if stats is not None and fallback_added > 0:
                        stats["untranslated_fallback_count"] = stats.get("untranslated_fallback_count", 0) + fallback_added
                while emitted_ptr in staged:
                    ready = staged.pop(emitted_ptr)
                    history.append((cleaned_window[emitted_ptr], ready))
                    if len(history) > CONTEXT_WINDOW:
                        history.pop(0)
                    emitted_ptr += 1
                    yield ready

            if emitted_ptr == pre_llm_ptr:
                raise RuntimeError(f"النموذج {active_model} لم يُرجع بيانات NDJSON متطابقة في الدفعة #{batch_num}")

        logging.info("Batch #%d flushed %d/%d cues", batch_num, emitted_ptr, len(window))
        window = window[emitted_ptr:]
        window.extend(take_cues(cues, batch_size - len(window)))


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
            if k.strip().lower() == "api_key":
                return v.strip().strip('"').strip("'")
    except OSError:
        return ""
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
) -> Tuple[str, str, str]:
    """Resolves `(api_key, base_url, model)` from ephemeral key, config file, environment variables, and provider profiles."""
    key = (explicit_key or "").strip().strip('"').strip("'") or read_api_key_from_conf(conf_path)
    matched_env_name = ""

    if not key:
        # Must match `env_order` in main.lua so Lua and Python always pick the same provider
        env_candidates = (
            "LLM_SUBTRANS_API_KEY",
            "GEMINI_API_KEY",
            "GOOGLE_API_KEY",
            "OPENAI_API_KEY",
            "OPENROUTER_API_KEY",
            "DEEPSEEK_API_KEY",
            "GROQ_API_KEY",
        )
        for env_name in env_candidates:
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

    for profile in PROVIDER_PROFILES:
        if matched_env_name in profile.env_vars and matched_env_name != "OPENAI_API_KEY":
            detected_base = profile.base_url
            detected_model = profile.default_model
            break
        if any(key.startswith(pref) for pref in profile.key_prefixes):
            detected_base = profile.base_url
            detected_model = profile.default_model
            break

    base_url = explicit_base_url.strip() or detected_base or PROVIDER_PROFILES[0].base_url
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

    def create_client(self) -> Tuple[OpenAICompatClient, str]:
        key, base_url, model = resolve_api_credentials(
            self.base_url,
            self.model,
            self.conf_path,
            explicit_key=self.resolved_key_override,
        )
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
        description="Live streaming LLM subtitle translator for mpv (Pure Dialogue + Smart Resume)",
    )
    parser.add_argument("--model", default="", help="Primary LLM model identifier")
    parser.add_argument("--fallback-models", default="", help="Comma-separated ordered fallback model IDs")
    parser.add_argument("--base-url", default="", help="OpenAI-compatible chat completions base URL")
    parser.add_argument("--ffmpeg-bin", default="", help="Path or command name for ffmpeg")
    parser.add_argument("--video-url", default="", help="Source video path or stream URL")
    parser.add_argument("--sub-track-id", default=0, type=int, help="0-based embedded subtitle stream ordinal")
    parser.add_argument("--ff-index", default=-1, type=int, help="Exact container stream index (0:ff_index)")
    parser.add_argument("--subtitle-url", default="", help="External subtitle file path")
    parser.add_argument(
        "--dest-lang",
        default="Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)",
    )
    parser.add_argument("--batch-size", type=int, default=120)
    parser.add_argument("--first-batch-size", type=int, default=20)
    parser.add_argument("--output-path", required=True)
    parser.add_argument("--ipc-path", required=True)
    parser.add_argument("--extra-prompt", default="")
    parser.add_argument("--strip-sdh", choices=["yes", "no"], default="yes")
    parser.add_argument("--force-restart", action="store_true", help="Ignore existing partial .srt and translate from cue 1")
    parser.add_argument("--debug-log", default="", help="Optional path to sanitized diagnostic log file")
    parser.add_argument("--conf-path", default="", help="Optional path to llm_subtrans.conf to read api_key without leaking into process env")
    parser.add_argument("--key-file", default="", help="Optional ephemeral file holding api_key (read and immediately deleted)")
    parser.add_argument("--polish-arabic", choices=["yes", "no"], default="yes", help="Apply conservative Arabic punctuation/dash polish")
    return CLIConfig(**vars(parser.parse_args()))


def match_resumable_prefix(
    source_iter: Iterator[DialogueCue],
    existing_translated: List[DialogueCue],
    target_is_arabic: bool = True,
) -> Tuple[List[DialogueCue], List[Tuple[DialogueCue, DialogueCue]], Iterator[DialogueCue]]:
    if not existing_translated:
        return [], [], source_iter

    valid_prefix: List[DialogueCue] = []
    history: List[Tuple[DialogueCue, DialogueCue]] = []
    buffered_unmatched: List[DialogueCue] = []

    for tr_cue in existing_translated:
        try:
            src_cue = next(source_iter)
        except StopIteration:
            break

        tr_joined = " ".join(tr_cue.text_lines)
        if not src_cue.has_translatable_letters:
            is_translated = True
        elif target_is_arabic:
            is_translated = bool(ARABIC_CHAR_RE.search(tr_joined))
        else:
            is_translated = bool(tr_cue.normalized_plain_text()) and (
                tr_cue.normalized_plain_text() != src_cue.normalized_plain_text()
            )

        if src_cue.time_line.strip() == tr_cue.time_line.strip() and is_translated:
            normalized_tr = DialogueCue(
                seq=src_cue.seq,
                time_line=src_cue.time_line,
                text_lines=tr_cue.text_lines,
                pos_tag=src_cue.pos_tag,
            )
            valid_prefix.append(normalized_tr)
            history.append((src_cue.cleaned_for_llm(), normalized_tr))
            if len(history) > CONTEXT_WINDOW:
                history.pop(0)
        else:
            buffered_unmatched.append(src_cue)
            break

    def remaining_gen() -> Iterator[DialogueCue]:
        for item in buffered_unmatched:
            yield item
        yield from source_iter

    return valid_prefix, history, remaining_gen()


def run_pipeline(cfg: CLIConfig, ipc_path: Path) -> None:
    client, model = cfg.create_client()
    model_chain = parse_fallback_chain(model, cfg.fallback_models)
    ffmpeg_bin = resolve_ffmpeg_bin(cfg.ffmpeg_bin)
    strip_sdh = cfg.strip_sdh == "yes"
    dest_lang = cfg.resolved_dest_lang
    target_is_arabic = is_arabic_target_lang(dest_lang)
    polish_arabic = (cfg.polish_arabic == "yes") and target_is_arabic
    system_prompt = build_system_prompt(dest_lang, cfg.extra_prompt)

    reporter = IPCReporter(ipc_path)
    reporter.active_model = model

    partial_marker = ipc_path.with_suffix(".partial")
    srt_path = Path(cfg.output_path)
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    partial_marker.parent.mkdir(parents=True, exist_ok=True)

    reporter.write(
        phase="extracting",
        status_ar="جاري استخراج وتنقية الحوار الصافي..." if strip_sdh else "جاري استخراج الترجمة...",
        active_model=model,
    )

    logging.info(
        "Target: %s | Endpoint: %s | Chain: %s | Strip-SDH: %s | Force-Restart: %s",
        dest_lang,
        client.base_url,
        " -> ".join(model_chain),
        strip_sdh,
        cfg.force_restart,
    )

    existing_tr = [] if cfg.force_restart else load_existing_translated_cues(srt_path)

    if cfg.subtitle_url:
        raw_cues = read_external_subtitle(cfg.subtitle_url, ffmpeg_bin)
    else:
        raw_cues = extract_embedded_subtitle(
            ffmpeg_bin=ffmpeg_bin,
            video_url=cfg.video_url,
            sub_track_id=cfg.sub_track_id,
            ff_index=cfg.ff_index,
        )

    clean_cues = filter_pure_dialogue_stream(raw_cues, strip_sdh=strip_sdh)
    resumed_prefix, resume_history, remaining_cues = match_resumable_prefix(
        clean_cues,
        existing_tr,
        target_is_arabic=target_is_arabic,
    )

    first_remaining = take_cues(remaining_cues, 1)
    if not first_remaining and resumed_prefix:
        logging.info("Existing translated .srt is already 100%% complete (%d cues)!", len(resumed_prefix))
        if partial_marker.exists():
            partial_marker.unlink(missing_ok=True)
        last_cue = resumed_prefix[-1]
        reporter.write(
            phase="done",
            status_ar="الترجمة مكتملة مسبقاً 100% ✓",
            last_seq=last_cue.seq,
            last_ts=last_cue.time_bounds_ms,
            active_model=model,
        )
        return

    def chained_remaining() -> Iterator[DialogueCue]:
        for c in first_remaining:
            yield c
        yield from remaining_cues

    # Lazy file creation: do NOT create `srt_path` or `.partial` until at least one cue
    # is ready to write, preventing stale 0-byte `.ar.srt` files on early API/network errors.
    wrote_any = False
    srt_out: Optional[IO[str]] = None
    stats: Dict[str, int] = {"untranslated_fallback_count": 0}

    def _ensure_output_open() -> IO[str]:
        nonlocal srt_out
        if srt_out is None:
            partial_marker.write_text(str(int(time.time())), encoding="utf-8")
            srt_out = srt_path.open("w", encoding="utf-8-sig")
        return srt_out

    try:
        if resumed_prefix:
            fh = _ensure_output_open()
            logging.info(
                "Smart Resume: restored %d translated cues; continuing from #%d.",
                len(resumed_prefix),
                len(resumed_prefix) + 1,
            )
            for cue in resumed_prefix:
                wrote_any = True
                fh.write(cue.to_srt_block(apply_rtl=True, strip_sdh=strip_sdh, polish_arabic=polish_arabic))
                fh.write("\n\n")
            fh.flush()
            last_resumed = resumed_prefix[-1]
            reporter.write(
                phase="resuming",
                status_ar=f"تم استئناف الترجمة من السطر {last_resumed.seq + 1}...",
                last_seq=last_resumed.seq,
                last_ts=last_resumed.time_bounds_ms,
                active_model=model,
            )

        stream = run_translation_batches(
            client=client,
            model_chain=model_chain,
            batch_size=max(10, cfg.batch_size),
            first_batch_size=max(6, cfg.first_batch_size),
            system_prompt=system_prompt,
            batch_meta=cfg.batch_metadata,
            cues=chained_remaining(),
            initial_history=resume_history,
            reporter=reporter,
            stats=stats,
        )

        for cue in stream:
            fh = _ensure_output_open()
            wrote_any = True
            fh.write(cue.to_srt_block(apply_rtl=True, strip_sdh=strip_sdh, polish_arabic=polish_arabic))
            fh.write("\n\n")
            fh.flush()

            reporter.write(
                phase="streaming",
                status_ar=f"جاري البث اللحظي (السطر {cue.seq})",
                last_seq=cue.seq,
                last_ts=cue.time_bounds_ms,
            )
    finally:
        if srt_out is not None:
            try:
                srt_out.close()
            except Exception:
                pass
        if not wrote_any and not resumed_prefix:
            partial_marker.unlink(missing_ok=True)
            try:
                if srt_path.is_file() and srt_path.stat().st_size == 0:
                    srt_path.unlink(missing_ok=True)
            except OSError:
                pass

    if not wrote_any:
        raise RuntimeError("لم يتم العثور على أي أسطر حوارية قابلة للترجمة في المسار المحدد.")

    partial_marker.unlink(missing_ok=True)
    fb_count = stats.get("untranslated_fallback_count", 0)
    if fb_count > 0:
        done_msg = f"اكتملت الترجمة ({fb_count} سطر بقي بنصه الأصلي للحفاظ على التزامن)"
    else:
        done_msg = "اكتملت ترجمة الحوار الصافي بالكامل ✓"
    write_ipc_atomic(
        ipc_path,
        {
            "last_seq": reporter.last_seq,
            "last_timestamp_millis": list(reporter.last_ts),
            "phase": "done",
            "status_ar": done_msg,
            "active_model": reporter.active_model,
            "wait_remaining": 0,
            "untranslated_fallback_count": fb_count,
        },
    )


def main() -> None:
    configure_utf8_stdio()
    logging.basicConfig(level=logging.INFO, format="[mpv-live-subtrans] %(levelname)s: %(message)s")
    cfg = parse_cli_config()
    if cfg.key_file:
        cfg.resolved_key_override = consume_key_file(cfg.key_file)
    redactor = attach_debug_file_logger(cfg.debug_log, explicit_secret=cfg.resolved_key_override)

    ipc_path = Path(cfg.ipc_path)
    ipc_path.parent.mkdir(parents=True, exist_ok=True)
    explicit_secret = cfg.resolved_key_override
    try:
        try:
            key, _, _ = resolve_api_credentials(
                cfg.base_url,
                cfg.model,
                cfg.conf_path,
                explicit_key=cfg.resolved_key_override,
            )
            if key:
                explicit_secret = key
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
        raise


if __name__ == "__main__":
    main()
