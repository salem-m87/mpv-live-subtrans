# mpv-live-subtrans

**ترجمة فورية حية للأفلام والمسلسلات داخل مشغّل [mpv](https://mpv.io/) بالذكاء الاصطناعي — بدون أي مكتبات خارجية**

**Zero-Dependency Live Streaming AI Subtitle Translator for [mpv](https://mpv.io/)**

[العربية](#-نظرة-عامة) · [English](#-english-documentation)

---

## 🎬 نظرة عامة

إضافة **`mpv-live-subtrans`** هي أداة متكاملة لمشغّل `mpv` تترجم مسارات الترجمة (المدمجة داخل الفيديو أو الخارجية) **أثناء المشاهدة في الوقت الفعلي (<bdi>Live Streaming</bdi>)** باستخدام نماذج **<bdi>Google Gemini</bdi>** افتراضياً (أو أي مزوّد متوافق مع واجهة <bdi>OpenAI</bdi> مثل <bdi>OpenAI</bdi> و <bdi>DeepSeek</bdi> و <bdi>Groq</bdi> و <bdi>OpenRouter</bdi> والخوادم المحلية <bdi>Ollama</bdi>).

تبدأ الأسطر المترجمة بالظهور على الشاشة خلال ثوانٍ من الضغط على <bdi>**`Ctrl+t`**</bdi>، وتُحفظ تلقائياً بجانب ملف الفيديو بصيغة <bdi>`.ar.srt`</bdi> متوافقة تماماً مع اتجاه الكتابة من اليمين إلى اليسار (<bdi>RTL</bdi>).

### أبرز المميزات
- **صفر مكتبات خارجية (<bdi>`Zero pip dependencies`</bdi>):** يعتمد محرك <bdi>Python</bdi> بالكامل على المكتبة القياسية فقط (<bdi>`Python 3.8+`</bdi>) — لا حاجة لتثبيت <bdi>`openai`</bdi> أو أي حزم إضافية.
- **قفل صارم للأسطر (<bdi>`1-to-1 NDJSON Line-Locking`</bdi>) + ترقيع ذكي:** يمنع انزياح التوقيت أو دمج الجمل بين الأسطر، وإذا أسقط النموذج أي سطر داخلي يعيد المحرك طلبه تلقائياً بطلب مصغّر (<bdi>`Micro-Patch`</bdi>) مع سياق الأسطر المجاورة.
- **تنقية الحوار الصافي (<bdi>`Pure-Dialogue SDH Filter`</bdi>):** يختار مسار الحوار النظيف تلقائياً بدلاً من مسارات ضعاف السمع (<bdi>`SDH/CC`</bdi>) ويتجاوز المسارات الصورية (<bdi>`Blu-ray PGS`</bdi>)، ويزيل الأوصاف الصوتية مثل <bdi>`[sighs]`</bdi> و <bdi>`(whispers)`</bdi> وأسماء المتحدثين <bdi>`MAN:`</bdi> وشارات الموسيقى `♪` مع الحفاظ على التوقيت الأصلي بالمللي ثانية.
- **الاستئناف الذكي (<bdi>`Smart Checkpoint & Resume`</bdi>):** يمكنك إيقاف الترجمة في أي لحظة أو إغلاق `mpv`، وعند الضغط على <bdi>`Ctrl+t`</bdi> لاحقاً يتحقق المحرك من آخر سطر مترجم ويستعيد سياق الحوار ويكمل من السطر التالي مباشرة.
- **قاطع دائرة ذكي وتدوير تلقائي للنماذج (<bdi>`Circuit Breaker`</bdi>):** عند انتهاء الحصة اليومية لنموذج مجاني أو ازدحام الخادم (<bdi>`503/504`</bdi>)، ينتقل فوراً للنموذج الاحتياطي التالي دون تعليق المشاهدة، مع عرض عداد تنازلي حي بالثانية على الشاشة عند تهدئة حدّ الدقيقة (<bdi>`429 RPM`</bdi>).
- **دعم الترجمة المزدوجة (<bdi>`Alt+t`</bdi>) وتكامل اختياري مع واجهة `uosc`:** يعمل بكفاءة كاملة في `mpv` الخام، وإذا كانت واجهة `uosc` مثبتة يوفر قائمة تفاعلية متكاملة وزر تحكم بحالة البث الحية.
- **محلل مدمج للترجمات الخارجية بدون `ffmpeg`:** يقرأ ملفات <bdi>`.srt`</bdi> و <bdi>`.vtt`</bdi> و <bdi>`.ass`</bdi> و <bdi>`.ssa`</bdi> الخارجية مباشرة عبر <bdi>Python</bdi> حتى لو لم يكن `ffmpeg` مثبتاً (لا يلزم `ffmpeg` إلا لاستخراج المسارات المدمجة داخل حاويات الفيديو مثل <bdi>`MKV/MP4`</bdi>).

---

## ⚙️ المتطلبات

1. **مشغّل [mpv](https://mpv.io/)** (الإصدار <bdi>`0.35+`</bdi> أو أحدث؛ وجود `uosc` اختياري تماماً).
2. **بيئة [Python](https://www.python.org/)** الإصدار <bdi>`3.8+`</bdi> أو أحدث (أو أداة [`uv`](https://docs.astral.sh/uv/)).
3. **أداة [FFmpeg](https://ffmpeg.org/)** *(مطلوبة فقط لاستخراج الترجمات المدمجة داخل ملفات الفيديو؛ غير مطلوبة لملفات <bdi>`.srt`</bdi> و <bdi>`.vtt`</bdi> و <bdi>`.ass`</bdi> الخارجية)*.
4. **مفتاح <bdi>Gemini API</bdi>** مجاني من [Google AI Studio](https://aistudio.google.com/apikey) (أو مفتاح أي مزوّد متوافق).

---

## 🚀 التثبيت السريع

انسخ مجلد <bdi>`scripts/llm-subtrans`</bdi> إلى مجلد إعدادات `mpv` حسب نظامك:

| النظام | مسار إعدادات `mpv` |
|---|---|
| **نظام Windows (تثبيت عادي)** | <bdi>`%APPDATA%\mpv\`</bdi> |
| **نظام Windows (نسخة محمولة Portable)** | `<مجلد mpv>\portable_config\` *(أو `<مجلد mpv>\` مباشرة)* |
| **نظاما Linux / macOS** | <bdi>`~/.config/mpv/`</bdi> |

بحيث يصبح الهيكل كالتالي:
```text
<mpv-config>/
├── scripts/
│   └── llm-subtrans/
│       ├── main.lua
│       └── subtrans.py
└── script-opts/
    └── llm_subtrans.conf
```

### إعداد مفتاح الـ API

انسخ ملف المثال `script-opts/llm_subtrans.conf.example` إلى `script-opts/llm_subtrans.conf` وأضف مفتاحك (بدون مسافات حول `=`):

```ini
api_key=YOUR_GEMINI_API_KEY
```

> **بديل بدون ملف إعدادات:** يمكنك تعيين متغير البيئة `GEMINI_API_KEY` (أو `OPENAI_API_KEY` / `OPENROUTER_API_KEY` / `GROQ_API_KEY` / `DEEPSEEK_API_KEY`) في نظام التشغيل وسيكتشفه السكربت تلقائياً.

---

## ⌨️ اختصارات لوحة المفاتيح

تعمل الاختصارات التالية افتراضياً فور التثبيت دون الحاجة لتعديل `input.conf`:

| الاختصار | الوظيفة |
|---|---|
| **`Ctrl+t`** | بدء بث الترجمة / إيقاف مؤقت / استئناف ذكي / تفعيل الترجمة المحفوظة (والضغط مرتين لإعادة الترجمة من الصفر) |
| **`Alt+t`** | تشغيل أو إيقاف **الترجمة المزدوجة** (العربية بالأسفل + المصدر بالأعلى) |
| **`Ctrl+Shift+t`** | فتح قائمة `mpv-live-subtrans` التفاعلية (مع `uosc`)، أو التبديل بين النماذج المعتمدة وحفظها (بدون `uosc`) |

### تخصيص الاختصارات في `input.conf` (اختياري)
```ini
Ctrl+t script-binding llm_subtrans/subtrans
Alt+t  script-binding llm_subtrans/dual_sub
Ctrl+T script-binding llm_subtrans/open_menu
# اختصارات إضافية اختيارية:
# Ctrl+Alt+t script-binding llm_subtrans/subtrans_force
# Alt+m      script-binding llm_subtrans/cycle_model
```

### إضافة زر للشريط السفلي في `uosc` (اختياري)
إذا كنت تستخدم واجهة [`uosc`](https://github.com/tomasklaen/uosc)، أضف `button:llm_subtrans` داخل خيار `controls=` في ملف `script-opts/uosc.conf` ليظهر زر الترجمة مع شارة نسبة التقدم الحية.

---

## 🛠️ خيارات الإعداد (`script-opts/llm_subtrans.conf`)

| الخيار | القيمة الافتراضية | الوصف |
|---|---|---|
| `api_key` | *(فارغ — يقرأ من البيئة)* | مفتاح الـ API للمزوّد |
| `dest_lang` | `Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)` | اللغة والأسلوب المستهدف للترجمة |
| `target_lang_code` | *(تلقائي مثل `ar`)* | رمز اللغة للاحقة الملف المحفوظ (`.ar.srt`) |
| `model` | *(تلقائي: `gemini-3-flash-preview`)* | النموذج الأساسي للترجمة |
| `fallback_models` | *(سلسلة نماذج Gemini Flash تلقائياً)* | قائمة النماذج الاحتياطية مفصولة بفواصل `,` |
| `base_url` | *(يُكتشف تلقائياً من المفتاح)* | رابط الخادم المتوافق مع OpenAI (يدعم `http://localhost:11434/v1` لـ Ollama بدون مفتاح) |
| `first_batch_size` | `20` | عدد أسطر الدفعة الأولى لسرعة ظهور الترجمة فور البدء |
| `batch_size` | `120` | عدد الأسطر في كل دفعة لاحقة |
| `strip_sdh` | `yes` | إزالة المؤثرات الصوتية `[sighs]` و`(whispers)` والشارات الموسيقية `♪` |
| `save_next_to_video` | `yes` | حفظ ملف الترجمة النهائي بجانب ملف الفيديو (يتحول تلقائياً لمجلد `cache` إذا كان المجلد للقراءة فقط) |
| `output_dir` | `~~/cache/llm_subtrans_subtitles` | مجلد التخزين المؤقت وملفات الحالة |
| `extra_prompt` | *(فارغ)* | تعليمات إضافية تُلحق ببرومبت النظام |
| `python_bin` | *(اكتشاف تلقائي)* | مسار مخصّص لـ Python أو `uv` إن لزم |
| `ffmpeg_bin` | *(اكتشاف تلقائي)* | مسار مخصّص لأداة `ffmpeg` إن لزم |

---
---

## 🌍 English Documentation

**`mpv-live-subtrans`** is a self-contained, zero-dependency live streaming subtitle translator for **mpv**. It extracts embedded or external subtitles on the fly, filters out hearing-impaired (SDH) clutter, streams context-aware translations in real time using **Google Gemini** by default (or any OpenAI-compatible API including OpenAI, OpenRouter, Groq, DeepSeek, and local Ollama/LM Studio), and hot-reloads the translated `.srt` track seamlessly while you watch.

### Key Highlights
- **Zero External Python Packages:** Runs purely on the Python `3.8+` standard library (`urllib`, `json`, `ssl`, `subprocess`) — no `pip install` or virtual environment required.
- **Strict 1-to-1 NDJSON Synchronization & Micro-Patching:** Every cue is locked by its integer ID (`{"i": 42, "src": "..."}` → `{"i": 42, "t": "..."}`), eliminating subtitle drift. Any skipped interior ID is automatically recovered via a targeted micro-request with surrounding context.
- **Pure-Dialogue SDH Filter & Smart Track Scoring:** Automatically prefers clean dialogue tracks over SDH/CC and skips bitmap tracks (Blu-ray PGS/VobSub). Strips `[sighs]`, `(whispers)`, `SPEAKER:`, and `♪` music cues while preserving exact original timestamps.
- **Smart Checkpoint & Resume:** Pause or close `mpv` anytime; pressing `Ctrl+t` later validates already-translated cues by timestamp, restores recent dialogue context, and resumes from the exact next cue.
- **Session Circuit Breaker & Live Telemetry:** Instantly rotates across fallback models on daily quota exhaustion (`PerDay`), `404`, or `503/504` timeouts, and displays live 1-second RPM cooldown countdowns on mpv's OSD (and optional `uosc` button/menu).
- **Built-in SRT/VTT/ASS Parsers:** External `.srt`, `.vtt`, and `.ass`/`.ssa` subtitles work out of the box even without `ffmpeg` installed (`ffmpeg` is only required for demuxing embedded subtitle tracks from video containers).
- **Multi-Language & Automatic RTL BiDi Support:** Defaults to natural cinematic Arabic (with automatic `U+200F` Right-to-Left Marks for proper punctuation placement), and adapts cleanly to any `dest_lang` (Spanish, French, Turkish, English, etc.).

### Requirements
- **mpv** `0.35+` (`uosc` is optional)
- **Python** `3.8+` (or `uv`) — standard library only
- **FFmpeg** *(only required for embedded video subtitle tracks)*

### Installation
1. Copy `scripts/llm-subtrans/` into your mpv configuration directory:
   - **Windows:** `%APPDATA%\mpv\scripts\llm-subtrans\` (or `<mpv-dir>\portable_config\scripts\llm-subtrans\`)
   - **Linux / macOS:** `~/.config/mpv/scripts/llm-subtrans/`
2. Copy `script-opts/llm_subtrans.conf.example` to `<mpv-config>/script-opts/llm_subtrans.conf` and set your API key:
   ```ini
   api_key=YOUR_GEMINI_API_KEY
   ```
   *(Alternatively, export `GEMINI_API_KEY` or `OPENAI_API_KEY` in your OS environment — no `.conf` file required! For non-Arabic target languages, set e.g. `dest_lang=Spanish` in `llm_subtrans.conf`.)*

### Default Shortcuts
- **`Ctrl+t`** — Start live translation / Pause / Smart Resume / Activate saved translation (press twice within 4s when already active to force re-translate)
- **`Alt+t`** — Toggle dual subtitles (translated primary + source secondary)
- **`Ctrl+Shift+t`** — Open interactive `uosc` menu (if `uosc` is installed) or cycle configured models

---

## 📜 Credits & License

- Inspired by the live subtitle streaming concept of [sorz/mpv-llm-subtrans](https://github.com/sorz/mpv-llm-subtrans), independently engineered from scratch as a zero-dependency NDJSON streaming engine.
- Released under the [MIT License](LICENSE).
