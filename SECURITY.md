# Security Policy

## API Key Handling & Privacy Guarantees

`mpv-live-subtrans` is designed around zero external dependencies and local credential isolation:

1. **No Process Environment Injection:** `main.lua` omits `env` when spawning `subtrans.py`, preventing `mpv --log-file` from dumping OS environment variables or API keys.
2. **Safe Key Storage Methods:**
   - `script-opts/llm_subtrans.conf` (`api_key=...`)
   - `api_key_file=/path/to/secret.key` in `llm_subtrans.conf` (or `--script-opts=llm_subtrans-api_key_file=...`)
   - OS environment variables (`LLM_SUBTRANS_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `GROQ_API_KEY`)
   - **Important:** Do **not** pass raw API keys on the `mpv` command line via `--script-opts=llm_subtrans-api_key=...`, because `mpv`'s core (`cplayer`) logs all raw command-line flags when `--log-file` is enabled and exposes them in OS process listings.
3. **Diagnostic & IPC Redaction:** When `debug_log=yes` is enabled, `RedactingFormatter` scrubs both log messages and full Python exception tracebacks before writing to `subtrans.debug.log`, and fatal IPC `panic` payloads are scrubbed via `redact_secrets()`.
4. **Remote Subtitle Safety:** External `HTTP/HTTPS` subtitle fetching enforces a 5 MB cap, 20s timeout, HTML response rejection, and pre-flight blocking of redirects to non-HTTP(S) schemes.

## Supported Versions

| Version | Supported |
| --- | --- |
| `2.0.x` | ✅ Yes |
| `< 2.0.0` | ❌ Upgrade to `v2.0.0+` |

## Reporting a Vulnerability

Please report security vulnerabilities privately via [GitHub Private Vulnerability Reporting](https://github.com/salem-m87/mpv-live-subtrans/security/advisories/new) rather than opening a public issue. Never include real API keys in any report.
