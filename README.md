<div align="center">

# mpv-live-subtrans

<p dir="rtl"><strong>ترجمة فورية حية للأفلام والمسلسلات داخل مشغّل <a href="https://mpv.io/">mpv</a> بالذكاء الاصطناعي — بدون أي مكتبات خارجية</strong></p>
<p dir="ltr"><strong>Zero-Dependency Live Streaming AI Subtitle Translator for <a href="https://mpv.io/">mpv</a></strong></p>

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B%20(Zero%20Deps)-3776AB.svg)](https://www.python.org/)
[![mpv 0.36+](https://img.shields.io/badge/mpv-0.36%2B-67216F.svg)](https://mpv.io/)
[![Tests](https://github.com/salem-m87/mpv-live-subtrans/actions/workflows/tests.yml/badge.svg)](https://github.com/salem-m87/mpv-live-subtrans/actions/workflows/tests.yml)

[**العربية**](#-نظرة-عامة) · [**English**](#-english-documentation)

<br>

<img src="images/demo.gif" alt="mpv-live-subtrans live demo" width="680">

</div>

| <img src="images/01-live-streaming.jpg" alt="Live translation completed with Gemini 4 Helium" width="100%"> | <img src="images/02-dual-subtitles.jpg" alt="Dual subtitles mode (Alt+t)" width="100%"> |
| :---: | :---: |
| *البث الفوري واكتمال الترجمة عبر <span dir="ltr">Gemini 4 Helium</span> (`Ctrl+t`)* | *وضع الترجمة المزدوجة (`Alt+t`)* |

<p align="center"><sub><i>ملاحظة: اللقطات ملتقطة بخط ترجمة عربي مخصّص في <code>mpv.conf</code> — Note: Demo captured with a custom Arabic subtitle font in <code>mpv.conf</code>.</i></sub></p>

---

<div dir="rtl">

## 🎬 نظرة عامة

**`mpv-live-subtrans`** هو إضافة مستقلة ومتكاملة لمشغّل `mpv` تترجم مسارات الترجمة (المدمجة داخل الفيديو أو الخارجية) **أثناء المشاهدة في الوقت الفعلي (<span dir="ltr">Live Streaming</span>)** باستخدام نماذج **<span dir="ltr">Google Gemini</span>** افتراضياً، أو أي مزوّد متوافق مع واجهة <span dir="ltr">OpenAI</span> (مثل <span dir="ltr">OpenAI</span> و <span dir="ltr">DeepSeek</span> و <span dir="ltr">Groq</span> و <span dir="ltr">OpenRouter</span> والخوادم المحلية <span dir="ltr">Ollama</span>).

تبدأ الأسطر المترجمة بالظهور على الشاشة خلال ثوانٍ من الضغط على <span dir="ltr">**`Ctrl+t`**</span>، وتُحفظ تلقائياً بجانب ملف الفيديو بصيغة <span dir="ltr">`.ar.srt`</span> مضبوطة بالكامل لاتجاه القراءة من اليمين إلى اليسار (<span dir="ltr">RTL</span>).

> **خصوصية تامة وملفات نظيفة:** الإضافة لا تعدّل ملف الفيديو الأصلي أبداً؛ كل ما تنتجه هو ملف ترجمة <span dir="ltr">`.ar.srt`</span> مستقل بجانب الفيديو يبقى لك للأبد للتشغيل الفوري في أي وقت لاحق بدون إنترنت.

### أبرز المميزات
- **صفر مكتبات خارجية (<span dir="ltr">`Zero pip dependencies`</span>):** يعتمد محرك <span dir="ltr">Python</span> بالكامل على المكتبة القياسية فقط (<span dir="ltr">`Python 3.8+`</span>) — لا حاجة لتثبيت <span dir="ltr">`openai`</span> أو إنشاء بيئة افتراضية.
- **قفل صارم للأسطر (<span dir="ltr">`1-to-1 NDJSON Line-Locking`</span>) + ترقيع ذكي:** يمنع انزياح التوقيت أو دمج الجمل بين الأسطر، وإذا أسقط النموذج أي سطر داخلي يعيد المحرك طلبه تلقائياً بطلب مصغّر (<span dir="ltr">`Micro-Patch`</span>) مع سياق الأسطر المجاورة.
- **تنقية الحوار الصافي (<span dir="ltr">`Pure-Dialogue SDH Filter`</span>):** يختار مسار الحوار النظيف تلقائياً بدلاً من مسارات ضعاف السمع (<span dir="ltr">`SDH/CC`</span>) ويتجاوز المسارات الصورية (<span dir="ltr">`Blu-ray PGS`</span>)، ويزيل الأوصاف الصوتية مثل <span dir="ltr">`[sighs]`</span> و <span dir="ltr">`(whispers)`</span> وأسماء المتحدثين <span dir="ltr">`MAN:`</span> وشارات الموسيقى `♪` مع الحفاظ على التوقيت الأصلي بالمللي ثانية.
- **الاستئناف الذكي (<span dir="ltr">`Smart Checkpoint & Resume`</span>):** أوقف البث أو أغلق `mpv` في أي وقت؛ وعند الضغط على <span dir="ltr">`Ctrl+t`</span> لاحقاً يتحقق المحرك من آخر سطر مترجم ويستعيد سياق الحوار ويكمل من السطر التالي مباشرة.
- **قاطع دائرة ذكي وتدوير تلقائي للنماذج (<span dir="ltr">`Circuit Breaker`</span>):** عند انتهاء الحصة اليومية لنموذج مجاني أو `404` يستبعده طوال الجلسة، وعند ازدحام الخادم العابر (<span dir="ltr">`503/504`</span>) يضعه في تهدئة مؤقتة (**180 ثانية**) وينتقل فوراً للنموذج الاحتياطي مع إتاحة العودة للأساسي لاحقاً، وعرض عداد تنازلي حي عند تهدئة حدّ الدقيقة (<span dir="ltr">`429 RPM`</span>).
- **دعم الترجمة المزدوجة (<span dir="ltr">`Alt+t`</span>) وتكامل اختياري مع `uosc`:** يعمل بكفاءة كاملة في `mpv` الخام، وإذا كانت واجهة `uosc` مثبتة يوفر قائمة تفاعلية متكاملة وزر تحكم بحالة البث الحية.
- **محلل مدمج للترجمات الخارجية والروابط بدون `ffmpeg`:** يقرأ ملفات <span dir="ltr">`.srt`</span> و <span dir="ltr">`.vtt`</span> و <span dir="ltr">`.ass`</span> و <span dir="ltr">`.ssa`</span> المحلية وكذلك روابط <span dir="ltr">`HTTP/HTTPS`</span> (مثل <span dir="ltr">Stremio / Jellyfin / Plex</span>) مع فلترة تلقائية لرسوميات الأنمي (<span dir="ltr">`ASS \p1`</span>) وتنعيم عربي محافظ لعلامات الترقيم والشرطات. لا يلزم `ffmpeg` إلا لاستخراج المسارات المدمجة داخل ملف الفيديو.

---

## ⚙️ ما تحتاجه

1. **مشغّل [mpv](https://mpv.io/)** بالإصدار <span dir="ltr">`0.36+`</span> أو أحدث (وجود واجهة `uosc` اختياري تماماً).
2. **بيئة [Python](https://www.python.org/)** بالإصدار <span dir="ltr">`3.8+`</span> أو أحدث (أو أداة [`uv`](https://docs.astral.sh/uv/)).
3. **أداة [FFmpeg](https://ffmpeg.org/)** *(مطلوبة فقط لاستخراج الترجمات المدمجة داخل ملفات الفيديو <span dir="ltr">`MKV/MP4`</span>؛ غير مطلوبة لملفات الترجمة الخارجية)*.
4. **مفتاح <span dir="ltr">Gemini API</span>** مجاني من [Google AI Studio](https://aistudio.google.com/apikey) (أو مفتاح أي مزوّد متوافق).

---

## 🚀 التثبيت

1. أغلق مشغّل `mpv`، ثم حمّل أحدث حزمة جاهزة (<span dir="ltr">`.zip`</span>) من صفحة [الإصدارات (Releases / Latest)](../../releases/latest) *(أو انسخ مجلد <span dir="ltr">`scripts/llm-subtrans`</span> من المستودع)*.
2. فك الضغط مباشرة داخل مجلد إعدادات `mpv` الخاص بنظامك:

| النظام | مسار مجلد إعدادات `mpv` |
|---|---|
| **Windows (تثبيت عادي)** | <span dir="ltr">`%APPDATA%\mpv\`</span> |
| **Windows (نسخة محمولة Portable)** | <span dir="ltr">`<مجلد mpv>\portable_config\`</span> *(أو <span dir="ltr">`<مجلد mpv>\`</span> مباشرة)* |
| **Linux / macOS** | <span dir="ltr">`~/.config/mpv/`</span> |

ليصبح هيكل الملفات داخل مجلد إعدادات `mpv` هكذا:

<div dir="ltr">

```text
<mpv-config>/
├── scripts/
│   └── llm-subtrans/
│       ├── main.lua
│       └── subtrans.py
└── script-opts/
    └── llm_subtrans.conf
```

</div>

3. **ضبط مفتاح الـ API:** أعِد تسمية الملف <span dir="ltr">`script-opts/llm_subtrans.conf.example`</span> إلى <span dir="ltr">`llm_subtrans.conf`</span> وضع مفتاحك في السطر الأول (بدون مسافات حول `=`):

<div dir="ltr">

```ini
api_key=YOUR_GEMINI_API_KEY
```

</div>

> **طريقة بديلة بدون ملف إعدادات:** إذا عيّنت متغير البيئة <span dir="ltr">`GEMINI_API_KEY`</span> (أو <span dir="ltr">`OPENAI_API_KEY`</span> / <span dir="ltr">`OPENROUTER_API_KEY`</span> / <span dir="ltr">`GROQ_API_KEY`</span> / <span dir="ltr">`DEEPSEEK_API_KEY`</span>) في النظام، سيتعرف عليه السكربت تلقائياً دون الحاجة لإنشاء <span dir="ltr">`llm_subtrans.conf`</span>.

---

## ⌨️ اختصارات التشغيل

تعمل هذه الاختصارات تلقائياً فور التثبيت دون الحاجة لتعديل <span dir="ltr">`input.conf`</span>:

| الاختصار | الوظيفة |
|---|---|
| <span dir="ltr">**`Ctrl+t`**</span> | بدء بث الترجمة / إيقاف مؤقت / استئناف ذكي / تفعيل الترجمة المحفوظة (والضغط مرتين خلال 4 ثوانٍ يعيد الترجمة من الصفر) |
| <span dir="ltr">**`Alt+t`**</span> | تشغيل أو إيقاف **الترجمة المزدوجة** (العربية بالأسفل + المصدر بالأعلى) |
| <span dir="ltr">**`Ctrl+Shift+t`**</span> | فتح القائمة التفاعلية (مع `uosc`)، أو التبديل المباشر بين النماذج وحفظها (بدون `uosc`) |

### تخصيص الاختصارات في <span dir="ltr">`input.conf`</span> (اختياري)

<div dir="ltr">

```ini
Ctrl+t script-binding llm_subtrans/subtrans
Alt+t  script-binding llm_subtrans/dual_sub
Ctrl+T script-binding llm_subtrans/open_menu
# Optional bindings:
# Ctrl+Alt+t script-binding llm_subtrans/subtrans_force
# Alt+m      script-binding llm_subtrans/cycle_model
```

</div>

### إظهار زر الترجمة في شريط `uosc` (اختياري)
إذا كنت تستخدم واجهة [`uosc`](https://github.com/tomasklaen/uosc)، أضف <span dir="ltr">`button:llm_subtrans`</span> داخل خيار <span dir="ltr">`controls=`</span> في ملف <span dir="ltr">`script-opts/uosc.conf`</span> ليظهر زر الترجمة مع شارة نسبة التقدم الحية.

---

## 🛠️ جدول الإعدادات (<span dir="ltr">`script-opts/llm_subtrans.conf`</span>)

| الخيار | الافتراضي | الوصف |
|---|---|---|
| <span dir="ltr">`api_key`</span> | *(فارغ — يقرأ من البيئة)* | مفتاح الـ API للمزوّد |
| <span dir="ltr">`dest_lang`</span> | <span dir="ltr">`Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)`</span> | اللغة والأسلوب المستهدف للترجمة |
| <span dir="ltr">`target_lang_code`</span> | *(تلقائي مثل <span dir="ltr">`ar`</span>)* | رمز اللغة للاحقة الملف المحفوظ (<span dir="ltr">`.ar.srt`</span>) |
| <span dir="ltr">`model`</span> | *(تلقائي: <span dir="ltr">`gemini-3-flash-preview`</span>)* | النموذج الأساسي للترجمة |
| <span dir="ltr">`fallback_models`</span> | *(سلسلة نماذج Gemini التلقائية: `3 Flash`، `4 Helium`، `3.1 / 3.5 Flash-Lite`، `4 Hydrogen`)* | النماذج الاحتياطية بالترتيب مفصولة بفواصل `,` |
| <span dir="ltr">`base_url`</span> | *(يُكتشف تلقائياً من المفتاح)* | رابط الخادم المتوافق مع OpenAI (يدعم <span dir="ltr">`http://localhost:11434/v1`</span> لـ Ollama بدون مفتاح) |
| <span dir="ltr">`first_batch_size`</span> | <span dir="ltr">`20`</span> | حجم الدفعة الأولى لسرعة ظهور أول الأسطر خلال ثوانٍ |
| <span dir="ltr">`batch_size`</span> | <span dir="ltr">`120`</span> | عدد الأسطر في كل دفعة لاحقة |
| <span dir="ltr">`strip_sdh`</span> | <span dir="ltr">`yes`</span> | إزالة المؤثرات الصوتية <span dir="ltr">`[sighs]`</span> و <span dir="ltr">`(whispers)`</span> والشارات الموسيقية `♪` ورسوميات <span dir="ltr">ASS (`\p1`)</span> |
| <span dir="ltr">`polish_arabic`</span> | <span dir="ltr">`yes`</span> | تنعيم عربي محافظ لعلامات الترقيم (<span dir="ltr">`؟`</span>، <span dir="ltr">`،`</span>، <span dir="ltr">`؛`</span>) والشرطات وإزالة النقطة المفردة في نهاية السطر دون المساس بـ <span dir="ltr">`...`</span> أو الأوسمة |
| <span dir="ltr">`save_next_to_video`</span> | <span dir="ltr">`yes`</span> | حفظ الترجمة بجانب الفيديو (يتحول لمجلد الكاش تلقائياً إذا كان مجلد الفيديو للقراءة فقط) |
| <span dir="ltr">`output_dir`</span> | <span dir="ltr">`~~/cache/llm_subtrans_subtitles`</span> | مجلد التخزين المؤقت وملفات الحالة |
| <span dir="ltr">`extra_prompt`</span> | *(فارغ)* | تعليمات إضافية تُلحق ببرومبت النظام |
| <span dir="ltr">`python_bin`</span> / <span dir="ltr">`ffmpeg_bin`</span> | *(اكتشاف تلقائي)* | تحديد مسار مخصّص لـ Python أو `ffmpeg` إن لزم |
| <span dir="ltr">`debug_log`</span> | <span dir="ltr">`no`</span> | كتابة سجل تشخيصي آمن (مع طمس تلقائي لمفتاح الـ API) في <span dir="ltr">`subtrans.debug.log`</span> داخل مجلد الكاش |

---

## 🩺 ملاحظات وحلول سريعة

- **ترجمات Blu-ray الصورية (<span dir="ltr">`PGS / VobSub`</span>):** بعض نسخ Blu-ray الخام تحتوي على ترجمة كصور نقطية وليس كنص؛ إذا كان في الفيلم مسار نصي آخر سيتحول إليه السكربت تلقائياً، أما إن كان صورياً بالكامل فأضف أي ملف <span dir="ltr">`.srt`</span> خارجي للفيديو ثم اضغط <span dir="ltr">`Ctrl+t`</span>.
- **رسالة «تهدئة حدّ الدقيقة»:** طبيعية في الخطة المجانية لـ Gemini عند تجاوز عدد الطلبات المسموح في الدقيقة؛ يعرض السكربت عداداً تنازلياً حياً ويستأنف البث من تلقاء نفسه، بينما تستمر أنت بالمشاهدة لأن البث يسبق سرعة التشغيل.
- **التشخيص والإبلاغ عن مشكلة:** فعّل <span dir="ltr">`debug_log=yes`</span> في <span dir="ltr">`llm_subtrans.conf`</span> وأرفق ملف <span dir="ltr">`cache/llm_subtrans_subtitles/subtrans.debug.log`</span> مع البلاغ. المحرك يطمس مفتاح الـ API تلقائياً، لكن **لا ترفق ملف <span dir="ltr">`llm_subtrans.conf`</span> أبداً**، واعلم أن السجل قد يحتوي على أسماء الملفات أو بعض أسطر الحوار.

## 🗑️ الإزالة

لإزالة الإضافة بالكامل، احذف المجلد <span dir="ltr">`scripts/llm-subtrans`</span> والملف <span dir="ltr">`script-opts/llm_subtrans.conf`</span> (ومجلد <span dir="ltr">`cache/llm_subtrans_subtitles`</span> إن وُجد) من مجلد إعدادات `mpv`. تبقى ملفات <span dir="ltr">`.ar.srt`</span> التي ترجمتها سابقاً بجانب أفلامك سليمة كما هي.

</div>

---
---

## 🌍 English Documentation

**`mpv-live-subtrans`** is a self-contained, zero-dependency live streaming subtitle translator for **mpv**. It extracts embedded or external subtitles on the fly, strips hearing-impaired (SDH) clutter, streams context-aware translations in real time using **Google Gemini** by default (or any OpenAI-compatible API including OpenAI, OpenRouter, Groq, DeepSeek, and local Ollama/LM Studio), and hot-reloads the translated `.srt` track seamlessly while you watch.

### Key Highlights
- **Zero External Python Packages:** Runs purely on the Python `3.8+` standard library (`urllib`, `json`, `ssl`, `subprocess`) — no `pip install` or virtual environment required.
- **Strict 1-to-1 NDJSON Synchronization & Micro-Patching:** Every cue is locked by its integer ID (`{"i": 42, "src": "..."}` → `{"i": 42, "t": "..."}`), eliminating subtitle drift. Any skipped interior ID is automatically recovered via a targeted micro-request with surrounding context.
- **Pure-Dialogue SDH Filter & Smart Track Scoring:** Automatically prefers clean dialogue tracks over SDH/CC and skips bitmap tracks (Blu-ray PGS/VobSub). Strips `[sighs]`, `(whispers)`, `SPEAKER:`, and `♪` music cues while preserving exact original timestamps.
- **Smart Checkpoint & Resume:** Pause or close `mpv` anytime; pressing `Ctrl+t` later validates already-translated cues by timestamp, restores recent dialogue context, and resumes from the exact next cue.
- **Session Circuit Breaker & Live Telemetry:** Instantly rotates across fallback models (including `gemini-3-flash-preview`, `gemini-4-helium`, `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`, and `gemini-4-hydrogen`) on daily quota exhaustion (`PerDay`), `404`, or `503/504` timeouts, and displays live 1-second RPM cooldown countdowns on mpv's OSD (and optional `uosc` button/menu).
- **Built-in SRT/VTT/ASS & HTTP/HTTPS Parsers:** External `.srt`, `.vtt`, and `.ass`/`.ssa` subtitles (local or `http://`/`https://` streams such as Stremio/Jellyfin/Plex) work out of the box even without `ffmpeg` installed, with automatic ASS vector drawing (`\p1`) filtering (`ffmpeg` is only required for demuxing embedded subtitle tracks from video containers).
- **Multi-Language & Automatic RTL BiDi Support:** Defaults to natural cinematic Arabic (with automatic `U+200F` Right-to-Left Marks for proper punctuation placement), and adapts cleanly to any `dest_lang` (Spanish, French, Turkish, English, etc.).

### What You Need
1. **[mpv](https://mpv.io/)** `0.36+` (`uosc` is completely optional).
2. **[Python](https://www.python.org/)** `3.8+` (or [`uv`](https://docs.astral.sh/uv/)) — standard library only.
3. **[FFmpeg](https://ffmpeg.org/)** *(only required for embedded video subtitle tracks)*.
4. A free **Gemini API Key** from [Google AI Studio](https://aistudio.google.com/apikey) (or any OpenAI-compatible API key).

### Installation
1. Download the latest release `.zip` from [Releases (Latest)](../../releases/latest) (or copy `scripts/llm-subtrans/` from this repository) and extract it directly into your `mpv` configuration folder:
   - **Windows (Standard):** `%APPDATA%\mpv\`
   - **Windows (Portable):** `<mpv-dir>\portable_config\` *(or `<mpv-dir>\`)*
   - **Linux / macOS:** `~/.config/mpv/`
2. Rename `script-opts/llm_subtrans.conf.example` to `script-opts/llm_subtrans.conf` and add your API key:
   ```ini
   api_key=YOUR_GEMINI_API_KEY
   ```
   *(Alternatively, set `GEMINI_API_KEY` or `OPENAI_API_KEY` in your OS environment — no `.conf` file needed! For non-Arabic target languages, set e.g. `dest_lang=Spanish` in `llm_subtrans.conf`.)*

### Default Shortcuts
- **`Ctrl+t`** — Start live translation / Pause / Smart Resume / Activate saved translation (press twice within 4s when already active to force re-translate)
- **`Alt+t`** — Toggle dual subtitles (translated primary + source secondary)
- **`Ctrl+Shift+t`** — Open interactive `uosc` menu (if `uosc` is installed) or cycle configured models

### Diagnostics & Uninstall
- **Diagnostic Logging:** Set `debug_log=yes` in `script-opts/llm_subtrans.conf` to write a sanitized log file (`subtrans.debug.log`, with all API keys automatically redacted) inside `cache/llm_subtrans_subtitles/` when reporting bugs. **Never attach `llm_subtrans.conf`** — and note that debug logs may contain media filenames or dialogue lines.
- **Uninstall:** Delete `scripts/llm-subtrans` and `script-opts/llm_subtrans.conf` from your `mpv` config folder. Previously saved `.srt` files next to your videos remain untouched.

---

## 📜 Credits & License

- Inspired by the live subtitle streaming concept of [sorz/mpv-llm-subtrans](https://github.com/sorz/mpv-llm-subtrans), independently engineered from scratch as a zero-dependency NDJSON streaming engine.
- Demo screenshots feature *Tears of Steel* — © Blender Foundation | [mango.blender.org](https://mango.blender.org/) (CC-BY 3.0).
- Released under the [MIT License](LICENSE).
