#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Unit & integration test suite for mpv-live-subtrans (Python 3.8+ standard library only).
Run with: python -m unittest discover -s tests -v
"""

from __future__ import annotations

import http.server
import io
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_DIR = REPO_ROOT / "scripts" / "llm-subtrans"
sys.path.insert(0, str(SCRIPT_DIR))

import subtrans  # noqa: E402


class SubtitleParserAndSDHTests(unittest.TestCase):
    def test_webvtt_short_timestamps_and_metadata_blocks(self) -> None:
        vtt = (
            "\ufeffWEBVTT\n"
            "Kind: captions\n"
            "Language: en\n\n"
            "NOTE Multiline comment\n"
            "should be ignored\n\n"
            "STYLE\n"
            "::cue { color: yellow; }\n\n"
            "00:05.20 --> 00:08.500 align:start position:10%\n"
            "[sighs] Hello there!\n\n"
            "00:09.000 --> 00:10.500\n"
            "♪ opening theme ♪\n\n"
            "00:11.000 --> 00:14.250\n"
            "DEXTER: Where are you?\n"
            "DEBRA: Right behind you."
        )
        raw_cues = subtrans.read_srt_vtt_stream(io.StringIO(vtt))
        cues = list(subtrans.filter_pure_dialogue_stream(raw_cues, strip_sdh=True))

        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0].seq, 1)
        self.assertEqual(cues[0].time_line, "00:00:05,200 --> 00:00:08,500")
        self.assertEqual(cues[0].text_lines, ["Hello there!"])
        self.assertEqual(cues[0].time_bounds_ms, (5200, 8500))

        self.assertEqual(cues[1].seq, 2)
        self.assertEqual(cues[1].text_lines, ["- Where are you?", "- Right behind you."])

    def test_ass_fallback_parser_and_unicode_scripts(self) -> None:
        ass = (
            "[Script Info]\n"
            "Title: Sample\n\n"
            "[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:01:06.00,0:01:08.00,Default,,0,0,0,,Привет, мир!\n"
            "Dialogue: 0,0:01:02.34,0:01:05.50,Default,,0,0,0,,{\\an8}{\\i1}Bonjour!{\\i0}\\N(whispers)\n"
        )
        with tempfile.TemporaryDirectory() as td:
            ass_path = Path(td) / "sample.ass"
            ass_path.write_text(ass, encoding="utf-8")
            cues = list(
                subtrans.filter_pure_dialogue_stream(
                    subtrans.read_external_subtitle(str(ass_path), ffmpeg_bin=None),
                    strip_sdh=True,
                )
            )

        self.assertEqual(len(cues), 2)
        # Sorted chronologically even though Dialogue lines were out of order
        self.assertEqual(cues[0].time_line, "00:01:02,340 --> 00:01:05,500")
        self.assertEqual(cues[0].pos_tag, "{\\an8}")
        self.assertEqual(cues[0].text_lines, ["<i>Bonjour!</i>"])
        self.assertTrue(cues[1].has_translatable_letters)

    def test_legacy_encodings_cp1256_and_utf16(self) -> None:
        arabic_srt = "1\n00:00:01,000 --> 00:00:03,000\nمرحباً بالعالم\n"
        decoded_1256 = subtrans.decode_subtitle_bytes(arabic_srt.encode("cp1256"))
        self.assertIn("مرحباً بالعالم", decoded_1256)

        decoded_u16 = subtrans.decode_subtitle_bytes(arabic_srt.encode("utf-16"))
        self.assertIn("مرحباً بالعالم", decoded_u16)

    def test_italic_balancing_and_rtl_formatting(self) -> None:
        cue = subtrans.DialogueCue(
            seq=4,
            time_line="00:00:10,000 --> 00:00:12,000",
            text_lines=["<i>مرحباً بك! [يتنهد]"],
            pos_tag="{\\an8}",
        )
        block = cue.to_srt_block(apply_rtl=True, strip_sdh=True)
        lines = block.splitlines()
        self.assertEqual(lines[0], "4")
        self.assertTrue(lines[2].startswith("{\\an8}\u200f<i>مرحباً بك!</i>"))


class NDJSONAndSecurityTests(unittest.TestCase):
    def test_ndjson_stream_chunk_splitting_and_code_fences(self) -> None:
        buf = subtrans.NDJSONStreamBuf()
        buf.put("```json\n{\"i\": 1, \"t\": \"السطر ")
        self.assertEqual(buf.pop_objects(flush_final=False), [])

        buf.put("الأول\"}\n{\"i\": \"2\", \"ar\": \"السطر\\nالثاني\"},\n```")
        objs = buf.pop_objects(flush_final=True)
        self.assertEqual(objs, [(1, ["السطر الأول"]), (2, ["السطر", "الثاني"])])

    def test_secret_redaction_in_debug_logger(self) -> None:
        secrets = [
            "AIzaSyDummySecretKey123456789",
            "AQ.Ab8RN6DummyTokenValue987654321",
            "sk-or-v1-abcdef0123456789abcdef",
            "sk-proj-xyz9876543210abcdef",
            "gsk_livekey1234567890abcdef",
            "myCustomSecretKey99",
        ]
        for s in secrets:
            redacted = subtrans.redact_secrets(f"Header Authorization: Bearer {s} | raw={s}", explicit_secret="myCustomSecretKey99")
            self.assertNotIn(s, redacted)
            self.assertIn("[REDACTED]", redacted)

        with tempfile.TemporaryDirectory() as td:
            log_file = Path(td) / "subtrans.debug.log"
            redactor = subtrans.attach_debug_file_logger(str(log_file), explicit_secret="CustomKey778899")
            self.assertIsNotNone(redactor)
            try:
                logging.info("Testing key AIzaSySecretKey000111222 and CustomKey778899")
                for h in list(logging.getLogger().handlers):
                    h.flush()
                    if isinstance(h, logging.FileHandler):
                        h.close()
                        logging.getLogger().removeHandler(h)
                content = log_file.read_text(encoding="utf-8")
                self.assertNotIn("AIzaSySecretKey000111222", content)
                self.assertNotIn("CustomKey778899", content)
                self.assertIn("[REDACTED]", content)
            finally:
                for h in list(logging.getLogger().handlers):
                    if isinstance(h, logging.FileHandler):
                        h.close()
                        logging.getLogger().removeHandler(h)

    def test_provider_credential_resolution_and_error_cleaning(self) -> None:
        raw_err = '[{"error": {"code": 400, "message": "API key not valid.\\nPlease pass a valid key."}}]'
        clean = subtrans.extract_clean_api_error(raw_err)
        self.assertNotIn("{", clean)
        self.assertNotIn("\n", clean)
        self.assertIn("API key not valid", clean)

        saved_env = os.environ.copy()
        try:
            for k in (
                "LLM_SUBTRANS_API_KEY",
                "OPENAI_API_KEY",
                "GEMINI_API_KEY",
                "GOOGLE_API_KEY",
                "OPENROUTER_API_KEY",
                "DEEPSEEK_API_KEY",
                "GROQ_API_KEY",
            ):
                os.environ.pop(k, None)

            os.environ["GEMINI_API_KEY"] = '"AIzaSyTestKey123456"'
            key, base, model = subtrans.resolve_api_credentials("", "")
            self.assertEqual(key, "AIzaSyTestKey123456")
            self.assertIn("generativelanguage.googleapis.com", base)
            self.assertEqual(model, "gemini-3-flash-preview")

            os.environ.pop("GEMINI_API_KEY", None)
            os.environ["OPENAI_API_KEY"] = "sk-proj-testkey123456"
            _, base, model = subtrans.resolve_api_credentials("", "")
            self.assertEqual(base, "https://api.openai.com/v1")
            self.assertEqual(model, "gpt-4o-mini")

            os.environ.pop("OPENAI_API_KEY", None)
            key, base, model = subtrans.resolve_api_credentials("http://localhost:11434/v1", "qwen2.5:7b")
            self.assertEqual(key, "local")
            self.assertEqual(model, "qwen2.5:7b")

            # Verify env precedence matches main.lua: GEMINI_API_KEY wins over OPENAI_API_KEY
            os.environ["OPENAI_API_KEY"] = "sk-proj-testkey123456"
            os.environ["GEMINI_API_KEY"] = "AIzaSyGeminiWins999"
            key, base, model = subtrans.resolve_api_credentials("", "")
            self.assertEqual(key, "AIzaSyGeminiWins999")
            self.assertIn("generativelanguage.googleapis.com", base)
            self.assertEqual(model, "gemini-3-flash-preview")

            # Verify ephemeral --key-file reading & immediate deletion
            with tempfile.TemporaryDirectory() as td:
                kf = Path(td) / "ephemeral.key"
                kf.write_text('"AIzaSyEphemeralKey123"', encoding="utf-8")
                self.assertEqual(subtrans.consume_key_file(str(kf)), "AIzaSyEphemeralKey123")
                self.assertFalse(kf.exists(), "Ephemeral key file must be deleted immediately after read!")

            # Verify reading api_key directly from --conf-path (prevents mpv --log-file env leaks)
            with tempfile.TemporaryDirectory() as td:
                conf_p = Path(td) / "llm_subtrans.conf"
                conf_p.write_text("# comment\napi_key=\"AIzaSyFromConfFile999\"\n", encoding="utf-8")
                key, base, model = subtrans.resolve_api_credentials("", "", conf_path=str(conf_p))
                self.assertEqual(key, "AIzaSyFromConfFile999")
                self.assertIn("generativelanguage.googleapis.com", base)
        finally:
            os.environ.clear()
            os.environ.update(saved_env)


class StreamingPipelineAndResumeTests(unittest.TestCase):
    def test_smart_resume_arabic_and_non_arabic(self) -> None:
        src = [
            subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:02,000", ["Hello!"]),
            subtrans.DialogueCue(2, "00:00:03,000 --> 00:00:04,000", ["How are you?"]),
            subtrans.DialogueCue(3, "00:00:05,000 --> 00:00:06,000", ["Goodbye!"]),
        ]
        # Cue 1 translated into Spanish, Cue 2 was untranslated English safety-net fallback
        existing_es = [
            subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:02,000", ["¡Hola!"]),
            subtrans.DialogueCue(2, "00:00:03,000 --> 00:00:04,000", ["How are you?"]),
        ]
        prefix, history, rem = subtrans.match_resumable_prefix(iter(src), existing_es, target_is_arabic=False)
        self.assertEqual(len(prefix), 1)
        self.assertEqual(len(history), 1)
        rem_list = list(rem)
        self.assertEqual([c.seq for c in rem_list], [2, 3])

    def test_e2e_sse_smart_resume_and_missing_cue_micropatch(self) -> None:
        request_counter = {"calls": 0}

        class MockSSEHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                request_counter["calls"] += 1
                call_no = request_counter["calls"]
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                user_msg = body["messages"][-1]["content"]
                ndjson_part = user_msg.split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in ndjson_part.strip().splitlines()]

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()

                for item in items:
                    # Simulate LLM accidentally skipping cue #3 on the primary batch call;
                    # the micro-patch call (call_no == 2) will recover cue #3!
                    if call_no == 1 and item["i"] == 3 and len(items) > 1:
                        continue
                    out_obj = json.dumps({"i": item["i"], "t": f"ترجمة السطر {item['i']}"}, ensure_ascii=False)
                    chunk = {"choices": [{"delta": {"content": out_obj + "\n"}, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockSSEHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                src_srt = td_p / "episode.srt"
                src_srt.write_text(
                    "1\n00:00:01,000 --> 00:00:02,500\nLine one.\n\n"
                    "2\n00:00:03,000 --> 00:00:04,000\n[door slams]\n\n"
                    "3\n00:00:05,000 --> 00:00:06,500\nLine two.\n\n"
                    "4\n00:00:07,000 --> 00:00:08,500\nLine three (dropped then patched).\n\n"
                    "5\n00:00:09,000 --> 00:00:10,500\nLine four.\n",
                    encoding="utf-8",
                )
                out_srt = td_p / "episode.ar.srt"
                ipc_p = td_p / ".episode.abcd1234.progress"
                dbg_p = td_p / "subtrans.debug.log"

                # Pre-populate cue 1 to test Smart Resume simultaneously
                out_srt.write_text(
                    "1\n00:00:01,000 --> 00:00:02,500\n\u200fالسطر الأول المحفوظ\n\n",
                    encoding="utf-8-sig",
                )

                env = os.environ.copy()
                for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY"):
                    env.pop(k, None)

                cmd = [
                    sys.executable,
                    str(SCRIPT_DIR / "subtrans.py"),
                    "--base-url", f"http://127.0.0.1:{port}/v1",
                    "--model", "mock-model",
                    "--subtitle-url", str(src_srt),
                    "--output-path", str(out_srt),
                    "--ipc-path", str(ipc_p),
                    "--strip-sdh", "yes",
                    "--debug-log", str(dbg_p),
                ]
                res = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=15)
                self.assertEqual(res.returncode, 0, res.stderr)

                # Call 1 = main batch (skipped cue 3), Call 2 = micro-patch for cue 3
                self.assertEqual(request_counter["calls"], 2)

                cues = subtrans.load_existing_translated_cues(out_srt)
                self.assertEqual(len(cues), 4)
                self.assertIn("المحفوظ", cues[0].text_lines[0])
                self.assertIn("ترجمة السطر 2", cues[1].text_lines[0])
                self.assertIn("ترجمة السطر 3", cues[2].text_lines[0])
                self.assertIn("ترجمة السطر 4", cues[3].text_lines[0])
                self.assertFalse(ipc_p.with_suffix(".partial").exists())
                self.assertTrue(dbg_p.is_file())
        finally:
            server.shutdown()
            server.server_close()

    def test_circuit_breaker_temporary_cooldown_vs_permanent_404(self) -> None:
        class FakeClient:
            def __init__(self, responses):
                self.responses = list(responses)
                self.calls = []

            def stream_chat(self, model, messages, fast_first_batch=False, reporter=None):
                self.calls.append(model)
                action = self.responses.pop(0)
                if isinstance(action, Exception):
                    raise action
                yield action, "stop"

        exhausted = set()
        cooldowns = {}
        msgs = [{"role": "user", "content": "hi"}]

        # 1. Primary hits transient 503 -> rotates to backup and places primary in cooldown (NOT exhausted!)
        client = FakeClient([
            subtrans.RateLimitOrTransientError("HTTP 503 overloaded", code=503),
            '{"i": 1, "t": "تم"}\n',
            '{"i": 2, "t": "حسناً"}\n',
        ])
        out1 = list(subtrans.stream_ndjson_with_patience(
            client, ["primary", "backup"], exhausted, msgs,
            cooldown_models=cooldowns, transient_cooldown_secs=0.05,
        ))
        self.assertEqual(out1[0][2], "backup")
        self.assertNotIn("primary", exhausted)
        self.assertIn("primary", cooldowns)

        # 2. Simulate cooldown expiry -> primary is eligible again and succeeds
        cooldowns["primary"] = 0.0
        out2 = list(subtrans.stream_ndjson_with_patience(
            client, ["primary", "backup"], exhausted, msgs,
            cooldown_models=cooldowns, transient_cooldown_secs=0.05,
        ))
        self.assertEqual(out2[0][2], "primary")
        self.assertNotIn("primary", cooldowns)

        # 3. 404 permanently adds model to exhausted_models
        client404 = FakeClient([
            subtrans.RateLimitOrTransientError("HTTP 404 missing", code=404, daily_quota_exhausted=True),
            '{"i": 3, "t": "بديل"}\n',
        ])
        out3 = list(subtrans.stream_ndjson_with_patience(
            client404, ["dead-model", "backup"], exhausted, msgs,
            cooldown_models=cooldowns,
        ))
        self.assertEqual(out3[0][2], "backup")
        self.assertIn("dead-model", exhausted)

    def test_no_empty_srt_or_partial_left_on_early_api_error(self) -> None:
        class FailingHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error": {"message": "Invalid API key"}}')

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FailingHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                src_srt = td_p / "ep.srt"
                src_srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello.\n", encoding="utf-8")
                out_srt = td_p / "ep.ar.srt"
                ipc_p = td_p / ".ep.11112222.progress"

                cmd = [
                    sys.executable,
                    str(SCRIPT_DIR / "subtrans.py"),
                    "--base-url", f"http://127.0.0.1:{port}/v1",
                    "--model", "bad-key-test",
                    "--subtitle-url", str(src_srt),
                    "--output-path", str(out_srt),
                    "--ipc-path", str(ipc_p),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=15)
                self.assertNotEqual(res.returncode, 0)
                self.assertFalse(out_srt.exists(), "0-byte .ar.srt must NOT be left on early error!")
                self.assertFalse(ipc_p.with_suffix(".partial").exists(), ".partial must NOT be left on early error!")
        finally:
            server.shutdown()
            server.server_close()

    def test_untranslated_fallback_count_reported_when_micropatch_fails(self) -> None:
        class DropCueHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                ndjson_part = body["messages"][-1]["content"].split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in ndjson_part.strip().splitlines()]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                for item in items:
                    if item["i"] == 2:
                        continue  # Drop cue 2 in both primary and micro-patch requests
                    out_obj = json.dumps({"i": item["i"], "t": f"مترجم {item['i']}"}, ensure_ascii=False)
                    chunk = {"choices": [{"delta": {"content": out_obj + "\n"}, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), DropCueHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                src_srt = td_p / "drop.srt"
                src_srt.write_text(
                    "1\n00:00:01,000 --> 00:00:02,000\nOne.\n\n"
                    "2\n00:00:03,000 --> 00:00:04,000\nTwo.\n\n"
                    "3\n00:00:05,000 --> 00:00:06,000\nThree.\n",
                    encoding="utf-8",
                )
                out_srt = td_p / "drop.ar.srt"
                ipc_p = td_p / ".drop.33334444.progress"
                cmd = [
                    sys.executable,
                    str(SCRIPT_DIR / "subtrans.py"),
                    "--base-url", f"http://127.0.0.1:{port}/v1",
                    "--model", "mock",
                    "--subtitle-url", str(src_srt),
                    "--output-path", str(out_srt),
                    "--ipc-path", str(ipc_p),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=20)
                self.assertEqual(res.returncode, 0, res.stderr)
                state = json.loads(ipc_p.read_text(encoding="utf-8"))
                self.assertEqual(state["phase"], "done")
                self.assertEqual(state["untranslated_fallback_count"], 1)
                self.assertIn("1", state["status_ar"])
        finally:
            server.shutdown()
            server.server_close()

    def test_smart_resume_handles_truncated_partial_tail(self) -> None:
        src = [
            subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:02,000", ["First."]),
            subtrans.DialogueCue(2, "00:00:03,000 --> 00:00:04,000", ["Second."]),
            subtrans.DialogueCue(3, "00:00:05,000 --> 00:00:06,000", ["Third."]),
        ]
        truncated_srt = "1\n00:00:01,000 --> 00:00:02,000\n\u200fالأول.\n\n2\n00:00:03,000 -->"
        parsed = list(subtrans.read_srt_vtt_stream(io.StringIO(truncated_srt)))
        prefix, _, rem = subtrans.match_resumable_prefix(iter(src), parsed, target_is_arabic=True)
        self.assertEqual(len(prefix), 1)
        self.assertEqual([c.seq for c in rem], [2, 3])


class V104FeatureTests(unittest.TestCase):
    def test_system_prompt_dynamic_language_and_arabic_punctuation(self) -> None:
        ar_prompt = subtrans.build_system_prompt("Natural Cinematic Modern Standard Arabic", "")
        self.assertIn("escaped internal quotes", ar_prompt)
        self.assertIn("≤ 42 chars", ar_prompt)
        self.assertIn("؟", ar_prompt)
        self.assertIn("،", ar_prompt)
        self.assertNotIn("Modern Standard Arabic", subtrans.SYSTEM_PROMPT_TEMPLATE)

        es_prompt = subtrans.build_system_prompt("Spanish", "")
        self.assertIn("Spanish", es_prompt)
        self.assertNotIn("؟", es_prompt)
        self.assertNotIn("[يتنهد]", es_prompt)

    def test_context_window_uses_twelve_cues(self) -> None:
        self.assertEqual(subtrans.CONTEXT_WINDOW, 12)
        history = [
            (
                subtrans.DialogueCue(i, "00:00:01,000 --> 00:00:02,000", [f"src {i}"]),
                subtrans.DialogueCue(i, "00:00:01,000 --> 00:00:02,000", [f"dst {i}"]),
            )
            for i in range(1, 20)
        ]
        ctx = subtrans.build_context_section(history)
        self.assertNotIn("[7]", ctx)
        self.assertIn("[8]", ctx)
        self.assertIn("[19]", ctx)

    def test_ass_vector_drawing_filtered_in_both_parsers_and_raw_mode(self) -> None:
        ass = (
            "[Script Info]\nScriptType: v4.00+\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Hello there, Captain.\n"
            "Dialogue: 1,0:00:01.00,0:00:03.00,Sign,,0,0,0,,{\\pos(10,10)\\p1}m 0 0 l 100 0 100 100 0 100{\\p0}\n"
            "Dialogue: 0,0:00:04.00,0:00:06.00,Sign,,0,0,0,,{\\an8}Tokyo Station\n"
        )
        built_in = list(subtrans.parse_ass_ssa_fallback(ass))
        self.assertEqual(len(built_in), 2)
        self.assertEqual(built_in[0].text_lines, ["Hello there, Captain."])
        self.assertEqual(built_in[1].text_lines, ["{\\an8}Tokyo Station"])

        # ffmpeg-converted SRT loses {\p1} and leaves `{\an8}m 0 0 l 100 0 100 100 0 100`
        ff_srt = (
            "1\n00:00:01,000 --> 00:00:03,000\n<font size=\"20\">{\\an8}m 0 0 l 100 0 100 100 0 100</font>\n\n"
            "2\n00:00:04,000 --> 00:00:06,000\n<font size=\"20\">Tokyo Station</font>\n"
        )
        filtered = list(
            subtrans.filter_pure_dialogue_stream(subtrans.read_srt_vtt_stream(io.StringIO(ff_srt)), strip_sdh=False)
        )
        self.assertEqual(len(filtered), 1)
        self.assertIn("Tokyo Station", filtered[0].text_lines[0])

    def test_polish_arabic_conservative_rules(self) -> None:
        self.assertEqual(
            subtrans.polish_arabic_lines(["كيف حالك? حسنا, سآتي."]),
            ["كيف حالك؟ حسنا، سآتي"],
        )
        # Ellipsis, decimals, HTML tags, and URLs remain untouched
        self.assertEqual(
            subtrans.polish_arabic_lines(["<i>انتظر يا صديقي...</i>"]),
            ["<i>انتظر يا صديقي...</i>"],
        )
        self.assertEqual(
            subtrans.polish_arabic_lines(["<i>انتهى الأمر.</i>"]),
            ["<i>انتهى الأمر</i>"],
        )
        self.assertEqual(
            subtrans.polish_arabic_lines(["النسبة 3.5 والموقع https://example.com?a=1,2"]),
            ["النسبة 3.5 والموقع https://example.com?a=1,2"],
        )
        # Two-speaker dash normalization
        self.assertEqual(
            subtrans.polish_arabic_lines(["-أهلاً.", "<i>-مرحباً.</i>"]),
            ["- أهلاً.", "<i>- مرحباً</i>"],
        )

    def test_http_external_subtitle_extensionless_and_guards(self) -> None:
        class MockSubHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/sub/12345":
                    payload = "1\n00:00:01,000 --> 00:00:03,000\nHello from HTTP!\n".encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(payload)
                elif self.path == "/sub/anime":
                    payload = (
                        "[Script Info]\nScriptType: v4.00+\n\n[Events]\n"
                        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                        "Dialogue: 0,0:00:02.00,0:00:04.00,Default,,0,0,0,,Anime line\n"
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(payload)
                elif self.path == "/sub/html":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"<!DOCTYPE html><html><body>Error</body></html>")
                elif self.path == "/sub/huge":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(subtrans.MAX_HTTP_SUB_BYTES + 10))
                    self.end_headers()
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockSubHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            srt_cues = list(subtrans.read_external_subtitle(f"http://127.0.0.1:{port}/sub/12345", None))
            self.assertEqual(len(srt_cues), 1)
            self.assertEqual(srt_cues[0].text_lines, ["Hello from HTTP!"])

            ass_cues = list(subtrans.read_external_subtitle(f"http://127.0.0.1:{port}/sub/anime", None))
            self.assertEqual(len(ass_cues), 1)
            self.assertEqual(ass_cues[0].text_lines, ["Anime line"])

            with self.assertRaises(RuntimeError):
                list(subtrans.read_external_subtitle(f"http://127.0.0.1:{port}/sub/html", None))

            with self.assertRaises(RuntimeError):
                list(subtrans.read_external_subtitle(f"http://127.0.0.1:{port}/sub/huge", None))
        finally:
            server.shutdown()
            server.server_close()

    def test_http_external_subtitle_blocks_non_http_redirect(self) -> None:
        class RedirectHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(302)
                self.send_header("Location", "file:///etc/passwd")
                self.end_headers()

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with self.assertRaises(RuntimeError) as ctx:
                list(subtrans.read_external_subtitle(f"http://127.0.0.1:{port}/redir", None))
            self.assertIn("بروتوكول غير مدعوم", str(ctx.exception))
        finally:
            server.shutdown()
            server.server_close()

    def test_polish_arabic_does_not_touch_non_arabic_or_double_dots(self) -> None:
        self.assertEqual(subtrans.polish_arabic_lines(["Wait, what? Really."]), ["Wait, what? Really."])
        self.assertEqual(subtrans.polish_arabic_lines(["انتظر.."]), ["انتظر.."])
        self.assertEqual(subtrans.polish_arabic_lines(["--- مرحباً"]), ["--- مرحباً"])

    def test_version_user_agent_and_ipc_panic_redaction(self) -> None:
        self.assertEqual(subtrans.USER_AGENT, f"mpv-live-subtrans/{subtrans.VERSION}")
        secret = "TEST-SECRET-TOKEN-99887766"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ipc_path = tmp_path / "ipc.json"
            key_file = tmp_path / "key.tmp"
            key_file.write_text(secret, encoding="utf-8")
            cfg = subtrans.CLIConfig(
                model="test-model",
                fallback_models="",
                base_url="http://127.0.0.1:9999/v1",
                ffmpeg_bin="",
                video_url="dummy.mkv",
                sub_track_id=1,
                ff_index=-1,
                subtitle_url="",
                dest_lang="ar",
                batch_size=10,
                first_batch_size=5,
                output_path=str(tmp_path / "out.ar.srt"),
                ipc_path=str(ipc_path),
                extra_prompt="",
                strip_sdh="yes",
                force_restart=False,
                debug_log="",
                conf_path="",
                key_file=str(key_file),
                polish_arabic="yes",
            )
            orig_parse = subtrans.parse_cli_config
            orig_run = subtrans.run_pipeline
            subtrans.parse_cli_config = lambda: cfg
            subtrans.run_pipeline = lambda *_a, **_kw: (_ for _ in ()).throw(
                RuntimeError(f"provider failed with token {secret}")
            )
            try:
                with self.assertRaises(RuntimeError):
                    subtrans.main()
            finally:
                subtrans.parse_cli_config = orig_parse
                subtrans.run_pipeline = orig_run

            self.assertFalse(key_file.exists())
            self.assertTrue(ipc_path.exists())
            data = json.loads(ipc_path.read_text(encoding="utf-8"))
            self.assertIn("panic", data)
            self.assertNotIn(secret, data["panic"])
            self.assertIn("[REDACTED]", data["panic"])


if __name__ == "__main__":
    unittest.main()
