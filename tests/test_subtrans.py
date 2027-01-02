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
        self.assertEqual(lines[2], "{\\an8}\u202b\u200f<i>مرحباً بك!</i>\u202c")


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
        restored, fb = subtrans.match_resumable_any_order(src, existing_es, target_is_arabic=False)
        self.assertEqual(sorted(restored.keys()), [1])
        self.assertEqual(fb, set())
        rem_seqs = [c.seq for c in src if c.seq not in restored]
        self.assertEqual(rem_seqs, [2, 3])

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
        restored, _ = subtrans.match_resumable_any_order(src, parsed, target_is_arabic=True)
        self.assertEqual(sorted(restored.keys()), [1])
        self.assertEqual([c.seq for c in src if c.seq not in restored], [2, 3])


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
                with self.assertRaises(SystemExit) as cm:
                    subtrans.main()
                self.assertEqual(cm.exception.code, 1)
            finally:
                subtrans.parse_cli_config = orig_parse
                subtrans.run_pipeline = orig_run

            self.assertFalse(key_file.exists())
            self.assertTrue(ipc_path.exists())
            data = json.loads(ipc_path.read_text(encoding="utf-8"))
            self.assertIn("panic", data)
            self.assertNotIn(secret, data["panic"])
            self.assertIn("[REDACTED]", data["panic"])


class V200FeatureAndAuditTests(unittest.TestCase):
    def test_traceback_secret_redaction_in_debug_log_H1(self) -> None:
        custom_secret = "CustomSuperSecretToken887766"
        gemini_secret = "AIzaSySuperSecretKey1234567890"
        or_secret = "sk-or-v1-abcdef0123456789abcdef"
        with tempfile.TemporaryDirectory() as td:
            log_file = Path(td) / "subtrans.debug.log"
            redactor = subtrans.attach_debug_file_logger(str(log_file), explicit_secret=custom_secret)
            self.assertIsNotNone(redactor)
            try:
                try:
                    raise RuntimeError(f"Auth failed for {custom_secret}, {gemini_secret}, and {or_secret}")
                except RuntimeError:
                    logging.exception("Fatal exception during test")
            finally:
                for h in list(logging.getLogger().handlers):
                    h.flush()
                    if isinstance(h, logging.FileHandler):
                        h.close()
                        logging.getLogger().removeHandler(h)

            text = log_file.read_text(encoding="utf-8")
            self.assertIn("Traceback (most recent call last):", text)
            self.assertNotIn(custom_secret, text)
            self.assertNotIn(gemini_secret, text)
            self.assertNotIn(or_secret, text)
            self.assertIn("[REDACTED]", text)

    def test_smart_legacy_encodings_cp1252_vs_cp1256_and_bomless_utf16_H3(self) -> None:
        # Even-length and odd-length Windows-1252 European/English strings
        cp1252_samples = [
            "Café",
            "España",
            "Résumé",
            "Größe",
            "São Paulo",
            "It\u2019s naïve, Señor!",
            "1\n00:00:01,000 --> 00:00:03,000\nCafé en España — São Paulo.\n",
        ]
        for s in cp1252_samples:
            decoded = subtrans.decode_subtitle_bytes(s.encode("cp1252"))
            self.assertEqual(decoded, s, f"Failed cp1252 sample (len={len(s.encode('cp1252'))}): {s!r}")

        # Even-length and odd-length Windows-1256 Arabic strings
        cp1256_samples = [
            "مرحبا",
            "في البيت",
            "1\n00:00:01,000 --> 00:00:03,000\nأهلاً وسهلاً بكم جميعاً\n",
        ]
        for s in cp1256_samples:
            decoded = subtrans.decode_subtitle_bytes(s.encode("cp1256"))
            self.assertEqual(decoded, s, f"Failed cp1256 sample (len={len(s.encode('cp1256'))}): {s!r}")

        # UTF-16 with BOM and BOM-less UTF-16 LE / BE
        u16_sample = "1\n00:00:01,000 --> 00:00:03,000\nHello Café!\n"
        self.assertEqual(subtrans.decode_subtitle_bytes(u16_sample.encode("utf-16")), u16_sample)
        self.assertEqual(subtrans.decode_subtitle_bytes(u16_sample.encode("utf-16-le")), u16_sample)
        self.assertEqual(subtrans.decode_subtitle_bytes(u16_sample.encode("utf-16-be")), u16_sample)

    def test_seek_aware_priority_backfill_and_sparse_checkpoint(self) -> None:
        batch_orders = []

        class SeekSSEHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                ndjson_part = body["messages"][-1]["content"].split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in ndjson_part.strip().splitlines()]
                batch_orders.append([it["i"] for it in items])

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                for it in items:
                    out_obj = json.dumps({"i": it["i"], "t": f"سطر مترجم {it['i']}"}, ensure_ascii=False)
                    chunk = {"choices": [{"delta": {"content": out_obj + "\n"}, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SeekSSEHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                blocks = []
                for idx in range(1, 11):
                    s_sec = idx * 10
                    e_sec = s_sec + 4
                    blocks.append(
                        f"{idx}\n00:{s_sec // 60:02d}:{s_sec % 60:02d},000 --> "
                        f"00:{e_sec // 60:02d}:{e_sec % 60:02d},000\nDialogue line number {idx}.\n"
                    )
                src_srt = td_p / "movie.srt"
                src_srt.write_text("\n".join(blocks), encoding="utf-8")
                out_srt = td_p / "movie.ar.srt"
                ipc_p = td_p / ".movie.run_1.progress"
                ckpt_p = td_p / ".movie.srt.partial"

                # Viewer is at 01:02 (62,000 ms) -> cue #6 (01:00 -> 01:04) must translate FIRST,
                # followed by backfill of cues #1..#5!
                cmd = [
                    sys.executable,
                    str(SCRIPT_DIR / "subtrans.py"),
                    "--base-url", f"http://127.0.0.1:{port}/v1",
                    "--model", "seek-mock",
                    "--subtitle-url", str(src_srt),
                    "--output-path", str(out_srt),
                    "--ipc-path", str(ipc_p),
                    "--checkpoint-path", str(ckpt_p),
                    "--start-time-ms", "62000",
                    "--first-batch-size", "6",
                    "--batch-size", "6",
                ]
                res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=20)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(batch_orders[0], [6, 7, 8, 9, 10], "Must translate from seek position forward first!")
                self.assertEqual(batch_orders[1], [1, 2, 3, 4, 5], "Must backfill earlier scenes automatically!")
                self.assertFalse(ckpt_p.exists())

                final_cues = subtrans.load_existing_translated_cues(out_srt)
                self.assertEqual(len(final_cues), 10)
                for idx, cue in enumerate(final_cues, start=1):
                    self.assertIn(f"سطر مترجم {idx}", cue.text_lines[0])
        finally:
            server.shutdown()
            server.server_close()

    def test_zero_call_folder_glossary_shared_across_episodes(self) -> None:
        prompts_seen = []

        class GlossarySSEHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                user_msg = body["messages"][-1]["content"]
                prompts_seen.append(user_msg)
                ndjson_part = user_msg.split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in ndjson_part.strip().splitlines()]

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                for it in items:
                    payload = {"i": it["i"], "t": "مرحباً يا إيفلين"}
                    if len(prompts_seen) == 1 and it["i"] == 1:
                        payload["g"] = {"Evelyn": "إيفلين (مؤنث)"}
                    out_obj = json.dumps(payload, ensure_ascii=False)
                    chunk = {"choices": [{"delta": {"content": out_obj + "\n"}, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GlossarySSEHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                series_dir = td_p / "Dexter_S01"
                cache_dir = td_p / "cache"
                series_dir.mkdir()
                cache_dir.mkdir()

                ep1_srt = series_dir / "S01E01.srt"
                ep2_srt = series_dir / "S01E02.srt"
                ep1_srt.write_text("1\n00:00:01,000 --> 00:00:03,000\nHello Evelyn!\n", encoding="utf-8")
                ep2_srt.write_text("1\n00:00:01,000 --> 00:00:03,000\nEvelyn is back.\n", encoding="utf-8")

                for idx, (vid_name, sub_p) in enumerate([("S01E01.mkv", ep1_srt), ("S01E02.mkv", ep2_srt)], start=1):
                    cmd = [
                        sys.executable,
                        str(SCRIPT_DIR / "subtrans.py"),
                        "--base-url", f"http://127.0.0.1:{port}/v1",
                        "--model", "gloss-mock",
                        "--video-url", str(series_dir / vid_name),
                        "--subtitle-url", str(sub_p),
                        "--output-path", str(series_dir / f"S01E0{idx}.ar.srt"),
                        "--ipc-path", str(cache_dir / f".ep{idx}.progress"),
                        "--glossary-scope", "folder",
                    ]
                    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=20)
                    self.assertEqual(res.returncode, 0, res.stderr)

                self.assertEqual(len(prompts_seen), 2)
                self.assertIn("Evelyn => إيفلين (مؤنث)", prompts_seen[1])
                # Series directory must have zero `.json` clutter
                self.assertEqual(list(series_dir.glob("*.json")), [])
                self.assertEqual(len(list(cache_dir.glob(".glossary_*.json"))), 1)
        finally:
            server.shutdown()
            server.server_close()

    def test_native_ass_anime_mode_preserves_styles_pos_and_drawings(self) -> None:
        llm_seen_items = []

        class AssSSEHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                ndjson_part = body["messages"][-1]["content"].split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in ndjson_part.strip().splitlines()]
                llm_seen_items.extend(items)

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                translations = {
                    1: "أكاديمية طوكيو",
                    2: "<i>صباح الخير جميعاً!</i>",
                }
                for it in items:
                    out_obj = json.dumps({"i": it["i"], "t": translations.get(it["i"], "مترجم")}, ensure_ascii=False)
                    chunk = {"choices": [{"delta": {"content": out_obj + "\n"}, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), AssSSEHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                src_ass = td_p / "anime_ep01.ass"
                src_ass.write_text(
                    "[Script Info]\n"
                    "ScriptType: v4.00+\n"
                    "PlayResX: 1920\n"
                    "PlayResY: 1080\n\n"
                    "[V4+ Styles]\n"
                    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
                    "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                    "Alignment, MarginL, MarginR, MarginV, Encoding\n"
                    "Style: Default,Open Sans,62,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,30,0\n"
                    "Style: SignTop,Impact,50,&H0000FFFF,&H000000FF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,2,0,8,10,10,20,0\n\n"
                    "[Events]\n"
                    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                    "Dialogue: 1,0:00:01.00,0:00:04.00,SignTop,,0,0,0,,{\\pos(960,120)\\p1}m 0 0 l 200 0 200 60 0 60{\\p0}\n"
                    "Dialogue: 2,0:00:01.00,0:00:04.00,SignTop,,0,0,0,,{\\pos(960,120)\\fad(150,150)}Tokyo Academy\n"
                    "Dialogue: 0,0:00:05.00,0:00:06.50,Default,,0,0,0,,[door slams]\n"
                    "Dialogue: 0,0:00:07.00,0:00:10.00,Default,Sakura,0,0,0,,{\\i1}Good morning, everyone!{\\i0}\n",
                    encoding="utf-8",
                )
                out_ass = td_p / "anime_ep01.ar.ass"
                ipc_p = td_p / ".anime.progress"

                cmd = [
                    sys.executable,
                    str(SCRIPT_DIR / "subtrans.py"),
                    "--base-url", f"http://127.0.0.1:{port}/v1",
                    "--model", "anime-mock",
                    "--subtitle-url", str(src_ass),
                    "--output-path", str(out_ass),
                    "--output-format", "auto",
                    "--ass-arabic-font", "Cairo",
                    "--ipc-path", str(ipc_p),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=20)
                self.assertEqual(res.returncode, 0, res.stderr)

                # Vector drawing (\p1) and SDH ([door slams]) must NOT be sent to the LLM!
                self.assertEqual(len(llm_seen_items), 2)
                rendered = out_ass.read_text(encoding="utf-8-sig")
                self.assertIn("PlayResX: 1920", rendered)
                # Default dialogue style gets `Cairo` and Encoding upgraded 0 -> -1 (libass full Unicode BiDi);
                # SignTop keeps `Impact` and Encoding upgraded 0 -> -1
                self.assertIn("Style: Default,Cairo,62,", rendered)
                self.assertTrue(any(ln.startswith("Style: Default,") and ln.endswith(",-1") for ln in rendered.splitlines()))
                self.assertIn("Style: SignTop,Impact,50,", rendered)
                self.assertTrue(any(ln.startswith("Style: SignTop,") and ln.endswith(",-1") for ln in rendered.splitlines()))
                # Vector sign background box preserved intact
                self.assertIn("m 0 0 l 200 0 200 60 0 60", rendered)
                # Sign position & fade preserved on translated Arabic sign
                self.assertIn("{\\pos(960,120)\\fad(150,150)}\u202b\u200fأكاديمية طوكيو\u202c", rendered)
                # Italics restored to ASS {\i1}...{\i0} with RLE+RLM...PDF cleanly inside full-line tags
                self.assertIn(r"{\i1}" + subtrans.RLE + subtrans.RLM + "صباح الخير جميعاً!" + subtrans.PDF + r"{\i0}", rendered)
        finally:
            server.shutdown()
            server.server_close()

    def test_fast_429_rpm_rotation_bad_ndjson_rotation_and_cooldown_wait_M3_M6(self) -> None:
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

        msgs = [{"role": "user", "content": "hi"}]

        # 1. 429 RPM on primary with backup available -> rotates IMMEDIATELY on 1st attempt without sleeping!
        exhausted: set[str] = set()
        cooldowns: dict[str, float] = {}
        c1 = FakeClient([
            subtrans.RateLimitOrTransientError("HTTP 429 RPM", retry_after=45.0, code=429, daily_quota_exhausted=False),
            '{"i": 1, "t": "فوري"}\n',
        ])
        out1 = list(subtrans.stream_ndjson_with_patience(
            c1, ["primary", "backup"], exhausted, msgs,
            cooldown_models=cooldowns, expected_ids={1},
        ))
        self.assertEqual(c1.calls, ["primary", "backup"])
        self.assertEqual(out1[0][2], "backup")
        self.assertIn("primary", cooldowns)
        self.assertNotIn("primary", exhausted)

        # 2. Primary returns non-matching NDJSON IDs (`{"i": 999}`) -> rotates cleanly to backup!
        exhausted2: set[str] = set()
        cooldowns2: dict[str, float] = {}
        c2 = FakeClient([
            '{"i": 999, "t": "معرف خاطئ"}\n',
            '{"i": 5, "t": "معرف صحيح"}\n',
        ])
        out2 = list(subtrans.stream_ndjson_with_patience(
            c2, ["hallucinating-model", "backup"], exhausted2, msgs,
            cooldown_models=cooldowns2, transient_cooldown_secs=0.05, expected_ids={5},
        ))
        self.assertEqual(c2.calls, ["hallucinating-model", "backup"])
        self.assertEqual(out2[0][0], 5)
        self.assertEqual(out2[0][2], "backup")

    def test_source_overwrite_guard_backup_and_ffmpeg_only_ext_M1_M4(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src_srt = td_p / "ep.en.srt"
            src_srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello.\n", encoding="utf-8")
            ipc_p = td_p / "cache" / ".ep.progress"

            # M1: output_path == subtitle_url must fail immediately without touching source file
            cfg = subtrans.CLIConfig(
                model="m", fallback_models="", base_url="http://127.0.0.1:11434/v1",
                ffmpeg_bin="", video_url="", sub_track_id=0, ff_index=-1,
                subtitle_url=str(src_srt), dest_lang="en", batch_size=10, first_batch_size=5,
                output_path=str(src_srt), ipc_path=str(ipc_p), extra_prompt="",
                strip_sdh="yes", force_restart=True,
            )
            with self.assertRaises(RuntimeError) as ctx:
                subtrans.run_pipeline(cfg, ipc_p)
            self.assertIn("المصدر نفسه", str(ctx.exception))
            self.assertIn("Hello.", src_srt.read_text(encoding="utf-8"))

            # M4: .smi / .ttml external subtitle without ffmpeg raises clear Arabic error
            smi_p = td_p / "legacy.smi"
            smi_p.write_text("<SAMI><BODY></BODY></SAMI>", encoding="utf-8")
            with self.assertRaises(RuntimeError) as ctx_smi:
                list(subtrans.read_external_subtitle(str(smi_p), ffmpeg_bin=None))
            self.assertIn("ffmpeg", str(ctx_smi.exception))

    def test_long_arabic_single_line_smart_wrapping(self) -> None:
        long_line = ["<i>لقد انتظرنا هذه اللحظة الحاسمة طويلاً يا صديقي، ولا يمكننا التراجع الآن أبداً</i>"]
        polished = subtrans.polish_arabic_lines(long_line, allow_wrap=True)
        self.assertEqual(len(polished), 2)
        self.assertTrue(polished[0].startswith("<i>"))
        self.assertTrue(polished[1].endswith("</i>"))

        # Positioned ASS sign (`allow_wrap=False`) stays single-line
        unwrapped = subtrans.polish_arabic_lines(long_line, allow_wrap=False)
        self.assertEqual(len(unwrapped), 1)

    def test_lua_python_and_conf_contract_parity_L4(self) -> None:
        lua_src = (SCRIPT_DIR / "main.lua").read_text(encoding="utf-8")
        conf_src = (REPO_ROOT / "script-opts" / "llm_subtrans.conf.example").read_text(encoding="utf-8")
        readme_src = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn(f'local VERSION = "{subtrans.VERSION}"', lua_src)
        lua_test_src = (REPO_ROOT / "tests" / "test_main_lua.lua").read_text(encoding="utf-8")
        changelog_src = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f'assert_eq(mod.VERSION, "{subtrans.VERSION}"', lua_test_src)
        self.assertIn(f"## [v{subtrans.VERSION}]", changelog_src)
        self.assertIn(f'GEMINI_DEFAULT_MODEL = "{subtrans.GEMINI_DEFAULT_MODEL}"', lua_src)
        self.assertIn(f'GEMINI_DEFAULT_FALLBACKS = "{subtrans.GEMINI_DEFAULT_FALLBACKS}"', lua_src)
        self.assertIn(f"fallback_models={subtrans.GEMINI_DEFAULT_FALLBACKS}", conf_src)
        self.assertIn('ass_arabic_font = "auto"', lua_src)
        self.assertIn("ass_arabic_font=auto", conf_src)
        self.assertEqual(subtrans.CLIConfig.__dataclass_fields__["ass_arabic_font"].default, "auto")
        self.assertEqual(subtrans.MAX_ARABIC_SINGLE_LINE_CHARS, 46)

        m = subtrans.re.search(r"local ENV_KEY_PRECEDENCE\s*=\s*\{([^}]+)\}", lua_src)
        self.assertIsNotNone(m)
        lua_envs = tuple(subtrans.re.findall(r'"([A-Z0-9_]+)"', m.group(1)))
        self.assertEqual(lua_envs, subtrans.ENV_KEY_PRECEDENCE)

        # Verify README documents all 7 env vars in exact precedence order (DEEPSEEK before GROQ)
        en_overview = readme_src.split("## 🎬 Overview", 1)[1]
        positions = [en_overview.index(f"`{env_name}`") for env_name in subtrans.ENV_KEY_PRECEDENCE]
        self.assertEqual(positions, sorted(positions), "README env var precedence order drifted from code!")
        self.assertEqual(readme_src.count("<span dir=\"ltr\">"), readme_src.count("</span>"))
        self.assertEqual(readme_src.count("<div "), readme_src.count("</div>"))

    def test_real_mpv_headless_e2e_and_zero_log_leak(self) -> None:
        mpv_bin = subtrans.shutil.which("mpv")
        ff_bin = subtrans.resolve_ffmpeg_bin("")
        if not mpv_bin or not ff_bin:
            self.skipTest("mpv or ffmpeg not installed on this runner")

        fake_secret = "AIzaSyHeadlessMpvIntegrationSecret998877"

        class MpvSSEHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                ndjson_part = body["messages"][-1]["content"].split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in ndjson_part.strip().splitlines()]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.end_headers()
                for it in items:
                    out_obj = json.dumps({"i": it["i"], "t": f"حوار أنمي مترجم {it['i']}"}, ensure_ascii=False)
                    chunk = {"choices": [{"delta": {"content": out_obj + "\n"}, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MpvSSEHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                cfg_dir = td_p / "mpv_cfg"
                (cfg_dir / "scripts" / "llm-subtrans").mkdir(parents=True)
                (cfg_dir / "script-opts").mkdir(parents=True)

                for fname in ("main.lua", "subtrans.py"):
                    subtrans.shutil.copy2(SCRIPT_DIR / fname, cfg_dir / "scripts" / "llm-subtrans" / fname)

                (cfg_dir / "script-opts" / "llm_subtrans.conf").write_text(
                    f"api_key={fake_secret}\n"
                    f"base_url=http://127.0.0.1:{port}/v1\n"
                    f"model=mpv-e2e-mock\n"
                    f"python_bin={sys.executable}\n"
                    f"ffmpeg_bin={ff_bin}\n"
                    f"debug_log=yes\n",
                    encoding="utf-8",
                )

                # Generate a tiny 6-second video + external .ass file + driver Lua script
                mkv_p = td_p / "anime.mkv"
                ass_p = td_p / "anime.en.ass"
                out_ass = td_p / "anime.ar.ass"
                mpv_log = td_p / "mpv.log"
                driver_lua = td_p / "driver.lua"

                subprocess.run(
                    [ff_bin, "-y", "-f", "lavfi", "-i", "color=c=black:s=320x240:d=6", "-c:v", "mpeg4", str(mkv_p)],
                    capture_output=True,
                    check=True,
                )
                ass_p.write_text(
                    "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\n\n"
                    "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                    "Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,{\\pos(960,120)}Welcome to Neo-Tokyo!\n",
                    encoding="utf-8",
                )
                out_ass_lua = str(out_ass).replace("\\", "/")
                driver_lua.write_text(
                    'local mp = require("mp")\n'
                    'local utils = require("mp.utils")\n'
                    'mp.register_event("file-loaded", function()\n'
                    '    mp.add_timeout(0.3, function()\n'
                    '        mp.commandv("script-binding", "llm_subtrans/subtrans")\n'
                    '    end)\n'
                    '    local elapsed = 0\n'
                    '    mp.add_periodic_timer(0.3, function()\n'
                    '        elapsed = elapsed + 0.3\n'
                    f'        local info = utils.file_info("{out_ass_lua}")\n'
                    '        if info and info.is_file and info.size > 50 then\n'
                    '            mp.add_timeout(0.4, function() mp.commandv("quit", "0") end)\n'
                    '        elseif elapsed > 12 then\n'
                    '            mp.commandv("quit", "2")\n'
                    '        end\n'
                    '    end)\n'
                    'end)\n',
                    encoding="utf-8",
                )

                res = subprocess.run(
                    [
                        mpv_bin,
                        f"--config-dir={cfg_dir}",
                        "--vo=null",
                        "--ao=null",
                        "--pause=yes",
                        f"--log-file={mpv_log}",
                        f"--sub-file={ass_p}",
                        f"--script={driver_lua}",
                        str(mkv_p),
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=25,
                )
                self.assertEqual(res.returncode, 0, f"mpv E2E failed: {res.stderr}")
                self.assertTrue(out_ass.is_file(), "Native .ar.ass output must be created by mpv!")
                ass_out_txt = out_ass.read_text(encoding="utf-8-sig")
                self.assertIn("{\\pos(960,120)}\u202b\u200fحوار أنمي مترجم 1\u202c", ass_out_txt)

                # Security verification: ZERO secret leak in both `mpv --log-file` and `subtrans.debug.log`!
                mpv_log_txt = mpv_log.read_text(encoding="utf-8", errors="replace")
                self.assertNotIn(fake_secret, mpv_log_txt, "Secret leaked into mpv --log-file!")

                dbg_log = cfg_dir / "cache" / "llm_subtrans_subtitles" / "subtrans.debug.log"
                self.assertTrue(dbg_log.is_file())
                self.assertNotIn(fake_secret, dbg_log.read_text(encoding="utf-8"), "Secret leaked into debug.log!")
        finally:
            server.shutdown()
            server.server_close()


class V201PolishAndEdgeTests(unittest.TestCase):
    def test_checkpoint_fingerprint_detects_interior_text_and_lang_change_N1(self) -> None:
        cues_a = [
            subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:02,000", ["Start."]),
            subtrans.DialogueCue(2, "00:00:03,000 --> 00:00:04,000", ["Original interior text."]),
            subtrans.DialogueCue(3, "00:00:05,000 --> 00:00:06,000", ["Middle."]),
            subtrans.DialogueCue(4, "00:00:07,000 --> 00:00:08,000", ["End."]),
        ]
        cues_edited = [
            cues_a[0],
            subtrans.DialogueCue(2, "00:00:03,000 --> 00:00:04,000", ["MODIFIED interior text!"]),
            cues_a[2],
            cues_a[3],
        ]
        fp_a = subtrans.compute_cues_fingerprint(cues_a, "Arabic")
        fp_edited = subtrans.compute_cues_fingerprint(cues_edited, "Arabic")
        fp_es = subtrans.compute_cues_fingerprint(cues_a, "Spanish")
        self.assertNotEqual(fp_a, fp_edited, "Interior text edit must change checkpoint fingerprint!")
        self.assertNotEqual(fp_a, fp_es, "Target language change must change checkpoint fingerprint!")

        with tempfile.TemporaryDirectory() as td:
            ckpt = Path(td) / "ep.srt.partial"
            subtrans.save_sparse_checkpoint(
                ckpt,
                fp_a,
                {1: subtrans.DialogueCue(1, cues_a[0].time_line, ["البداية"])},
                set(),
            )
            restored_same, _ = subtrans.load_sparse_checkpoint(ckpt, cues_a, "Arabic")
            restored_mod, _ = subtrans.load_sparse_checkpoint(ckpt, cues_edited, "Arabic")
            self.assertEqual(len(restored_same), 1)
            self.assertEqual(restored_mod, {}, "Edited source must invalidate stale checkpoint!")

    def test_glossary_isolates_urls_and_dest_lang_N3(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache = Path(td)
            base_kw = dict(
                model="m", fallback_models="", base_url="", ffmpeg_bin="", sub_track_id=0, ff_index=-1,
                subtitle_url="", batch_size=20, first_batch_size=10, output_path=str(cache / "out.srt"),
                ipc_path=str(cache / "ipc"), extra_prompt="", strip_sdh="yes", force_restart=False,
                glossary_scope="folder",
            )
            yt1 = subtrans.CLIConfig(video_url="https://www.youtube.com/watch?v=AAA", dest_lang="Arabic", **base_kw)
            yt2 = subtrans.CLIConfig(video_url="https://www.youtube.com/watch?v=BBB", dest_lang="Arabic", **base_kw)
            yt1_es = subtrans.CLIConfig(video_url="https://www.youtube.com/watch?v=AAA", dest_lang="Spanish", **base_kw)
            self.assertNotEqual(
                subtrans.resolve_glossary_path(yt1, cache),
                subtrans.resolve_glossary_path(yt2, cache),
                "Different YouTube watch URLs must NOT share a glossary!",
            )
            self.assertNotEqual(
                subtrans.resolve_glossary_path(yt1, cache),
                subtrans.resolve_glossary_path(yt1_es, cache),
                "Different dest_lang must NOT share a glossary!",
            )

    def test_bare_p1_drawing_and_fake_ass_content_detection_N7_N10(self) -> None:
        self.assertTrue(subtrans.ASS_DRAWING_TAG_RE.search(r"{\p1}m 0 0 l 10 0 10 10"))
        self.assertTrue(subtrans.ASS_DRAWING_TAG_RE.search(r"{\p1\an7}m 0 0 l 10 0 10 10"))
        self.assertTrue(subtrans.ASS_DRAWING_TAG_RE.search(r"{\pos(10,10)\p1}m 0 0 l 10 0 10 10"))

        with tempfile.TemporaryDirectory() as td:
            fake_ass = Path(td) / "misnamed.ass"
            fake_ass.write_text("1\n00:00:01,000 --> 00:00:03,000\nActually SRT content!\n", encoding="utf-8")
            self.assertFalse(subtrans.looks_like_ass_text(fake_ass.read_text(encoding="utf-8"), ".ass"))
            cues = list(subtrans.read_external_subtitle(str(fake_ass), ffmpeg_bin=None))
            self.assertEqual(len(cues), 1)
            self.assertEqual(cues[0].text_lines, ["Actually SRT content!"])

    def test_bomless_utf16_pure_arabic_and_base_url_model_inference_N6_N8(self) -> None:
        pure_ar = "مرحبا بكم في هذا المكان الجميل"
        long_ar = " ".join(["هذه جملة عربية طويلة جداً للاختبار"] * 10)
        for sample in (pure_ar, long_ar):
            self.assertEqual(subtrans.decode_subtitle_bytes(sample.encode("utf-16-le")), sample)
            self.assertEqual(subtrans.decode_subtitle_bytes(sample.encode("utf-16-be")), sample)

        # N8: explicit DeepSeek base_url with `sk-` key and no --model must infer `deepseek-chat`, NOT `gpt-4o-mini`
        _, base, model = subtrans.resolve_api_credentials(
            "https://api.deepseek.com/v1", "", explicit_key="sk-deepseek1234567890"
        )
        self.assertEqual(base, "https://api.deepseek.com/v1")
        self.assertEqual(model, "deepseek-chat")

    def test_http_remote_smi_requires_ffmpeg_N4(self) -> None:
        class SmiHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"<SAMI><BODY><SYNC Start=1000><P>Hello</P></SYNC></BODY></SAMI>")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SmiHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with self.assertRaises(RuntimeError) as ctx:
                list(subtrans.read_external_subtitle(f"http://127.0.0.1:{port}/sub.smi", ffmpeg_bin=None))
            self.assertIn("ffmpeg", str(ctx.exception))
        finally:
            server.shutdown()
            server.server_close()


class V202AuditFixesTests(unittest.TestCase):
    def test_cli_stderr_redacts_secret_on_fatal_error_1(self) -> None:
        secret = "AIzaSyCliStderrSecret99887766"

        class EchoKeyErrorHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                msg = json.dumps({"error": {"message": f"Please pass a valid API key: {secret}"}})
                self.wfile.write(msg.encode("utf-8"))

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), EchoKeyErrorHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                src = td_p / "ep.srt"
                src.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello.\n", encoding="utf-8")
                kf = td_p / "key.txt"
                kf.write_text(secret, encoding="utf-8")
                ipc = td_p / ".ep.progress"

                res = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPT_DIR / "subtrans.py"),
                        "--base-url", f"http://127.0.0.1:{port}/v1",
                        "--model", "m1",
                        "--fallback-models", "m1,m2,m3",
                        "--api-key-file", str(kf),
                        "--subtitle-url", str(src),
                        "--output-path", str(td_p / "ep.ar.srt"),
                        "--ipc-path", str(ipc),
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=15,
                )
                self.assertEqual(res.returncode, 1)
                self.assertNotIn(secret, res.stderr, "Raw API key must NEVER appear in CLI stderr!")
                self.assertNotIn(secret, res.stdout)
                ipc_data = json.loads(ipc.read_text(encoding="utf-8"))
                self.assertIn("مفتاح API غير صالح", ipc_data["panic"])
                self.assertNotIn(secret, ipc_data["panic"])
        finally:
            server.shutdown()
            server.server_close()

    def test_sami_with_html_comments_not_misclassified_as_srt_3(self) -> None:
        sami_body = (
            b"<SAMI><HEAD><STYLE TYPE='text/css'><!-- P { font-size:12pt; } --></STYLE></HEAD>"
            b"<BODY><SYNC Start=1000><P>Hello</P></SYNC></BODY></SAMI>"
        )

        class SamiCommentHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(sami_body)

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SamiCommentHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with self.assertRaises(RuntimeError) as ctx:
                list(subtrans.read_external_subtitle(f"http://127.0.0.1:{port}/ep.smi", ffmpeg_bin=None))
            self.assertIn("ffmpeg", str(ctx.exception))
        finally:
            server.shutdown()
            server.server_close()

    def test_ass_render_converts_bold_underline_strike_and_local_srt_with_ass_content_6_7(self) -> None:
        ass_src = (
            "[Script Info]\nScriptType: v4.00+\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Hello\n"
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        out = doc.render(
            {1: subtrans.DialogueCue(1, doc.cues[0].time_line, ["<b>مرحباً</b> <u>يا</u> <s>صديقي</s> <span>الآن</span>"])},
            apply_rtl=True,
            strip_sdh=True,
            polish_arabic=False,
        )
        self.assertIn(r"{\b1}مرحباً{\b0}", out)
        self.assertIn(r"{\u1}يا{\u0}", out)
        self.assertIn(r"{\s1}صديقي{\s0}", out)
        self.assertNotIn("<span>", out)

        # #7: Local `.srt` file actually containing ASS content
        with tempfile.TemporaryDirectory() as td:
            fake_srt = Path(td) / "disguised.srt"
            fake_srt.write_text(ass_src, encoding="utf-8")
            cues = list(subtrans.read_external_subtitle(str(fake_srt), ffmpeg_bin=None))
            self.assertEqual(len(cues), 1)
            self.assertEqual(cues[0].text_lines, ["Hello"])

    def test_stale_arabic_srt_rejected_for_non_arabic_target_2(self) -> None:
        src = subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:03,000", ["Hello world"])
        old_ar = subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:03,000", ["مرحباً بالعالم"])
        fr = subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:03,000", ["Bonjour le monde"])
        self.assertFalse(subtrans.is_cue_translated_vs_source(src, old_ar, target_is_arabic=False))
        self.assertTrue(subtrans.is_cue_translated_vs_source(src, fr, target_is_arabic=False))


class V204BluRayAssEngineTests(unittest.TestCase):
    """Comprehensive Blu-ray anime ASS tests (simulating [LostYears] fansub structure)."""

    def test_bluray_five_layer_filter_comments_and_roundtrip(self) -> None:
        custom_fx_lines = [
            f"Dialogue: 0,0:01:{i:02d}.00,0:01:{i:02d}.50,CustomFX,,0,0,0,,{chr(97 + (i % 26))}"
            for i in range(20)
        ]
        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "PlayResX: 1920",
                "PlayResY: 1080",
                "",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
                "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding",
                "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,30,0",
                "",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                # Comment: must survive round-trip verbatim
                "Comment: 0,0:00:00.00,0:00:05.00,Default,,0,0,0,template line,!retime()!",
                # Layer 1: Effect=fx & Effector [fx]
                "Dialogue: 0,0:00:01.00,0:00:02.00,OPR,,0,0,0,fx,{\\pos(640,65)}k",
                "Dialogue: 0,0:00:01.00,0:00:02.00,EDE,,0,0,0,Effector [fx],{Kara Effector 3.6 legacy: fx}y",
                # Layer 2: Vector drawing (\p1, \p4) vs hybrid (\p1...\p0) vs \pbo (NOT drawing!)
                "Dialogue: 0,0:00:02.00,0:00:04.00,Sign,,0,0,0,,{\\p1}m 0 0 l 100 0 100 100",
                "Dialogue: 0,0:00:02.50,0:00:04.50,Default,,0,0,0,,{\\p1}m 0 0 l 10 10{\\p0}Hello after icon",
                "Dialogue: 0,0:00:03.00,0:00:05.00,Default,,0,0,0,,{\\pbo-5}Baseline offset dialogue",
                # Layer 3: Invisible transparent text vs fade-in with \t(...)
                "Dialogue: 0,0:00:04.00,0:00:06.00,Default,,0,0,0,,{\\alpha&HFF&}Invisible placeholder",
                "Dialogue: 0,0:00:04.50,0:00:06.50,Default,,0,0,0,,{\\alpha&HFF&\\t(0,300,\\alpha&H00&)}Fading in line",
                # Layer 4: Inline karaoke \k tag & OP/ED style name
                "Dialogue: 0,0:00:05.00,0:00:08.00,Default,,0,0,0,,{\\k50}La {\\kf80}la la",
                "Dialogue: 0,0:00:06.00,0:00:08.00,OPL,,0,0,0,,{=0}BOKUYABA",
                # Clean dialogue with inline ASS comment `{=0}` that must be stripped before LLM
                "Dialogue: 0,0:00:09.00,0:00:11.00,Default,,0,0,0,,{=0}My name is Kyotaro.",
                *custom_fx_lines,
            ]
        )

        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        cue_texts = [c.text_lines[0] for c in doc.cues]
        self.assertEqual(
            cue_texts,
            [
                "Hello after icon",
                "Baseline offset dialogue",
                "Fading in line",
                "My name is Kyotaro.",
            ],
        )

        # Render and verify round-trip preservation of Comment + passthrough lines
        tr_map = {
            c.seq: subtrans.DialogueCue(c.seq, c.time_line, [f"ترجمة {c.seq}"])
            for c in doc.cues
        }
        rendered = doc.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=False)
        self.assertIn("Comment: 0,0:00:00.00,0:00:05.00,Default,,0,0,0,template line,!retime()!", rendered)
        self.assertIn("Dialogue: 0,0:00:01.00,0:00:02.00,OPR,,0,0,0,fx,{\\pos(640,65)}k", rendered)
        self.assertIn("Dialogue: 0,0:00:02.00,0:00:04.00,Sign,,0,0,0,,{\\p1}m 0 0 l 100 0 100 100", rendered)
        self.assertIn("Dialogue: 0,0:00:04.00,0:00:06.00,Default,,0,0,0,,{\\alpha&HFF&}Invisible placeholder", rendered)
        self.assertIn("Dialogue: 0,0:01:00.00,0:01:00.50,CustomFX,,0,0,0,,a", rendered)
        # Ensure `\t(0,300,\alpha&H00&)` stayed completely intact (balanced-paren tokenizer)
        self.assertIn(r"{\alpha&HFF&\t(0,300,\alpha&H00&)}", rendered)

    def test_frame_by_frame_sign_dedup_and_default_non_dedup(self) -> None:
        sign_frames = []
        for i in range(25):
            ms0 = 10000 + i * 40
            ms1 = ms0 + 40
            t0 = subtrans.ms_to_ass_timestamp(ms0)
            t1 = subtrans.ms_to_ass_timestamp(ms1)
            x = 980 - i * 2
            sign_frames.append(
                f"Dialogue: 0,{t0},{t1},Sign,,0,0,0,,{{\\pos({x},485)\\frz-25\\t(0,40,\\fscx105)\\b1}}Year 2 Class 3"
            )
        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                "Dialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,Wait!",
                *sign_frames,
                "Dialogue: 0,0:00:15.00,0:00:16.50,Default,,0,0,0,,Wait!",
            ]
        )

        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        # 2 Default cues ("Wait!" x2 MUST NOT dedup) + ONLY 1 unique Sign cue (25 frames -> 1 cue!)
        self.assertEqual(len(doc.cues), 3)
        self.assertEqual(doc.cues[0].text_lines, ["Wait!"])
        self.assertEqual(doc.cues[1].text_lines, ["Year 2 Class 3"])
        self.assertEqual(doc.cues[2].text_lines, ["Wait!"])

        tr_map = {
            1: subtrans.DialogueCue(1, doc.cues[0].time_line, ["انتظر!"]),
            2: subtrans.DialogueCue(2, doc.cues[1].time_line, ["السنة الثانية، الصف الثالث"]),
            3: subtrans.DialogueCue(3, doc.cues[2].time_line, ["انتظري!"]),
        }
        rendered = doc.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=False)
        sign_out_lines = [ln for ln in rendered.splitlines() if ",Sign," in ln]
        self.assertEqual(len(sign_out_lines), 25)
        self.assertIn(r"{\pos(980,485)\frz-25\t(0,40,\fscx105)\b1}" + subtrans.RLE + subtrans.RLM + "السنة الثانية، الصف الثالث" + subtrans.PDF, sign_out_lines[0])
        self.assertIn(r"{\pos(932,485)\frz-25\t(0,40,\fscx105)\b1}" + subtrans.RLE + subtrans.RLM + "السنة الثانية، الصف الثالث" + subtrans.PDF, sign_out_lines[-1])
        self.assertIn("انتظر!", rendered)
        self.assertIn("انتظري!", rendered)

    def test_mid_tag_masking_collision_guard_and_per_letter_gradient_simplify(self) -> None:
        # Case A: Mid-line color tag + collision with literal `⟦M0⟧` in source text
        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                r"Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,{\pos(640,80)\t(0,200,\fscx110)}Code ⟦M0⟧ {\c&H0000FF&}Alert{\r}",
                # Case B: Per-letter gradient (`H{\c...}o{\c...}m{\c...}e`) -> simplified cleanly
                r"Dialogue: 0,0:00:04.00,0:00:06.00,Sign,,0,0,0,,{\pos(500,300)\c&H413A38&}H{\c&H423B39&}o{\c&H433C3A&}m{\c&H443D3B&}e",
            ]
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        self.assertEqual(len(doc.cues), 2)
        # Collision guard must have picked `⟪M0⟫` instead of `⟦M0⟧`
        self.assertIn("⟪M0⟫", doc.cues[0].text_lines[0])
        self.assertIn("⟪M1⟫", doc.cues[0].text_lines[0])
        self.assertIn("⟦M0⟧", doc.cues[0].text_lines[0])
        # Per-letter gradient must produce clean readable word `Home`
        self.assertEqual(doc.cues[1].text_lines, ["Home"])

        # Simulate LLM returning cue 1 with `⟪M0⟫` preserved and `⟪M1⟫` dropped
        tr_map = {
            1: subtrans.DialogueCue(1, doc.cues[0].time_line, ["رمز ⟪M0⟫ تنبيه"]),
            2: subtrans.DialogueCue(2, doc.cues[1].time_line, ["المنزل"]),
        }
        rendered = doc.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=False)
        self.assertIn(r"{\pos(640,80)\t(0,200,\fscx110)}" + subtrans.RLE + subtrans.RLM + r"رمز {\c&H0000FF&} تنبيه" + subtrans.PDF, rendered)
        self.assertNotIn("⟪M0⟫", rendered)
        self.assertNotIn("⟪M1⟫", rendered)
        self.assertIn(r"{\pos(500,300)\c&H413A38&}" + subtrans.RLE + subtrans.RLM + "المنزل" + subtrans.PDF, rendered)

    def test_libass_295_rtl_rlm_after_every_newline_and_literal_backslash_N(self) -> None:
        ass_src = (
            "[Script Info]\nScriptType: v4.00+\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            r"Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,{\an8\pos(960,80)}Line one\NLine two" + "\n"
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        # Simulate LLM emitting literal `\N` inside one line plus an extra RLM
        tr_map = {
            1: subtrans.DialogueCue(
                1,
                doc.cues[0].time_line,
                [subtrans.RLM + r"<i>السطر الأول!</i>\Nالسطر الثاني؟"],
            )
        }
        rendered = doc.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=False)
        expected_tail = (
            r"{\an8\pos(960,80)}"
            + r"{\i1}"
            + subtrans.RLE
            + subtrans.RLM
            + "السطر الأول!"
            + subtrans.PDF
            + r"{\i0}"
            + r"\N"
            + subtrans.RLE
            + subtrans.RLM
            + "السطر الثاني؟"
            + subtrans.PDF
        )
        self.assertIn(expected_tail, rendered)
        self.assertNotIn(subtrans.RLM + subtrans.RLM, rendered)

    def test_sign_dedup_smart_checkpoint_and_resume_preserves_all_frames(self) -> None:
        """E2E .partial checkpoint + resume test for deduplicated 25-frame signs via mock SSE."""
        sign_frames = []
        for i in range(25):
            ms0 = 10000 + i * 40
            ms1 = ms0 + 40
            t0 = subtrans.ms_to_ass_timestamp(ms0)
            t1 = subtrans.ms_to_ass_timestamp(ms1)
            x = 980 - i * 2
            sign_frames.append(
                f"Dialogue: 0,{t0},{t1},Sign,,0,0,0,,{{\\pos({x},485)\\frz-25\\t(0,40,\\fscx105)\\b1}}Year 2 Class 3"
            )
        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
                "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding",
                "Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,30,0",
                "Style: Sign,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,30,0",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                "Comment: 0,0:00:00.00,0:00:05.00,Default,,0,0,0,template line,!retime()!",
                "Dialogue: 0,0:00:00.50,0:00:01.00,OPR,,0,0,0,fx,{\\pos(640,65)}k",
                "Dialogue: 0,0:00:02.00,0:00:03.00,Default,,0,0,0,,Good morning.",
                "Dialogue: 0,0:00:04.00,0:00:05.00,Default,,0,0,0,,How are you?",
                "Dialogue: 0,0:00:06.00,0:00:07.00,Default,,0,0,0,,I am fine.",
                "Dialogue: 0,0:00:08.00,0:00:09.00,Default,,0,0,0,,Look at that sign.",
                *sign_frames,
                "Dialogue: 0,0:00:20.00,0:00:22.00,Default,,0,0,0,,Let's go!",
                "Dialogue: 0,0:00:23.00,0:00:25.00,Default,,0,0,0,,See you tomorrow.",
            ]
        )

        # Cues: #1..#4 Default, #5="Year 2 Class 3" (25 frames!), #6..#7 Default
        translations = {
            1: "صباح الخير",
            2: "كيف حالك؟",
            3: "أنا بخير",
            4: "انظر إلى تلك اللافتة",
            5: "السنة الثانية، الصف الثالث",
            6: "هيا بنا!",
            7: "أراك غداً",
        }
        requested_batches: List[List[int]] = []
        fail_on_batch_num = [2]  # Interrupt run 1 on batch 2 (cue #3) so .partial persists

        class _DedupResumeHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                user_msg = body["messages"][-1]["content"]
                marker = "<<<DIALOGUE_NDJSON>>>"
                payload = user_msg.split(marker, 1)[1].strip() if marker in user_msg else ""
                ids = [int(json.loads(ln)["i"]) for ln in payload.splitlines() if ln.strip().startswith("{")]
                requested_batches.append(ids)

                if fail_on_batch_num[0] == len(requested_batches):
                    self.send_response(401)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"simulated interrupt"}}')
                    return

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for seq in ids:
                    nd = json.dumps({"i": seq, "t": translations[seq]}, ensure_ascii=False) + "\n"
                    evt = json.dumps({"choices": [{"delta": {"content": nd}, "finish_reason": None}]})
                    self.wfile.write(f"data: {evt}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _DedupResumeHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()

        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                src_ass = td_p / "ep01.en.ass"
                out_ass = td_p / "ep01.ar.ass"
                ipc_p = td_p / "run.progress"
                partial_p = td_p / "ep01.ass.partial"
                src_ass.write_text(ass_src, encoding="utf-8")

                def _make_cfg() -> subtrans.CLIConfig:
                    return subtrans.CLIConfig(
                        model="mock-model",
                        fallback_models="mock-model",
                        base_url=f"http://127.0.0.1:{port}/v1",
                        ffmpeg_bin="",
                        video_url=str(td_p / "ep01.mkv"),
                        sub_track_id=0,
                        ff_index=-1,
                        subtitle_url=str(src_ass),
                        sub_codec="ass",
                        dest_lang="Natural Cinematic Modern Standard Arabic",
                        extra_prompt="",
                        batch_size=6,
                        first_batch_size=6,
                        output_path=str(out_ass),
                        output_format="ass",
                        ipc_path=str(ipc_p),
                        checkpoint_path=str(partial_p),
                        glossary_scope="off",
                        strip_sdh="yes",
                        force_restart=False,
                        polish_arabic="no",
                    )

                # Run 1: translates batch 1 ([1..6], including 25-frame sign #5) then fails on batch 2 ([7])
                with self.assertRaises(RuntimeError):
                    subtrans.run_pipeline(_make_cfg(), ipc_p)

                self.assertTrue(partial_p.is_file(), ".partial checkpoint must persist after interruption")
                partial_data = json.loads(partial_p.read_text(encoding="utf-8"))
                self.assertEqual(sorted(int(k) for k in partial_data["cues"].keys()), [1, 2, 3, 4, 5, 6])

                # Run 2: resume from .partial -> must ONLY request cue [7], never re-request [1..6]
                fail_on_batch_num[0] = -1
                requested_batches.clear()
                subtrans.run_pipeline(_make_cfg(), ipc_p)

                self.assertEqual(requested_batches, [[7]], "Resume must only translate missing cue [7]")
                self.assertFalse(partial_p.is_file(), ".partial must be cleaned up after 100% completion")

                final_ass = out_ass.read_text(encoding="utf-8-sig")
                sign_lines = [ln for ln in final_ass.splitlines() if ",Sign," in ln]
                self.assertEqual(len(sign_lines), 25, "All 25 deduplicated sign frames must survive resume")
                self.assertIn(r"{\pos(980,485)\frz-25\t(0,40,\fscx105)\b1}" + subtrans.RLE + subtrans.RLM + "السنة الثانية، الصف الثالث" + subtrans.PDF, sign_lines[0])
                self.assertIn(r"{\pos(932,485)\frz-25\t(0,40,\fscx105)\b1}" + subtrans.RLE + subtrans.RLM + "السنة الثانية، الصف الثالث" + subtrans.PDF, sign_lines[-1])
                self.assertIn("صباح الخير", final_ass)
                self.assertIn("هيا بنا!", final_ass)
                self.assertIn("أراك غداً", final_ass)
                self.assertIn("Comment: 0,0:00:00.00,0:00:05.00,Default,,0,0,0,template line,!retime()!", final_ass)
                self.assertIn("Dialogue: 0,0:00:00.50,0:00:01.00,OPR,,0,0,0,fx,{\\pos(640,65)}k", final_ass)

                # Run 3: re-running on completed .ar.ass without .partial -> 0 API requests!
                requested_batches.clear()
                subtrans.run_pipeline(_make_cfg(), ipc_p)
                self.assertEqual(requested_batches, [], "Completed deduplicated .ar.ass must require 0 API calls")
        finally:
            server.shutdown()
            server.server_close()


class V205AssAuditAndRtlTests(unittest.TestCase):
    """Targeted regression tests for all v2.0.5 ASS edge-case fixes and RLE...PDF libass RTL punctuation."""

    def test_bracketed_signs_preserved_under_strip_sdh_while_dialogue_sdh_dropped_1(self) -> None:
        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                "Dialogue: 0,0:00:01.00,0:00:03.00,Sign,,0,0,0,,{\\pos(960,200)}[OPEN]",
                "Dialogue: 0,0:00:03.00,0:00:05.00,Sign,,0,0,0,,(Closed)",
                "Dialogue: 0,0:00:05.00,0:00:07.00,Default,,0,0,0,,(Phone ringing)",
                "Dialogue: 0,0:00:07.00,0:00:09.00,Default,,0,0,0,,♪ La la ♪",
                "Dialogue: 0,0:00:09.00,0:00:11.00,Default,,0,0,0,,Hello there!",
            ]
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        self.assertEqual([c.text_lines[0] for c in doc.cues], ["[OPEN]", "(Closed)", "Hello there!"])

        tr_map = {
            1: subtrans.DialogueCue(1, doc.cues[0].time_line, ["[مفتوح]"]),
            2: subtrans.DialogueCue(2, doc.cues[1].time_line, ["(مغلق)"]),
            3: subtrans.DialogueCue(3, doc.cues[2].time_line, ["مرحباً!"]),
        }
        rendered = doc.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=False)
        self.assertIn("[مفتوح]", rendered)
        self.assertIn("(مغلق)", rendered)
        self.assertIn(subtrans.RLE + subtrans.RLM + "مرحباً!" + subtrans.PDF, rendered)

    def test_single_digit_hex_alpha_op_slash_ed_and_menu_false_positive_2_4_5(self) -> None:
        menu_words = ["OK", "ON", "NO", "IN", "UP", "GO", "TV", "CD", "PC", "ID", "VS", "EX", "HP", "MP", "LV", "XP"]
        menu_lines = [
            f"Dialogue: 0,0:01:{i:02d}.00,0:01:{i:02d}.80,Menu,,0,0,0,,{w}"
            for i, w in enumerate(menu_words)
        ]
        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                # #2: Single-digit hex alpha `&H0&` restores visibility
                r"Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,{\alpha&HFF&}Hidden {\alpha&H0&}Visible",
                # #4: `OP/ED` with slash must be skipped just like OPR/EDR
                "Dialogue: 0,0:00:04.00,0:00:06.00,OP/ED,,0,0,0,,Opening theme lyric",
                # #5: Menu with 16 short 2-letter labels must NOT be skipped as per-letter karaoke
                *menu_lines,
            ]
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        cue_texts = [c.text_lines[0] for c in doc.cues]
        self.assertTrue(any("Visible" in t for t in cue_texts), "Single-digit \\alpha&H0& line must remain translatable")
        self.assertFalse(any("Opening theme lyric" in t for t in cue_texts), "OP/ED style must be passthrough")
        self.assertEqual(sum(1 for w in menu_words if w in cue_texts), 16, "Short 2-letter Menu labels must not be false-positive skipped")

    def test_literal_angle_brackets_unbalanced_tags_pbo_and_hybrid_drawing_3_6_7(self) -> None:
        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                # #3: Literal `<Enter>` must survive extraction & render
                "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Press <Enter> to continue.",
                # #6: Hybrid vector drawing icon + text must keep the drawing prefix in output
                r"Dialogue: 0,0:00:04.00,0:00:06.00,Default,,0,0,0,,{\pos(100,200)\p1}m 0 0 l 10 10{\p0}Hello after icon",
                # #7: `\pbo-5` baseline offset must be kept in leading overrides
                r"Dialogue: 0,0:00:07.00,0:00:09.00,Sign,,0,0,0,,{\pbo-5\fsp2\blur2}Offset sign",
            ]
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        self.assertEqual(doc.cues[0].text_lines, ["Press <Enter> to continue."])
        self.assertEqual(doc.cues[1].text_lines, ["Hello after icon"])
        self.assertEqual(doc.cues[2].text_lines, ["Offset sign"])

        tr_map = {
            1: subtrans.DialogueCue(1, doc.cues[0].time_line, ["اضغط <Enter> أو </b> للمتابعة"]),
            2: subtrans.DialogueCue(2, doc.cues[1].time_line, ["مرحباً بعد الأيقونة!"]),
            3: subtrans.DialogueCue(3, doc.cues[2].time_line, ["لافتة مزاحة"]),
        }
        rendered = doc.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=False)
        self.assertIn("<Enter>", rendered)
        self.assertNotIn(r"{\b0}", rendered, "Unbalanced lone </b> must never become ASS {\\b0}")
        self.assertIn(r"{\pos(100,200)\p1}m 0 0 l 10 10{\p0}" + subtrans.RLE + subtrans.RLM + "مرحباً بعد الأيقونة!" + subtrans.PDF, rendered)
        # `\pbo-5` & `\blur2` are preserved, while `\fsp2` is stripped in Arabic mode so libass keeps letters joined
        self.assertIn(r"{\pbo-5\blur2}", rendered)
        self.assertNotIn(r"\fsp2", rendered)

        # In non-Arabic mode, `\fsp2` remains untouched alongside `\pbo-5`
        doc_en = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=False)
        rendered_en = doc_en.render(
            {3: subtrans.DialogueCue(3, doc_en.cues[2].time_line, ["Offset sign"])},
            apply_rtl=False,
            strip_sdh=True,
            polish_arabic=False,
        )
        self.assertIn(r"{\pbo-5\fsp2\blur2}", rendered_en)

    def test_short_default_dialogue_not_deduplicated_and_rle_pdf_punctuation_9(self) -> None:
        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                "Dialogue: 0,0:00:01.00,0:00:01.10,Default,,0,0,0,,Wait.",
                "Dialogue: 0,0:00:06.00,0:00:06.10,Default,,0,0,0,,Wait.",
                "Dialogue: 0,0:00:10.00,0:00:12.00,Default,,0,0,0,,No! It's my fault!",
            ]
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        # Short 100ms Default lines MUST NOT be deduplicated (#9)
        self.assertEqual(len(doc.cues), 3)
        tr_map = {
            1: subtrans.DialogueCue(1, doc.cues[0].time_line, ["انتظر."]),
            2: subtrans.DialogueCue(2, doc.cues[1].time_line, ["انتظري."]),
            3: subtrans.DialogueCue(3, doc.cues[2].time_line, ["لا! بل خطئي أنا!"]),
        }
        rendered = doc.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=False)
        self.assertIn(subtrans.RLE + subtrans.RLM + "لا! بل خطئي أنا!" + subtrans.PDF, rendered)
        # normalized_plain_text must ignore RLE/PDF/RLM for clean Smart Resume matching
        c_wrapped = subtrans.DialogueCue(3, doc.cues[2].time_line, [subtrans.RLE + subtrans.RLM + "لا! بل خطئي أنا!" + subtrans.PDF])
        self.assertEqual(c_wrapped.normalized_plain_text(), "لا! بل خطئي أنا!")


class V210AuditAndFeatureTests(unittest.TestCase):
    """Comprehensive regression & feature suite for v2.1.0 (Phase 1 + Phase 2 audit upgrades)."""

    def test_c1_invalidated_partial_does_not_fallback_to_stale_output(self) -> None:
        class FreshSSEHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                nd = body["messages"][-1]["content"].split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in nd.strip().splitlines()]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for it in items:
                    out = json.dumps({"i": it["i"], "t": f"ترجمة جديدة {it['i']}"}, ensure_ascii=False)
                    chunk = {"choices": [{"delta": {"content": out + "\n"}, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FreshSSEHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                src = td_p / "ep.srt"
                out_srt = td_p / "ep.ar.srt"
                ipc = td_p / "cache" / "ep.progress"
                ckpt = td_p / "cache" / "ep.srt.partial"
                ipc.parent.mkdir(parents=True)

                # Old checkpoint + old output from original dialogue
                old_cues = [
                    subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:02,000", ["Old line one."]),
                    subtrans.DialogueCue(2, "00:00:03,000 --> 00:00:04,000", ["Old line two."]),
                ]
                old_tr = {
                    1: subtrans.DialogueCue(1, old_cues[0].time_line, ["سطر قديم فاسد 1"]),
                    2: subtrans.DialogueCue(2, old_cues[1].time_line, ["سطر قديم فاسد 2"]),
                }
                subtrans.save_sparse_checkpoint(ckpt, subtrans.compute_cues_fingerprint(old_cues, "Arabic"), old_tr, set())
                out_srt.write_text(subtrans.render_srt_document(old_tr, True, False), encoding="utf-8-sig")

                # Now source text changed with identical timestamps
                src.write_text(
                    "1\n00:00:01,000 --> 00:00:02,000\nOld line one.\n\n"
                    "2\n00:00:03,000 --> 00:00:04,000\nCOMPLETELY EDITED DIALOGUE!\n",
                    encoding="utf-8",
                )
                cfg = subtrans.CLIConfig(
                    model="mock", fallback_models="mock", base_url=f"http://127.0.0.1:{port}/v1",
                    ffmpeg_bin="", video_url="", sub_track_id=0, ff_index=-1,
                    subtitle_url=str(src), dest_lang="Arabic", batch_size=20, first_batch_size=10,
                    output_path=str(out_srt), ipc_path=str(ipc), checkpoint_path=str(ckpt),
                    extra_prompt="", strip_sdh="yes", force_restart=False, glossary_scope="off",
                )
                subtrans.run_pipeline(cfg, ipc)

                final_txt = out_srt.read_text(encoding="utf-8-sig")
                self.assertIn("ترجمة جديدة 1", final_txt)
                self.assertIn("ترجمة جديدة 2", final_txt)
                self.assertNotIn("قديم فاسد", final_txt)
                self.assertTrue((ipc.parent / "ep.ar.srt.bak").is_file(), "Stale output must be backed up before overwrite")
        finally:
            server.shutdown()
            server.server_close()

    def test_h2_cancellable_ffmpeg_runner_kills_child_process(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ipc = Path(td) / "cancel_test.progress"
            reporter = subtrans.IPCReporter(ipc)
            # Launch a child Python process that sleeps for 30s; write cancel signal after 0.25s
            def _cancel_soon() -> None:
                import time as _t
                _t.sleep(0.25)
                reporter.cancel_path.write_text("1", encoding="utf-8")

            threading.Thread(target=_cancel_soon, daemon=True).start()
            with self.assertRaises(subtrans.CancelledError):
                subtrans.run_ffmpeg_text(
                    [sys.executable, "-c", "import time; time.sleep(30)"],
                    reporter=reporter,
                    timeout_secs=10.0,
                )
            self.assertEqual(len(subtrans._ACTIVE_CHILD_PROCS), 0)

    def test_h3_micropatch_propagates_fatal_auth_error(self) -> None:
        class AuthFailClient:
            def stream_chat(self, *args, **kwargs):
                raise subtrans.FatalAPIError("مفتاح API غير صالح (401)")

        cues = [
            subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:02,000", ["Line 1"]),
            subtrans.DialogueCue(2, "00:00:03,000 --> 00:00:04,000", ["Line 2"]),
        ]
        staged = {0: subtrans.DialogueCue(1, cues[0].time_line, ["سطر 1"])}
        with self.assertRaises(subtrans.FatalAPIError):
            subtrans.patch_missing_interior_cues(
                client=AuthFailClient(),  # type: ignore[arg-type]
                model_chain=["m1"],
                exhausted_models=set(),
                system_prompt="sys",
                batch_meta={"media_title": "M", "track_title": "T"},
                batch_cleaned=cues,
                batch_raw=cues,
                staged=staged,
                missing_indices=[1],
            )
        self.assertNotIn(1, staged, "Fatal auth error must NOT silently fill untranslated source text")

    def test_h4_leading_dash_filename_via_equals_cli_flag(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            dash_srt = td_p / "-leading-dash.srt"
            dash_srt.write_text("1\n00:00:01,000 --> 00:00:02,000\nHello!\n", encoding="utf-8")
            # Invoke argparse with `--flag=value` syntax used by main.lua
            orig_argv = sys.argv
            try:
                sys.argv = [
                    "subtrans.py",
                    "--subtitle-url=-episode01.srt",
                    f"--output-path={td_p / '-out.ar.srt'}",
                    f"--ipc-path={td_p / '-ipc.progress'}",
                    "--extra-prompt=-keep formal",
                ]
                cfg = subtrans.parse_cli_config()
                self.assertEqual(cfg.subtitle_url, "-episode01.srt")
                self.assertEqual(cfg.extra_prompt, "-keep formal")
            finally:
                sys.argv = orig_argv

    def test_h6_mid_stream_live_seek_interrupt_aborts_old_batch_and_jumps(self) -> None:
        requested_batches: List[List[int]] = []
        ipc_holder: List[Path] = []

        class SlowSeekSSEHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                import time as _t
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                nd = body["messages"][-1]["content"].split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in nd.strip().splitlines()]
                ids = [it["i"] for it in items]
                requested_batches.append(ids)

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                try:
                    for idx, it in enumerate(items):
                        out = json.dumps({"i": it["i"], "t": f"مترجم {it['i']}"}, ensure_ascii=False)
                        chunk = {"choices": [{"delta": {"content": out + "\n"}, "finish_reason": None}]}
                        self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        # On batch 1 after emitting cue #1, simulate user seeking to minute 2 (120,000 ms -> cue #12)!
                        if len(requested_batches) == 1 and idx == 0:
                            _t.sleep(0.05)
                            subtrans.write_text_atomic(ipc_holder[0].with_suffix(".progress.seek"), "120000")
                            _t.sleep(0.45)
                        elif len(requested_batches) == 1 and idx < 4:
                            _t.sleep(0.15)
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SlowSeekSSEHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                blocks = []
                for i in range(1, 16):
                    s = i * 10
                    e = s + 4
                    blocks.append(f"{i}\n00:{s//60:02d}:{s%60:02d},000 --> 00:{e//60:02d}:{e%60:02d},000\nLine {i}.\n")
                src = td_p / "long.srt"
                src.write_text("\n".join(blocks), encoding="utf-8")
                out_srt = td_p / "long.ar.srt"
                ipc = td_p / "run.progress"
                ipc_holder.append(ipc)

                cfg = subtrans.CLIConfig(
                    model="mock", fallback_models="mock", base_url=f"http://127.0.0.1:{port}/v1",
                    ffmpeg_bin="", video_url="", sub_track_id=0, ff_index=-1,
                    subtitle_url=str(src), dest_lang="Arabic", batch_size=10, first_batch_size=10,
                    output_path=str(out_srt), ipc_path=str(ipc), checkpoint_path=str(td_p / "long.partial"),
                    extra_prompt="", strip_sdh="yes", force_restart=True, glossary_scope="off",
                )
                subtrans.run_pipeline(cfg, ipc)

                # Batch 1 started at [1..10], got interrupted mid-stream -> Batch 2 MUST jump immediately to [12..15]!
                self.assertGreaterEqual(len(requested_batches), 3)
                self.assertEqual(requested_batches[0][0], 1)
                self.assertEqual(requested_batches[1], [12, 13, 14, 15], f"Expected immediate jump to [12..15], got {requested_batches}")
                final_cues = subtrans.load_existing_translated_cues(out_srt)
                self.assertEqual(len(final_cues), 15)
        finally:
            server.shutdown()
            server.server_close()

    def test_m4_ndjson_hardening_and_srt_literal_newline_split(self) -> None:
        buf = subtrans.NDJSONStreamBuf()
        buf.put(
            '{"i": true, "t": "bad bool"}\n'
            '{"i": 1.5, "t": "bad float"}\n'
            '{"i": 1, "t": {"bad": "dict"}}\n'
            '{"i": 2, "t": "أول"}{"i": 3, "t": "ثاني"}\n'
            'Here: [{"i": 4, "t": ["سطر أ", "سطر ب"]}, {"i": 5, "t": "سطر\\\\nجديد"}]\n'
        )
        objs = buf.pop_objects(flush_final=True)
        self.assertEqual(
            objs,
            [
                (2, ["أول"]),
                (3, ["ثاني"]),
                (4, ["سطر أ", "سطر ب"]),
                (5, ["سطر", "جديد"]),
            ],
        )

        # SRT block must also split literal `\n` / `\N` and never duplicate `{\an8}`
        cue = subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:03,000", [r"{\an8}السطر الأول\Nالسطر الثاني"], pos_tag=r"{\an8}")
        srt_txt = cue.to_srt_block(apply_rtl=True, strip_sdh=True, polish_arabic=False)
        self.assertEqual(srt_txt.count(r"{\an8}"), 1)
        self.assertNotIn(r"\N", srt_txt)
        self.assertEqual(len(srt_txt.splitlines()), 4)

    def test_m5_arabic_polish_persian_norm_multiline_bold_and_ltr_isolation(self) -> None:
        # Negative number inside <b> must NOT get space inserted (`<b>-10</b>`, not `<b>- 10</b>`)
        self.assertEqual(
            subtrans.polish_arabic_lines(["<b>-10</b> درجات تحت الصفر", "الطقس بارد"]),
            ["<b>-10</b> درجات تحت الصفر", "الطقس بارد"],
        )
        # Persian Kaf/Yeh normalization + comma/question after digits/parens
        self.assertEqual(
            subtrans.polish_arabic_lines(["فی عام 1999, ذهب (أحمد), إلیک?"]),
            ["في عام 1999، ذهب (أحمد)، إليك؟"],
        )
        # Multi-line & auto-wrapped <b>...</b> preserved in AssDocument.render()
        ass_src = (
            "[Script Info]\nScriptType: v4.00+\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,Line\n"
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        out_bold = doc.render(
            {1: subtrans.DialogueCue(1, doc.cues[0].time_line, ["<b>لقد انتظرنا هذه اللحظة الحاسمة طويلاً يا صديقي العزيز ولا يمكننا التراجع الآن</b>"])},
            apply_rtl=True,
            strip_sdh=True,
            polish_arabic=True,
        )
        self.assertIn(r"{\b1}", out_bold)
        self.assertIn(r"{\b0}", out_bold)
        self.assertIn(r"\N", out_bold)

        # Compound Latin/numeric tokens (`USB-C`, `C++`, `3:00 PM`) isolated with LRE...PDF
        wrapped = subtrans.wrap_rtl_subtitle_line("استخدمت منفذ USB-C ولغة C++ الساعة 3:00 PM")
        self.assertIn(subtrans.LRE + "USB-C" + subtrans.PDF, wrapped)
        self.assertIn(subtrans.LRE + "C++" + subtrans.PDF, wrapped)
        self.assertIn(subtrans.LRE + "3:00 PM" + subtrans.PDF, wrapped)

    def test_m6_duplicate_timestamp_partial_resume_guard(self) -> None:
        dup_src = [
            subtrans.DialogueCue(1, "00:00:05,000 --> 00:00:08,000", ["Hello there!"]),
            subtrans.DialogueCue(2, "00:00:05,000 --> 00:00:08,000", ["TOKYO STATION"]),
            subtrans.DialogueCue(3, "00:00:09,000 --> 00:00:11,000", ["Let's go."]),
        ]
        partial_tr = [
            subtrans.DialogueCue(2, "00:00:05,000 --> 00:00:08,000", ["محطة طوكيو"]),
            subtrans.DialogueCue(3, "00:00:09,000 --> 00:00:11,000", ["هيا بنا"]),
        ]
        restored, _ = subtrans.match_resumable_any_order(dup_src, partial_tr, target_is_arabic=True)
        # Ambiguous duplicate timestamp (2 in src vs 1 in partial) must be skipped, while unique cue #3 matches!
        self.assertNotIn(1, restored)
        self.assertNotIn(2, restored)
        self.assertIn(3, restored)

    def test_ass_actor_speaker_context_lookahead_gender_prompt_and_auto_font(self) -> None:
        ass_src = (
            "[Script Info]\nScriptType: v4.00+\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:03.00,Default,Sakura,0,0,0,,I won't give up!\n"
            "Dialogue: 0,0:00:03.00,0:00:05.00,Default,Default,0,0,0,,Generic actor ignored.\n"
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True, arabic_font="auto")
        self.assertEqual(doc.cues[0].speaker, "Sakura")
        self.assertEqual(doc.cues[1].speaker, "")
        nd0 = json.loads(doc.cues[0].to_ndjson())
        nd1 = json.loads(doc.cues[1].to_ndjson())
        self.assertEqual(nd0.get("s"), "Sakura")
        self.assertNotIn("s", nd1)

        # Lookahead preview in build_context_section
        ctx = subtrans.build_context_section(
            [],
            following_lookahead=[subtrans.DialogueCue(10, "00:00:10,000 --> 00:00:12,000", ["...so be careful!"], speaker="Kenji")],
        )
        self.assertIn("Following scene cues", ctx)
        self.assertIn("(Kenji) ...so be careful!", ctx)

        # Arabic system prompt includes (م)/(ث) gender tags in glossary rule
        ar_sys = subtrans.build_system_prompt("Arabic", "", enable_glossary=True)
        self.assertIn("(م)", ar_sys)
        self.assertIn("(ث)", ar_sys)

        # Auto Arabic font resolution returns a real non-empty font name (never literal "auto")
        auto_font = subtrans.resolve_ass_arabic_font("auto")
        self.assertTrue(bool(auto_font) and auto_font.lower() != "auto")

        # L5: URL query key and x-goog-api-key header redaction
        red = subtrans.redact_secrets("GET https://api.example/v1?key=MyQuerySecret99 | x-goog-api-key: MyHdrSecret88")
        self.assertNotIn("MyQuerySecret99", red)
        self.assertNotIn("MyHdrSecret88", red)

    def test_h1_ass_incremental_render_cache_and_echo_guard(self) -> None:
        ass_src = (
            "[Script Info]\nScriptType: v4.00+\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Hello\n"
            "Dialogue: 0,0:00:04.00,0:00:06.00,Default,,0,0,0,,World\n"
        )
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True)
        tr_map = {1: subtrans.DialogueCue(1, doc.cues[0].time_line, ["مرحباً"])}
        r1 = doc.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=True)
        self.assertEqual(len(doc._render_cache), 1)
        tr_map[2] = subtrans.DialogueCue(2, doc.cues[1].time_line, ["بالعالم"])
        r2 = doc.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=True)
        self.assertEqual(len(doc._render_cache), 2)
        self.assertIn("مرحباً", r1)
        self.assertIn("بالعالم", r2)

        # Echo guard E2E: if LLM echoes English verbatim in batch 1, micro-patch recovers Arabic
        calls = {"n": 0}

        class EchoHandler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                calls["n"] += 1
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                nd = body["messages"][-1]["content"].split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in nd.strip().splitlines()]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for it in items:
                    txt = it["src"] if (calls["n"] == 1 and it["i"] == 2) else f"ترجمة سليمة {it['i']}"
                    out = json.dumps({"i": it["i"], "t": txt}, ensure_ascii=False)
                    chunk = {"choices": [{"delta": {"content": out + "\n"}, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), EchoHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                src = td_p / "echo.srt"
                src.write_text(
                    "1\n00:00:01,000 --> 00:00:02,000\nGood morning.\n\n"
                    "2\n00:00:03,000 --> 00:00:04,000\nThis should not stay English.\n",
                    encoding="utf-8",
                )
                out_srt = td_p / "echo.ar.srt"
                ipc = td_p / "echo.progress"
                cfg = subtrans.CLIConfig(
                    model="mock", fallback_models="mock", base_url=f"http://127.0.0.1:{port}/v1",
                    ffmpeg_bin="", video_url="", sub_track_id=0, ff_index=-1,
                    subtitle_url=str(src), dest_lang="Arabic", batch_size=10, first_batch_size=10,
                    output_path=str(out_srt), ipc_path=str(ipc), extra_prompt="",
                    strip_sdh="yes", force_restart=True, glossary_scope="off",
                )
                subtrans.run_pipeline(cfg, ipc)
                self.assertEqual(calls["n"], 2, "Echo guard must trigger micro-patch for verbatim English echo")
                self.assertIn("ترجمة سليمة 2", out_srt.read_text(encoding="utf-8-sig"))
        finally:
            server.shutdown()
            server.server_close()

    def test_arabic_ass_spacing_zero_fsp_strip_symbol_fonts_and_dubai_font(self) -> None:
        self.assertIn("Dubai", subtrans.ARABIC_PREFERRED_FONTS)
        self.assertLess(
            subtrans.ARABIC_PREFERRED_FONTS.index("Dubai"),
            subtrans.ARABIC_PREFERRED_FONTS.index("Tahoma"),
        )

        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                "Style: *Default,Lato Semibold,50,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,1.5,0,1,2,1,2,20,20,20,0",
                "Style: Sign,Calibri,40,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,2,0,1,2,1,8,20,20,20,1",
                "Style: OP_Romaji,Arial,36,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,3.5,0,1,2,1,8,20,20,20,1",
                "Style: Ending_02,Nothing You Could Say Custom,80,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,90,3,0,1,5,0,2,60,60,60,1",
                "Style: Grunge,Wingdings,60,&H00000000,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,4,0,1,0,0,5,0,0,0,2",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                # Translated dialogue with inline leading/mid-line `\fsp` and `\fe0`
                r"Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,{\fe0\fsp1.5\blur1}Hello {\fe178\fsp-1\c&H00FFFF&}world!",
                # Translated CJK single-char sign (must NOT be dropped!)
                r"Dialogue: 0,0:00:03.00,0:00:05.00,Sign,,0,0,0,,{\pos(500,300)\fsp0.5}開",
                # Passthrough OP karaoke style & Ending_02 style (keep original fonts, Spacing & Encoding)
                r"Dialogue: 0,0:00:05.00,0:00:07.00,OP_Romaji,,0,0,0,,Yume wo misete",
                r"Dialogue: 0,0:00:06.00,0:00:07.00,Ending_02,,0,0,0,,{\k40}Ending lyric",
                # Passthrough inline symbol/grunge font (`splatter`)
                r"Dialogue: 0,0:00:07.00,0:00:09.00,Sign,,0,0,0,,{\fnsplatter\c&H000000&\1a&HC0&\pos(1530,327)}S",
                # Passthrough style-level symbol font (`Wingdings`)
                r"Dialogue: 0,0:00:09.00,0:00:11.00,Grunge,,0,0,0,,J",
                # Passthrough letter-less divider bar sign (`\fscx3750` stretched hyphen) and pure numeric sign
                r"Dialogue: 0,0:00:10.00,0:00:11.00,Sign,,0,0,0,,{\an5\fscx3750\pos(1626,78)}-",
                r"Dialogue: 0,0:00:10.50,0:00:11.00,Sign,,0,0,0,,{\pos(100,100)}2024",
                # Mixed symbol icon + normal Arial text must STILL be translated
                r"Dialogue: 0,0:00:11.00,0:00:13.00,Grunge,,0,0,0,,{\fnArial}Open Now",
                # Bare ASS closing tags (`{\i}` used by Crunchyroll official ASS) must close cleanly without nesting
                r"Dialogue: 0,0:00:14.00,0:00:16.00,Default,,0,0,0,,{\i1}Line one,{\i}\N{\i1}line two{\i}",
            ]
        )

        doc_ar = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True, arabic_font="Dubai")
        # 4 cues sent to LLM (Default, CJK Sign `開`, mixed Arial line, bare `{\i}` line)
        self.assertEqual(len(doc_ar.cues), 4)
        self.assertEqual(doc_ar.cues[1].text_lines, ["開"])
        self.assertEqual(doc_ar.cues[2].text_lines, ["Open Now"])
        self.assertEqual(doc_ar.cues[3].text_lines, ["<i>Line one,</i>", "<i>line two</i>"])

        header_by_style = {
            ln.split(":", 1)[1].split(",", 1)[0].strip(): ln.split(":", 1)[1].split(",")
            for ln in doc_ar.header_lines
            if ln.startswith("Style:")
        }
        # Translated styles (`*Default`, `Sign`) have Spacing zeroed (`0`) and Encoding upgraded to `-1`
        self.assertEqual(header_by_style["*Default"][13].strip(), "0")
        self.assertEqual(header_by_style["*Default"][1].strip(), "Dubai")
        self.assertEqual(header_by_style["*Default"][22].strip(), "-1")
        self.assertEqual(header_by_style["Sign"][13].strip(), "0")
        self.assertEqual(header_by_style["Sign"][22].strip(), "-1")
        # Untouched passthrough styles keep original fonts, Spacing, and Encoding
        self.assertEqual(header_by_style["OP_Romaji"][13].strip(), "3.5")
        self.assertEqual(header_by_style["OP_Romaji"][22].strip(), "1")
        self.assertEqual(header_by_style["Ending_02"][1].strip(), "Nothing You Could Say Custom")
        self.assertEqual(header_by_style["Ending_02"][13].strip(), "3")
        self.assertEqual(header_by_style["Ending_02"][22].strip(), "1")
        self.assertEqual(header_by_style["Grunge"][1].strip(), "Wingdings")
        self.assertEqual(header_by_style["Grunge"][13].strip(), "4")
        self.assertEqual(header_by_style["Grunge"][22].strip(), "2")

        tr_map = {
            1: subtrans.DialogueCue(1, doc_ar.cues[0].time_line, ["مرحباً ⟦M0⟧بالعالم!"]),
            2: subtrans.DialogueCue(2, doc_ar.cues[1].time_line, ["مفتوح"]),
            3: subtrans.DialogueCue(3, doc_ar.cues[2].time_line, ["مفتوح الآن"]),
            4: subtrans.DialogueCue(4, doc_ar.cues[3].time_line, ["<i>السطر الأول،</i>", "<i>السطر الثاني</i>"]),
        }
        rendered_ar = doc_ar.render(tr_map, apply_rtl=True, strip_sdh=True, polish_arabic=True)
        # `\fsp` & `\fe` stripped from both leading and mid-line tags, while `\blur1` and `\c&H00FFFF&` remain
        self.assertIn(r"{\blur1}", rendered_ar)
        self.assertIn(r"{\c&H00FFFF&}", rendered_ar)
        self.assertNotIn(r"\fsp", rendered_ar)
        self.assertNotIn(r"\fe", rendered_ar)
        # Symbol-font and letter-less divider/numeric sign lines preserved verbatim as passthrough
        self.assertIn(r"{\fnsplatter\c&H000000&\1a&HC0&\pos(1530,327)}S", rendered_ar)
        self.assertIn(",Grunge,,0,0,0,,J", rendered_ar)
        self.assertIn(r"{\an5\fscx3750\pos(1626,78)}-", rendered_ar)
        self.assertIn(r"{\pos(100,100)}2024", rendered_ar)

        # `from_cues()` uses Encoding=-1 for Arabic and Encoding=1 for non-Arabic
        fc_ar = subtrans.AssDocument.from_cues(doc_ar.cues[:1], target_is_arabic=True)
        fc_es = subtrans.AssDocument.from_cues(doc_ar.cues[:1], target_is_arabic=False)
        self.assertTrue(any(ln.startswith("Style: Default,") and ln.endswith(",-1") for ln in fc_ar.header_lines))
        self.assertTrue(any(ln.startswith("Style: Default,") and ln.endswith(",1") for ln in fc_es.header_lines))

        # Non-Arabic target preserves original Spacing, Encoding, `\fsp`, and `\fe`
        doc_es = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=False)
        es_styles = {
            ln.split(":", 1)[1].split(",", 1)[0].strip(): ln.split(":", 1)[1].split(",")
            for ln in doc_es.header_lines
            if ln.startswith("Style:")
        }
        self.assertEqual(es_styles["*Default"][13].strip(), "1.5")
        self.assertEqual(es_styles["*Default"][22].strip(), "0")
        self.assertEqual(es_styles["Sign"][13].strip(), "2")
        self.assertIn(r"\fsp1.5", doc_es.slots[0].leading_tags)
        self.assertIn(r"\fe0", doc_es.slots[0].leading_tags)

    def test_polish_arabic_fixes_reversed_leading_punctuation_safely(self) -> None:
        self.assertEqual(subtrans.polish_arabic_lines(["!هذا مذهل"]), ["هذا مذهل!"])
        self.assertEqual(subtrans.polish_arabic_lines(["؟أين تذهب"]), ["أين تذهب؟"])
        self.assertEqual(subtrans.polish_arabic_lines(["?أين أنت"]), ["أين أنت؟"])
        self.assertEqual(subtrans.polish_arabic_lines(["?!ماذا قلت"]), ["ماذا قلت؟!"])
        self.assertEqual(subtrans.polish_arabic_lines(["<i>!لا أصدق ذلك</i>"]), ["<i>لا أصدق ذلك!</i>"])
        self.assertEqual(subtrans.polish_arabic_lines(["- !انتظر لحظة", "- ؟أنت متأكد"]), ["- انتظر لحظة!", "- أنت متأكد؟"])
        # Already terminated or lone trailing period combined with leading `!`
        self.assertEqual(subtrans.polish_arabic_lines(["!يا إلهي."]), ["يا إلهي!"])
        self.assertEqual(subtrans.polish_arabic_lines(["!مرحباً بك!"]), ["مرحباً بك!"])
        # Never touch continuation ellipses, standalone punctuation, or non-Arabic text
        self.assertEqual(subtrans.polish_arabic_lines(["...وبعد ذلك ذهبنا"]), ["...وبعد ذلك ذهبنا"])
        self.assertEqual(subtrans.polish_arabic_lines(["..انتظر"]), ["..انتظر"])
        self.assertEqual(subtrans.polish_arabic_lines(["؟!"]), ["؟!"])
        self.assertEqual(subtrans.polish_arabic_lines(["!important"]), ["!important"])
        self.assertEqual(subtrans.polish_arabic_lines(["Wait?! مرحباً"]), ["Wait?! مرحباً"])

    def test_ass_arabic_font_auto_default_and_off_opt_out(self) -> None:
        # `off`/`none`/`original`/empty disable font replacement; `auto` picks a real installed font
        for disabled in ("", "off", "OFF", "none", "original", "false", "no"):
            self.assertEqual(subtrans.resolve_ass_arabic_font(disabled), "")
        auto_font = subtrans.resolve_ass_arabic_font("auto")
        self.assertTrue(bool(auto_font) and auto_font.lower() not in {"auto", "off", "none"})
        self.assertEqual(subtrans.resolve_ass_arabic_font("Dubai"), "Dubai")

        ass_src = "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                "Style: GJM_Main,Gandhi Sans,75,&H00FFFFFF,&H000000FF,&H00000000,&HA0000000,-1,0,0,0,100,100,0,0,1,3.6,1.5,2,225,225,60,1",
                "Style: Signs,Lato,54,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                "Dialogue: 0,0:00:01.00,0:00:03.00,GJM_Main,,0,0,0,,Hello there!",
                "Dialogue: 0,0:00:03.00,0:00:05.00,Signs,,0,0,0,,{\\pos(100,100)}CLOSED",
            ]
        )
        # `auto` replaces dialogue font while keeping Signs font intact
        doc_auto = subtrans.AssDocument.from_ass_text(ass_src, target_is_arabic=True, arabic_font="auto")
        styles_auto = {ln.split(":", 1)[1].strip().split(",")[0]: ln.split(":", 1)[1].strip().split(",") for ln in doc_auto.header_lines if ln.startswith("Style:")}
        self.assertEqual(styles_auto["GJM_Main"][1].strip(), auto_font)
        self.assertEqual(styles_auto["Signs"][1].strip(), "Lato")

        # `off` preserves original dialogue font even in Arabic mode, and never leaks literal "off" in non-Arabic mode
        doc_off = subtrans.AssDocument.from_ass_text(ass_src, target_is_arabic=True, arabic_font="off")
        styles_off = {ln.split(":", 1)[1].strip().split(",")[0]: ln.split(":", 1)[1].strip().split(",") for ln in doc_off.header_lines if ln.startswith("Style:")}
        self.assertEqual(styles_off["GJM_Main"][1].strip(), "Gandhi Sans")
        doc_es = subtrans.AssDocument.from_ass_text(ass_src, target_is_arabic=False, arabic_font="off")
        styles_es = {ln.split(":", 1)[1].strip().split(",")[0]: ln.split(":", 1)[1].strip().split(",") for ln in doc_es.header_lines if ln.startswith("Style:")}
        self.assertEqual(styles_es["GJM_Main"][1].strip(), "Gandhi Sans")

    def test_rtl_bidi_inside_full_line_ass_tags_only_and_46_char_wrap(self) -> None:
        # Full-line ASS italic & stacked bold+italic place RLE+RLM...PDF cleanly inside outer tags
        self.assertEqual(
            subtrans.wrap_rtl_subtitle_line(r"{\i1}ظننتها لطيفةً!{\i0}"),
            r"{\i1}" + subtrans.RLE + subtrans.RLM + "ظننتها لطيفةً!" + subtrans.PDF + r"{\i0}",
        )
        self.assertEqual(
            subtrans.wrap_rtl_subtitle_line(r"{\b1}{\i1}تنبيه مهم جداً!{\i0}{\b0}"),
            r"{\b1}{\i1}" + subtrans.RLE + subtrans.RLM + "تنبيه مهم جداً!" + subtrans.PDF + r"{\i0}{\b0}",
        )
        # Partial mid-line tags stay wrapped as a single RTL line so trailing punctuation & order stay intact
        self.assertEqual(
            subtrans.wrap_rtl_subtitle_line(r"{\i1}أنا{\i0} هنا!"),
            subtrans.RLE + subtrans.RLM + r"{\i1}أنا{\i0} هنا!" + subtrans.PDF,
        )
        self.assertEqual(
            subtrans.wrap_rtl_subtitle_line(r"عندما أقاتل {\i1}أنا{\i0} رجلاً،"),
            subtrans.RLE + subtrans.RLM + r"عندما أقاتل {\i1}أنا{\i0} رجلاً،" + subtrans.PDF,
        )
        self.assertEqual(
            subtrans.wrap_rtl_subtitle_line(r"{\i1}أولاً{\i0} ثم {\i1}ثانياً{\i0}"),
            subtrans.RLE + subtrans.RLM + r"{\i1}أولاً{\i0} ثم {\i1}ثانياً{\i0}" + subtrans.PDF,
        )

        # 46-char Arabic line wrap threshold: 49-char line splits cleanly, 43-char line stays single-line
        line_49 = "هذا المقر الرئيسي لصائدي الشياطين في العاصمة كلها"
        self.assertGreater(len(line_49), 46)
        self.assertEqual(len(subtrans.polish_arabic_lines([line_49], allow_wrap=True)), 2)

        line_43 = "هذا المقر الرئيسي لصائدي الشياطين في طوكيو!"
        self.assertLessEqual(len(line_43), 46)
        self.assertEqual(len(subtrans.polish_arabic_lines([line_43], allow_wrap=True)), 1)

    def test_arabic_prompt_includes_context_number_idioms_and_org_glossary(self) -> None:
        prompt = subtrans.build_system_prompt("Arabic", "", enable_glossary=True)
        self.assertIn("singular/dual/plural", prompt)
        self.assertIn("ألا تسمعني؟", prompt)
        self.assertIn("organization", prompt)


class V212StabilityAndUpgradeTests(unittest.TestCase):
    """Comprehensive regression & feature suite for v2.1.2 (Phase 1 audit fixes + 4 focused upgrades)."""

    def test_h1_is_sign_style_boundary_preserves_dialogue_and_signs(self) -> None:
        dialogue_styles = [
            "Default", "Default_Top", "Main_Top", "Top", "Thoughts",
            "Default_Thoughts", "Subtitle", "Italicized", "Shaded", "Centered",
        ]
        sign_styles = ["SignTop", "Signs", "TS_01", "Title", "OP_Romaji", "Ending_02"]
        all_styles = dialogue_styles + sign_styles
        lines = [
            "[Script Info]", "ScriptType: v4.00+", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        ]
        for st in all_styles:
            lines.append(f"Style: {st},Gandhi Sans,50,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,20,1")
        lines.extend(["[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"])
        for idx, st in enumerate(all_styles):
            lines.append(f"Dialogue: 0,0:00:{idx*2+1:02d}.00,0:00:{idx*2+2:02d}.00,{st},,0,0,0,,Dialogue text {idx}")

        doc = subtrans.AssDocument.from_ass_text("\n".join(lines), target_is_arabic=True, arabic_font="Dubai")
        style_map = {
            ln.split(":", 1)[1].split(",", 1)[0].strip(): [p.strip() for p in ln.split(":", 1)[1].split(",")]
            for ln in doc.header_lines
            if ln.startswith("Style:")
        }
        for st in dialogue_styles:
            self.assertEqual(style_map[st][1], "Dubai", f"Dialogue style {st!r} must receive Arabic font!")
        for st in sign_styles:
            self.assertEqual(style_map[st][1], "Gandhi Sans", f"Sign/OP/ED style {st!r} must keep original font!")

    def test_h2_star_default_style_treated_as_dialogue_not_sign(self) -> None:
        ass_src = "\n".join([
            "[Script Info]", "ScriptType: v4.00+", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: *Default,Lato,50,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,20,1",
            "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            "Dialogue: 0,0:00:01.00,0:00:03.00,*Default,Sakura,0,0,0,,[sighs] Wait!",
            "Dialogue: 0,0:00:05.00,0:00:07.00,*Default,Kenji,0,0,0,,[sighs] Wait!",
            "Dialogue: 0,0:00:08.00,0:00:10.00,*Default,,0,0,0,,1999",
        ])
        doc = subtrans.AssDocument.from_ass_text(ass_src, strip_sdh=True, target_is_arabic=True, arabic_font="Dubai")
        self.assertEqual(len(doc.cues), 3, "*Default dialogue must neither deduplicate nor drop numeric spoken lines")
        self.assertEqual(doc.cues[0].text_lines, ["Wait!"])
        self.assertEqual(doc.cues[0].speaker, "Sakura")
        self.assertEqual(doc.cues[1].speaker, "Kenji")
        self.assertEqual(doc.cues[2].text_lines, ["1999"])
        self.assertTrue(all(not s.is_sign for s in doc.slots))

    def test_h3_stream_ffmpeg_srt_timeout_cancel_and_win_job_object(self) -> None:
        if os.name == "nt":
            self.assertIsNotNone(subtrans._ensure_win_kill_on_close_job(), "Windows Job Object must initialize cleanly")

        with tempfile.TemporaryDirectory() as td:
            ipc = Path(td) / "ff_srt.progress"
            reporter = subtrans.IPCReporter(ipc)
            with self.assertRaises(RuntimeError) as ctx:
                list(subtrans.stream_ffmpeg_srt([sys.executable, "-c", "import time; time.sleep(15)"], reporter=reporter, timeout_secs=0.35))
            self.assertIn("انتهت مهلة", str(ctx.exception))
            self.assertEqual(len(subtrans._ACTIVE_CHILD_PROCS), 0)

            def _cancel_later() -> None:
                import time as _t
                _t.sleep(0.2)
                reporter.cancel_path.write_text("1", encoding="utf-8")

            threading.Thread(target=_cancel_later, daemon=True).start()
            with self.assertRaises(subtrans.CancelledError):
                list(subtrans.stream_ffmpeg_srt([sys.executable, "-c", "import time; time.sleep(15)"], reporter=reporter, timeout_secs=10.0))
            self.assertEqual(len(subtrans._ACTIVE_CHILD_PROCS), 0)

    def test_h4_smart_resume_retries_fallbacks_and_caps_large_micropatch(self) -> None:
        seen_batches: List[List[int]] = []

        class SelectiveSSEHandler(http.server.BaseHTTPRequestHandler):
            mode = "retry_fb"

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                nd = body["messages"][-1]["content"].split("<<<DIALOGUE_NDJSON>>>\n", 1)[1]
                items = [json.loads(ln) for ln in nd.strip().splitlines()]
                ids = [it["i"] for it in items]
                seen_batches.append(ids)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                if SelectiveSSEHandler.mode == "out_of_order" and len(seen_batches) == 1:
                    # Emit ONLY the last cue (#20) in batch 1, leaving 19 interior cues missing (>16 cap!)
                    out = json.dumps({"i": 20, "t": "ترجمة السطر 20"}, ensure_ascii=False)
                    chunk = {"choices": [{"delta": {"content": out + "\n"}, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                else:
                    for it in items:
                        out = json.dumps({"i": it["i"], "t": f"مترجم سليم {it['i']}"}, ensure_ascii=False)
                        chunk = {"choices": [{"delta": {"content": out + "\n"}, "finish_reason": None}]}
                        self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, fmt: str, *args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SelectiveSSEHandler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                # (a) Prior .partial had cue #2 in fallback_seqs -> Smart Resume must retry cue #2!
                src = td_p / "retry.srt"
                src.write_text(
                    "1\n00:00:01,000 --> 00:00:02,000\nOne.\n\n"
                    "2\n00:00:03,000 --> 00:00:04,000\nTwo.\n\n"
                    "3\n00:00:05,000 --> 00:00:06,000\nThree.\n",
                    encoding="utf-8",
                )
                cues = list(subtrans.filter_pure_dialogue_stream(subtrans.read_srt_vtt_stream(io.StringIO(src.read_text(encoding="utf-8")))))
                ckpt = td_p / "retry.partial"
                subtrans.save_sparse_checkpoint(
                    ckpt,
                    subtrans.compute_cues_fingerprint(cues, "Arabic"),
                    {
                        1: subtrans.DialogueCue(1, cues[0].time_line, ["واحد"]),
                        2: subtrans.DialogueCue(2, cues[1].time_line, ["Two."]),
                    },
                    {2},
                )
                out_srt = td_p / "retry.ar.srt"
                ipc = td_p / "retry.progress"
                cfg = subtrans.CLIConfig(
                    model="mock", fallback_models="mock", base_url=f"http://127.0.0.1:{port}/v1",
                    ffmpeg_bin="", video_url="", sub_track_id=0, ff_index=-1,
                    subtitle_url=str(src), dest_lang="Arabic", batch_size=20, first_batch_size=10,
                    output_path=str(out_srt), ipc_path=str(ipc), checkpoint_path=str(ckpt),
                    extra_prompt="", strip_sdh="yes", force_restart=False, glossary_scope="off",
                )
                subtrans.run_pipeline(cfg, ipc)
                self.assertIn(2, seen_batches[0], "Smart Resume must re-queue prior fallback cue #2!")
                final_txt = out_srt.read_text(encoding="utf-8-sig")
                self.assertIn("مترجم سليم 2", final_txt)
                self.assertNotIn("Two.", final_txt)

                # (b) Out-of-order stream drop leaving 19 missing cues (>16 cap) defers cleanly to next full batch
                seen_batches.clear()
                SelectiveSSEHandler.mode = "out_of_order"
                blocks = [f"{i}\n00:00:{i:02d},000 --> 00:00:{i:02d},500\nLine {i}.\n" for i in range(1, 21)]
                src2 = td_p / "ooo.srt"
                src2.write_text("\n".join(blocks), encoding="utf-8")
                out2 = td_p / "ooo.ar.srt"
                ipc2 = td_p / "ooo.progress"
                cfg2 = subtrans.CLIConfig(
                    model="mock", fallback_models="mock", base_url=f"http://127.0.0.1:{port}/v1",
                    ffmpeg_bin="", video_url="", sub_track_id=0, ff_index=-1,
                    subtitle_url=str(src2), dest_lang="Arabic", batch_size=20, first_batch_size=20,
                    output_path=str(out2), ipc_path=str(ipc2), checkpoint_path=str(td_p / "ooo.partial"),
                    extra_prompt="", strip_sdh="yes", force_restart=True, glossary_scope="off",
                )
                subtrans.run_pipeline(cfg2, ipc2)
                self.assertEqual(len(seen_batches), 2, "19 missing cues must defer to batch #2 rather than micro-patching")
                self.assertEqual(seen_batches[1], list(range(1, 20)))
                self.assertEqual(json.loads(ipc2.read_text(encoding="utf-8"))["untranslated_fallback_count"], 0)
        finally:
            server.shutdown()
            server.server_close()

    def test_h5_local_ass_in_srt_mode_uses_5_layer_filter_without_ffmpeg(self) -> None:
        ass_lines = [
            "[Script Info]", "ScriptType: v4.00+", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: Default,Arial,50,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,20,1",
            "Style: Grunge,Wingdings,50,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,2",
            "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            r"Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Hello world!",
            r"Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,fx,{\k20}Karaoke",
            r"Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,{\p1}m 0 0 l 100 0 100 50{\p0}",
            r"Dialogue: 0,0:00:01.00,0:00:02.00,Grunge,,0,0,0,,J",
        ]
        for f in range(15):
            ass_lines.append(f"Dialogue: 0,0:00:05.{f*4:02d},0:00:05.{f*4+4:02d},Sign,,0,0,0,,{{\\pos({100+f},200)}}TOKYO")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "anime.ass"
            p.write_text("\n".join(ass_lines), encoding="utf-8")
            # Pass a bogus ffmpeg path; local .ass MUST parse natively without ever invoking ffmpeg!
            cues = list(subtrans.read_external_subtitle(str(p), ffmpeg_bin="__must_not_invoke_ffmpeg__"))
            self.assertEqual(len(cues), 2)
            self.assertEqual([c.text_lines[0] for c in cues], ["Hello world!", "TOKYO"])

    def test_m1_bare_ass_closing_tags_r_reset_and_b700_override(self) -> None:
        lt_b, lines_b, _, _ = subtrans.extract_ass_translatable_body(r"{\b1}Bold{\b} plain", target_is_arabic=True)
        self.assertEqual(lt_b, "")
        self.assertEqual(lines_b, ["<b>Bold</b> plain"])

        lt_u, lines_u, _, _ = subtrans.extract_ass_translatable_body(r"{\u1}Under{\u} plain", target_is_arabic=True)
        self.assertEqual(lt_u, "")
        self.assertEqual(lines_u, ["<u>Under</u> plain"])

        lt_s, lines_s, _, _ = subtrans.extract_ass_translatable_body(r"{\s1}Strike{\s} plain", target_is_arabic=True)
        self.assertEqual(lt_s, "")
        self.assertEqual(lines_s, ["<s>Strike</s> plain"])

        # Mid-line `\r` closes open `<i>` cleanly and prevents stray `{\i}` from emitting a second `</i>`
        _, lines_r, mid_r, _ = subtrans.extract_ass_translatable_body(r"{\i1}Italic{\r}Normal{\i}", target_is_arabic=True)
        self.assertEqual(lines_r, ["<i>Italic</i>⟦M0⟧Normal"])
        self.assertEqual(mid_r, {"⟦M0⟧": r"{\r}"})

        # Numeric ASS bold weight `\b700` preserved in leading_tags; `\fe-1` preserved in non-Arabic mode
        lt_w, _, _, _ = subtrans.extract_ass_translatable_body(r"{\b700}Heavy text", target_is_arabic=True)
        self.assertEqual(lt_w, r"{\b700}")
        lt_fe, _, _, _ = subtrans.extract_ass_translatable_body(r"{\fe-1}Foreign", target_is_arabic=False)
        self.assertEqual(lt_fe, r"{\fe-1}")

    def test_m7_polish_arabic_multiline_period_digits_and_combined_ass_bidi(self) -> None:
        self.assertEqual(
            subtrans.polish_arabic_lines(["!يا إلهي.", "ماذا حدث؟"], allow_wrap=False),
            ["يا إلهي!", "ماذا حدث؟"],
        )
        self.assertEqual(subtrans.polish_arabic_lines(["!100 مرة قلت لك"], allow_wrap=False), ["100 مرة قلت لك!"])
        self.assertEqual(subtrans.polish_arabic_lines(["؟3 أيام فقط"], allow_wrap=False), ["3 أيام فقط؟"])
        self.assertEqual(
            subtrans.wrap_rtl_subtitle_line(r"{\b1\i1}تنبيه مهم جداً!{\i0\b0}"),
            r"{\b1\i1}" + subtrans.RLE + subtrans.RLM + "تنبيه مهم جداً!" + subtrans.PDF + r"{\i0\b0}",
        )

    def test_m9_compact_atomic_tmp_and_atomic_bytes_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            long_name = ("فيلم_أنمي_طويل_جداً_" * 8) + ".ar.srt"
            target = Path(td) / long_name
            tmp_p = subtrans._compact_atomic_tmp_path(target)
            self.assertLessEqual(len(tmp_p.name), 24, f"Compact temp name must stay short: {tmp_p.name}")
            subtrans.write_bytes_atomic(target, b"hello-bytes")
            self.assertEqual(target.read_bytes(), b"hello-bytes")

    def test_upgrade1_lru_frequency_glossary_and_clear_glossary_cli(self) -> None:
        glossary = {"HeroA": "البطل أ (م)", "HeroB": "البطلة ب (ث)"}
        meta = {
            "HeroA": {"count": 15, "last_seen": 100},
            "HeroB": {"count": 12, "last_seen": 110},
        }
        for i in range(45):
            k = f"Minor_{i:02d}"
            glossary[k] = f"ثانوي {i}"
            meta[k] = {"count": 1, "last_seen": 200 + i}

        selected = subtrans.select_top_glossary_entries(glossary, meta, limit=40)
        self.assertEqual(len(selected), 40)
        self.assertIn("HeroA", selected, "High-frequency protagonist must NOT be evicted by one-off minor terms!")
        self.assertIn("HeroB", selected, "High-frequency protagonist must NOT be evicted by one-off minor terms!")
        self.assertIn("Minor_44", selected, "Most recent minor term must stay retained via LRU slots!")

        # Mention touch + v3 save/load + `--clear-glossary` CLI without API key
        cues = [subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:02,000", ["HeroA spoke to Minor_44."], speaker="HeroB")]
        self.assertTrue(subtrans.touch_glossary_mentions(glossary, meta, cues, now_ts=500))
        self.assertEqual(meta["HeroA"]["count"], 16)
        self.assertEqual(meta["HeroB"]["count"], 13)
        self.assertEqual(meta["Minor_44"]["count"], 2)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cache = td_p / "cache"
            cache.mkdir()
            vid = td_p / "Series" / "Ep01.mkv"
            cfg = subtrans.CLIConfig(
                model="", fallback_models="", base_url="", ffmpeg_bin="", video_url=str(vid),
                sub_track_id=0, ff_index=-1, subtitle_url="", dest_lang="Arabic",
                batch_size=20, first_batch_size=10, output_path=str(td_p / "Ep01.ar.srt"),
                ipc_path=str(cache / "run.progress"), extra_prompt="", strip_sdh="yes",
                force_restart=False, glossary_scope="folder",
            )
            g_path = subtrans.resolve_glossary_path(cfg, cache)
            assert g_path is not None
            subtrans.save_glossary(g_path, glossary, meta, scope_hint=str(vid.parent))
            loaded_g, loaded_m = subtrans.load_glossary_with_meta(g_path)
            self.assertEqual(len(loaded_g), 40)
            self.assertEqual(loaded_m["HeroA"]["count"], 16)

            # Invoke `--clear-glossary` via CLI without any API key configured
            cmd = [
                sys.executable, str(SCRIPT_DIR / "subtrans.py"),
                "--clear-glossary",
                f"--video-url={vid}",
                f"--ipc-path={cache / 'run.progress'}",
                "--dest-lang=Arabic",
                "--glossary-scope=folder",
            ]
            r1 = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=15)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertIn("CLEARED", r1.stdout)
            self.assertFalse(g_path.exists())
            r2 = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=15)
            self.assertEqual(r2.returncode, 0)
            self.assertIn("NOT_FOUND", r2.stdout)

    def test_upgrade2_dual_batch_cap_cues_and_source_chars(self) -> None:
        dense_cues = [
            subtrans.DialogueCue(i, f"00:00:{i%60:02d},000 --> 00:00:{i%60:02d},500", ["x" * 200])
            for i in range(1, 101)
        ]
        win, is_bf = subtrans.select_next_seek_aware_window(
            dense_cues, {}, anchor_idx=0, limit=120, max_chars=subtrans.MAX_BATCH_SOURCE_CHARS
        )
        self.assertFalse(is_bf)
        self.assertEqual(len(win), 17, "17 x 200 = 3400 <= 3500 chars cap must trigger before 120 cues!")

        # A single giant cue (>3500 chars) must still make forward progress (never return empty)
        giant = [subtrans.DialogueCue(1, "00:00:01,000 --> 00:00:05,000", ["y" * 5000])]
        win_g, _ = subtrans.select_next_seek_aware_window(giant, {}, 0, limit=120, max_chars=3500)
        self.assertEqual(len(win_g), 1)

    def test_upgrade3_arabic_preposition_wrap_wrapstyle_zero_and_font_calibration(self) -> None:
        # Sentence where preposition `إلى` sits right at midpoint: line 1 MUST NOT end with `إلى`!
        s = "سنذهب جميعاً غداً صباحاً إلى المدرسة الجديدة الكبيرة"
        wrapped = subtrans.wrap_long_arabic_single_line([s], max_chars=46)
        self.assertEqual(len(wrapped), 2)
        self.assertFalse(wrapped[0].endswith("إلى"), f"Line 1 must not orphan preposition 'إلى': {wrapped}")
        self.assertTrue(wrapped[1].startswith("إلى"), f"Line 2 should keep preposition attached: {wrapped}")

        # WrapStyle: 2 -> 0 + Dubai font-size calibration (50 * 1.14 = 57) in Arabic mode
        ass_src = "\n".join([
            "[Script Info]", "ScriptType: v4.00+", "WrapStyle: 2", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: Default,Gandhi Sans,50,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,20,20,20,1",
            "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Hello world!",
        ])
        doc_ar = subtrans.AssDocument.from_ass_text(ass_src, target_is_arabic=True, arabic_font="Dubai")
        self.assertIn("WrapStyle: 0", doc_ar.header_lines)
        self.assertNotIn("WrapStyle: 2", doc_ar.header_lines)
        st_line = [ln for ln in doc_ar.header_lines if ln.startswith("Style: Default,")][0]
        self.assertIn("Style: Default,Dubai,57,", st_line)

        # Non-Arabic preserves WrapStyle: 2 and original Fontsize
        doc_en = subtrans.AssDocument.from_ass_text(ass_src, target_is_arabic=False, arabic_font="off")
        self.assertIn("WrapStyle: 2", doc_en.header_lines)
        st_en = [ln for ln in doc_en.header_lines if ln.startswith("Style: Default,")][0]
        self.assertIn("Style: Default,Gandhi Sans,50,", st_en)

    def test_h6_installers_enforce_sha256_and_zipslip_guards(self) -> None:
        ps1 = (REPO_ROOT / "install.ps1").read_text(encoding="utf-8")
        sh = (REPO_ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("Verify-ReleaseArchiveSha256", ps1)
        self.assertIn("Get-FileHash", ps1)
        self.assertIn("Remove-UoscButtonIfPresent", ps1.split("BtnUninstall.Add_Click", 1)[1])
        self.assertIn("sha256sum", sh)
        self.assertIn("root_prefix", sh)


if __name__ == "__main__":
    unittest.main()
