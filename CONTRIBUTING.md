# Contributing to `mpv-live-subtrans`

Contributions, bug reports, and ideas are welcome!

## Core Design Principles
1. **Zero External Dependencies:** `scripts/llm-subtrans/subtrans.py` must run strictly on the **Python 3.8+ standard library** (`no pip packages`).
2. **Two-File Runtime Footprint:** Keep the plugin self-contained as `scripts/llm-subtrans/main.lua` and `scripts/llm-subtrans/subtrans.py` so users can install or update cleanly without import-path or stale-file issues.
3. **Credential Safety:** Never commit real API keys, never inject secrets into `mpv` subprocess `env`, and ensure any new logging/IPC paths pass through secret redaction.

## Running the Test Suites

### Python + Contract + Headless `mpv` E2E Tests
```bash
python -m py_compile scripts/llm-subtrans/subtrans.py tests/test_subtrans.py
python -m unittest discover -s tests -v
```

### Lua Behavioral Tests
Run with `lua5.2`, `luajit`, or `mpv` directly:
```bash
lua5.2 tests/test_main_lua.lua
# or inside mpv's embedded LuaJIT:
mpv --no-config --vo=null --ao=null --idle=once --script=tests/test_main_lua.lua
```

## Pull Request Checklist
- Keep changes focused and add/update tests in `tests/test_subtrans.py` or `tests/test_main_lua.lua`.
- If you change default models, env var precedence, or options, keep `main.lua`, `subtrans.py`, `script-opts/llm_subtrans.conf.example`, and `README.md` in sync (verified by `test_lua_python_and_conf_contract_parity_L4`).
- Update `CHANGELOG.md` when appropriate.
