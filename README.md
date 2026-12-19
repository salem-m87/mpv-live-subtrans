<div align="center">

# mpv-live-subtrans

<p dir="rtl"><strong>ترجمة فورية حية للأفلام والمسلسلات داخل مشغّل <a href="https://mpv.io/">mpv</a> بالذكاء الاصطناعي — بدون أي مكتبات خارجية</strong></p>
<p dir="ltr"><strong>Zero-Dependency Live Streaming AI Subtitle Translator for <a href="https://mpv.io/">mpv</a></strong></p>

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B%20(Zero%20Deps)-3776AB.svg)](https://www.python.org/)
[![mpv 0.36+](https://img.shields.io/badge/mpv-0.36%2B-67216F.svg)](https://mpv.io/)
[![Tests](https://github.com/salem-m87/mpv-live-subtrans/actions/workflows/tests.yml/badge.svg)](https://github.com/salem-m87/mpv-live-subtrans/actions/workflows/tests.yml)

[**العربية**](#-نظرة-عامة) · [**English**](#-overview)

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

**`mpv-live-subtrans`** هو إضافة مستقلة ومتكاملة لمشغّل `mpv` تترجم مسارات الترجمة (المدمجة داخل الفيديو أو الخارجية أو عبر روابط الشبكة) **أثناء المشاهدة في الوقت الفعلي (<span dir="ltr">Live Streaming</span>)** باستخدام نماذج **<span dir="ltr">Google Gemini</span>** افتراضياً، أو أي مزوّد متوافق مع واجهة <span dir="ltr">OpenAI</span> (مثل <span dir="ltr">OpenAI</span> و <span dir="ltr">OpenRouter</span> و <span dir="ltr">Groq</span> و <span dir="ltr">DeepSeek</span> والخوادم المحلية <span dir="ltr">Ollama / LM Studio</span>).

تبدأ الأسطر المترجمة بالظهور على الشاشة خلال ثوانٍ من الضغط على <span dir="ltr">**`Ctrl+t`**</span>، وتُحفظ تلقائياً بجانب ملف الفيديو بصيغة <span dir="ltr">`.ar.srt`</span> مضبوطة بالكامل لاتجاه القراءة من اليمين إلى اليسار (<span dir="ltr">RTL</span>).

> **خصوصية تامة وملفات نظيفة:** الإضافة لا تعدّل ملف الفيديو الأصلي أبداً؛ كل ما تنتجه هو ملف ترجمة <span dir="ltr">`.ar.srt`</span> مستقل بجانب الفيديو يبقى لك للأبد للتشغيل الفوري لاحقاً بدون إنترنت. كما أنها لا تسرّب مفتاح <span dir="ltr">API</span> لا في سجلها التشخيصي ولا في سجل <span dir="ltr">`mpv --log-file`</span>.

### أبرز المميزات
- **صفر مكتبات خارجية (<span dir="ltr">`Zero pip dependencies`</span>):** يعتمد محرك <span dir="ltr">Python</span> بالكامل على المكتبة القياسية فقط (<span dir="ltr">`Python 3.8+`</span>) — لا حاجة لتثبيت <span dir="ltr">`openai`</span> أو إنشاء بيئة افتراضية.
- **قفل صارم للأسطر (<span dir="ltr">`1-to-1 NDJSON Line-Locking`</span>) + نافذة سياق 12 سطراً:** يمنع انزياح التوقيت أو دمج الجمل بين الأسطر، ويحافظ على اتساق المعنى والتذكير/التأنيث عبر نافذة سياق من **12 سطراً** (<span dir="ltr">`CONTEXT_WINDOW = 12`</span>)، وإذا أسقط النموذج أي سطر داخلي يعيد المحرك طلبه تلقائياً بطلب مصغّر (<span dir="ltr">`Micro-Patch`</span>) مع سياق الأسطر المجاورة (ويعرض تنبيهاً واضحاً بعدد أي أسطر تعذّر ترقيعها).
- **تنقية الحوار الصافي (<span dir="ltr">`Pure-Dialogue SDH Filter`</span>):** يختار مسار الحوار النظيف تلقائياً بدلاً من مسارات ضعاف السمع (<span dir="ltr">`SDH/CC`</span>) ويتجاوز المسارات الصورية (<span dir="ltr">`Blu-ray PGS / VobSub`</span>)، ويزيل الأوصاف الصوتية مثل <span dir="ltr">`[sighs]`</span> و <span dir="ltr">`(whispers)`</span> وأسماء المتحدثين <span dir="ltr">`MAN:`</span> وشارات الموسيقى `♪` مع الحفاظ على التوقيت الأصلي بالمللي ثانية.
- **الاستئناف الذكي (<span dir="ltr">`Smart Checkpoint & Resume`</span>):** أوقف البث أو أغلق `mpv` في أي وقت؛ وعند الضغط على <span dir="ltr">`Ctrl+t`</span> لاحقاً يتحقق المحرك من آخر سطر مترجم ويستعيد سياق الحوار ويكمل من السطر التالي مباشرة، ولا يترك ملفات <span dir="ltr">`.ar.srt`</span> فارغة (`0` بايت) عند الفشل المبكر.
- **قاطع دائرة ذكي من مستويين (<span dir="ltr">`Two-Tier Circuit Breaker`</span>):** عند انتهاء الحصة اليومية لنموذج مجاني (<span dir="ltr">`PerDay`</span>) أو `404` يستبعده طوال الجلسة، وعند ازدحام الخادم العابر (<span dir="ltr">`500 / 502 / 503 / 504 / 529`</span>) يضعه في تهدئة مؤقتة (**180 ثانية**) وينتقل فوراً للنموذج الاحتياطي مع إتاحة العودة للأساسي لاحقاً، ويعرض عداداً تنازلياً حياً بالثانية عند تهدئة حدّ الدقيقة (<span dir="ltr">`429 RPM`</span>).
- **دعم الترجمة المزدوجة (<span dir="ltr">`Alt+t`</span>) وتكامل اختياري مع `uosc`:** يعمل بكفاءة كاملة في `mpv` الخام، وإذا كانت واجهة `uosc` مثبتة يوفر قائمة تفاعلية متكاملة وزر تحكم بحالة البث الحية.
- **محلل مدمج للترجمات الخارجية والروابط بدون `ffmpeg`:** يقرأ ملفات <span dir="ltr">`.srt`</span> و <span dir="ltr">`.vtt`</span> و <span dir="ltr">`.ass`</span> و <span dir="ltr">`.ssa`</span> المحلية وكذلك روابط <span dir="ltr">`HTTP/HTTPS`</span> (مثل <span dir="ltr">Stremio / Jellyfin / Plex</span>) مع فلترة تلقائية لرسوميات الأنمي (<span dir="ltr">`ASS \p1`</span>) وحماية ضد صفحات <span dir="ltr">HTML</span> وإعادة التوجيه غير الآمنة. لا يلزم `ffmpeg` إلا لاستخراج المسارات المدمجة داخل ملف الفيديو.
- **دعم متعدد اللغات وضبط <span dir="ltr">RTL</span> وتنعيم عربي محافظ:** الافتراضي هو العربية الفصحى السينمائية مع علامات <span dir="ltr">`U+200F (RLM)`</span> وتنعيم علامات الترقيم والشرطات (<span dir="ltr">`polish_arabic=yes`</span>)، ويتكيف تلقائياً مع أي لغة هدف مثل الإسبانية أو الفرنسية أو التركية أو الإنجليزية عبر <span dir="ltr">`dest_lang`</span>.

---

## ⚙️ المتطلبات

1. **مشغّل [mpv](https://mpv.io/)** بالإصدار <span dir="ltr">`0.36+`</span> أو أحدث (وجود واجهة `uosc` اختياري تماماً).
2. **بيئة [Python](https://www.python.org/)** بالإصدار <span dir="ltr">`3.8+`</span> أو أحدث (أو أداة [`uv`](https://docs.astral.sh/uv/)) — المكتبة القياسية فقط.
3. **أداة [FFmpeg](https://ffmpeg.org/)** *(مطلوبة فقط لاستخراج الترجمات المدمجة داخل ملفات الفيديو <span dir="ltr">`MKV/MP4`</span>؛ غير مطلوبة لملفات الترجمة الخارجية أو الروابط)*.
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

> **بدائل بدون ملف إعدادات:** يمكنك تعيين متغير البيئة <span dir="ltr">`GEMINI_API_KEY`</span> (أو <span dir="ltr">`GOOGLE_API_KEY`</span> / <span dir="ltr">`OPENAI_API_KEY`</span> / <span dir="ltr">`OPENROUTER_API_KEY`</span> / <span dir="ltr">`GROQ_API_KEY`</span> / <span dir="ltr">`DEEPSEEK_API_KEY`</span>) في النظام، أو تمريره بأمان عبر <span dir="ltr">`--script-opts=llm_subtrans-api_key=...`</span> (يُقرأ عبر ملف مؤقت يُحذف فوراً دون تسريب إلى سجل `mpv`). لترجمة لغة أخرى غير العربية، اضبط مثلاً <span dir="ltr">`dest_lang=Spanish`</span> في <span dir="ltr">`llm_subtrans.conf`</span>.

---

## ⌨️ اختصارات التشغيل

تعمل هذه الاختصارات تلقائياً فور التثبيت دون الحاجة لتعديل <span dir="ltr">`input.conf`</span>:

| الاختصار | الوظيفة |
|---|---|
| <span dir="ltr">**`Ctrl+t`**</span> | بدء بث الترجمة / إيقاف مؤقت / استئناف ذكي / تفعيل الترجمة المحفوظة (والضغط مرتين خلال 4 ثوانٍ يعيد الترجمة من الصفر) |
| <span dir="ltr">**`Alt+t`**</span> | تشغيل أو إيقاف **الترجمة المزدوجة** (المترجمة بالأسفل + المصدر بالأعلى) |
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
| <span dir="ltr">`polish_arabic`</span> | <span dir="ltr">`yes`</span> | تنعيم عربي محافظ لعلامات الترقيم (<span dir="ltr">`؟`</span>، <span dir="ltr">`،`</span>، <span dir="ltr">`؛`</span>) والشرطات وإزالة النقطة المفردة في نهاية السطر دون المساس بـ <span dir="ltr">`...`</span> أو الأرقام العشرية أو الأوسمة |
| <span dir="ltr">`save_next_to_video`</span> | <span dir="ltr">`yes`</span> | حفظ الترجمة بجانب الفيديو (يتحول لمجلد الكاش تلقائياً إذا كان مجلد الفيديو للقراءة فقط) |
| <span dir="ltr">`output_dir`</span> | <span dir="ltr">`~~/cache/llm_subtrans_subtitles`</span> | مجلد التخزين المؤقت وملفات الحالة |
| <span dir="ltr">`extra_prompt`</span> | *(فارغ)* | تعليمات إضافية تُلحق ببرومبت النظام |
| <span dir="ltr">`python_bin`</span> / <span dir="ltr">`ffmpeg_bin`</span> | *(اكتشاف تلقائي)* | تحديد مسار مخصّص لـ Python أو `ffmpeg` إن لزم |
| <span dir="ltr">`skip_env_check`</span> | <span dir="ltr">`no`</span> | تخطي فحص Python المبدئي عند تحديد <span dir="ltr">`python_bin`</span> يدوياً |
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

<div dir="ltr">

## 🎬 Overview

**`mpv-live-subtrans`** is a self-contained, zero-dependency live streaming subtitle translator for **mpv**. It translates embedded, local external, or remote HTTP/HTTPS subtitles **in real time while you watch**, using **Google Gemini** by default or any OpenAI-compatible API (such as OpenAI, OpenRouter, Groq, DeepSeek, or local Ollama / LM Studio).

Translated cues begin appearing on screen within seconds of pressing **`Ctrl+t`**, and are saved automatically next to your video file as an `.ar.srt` (or `.<lang>.srt`) track ready for instant offline playback.

> **Privacy-First & Non-Destructive:** This plugin never modifies your video file — it only creates a standalone `.srt` file beside it. Your API key is never written to `subtrans.debug.log` or leaked into `mpv --log-file`.

### Key Highlights
- **Zero External Python Packages (`Zero pip dependencies`):** Runs purely on the Python `3.8+` standard library (`urllib`, `json`, `ssl`, `subprocess`) — no `pip install` or virtual environment required.
- **Strict 1-to-1 NDJSON Synchronization & 12-Cue Context:** Every cue is locked by its integer ID (`{"i": 42, "src": "..."}` → `{"i": 42, "t": "..."}`), preventing timing drift and merged lines. Maintains a **12-cue rolling context window** (`CONTEXT_WINDOW = 12`) for grammatical and gender consistency, recovers dropped interior cues via targeted micro-requests (`Micro-Patch`), and transparently reports the exact `untranslated_fallback_count` if any cue could not be patched.
- **Pure-Dialogue SDH Filter & Smart Track Scoring:** Automatically prefers clean dialogue tracks over SDH/CC and skips bitmap tracks (Blu-ray PGS/VobSub). Strips `[sighs]`, `(whispers)`, `SPEAKER:`, and `♪` music cues while preserving exact millisecond timestamps.
- **Smart Checkpoint & Resume:** Pause or close `mpv` anytime; pressing `Ctrl+t` later validates already-translated cues by timestamp, restores recent dialogue context, and resumes from the exact next cue. Lazy output creation prevents leaving 0-byte `.srt` or stale `.partial` files on early errors.
- **Two-Tier Circuit Breaker & Live Telemetry:** Permanently skips models on daily quota exhaustion (`PerDay`) or `404` for the session, while transient `500/502/503/504/529` errors trigger a temporary **180-second cooldown** so long films can recover the primary model once outages clear (default chain: `gemini-3-flash-preview`, `gemini-4-helium`, `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`, `gemini-4-hydrogen`). Displays live 1-second RPM cooldown countdowns on mpv's OSD.
- **Dual Subtitles (`Alt+t`) & Optional `uosc` Integration:** Works seamlessly in stock `mpv`; when `uosc` is installed, adds an interactive menu and live status button.
- **Built-in SRT/VTT/ASS & HTTP/HTTPS Parsers (No `ffmpeg` Needed for External Subs):** Reads local `.srt`, `.vtt`, `.ass`, `.ssa` files and remote `http://`/`https://` subtitle URLs (such as Stremio / Jellyfin / Plex, even without file extensions), with automatic ASS vector drawing (`\p1`) filtering, HTML error rejection, and strict pre-flight redirect validation. `ffmpeg` is only required for demuxing embedded tracks inside video containers.
- **Multi-Language, Automatic RTL & Conservative Arabic Polish:** Defaults to natural cinematic Arabic with `U+200F (RLM)` marks and optional punctuation/dash polishing (`polish_arabic=yes`), and adapts cleanly to any target language (`dest_lang=Spanish`, French, Turkish, English, etc.).

---

## ⚙️ Requirements

1. **[mpv](https://mpv.io/)** `0.36+` (`uosc` is completely optional).
2. **[Python](https://www.python.org/)** `3.8+` (or [`uv`](https://docs.astral.sh/uv/)) — standard library only.
3. **[FFmpeg](https://ffmpeg.org/)** *(only required for embedded subtitle tracks inside `MKV/MP4` containers; not needed for external files or URLs)*.
4. A free **Gemini API Key** from [Google AI Studio](https://aistudio.google.com/apikey) (or any OpenAI-compatible API key).

---

## 🚀 Installation

1. Close `mpv`, download the latest release `.zip` from [Releases (Latest)](../../releases/latest) *(or copy `scripts/llm-subtrans/` from this repository)*.
2. Extract it directly into your `mpv` configuration folder:

| OS | `mpv` Configuration Directory |
|---|---|
| **Windows (Standard)** | `%APPDATA%\mpv\` |
| **Windows (Portable)** | `<mpv-dir>\portable_config\` *(or `<mpv-dir>\`)* |
| **Linux / macOS** | `~/.config/mpv/` |

Your folder structure should look like:

```text
<mpv-config>/
├── scripts/
│   └── llm-subtrans/
│       ├── main.lua
│       └── subtrans.py
└── script-opts/
    └── llm_subtrans.conf
```

3. **Configure your API key:** Rename `script-opts/llm_subtrans.conf.example` to `llm_subtrans.conf` and paste your key (no spaces around `=`):

```ini
api_key=YOUR_GEMINI_API_KEY
```

> **Alternatives without a `.conf` file:** Export `GEMINI_API_KEY` (or `GOOGLE_API_KEY` / `OPENAI_API_KEY` / `OPENROUTER_API_KEY` / `GROQ_API_KEY` / `DEEPSEEK_API_KEY`) in your OS environment, or pass `--script-opts=llm_subtrans-api_key=...` safely (read via a short-lived ephemeral `--key-file` that is immediately deleted, with zero leakage into `mpv --log-file`). For non-Arabic target languages, set e.g. `dest_lang=Spanish` in `llm_subtrans.conf`.

---

## ⌨️ Default Shortcuts

These shortcuts work out of the box with no `input.conf` edits required:

| Shortcut | Action |
|---|---|
| **`Ctrl+t`** | Start live translation / Pause / Smart Resume / Activate saved translation (press twice within 4s when already active to force re-translate) |
| **`Alt+t`** | Toggle **dual subtitles** (translated primary below + source secondary above) |
| **`Ctrl+Shift+t`** | Open interactive `uosc` menu (when `uosc` is installed) or cycle configured models and persist selection |

### Custom Keybindings in `input.conf` (Optional)

```ini
Ctrl+t script-binding llm_subtrans/subtrans
Alt+t  script-binding llm_subtrans/dual_sub
Ctrl+T script-binding llm_subtrans/open_menu
# Optional bindings:
# Ctrl+Alt+t script-binding llm_subtrans/subtrans_force
# Alt+m      script-binding llm_subtrans/cycle_model
```

### Add a Toolbar Button in `uosc` (Optional)
If you use [`uosc`](https://github.com/tomasklaen/uosc), add `button:llm_subtrans` to `controls=` in `script-opts/uosc.conf` to show a live progress badge button.

---

## 🛠️ Configuration Options (`script-opts/llm_subtrans.conf`)

| Option | Default | Description |
|---|---|---|
| `api_key` | *(empty — reads from env)* | Provider API key |
| `dest_lang` | `Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)` | Target translation language & style |
| `target_lang_code` | *(auto, e.g. `ar`)* | Language code used for the output suffix (`.ar.srt`) |
| `model` | *(auto: `gemini-3-flash-preview`)* | Primary translation model |
| `fallback_models` | *(auto Gemini chain: `3 Flash`, `4 Helium`, `3.1 / 3.5 Flash-Lite`, `4 Hydrogen`)* | Comma-separated ordered fallback models |
| `base_url` | *(auto-detected from key)* | OpenAI-compatible base URL (supports `http://localhost:11434/v1` for keyless local Ollama) |
| `first_batch_size` | `20` | First batch size so initial cues appear within seconds |
| `batch_size` | `120` | Cue count per subsequent batch |
| `strip_sdh` | `yes` | Remove `[sighs]`, `(whispers)`, `SPEAKER:`, `♪` music cues, and ASS vector drawings (`\p1`) |
| `polish_arabic` | `yes` | Conservative Arabic polish: converts `?`, `,`, `;` adjacent to Arabic letters to `؟`, `،`, `؛`, normalizes dialogue dashes, and trims lone trailing periods (leaving `...`, decimals, URLs, and HTML tags untouched) |
| `save_next_to_video` | `yes` | Save translated `.srt` next to the video (falls back to `output_dir` when read-only) |
| `output_dir` | `~~/cache/llm_subtrans_subtitles` | Cache directory for IPC progress & `.partial` markers |
| `extra_prompt` | *(empty)* | Extra instructions appended to the system prompt |
| `python_bin` / `ffmpeg_bin` | *(auto-detected)* | Custom path to Python/`uv` or `ffmpeg` if needed |
| `skip_env_check` | `no` | Skip initial Python probing when `python_bin` is set explicitly |
| `debug_log` | `no` | Write a sanitized diagnostic log (API keys redacted) to `subtrans.debug.log` inside `output_dir` |

---

## 🩺 Troubleshooting & Notes

- **Bitmap Blu-ray Subtitles (`PGS / VobSub`):** Raw Blu-ray rips sometimes contain image-only subtitles. If a text track also exists, the plugin selects it automatically; otherwise load any external `.srt` file and press `Ctrl+t`.
- **Per-minute RPM cooldown notice:** Normal on Gemini's free tier when hitting requests-per-minute limits. A live countdown is shown and streaming resumes automatically while playback continues smoothly.
- **Diagnostics & Bug Reports:** Set `debug_log=yes` in `llm_subtrans.conf` and attach `cache/llm_subtrans_subtitles/subtrans.debug.log`. API keys are redacted automatically, but **never attach `llm_subtrans.conf`** — and note that debug logs may contain media filenames or dialogue lines.

## 🗑️ Uninstall

Delete `scripts/llm-subtrans`, `script-opts/llm_subtrans.conf` (and `cache/llm_subtrans_subtitles` if desired) from your `mpv` configuration folder. Previously generated `.srt` files next to your videos remain untouched.

---

## 📜 Credits & License

- Inspired by the live subtitle streaming concept of [sorz/mpv-llm-subtrans](https://github.com/sorz/mpv-llm-subtrans), independently engineered from scratch as a zero-dependency NDJSON streaming engine.
- Demo screenshots feature *Tears of Steel* — © Blender Foundation | [mango.blender.org](https://mango.blender.org/) (CC-BY 3.0).
- Released under the [MIT License](LICENSE).

</div>
