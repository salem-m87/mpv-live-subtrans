<div align="center">

# mpv-live-subtrans

<p dir="rtl"><strong>ترجمة فورية حية للأفلام والمسلسلات والأنمي داخل مشغّل <a href="https://mpv.io/">mpv</a> بالذكاء الاصطناعي — بدون أي مكتبات خارجية</strong></p>
<p dir="ltr"><strong>Zero-Dependency Seek-Aware Live Streaming AI Subtitle Translator for <a href="https://mpv.io/">mpv</a></strong></p>

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/salem-m87/mpv-live-subtrans?color=0A7EA4&label=Release)](../../releases/latest)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8%2B%20(Zero%20Deps)-3776AB.svg)](https://www.python.org/)
[![mpv 0.36+](https://img.shields.io/badge/mpv-0.36%2B-67216F.svg)](https://mpv.io/)
[![Tests](https://github.com/salem-m87/mpv-live-subtrans/actions/workflows/tests.yml/badge.svg)](https://github.com/salem-m87/mpv-live-subtrans/actions/workflows/tests.yml)

[**العربية**](#-نظرة-عامة) · [**English**](#-overview)

<br>

<img src="images/demo.gif" alt="mpv-live-subtrans live demo" width="680">

</div>

| <img src="images/01-live-streaming.jpg" alt="Live translation completed with Gemini 4 Helium" width="100%"> | <img src="images/02-dual-subtitles.jpg" alt="Dual subtitles mode (Alt+t)" width="100%"> |
| :---: | :---: |
| البث الفوري واكتمال الترجمة عبر <span dir="ltr">Gemini 4 Helium</span> (<span dir="ltr">`Ctrl+t`</span>) | وضع الترجمة المزدوجة (<span dir="ltr">`Alt+t`</span>) |

<p align="center"><sub>ملاحظة: اللقطات ملتقطة بخط ترجمة عربي مخصّص في <code>mpv.conf</code> — <i>Note: Demo captured with a custom Arabic subtitle font in <code>mpv.conf</code>.</i></sub></p>

---

<div dir="rtl">

## 🎬 نظرة عامة

إضافة <span dir="ltr">**`mpv-live-subtrans`**</span> هي أداة مستقلة ومتكاملة لمشغّل <span dir="ltr">`mpv`</span> تترجم مسارات الترجمة (المدمجة داخل الفيديو أو الخارجية أو عبر روابط الشبكة) **أثناء المشاهدة في الوقت الفعلي (<span dir="ltr">Live Streaming</span>)** باستخدام نماذج **<span dir="ltr">Google Gemini</span>** افتراضياً، أو أي مزوّد متوافق مع واجهة <span dir="ltr">OpenAI</span> (مثل <span dir="ltr">OpenAI</span> و <span dir="ltr">OpenRouter</span> و <span dir="ltr">Groq</span> و <span dir="ltr">DeepSeek</span> والخوادم المحلية <span dir="ltr">Ollama / LM Studio</span>).

تبدأ الأسطر المترجمة بالظهور على الشاشة خلال ثوانٍ من الضغط على <span dir="ltr">**`Ctrl+t`**</span> **من اللحظة التي تشاهدها مباشرة** حتى لو قفزت إلى منتصف الفيلم، وتُحفظ تلقائياً بجانب ملف الفيديو بصيغة <span dir="ltr">`.ar.srt`</span> (أو <span dir="ltr">`.ar.ass`</span> تلقائياً لملفات الأنمي) مضبوطة بالكامل لاتجاه القراءة من اليمين إلى اليسار (<span dir="ltr">RTL</span>).

> **خصوصية تامة وملفات نظيفة:** الإضافة لا تعدّل ملف الفيديو الأصلي ولا تكتب فوق ملف الترجمة المصدر؛ كل ما تنتجه هو ملف ترجمة مستقل بجانب الفيديو يبقى لك للتشغيل الفوري لاحقاً بدون إنترنت. كما أنها لا تحقن مفتاح <span dir="ltr">API</span> في بيئة العمليات الفرعية لـ `mpv`، وتطمس المفاتيح والتتبعات (<span dir="ltr">Tracebacks</span>) تلقائياً في سجل التشخيص ورسائل <span dir="ltr">IPC</span>.

### أبرز المميزات
- **صفر مكتبات خارجية (<span dir="ltr">`Zero pip dependencies`</span>):** يعتمد محرك <span dir="ltr">Python</span> بالكامل على المكتبة القياسية فقط (<span dir="ltr">`Python 3.8+`</span>) — لا حاجة لتثبيت <span dir="ltr">`openai`</span> أو إنشاء بيئة افتراضية.
- **قفز حي فوري وقاطع (<span dir="ltr">`Interruptible Seek-Aware Priority & Backfill`</span>):** اقفز إلى الدقيقة 50 واضغط <span dir="ltr">`Ctrl+t`</span> أو اقفز أثناء البث نفسه؛ يقطع المحرك الدفعة القديمة فوراً (مع حفظ ما وصل منها) ويبدأ بترجمة المشهد الحالي ثم يستكمل الأجزاء السابقة بالخلفية (<span dir="ltr">`Backfill`</span>) مع الحفاظ على الترتيب الزمني الكامل.
- **محرك Blu-ray <span dir="ltr">`.ass`</span> أصيل للأنمي (<span dir="ltr">`output_format=auto`</span>):** عندما يكون المصدر بصيغة <span dir="ltr">`.ass` / `.ssa`</span> (مدمجاً أو خارجياً)، يحفظ الناتج بصيغة <span dir="ltr">`.ar.ass`</span> مع تصيير تزايدي فائق السرعة وفلتر خماسي الطبقات يحتفظ بأنماط الخطوط (<span dir="ltr">`[V4+ Styles]`</span> مع ضبط تلقائي لـ <span dir="ltr">`Encoding=-1`</span> و<span dir="ltr">`Spacing=0`</span> و<span dir="ltr">`WrapStyle=0`</span> وتفعيل <span dir="ltr">`ass_arabic_font=auto`</span> مع معايرة حجم الخط العربي افتراضياً) ورسوميات الخلفيات (<span dir="ltr">`\p1`</span>) ومواضع اللافتات (<span dir="ltr">`\pos`</span>، <span dir="ltr">`\move`</span>، <span dir="ltr">`\fad`</span>، <span dir="ltr">`\an`</span>) وتمرير اسم المتحدث (<span dir="ltr">`Actor`</span>) كسياق.
- **مسرد شخصيات ومصطلحات ذكي بالتكرار (<span dir="ltr">`Zero-Call LRU/Frequency Glossary`</span>):** يتذكر تلقائياً رسم أسماء الشخصيات المتكررة والمنظمات وجنس المخاطب (<span dir="ltr">`(م)`/`(ث)`</span>) عبر حلقات نفس المجلد **بدون أي طلبات <span dir="ltr">API</span> إضافية** مع حماية الشخصيات الرئيسية من الحذف في المواسم الطويلة وزر مسح فوري من قائمة <span dir="ltr">`uosc`</span>.
- **قفل صارم للأسطر (<span dir="ltr">`1-to-1 NDJSON Line-Locking`</span>) وسقف دفعة مزدوج:** سقف مزدوج للدفعة (`<= 120` سطراً و`<= 3,500` حرف مصدر) لمنع تقطّع الحوارات الطويلة، مع نافذة سياق 12 سطراً واستشراف لسطرين، واسترجاع أي سطر داخلي مفقود أو صدى غير مترجم بطلب مصغّر (<span dir="ltr">`Micro-Patch`</span>) مع عداد شفاف.
- **تنقية الحوار الصافي (<span dir="ltr">`Pure-Dialogue SDH Filter`</span>) واكتشاف مجلدات <span dir="ltr">`Subs/`</span> وكشف ذكي للترميز:** يختار مسار الحوار النظيف تلقائياً، ويتجاوز المسارات الصورية (<span dir="ltr">`Blu-ray PGS / VobSub`</span>)، ويبحث تلقائياً في مجلدات <span dir="ltr">`Subs/`</span> و<span dir="ltr">`Subtitles/`</span> المجاورة عند عدم توفر مسار نصي مدمج، ويزيل <span dir="ltr">`[sighs]`</span> و <span dir="ltr">`(whispers)`</span> وأسماء المتحدثين <span dir="ltr">`MAN:`</span> وشارات الموسيقى `♪`، ويكتشف ترميزات الملفات القديمة (<span dir="ltr">`UTF-8 / UTF-16 / Windows-1256 / Windows-1252`</span>) بدقة.
- **الاستئناف الخرائطي الذكي (<span dir="ltr">`Sparse Smart Checkpoint & Resume`</span>):** أوقف البث أو أغلق `mpv` في أي وقت؛ يحفظ المحرك خريطة الأسطر المنجزة ببصمة محتوى كاملة ويكمل الأسطر المتبقية فقط عند الضغط على <span dir="ltr">`Ctrl+t`</span>، دون ترك ملفات فارغة (`0` بايت) أو عمليات <span dir="ltr">`ffmpeg`</span> عالقة.
- **قاطع دائرة سريع التدوير (<span dir="ltr">`Fast-Rotating Two-Tier Circuit Breaker`</span>):** يستبعد النماذج منتهية الحصة اليومية (<span dir="ltr">`PerDay`</span>) أو غير المتاحة (`404`)، وعند حدوث حدّ الدقيقة (<span dir="ltr">`429 RPM`</span>) أو ضغط الخادم (<span dir="ltr">`500–529`</span>) ينتقل **فوراً بدون توقف** للنموذج الاحتياطي مع وضع الأساسي في تهدئة مؤقتة والعودة إليه تلقائياً فور انتهائها (ويعرض عداداً تنازلياً حياً إذا كانت كل النماذج في تهدئة).
- **تنعيم وتقسيم عربي ذكي + دعم متعدد اللغات (<span dir="ltr">`ISO 639-1/2`</span>):** يضبط تغليف <span dir="ltr">`RLE+RLM...PDF`</span> وعزل الرموز اللاتينية المركّبة (<span dir="ltr">`USB-C`</span>، <span dir="ltr">`C++`</span>) والترقيم العربي (<span dir="ltr">`؟`</span>، <span dir="ltr">`،`</span>، <span dir="ltr">`؛`</span>) وتطبيع <span dir="ltr">`ک/ی`</span>، ويقسم الأسطر العربية المفردة الطويلة تلقائياً لسطرين متوازنين (<span dir="ltr">`polish_arabic=yes`</span>)، كما يدعم الترجمة إلى أي لغة هدف (<span dir="ltr">`Spanish`</span>، <span dir="ltr">`French`</span>، <span dir="ltr">`German`</span>، <span dir="ltr">`Turkish`</span>، <span dir="ltr">`English`</span>...) مع استبعاد ذكي لمسارات اللغة الهدف.

---

## ⚙️ المتطلبات

1. **مشغّل [mpv](https://mpv.io/)** بالإصدار <span dir="ltr">`0.36+`</span> أو أحدث (وجود واجهة `uosc` اختياري تماماً).
2. **بيئة [Python](https://www.python.org/)** بالإصدار <span dir="ltr">`3.8+`</span> أو أحدث (أو أداة [`uv`](https://docs.astral.sh/uv/)) — المكتبة القياسية فقط.
3. **أداة [FFmpeg](https://ffmpeg.org/)** (مطلوبة فقط لاستخراج الترجمات المدمجة داخل حاويات الفيديو <span dir="ltr">`MKV/MP4`</span> أو تحويل صيغ <span dir="ltr">`.sub/.smi/.ttml`</span> النادرة محلياً أو عبر الروابط؛ **غير مطلوبة** لملفات وروابط <span dir="ltr">`.srt / .vtt / .ass / .ssa`</span>).
4. **مفتاح <span dir="ltr">Gemini API</span>** مجاني من [Google AI Studio](https://aistudio.google.com/apikey) (أو مفتاح أي مزوّد متوافق).

---

## 🚀 التثبيت

### الطريقة السريعة (الموصى بها — سطر واحد)

- **لنظام <span dir="ltr">Windows</span> (مثبّت ومحدّث بواجهة رسومية عصرية — يدعم العربية والإنجليزية):** افتح <span dir="ltr">`PowerShell`</span> والصق الأمر التالي:

<div dir="ltr">

```powershell
irm https://raw.githubusercontent.com/salem-m87/mpv-live-subtrans/main/install.ps1 | iex
```

</div>

> يكتشف المثبّت مجلد <span dir="ltr">`mpv`</span> تلقائياً (العادي أو المحمول <span dir="ltr">`portable_config`</span>)، ويفحص <span dir="ltr">`Python`</span> و<span dir="ltr">`FFmpeg`</span> (مع زر تثبيت مباشر عبر <span dir="ltr">`winget`</span>)، ويحفظ مفتاحك وإعداداتك عند التحديث دون مساس بها، ويضيف زر الترجمة لشريط <span dir="ltr">`uosc`</span> بضغطة واحدة.

- **لأنظمة <span dir="ltr">Linux / macOS</span>:** افتح الطرفية والصق الأمر التالي:

<div dir="ltr">

```bash
curl -fsSL https://raw.githubusercontent.com/salem-m87/mpv-live-subtrans/main/install.sh | bash
```

</div>

<details>
<summary><strong>التثبيت اليدوي والبدائل المتقدمة لمفتاح الـ <span dir="ltr">API</span> (اختياري)</strong></summary>

<br>

1. أغلق مشغّل `mpv`، ثم حمّل أحدث حزمة جاهزة (<span dir="ltr">`.zip`</span>) من صفحة [الإصدارات (Releases / Latest)](../../releases/latest) (أو انسخ مجلد <span dir="ltr">`scripts/llm-subtrans`</span> من المستودع).
2. فك الضغط مباشرة داخل مجلد إعدادات `mpv` الخاص بنظامك:

| النظام | مسار مجلد إعدادات `mpv` |
|---|---|
| **نظام <span dir="ltr">Windows</span> (تثبيت عادي)** | <span dir="ltr">`%APPDATA%\mpv\`</span> |
| **نظام <span dir="ltr">Windows</span> (نسخة محمولة <span dir="ltr">Portable</span>)** | <span dir="ltr">`<مجلد mpv>\portable_config\`</span> (أو <span dir="ltr">`<مجلد mpv>\`</span> مباشرة) |
| **أنظمة <span dir="ltr">Linux / macOS</span>** | <span dir="ltr">`~/.config/mpv/`</span> |

ليصبح هيكل الملفات داخل مجلد إعدادات `mpv` هكذا:

<div dir="ltr">

```text
<mpv-config>/
├── scripts/
│   └── llm-subtrans/
│       ├── main.lua
│       ├── subtrans.py
│       └── LICENSE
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

> **بدائل آمنة بدون كتابة المفتاح في `.conf`:** يمكنك تعيين أحد متغيرات البيئة بالترتيب: <span dir="ltr">`LLM_SUBTRANS_API_KEY`</span> ثم <span dir="ltr">`GEMINI_API_KEY`</span> / <span dir="ltr">`GOOGLE_API_KEY`</span> / <span dir="ltr">`OPENAI_API_KEY`</span> / <span dir="ltr">`OPENROUTER_API_KEY`</span> / <span dir="ltr">`DEEPSEEK_API_KEY`</span> / <span dir="ltr">`GROQ_API_KEY`</span>، أو تحديد مسار ملف نصي يحوي المفتاح عبر <span dir="ltr">`api_key_file=/path/to/key.txt`</span>. (تنبيه أمني: تجنّب تمرير قيمة المفتاح الخام مباشرة عبر سطر أوامر `mpv` مثل <span dir="ltr">`--script-opts=llm_subtrans-api_key=...`</span> لأن نواة `mpv` تسجّل وسائط سطر الأوامر عند تفعيل <span dir="ltr">`--log-file`</span>؛ استخدم <span dir="ltr">`llm_subtrans.conf`</span> أو <span dir="ltr">`api_key_file`</span> بدلاً من ذلك).

</details>

---

## ⌨️ اختصارات التشغيل

تعمل هذه الاختصارات تلقائياً فور التثبيت دون الحاجة لتعديل <span dir="ltr">`input.conf`</span>:

| الاختصار | الوظيفة |
|---|---|
| <span dir="ltr">**`Ctrl+t`**</span> | بدء بث الترجمة من موضع المشاهدة الحالي / إيقاف مؤقت / استئناف ذكي / تفعيل الترجمة المحفوظة (والضغط مرتين خلال 4 ثوانٍ يعيد الترجمة من الصفر مع حفظ نسخة احتياطية في الكاش) |
| <span dir="ltr">**`Alt+t`**</span> | تشغيل أو إيقاف **الترجمة المزدوجة** (المترجمة بالأسفل + المصدر بالأعلى؛ متاحة في وضع <span dir="ltr">`SRT`</span> وتُعطَّل مع <span dir="ltr">`ASS`</span> لتجنّب تراكب النصوص) |
| <span dir="ltr">**`Ctrl+Shift+t`**</span> | فتح القائمة التفاعلية (مع `uosc`)، أو التبديل المباشر بين النماذج وحفظها (بدون `uosc`) |

<details>
<summary><strong>تخصيص الاختصارات في <span dir="ltr">`input.conf`</span> وإظهار زر شريط <span dir="ltr">`uosc`</span> (اختياري)</strong></summary>

<br>

<div dir="ltr">

```ini
Ctrl+t script-binding llm_subtrans/subtrans
Alt+t  script-binding llm_subtrans/dual_sub
Ctrl+T script-binding llm_subtrans/open_menu
# Optional bindings:
# Ctrl+Alt+t script-binding llm_subtrans/subtrans_force
# Alt+m      script-binding llm_subtrans/cycle_model
# Ctrl+Alt+g script-binding llm_subtrans/clear_glossary
```

</div>

إذا كنت تستخدم واجهة [`uosc`](https://github.com/tomasklaen/uosc)، أضف <span dir="ltr">`button:llm_subtrans`</span> داخل خيار <span dir="ltr">`controls=`</span> في ملف <span dir="ltr">`script-opts/uosc.conf`</span> ليظهر زر الترجمة مع شارة نسبة التقدم الحية (يعمل تلقائياً بغض النظر عن ترتيب تحميل السكربتات).

</details>

---

## 🛠️ الإعدادات المتقدمة (<span dir="ltr">`script-opts/llm_subtrans.conf`</span>)

تعمل الإضافة بإعدادات افتراضية مدروسة فور إضافة <span dir="ltr">`api_key`</span> فقط. لتخصيص النماذج أو اللغة أو صيغة الأنمي أو المسرد، افتح الجدول التالي:

<details>
<summary><strong>عرض جدول الإعدادات الكامل (21 خياراً)</strong></summary>

<br>

| الخيار | الافتراضي | الوصف |
|---|---|---|
| <span dir="ltr">`api_key`</span> | (فارغ — يقرأ من البيئة) | مفتاح الـ API للمزوّد |
| <span dir="ltr">`api_key_file`</span> | (فارغ) | مسار ملف خارجي يحوي المفتاح (بديل آمن دون وضع المفتاح الخام في سطر الأوامر) |
| <span dir="ltr">`dest_lang`</span> | <span dir="ltr">`Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)`</span> | اللغة والأسلوب المستهدف للترجمة |
| <span dir="ltr">`target_lang_code`</span> | (تلقائي مثل <span dir="ltr">`ar`</span>) | رمز اللغة للاحقة الملف المحفوظ (<span dir="ltr">`.ar.srt`</span> أو <span dir="ltr">`.ar.ass`</span>) |
| <span dir="ltr">`output_format`</span> | <span dir="ltr">`auto`</span> | صيغة الإخراج: <span dir="ltr">`auto`</span> (يُخرج <span dir="ltr">`.ass`</span> تلقائياً لمصادر الأنمي <span dir="ltr">`ASS/SSA`</span> و <span dir="ltr">`.srt`</span> لغيرها) أو <span dir="ltr">`srt`</span> أو <span dir="ltr">`ass`</span> |
| <span dir="ltr">`glossary_scope`</span> | <span dir="ltr">`folder`</span> | نطاق مسرد الأسماء والجنس: <span dir="ltr">`folder`</span> (مشترك لحلقات نفس المجلد) أو <span dir="ltr">`file`</span> أو <span dir="ltr">`off`</span> |
| <span dir="ltr">`ass_arabic_font`</span> | <span dir="ltr">`auto`</span> | خط أنماط الحوار العربي في `.ass`: <span dir="ltr">`auto`</span> (اختيار أفضل خط عربي مثبّت تلقائياً)، أو اسم خط محدد (مثل <span dir="ltr">`Cairo`</span>)، أو <span dir="ltr">`off`</span> لإبقاء خط النمط الأصلي |
| <span dir="ltr">`model`</span> | (تلقائي: <span dir="ltr">`gemini-3-flash-preview`</span>) | النموذج الأساسي للترجمة |
| <span dir="ltr">`fallback_models`</span> | (سلسلة نماذج Gemini التلقائية: `3 Flash`، `4 Helium`، `3.1 / 3.5 Flash-Lite`، `4 Hydrogen`) | النماذج الاحتياطية بالترتيب مفصولة بفواصل `,` |
| <span dir="ltr">`base_url`</span> | (يُكتشف تلقائياً من بادئة المفتاح) | رابط الخادم المتوافق مع OpenAI (لـ DeepSeek داخل `.conf` اضبط <span dir="ltr">`https://api.deepseek.com/v1`</span>؛ ولـ Ollama المحلي <span dir="ltr">`http://localhost:11434/v1`</span> بدون مفتاح) |
| <span dir="ltr">`first_batch_size`</span> | <span dir="ltr">`20`</span> | حجم الدفعة الأولى (وبعد القفز) لسرعة ظهور أول الأسطر خلال ثوانٍ |
| <span dir="ltr">`batch_size`</span> | <span dir="ltr">`120`</span> | عدد الأسطر في كل دفعة لاحقة |
| <span dir="ltr">`strip_sdh`</span> | <span dir="ltr">`yes`</span> | إزالة المؤثرات الصوتية <span dir="ltr">`[sighs]`</span> و <span dir="ltr">`(whispers)`</span> والشارات الموسيقية `♪` من الحوار (مع الحفاظ على لافتات الأنمي) |
| <span dir="ltr">`polish_arabic`</span> | <span dir="ltr">`yes`</span> | تنعيم الترقيم العربي (<span dir="ltr">`؟`</span>، <span dir="ltr">`،`</span>، <span dir="ltr">`؛`</span>) والشرطات، إزالة النقطة المفردة آخر السطر، وتقسيم الأسطر المفردة الطويلة لسطرين متوازنين |
| <span dir="ltr">`save_next_to_video`</span> | <span dir="ltr">`yes`</span> | حفظ الترجمة بجانب الفيديو (يتحول لمجلد الكاش تلقائياً إذا كان مجلد الفيديو للقراءة فقط) |
| <span dir="ltr">`output_dir`</span> | <span dir="ltr">`~~/cache/llm_subtrans_subtitles`</span> | مجلد التخزين المؤقت وملفات الاستئناف والمسرد والنسخ الاحتياطية |
| <span dir="ltr">`extra_prompt`</span> | (فارغ) | تعليمات إضافية تُلحق ببرومبت النظام |
| <span dir="ltr">`python_bin`</span> / <span dir="ltr">`ffmpeg_bin`</span> | (اكتشاف تلقائي) | تحديد مسار مخصّص لـ Python أو `ffmpeg` إن لزم |
| <span dir="ltr">`skip_env_check`</span> | <span dir="ltr">`no`</span> | تخطي فحص Python المبدئي عند تحديد <span dir="ltr">`python_bin`</span> يدوياً |
| <span dir="ltr">`debug_log`</span> | <span dir="ltr">`no`</span> | كتابة سجل تشخيصي مُنقّح بالكامل (شاملاً التتبعات <span dir="ltr">Tracebacks</span>) في <span dir="ltr">`subtrans.debug.log`</span> داخل مجلد الكاش |

</details>

---

## 🩺 ملاحظات وحلول سريعة

- **ترجمات Blu-ray الصورية (<span dir="ltr">`PGS / VobSub`</span>):** بعض نسخ Blu-ray الخام تحتوي على ترجمة كصور نقطية وليس كنص؛ إذا كان في الفيلم مسار نصي آخر سيتحول إليه السكربت تلقائياً، أما إن كان صورياً بالكامل فأضف أي ملف <span dir="ltr">`.srt`</span> أو <span dir="ltr">`.ass`</span> خارجي للفيديو ثم اضغط <span dir="ltr">`Ctrl+t`</span>.
- **تدوير حدّ الدقيقة (<span dir="ltr">`429 RPM`</span>):** في الخطة المجانية لـ Gemini، ينتقل المحرك فوراً للنموذج التالي في السلسلة بدون توقف البث ويعود للنموذج الأساسي بعد انتهاء دقيقة التهدئة؛ وإذا كنت تستخدم نموذجاً واحداً فقط يعرض عداداً تنازلياً حياً بالثانية ويستأنف تلقائياً.
- **إذا تغيّر اسم نموذج <span dir="ltr">Gemini</span> أو ظهر خطأ <span dir="ltr">`404`</span>:** يتجاوز قاطع الدائرة النموذج غير المتاح تلقائياً نحو التالي في السلسلة، ويمكنك في أي وقت تحديد أسماء النماذج الحالية من [Google AI Studio](https://aistudio.google.com/) عبر ضبط <span dir="ltr">`model=`</span> و <span dir="ltr">`fallback_models=`</span> داخل <span dir="ltr">`script-opts/llm_subtrans.conf`</span> دون انتظار تحديث الإضافة.
- **التشخيص والإبلاغ عن مشكلة:** فعّل <span dir="ltr">`debug_log=yes`</span> في <span dir="ltr">`llm_subtrans.conf`</span> وأرفق ملف <span dir="ltr">`cache/llm_subtrans_subtitles/subtrans.debug.log`</span> مع البلاغ. المحرك يطمس مفتاح الـ API من الرسائل والتتبعات تلقائياً، لكن **لا ترفق ملف <span dir="ltr">`llm_subtrans.conf`</span> أبداً**، واعلم أن السجل قد يحتوي على أسماء الملفات أو بعض أسطر الحوار.

## 🗑️ الإزالة

لإزالة الإضافة بالكامل، احذف المجلد <span dir="ltr">`scripts/llm-subtrans`</span> والملف <span dir="ltr">`script-opts/llm_subtrans.conf`</span> (ومجلد <span dir="ltr">`cache/llm_subtrans_subtitles`</span> إن وُجد) من مجلد إعدادات `mpv`. تبقى ملفات <span dir="ltr">`.ar.srt`</span> و <span dir="ltr">`.ar.ass`</span> التي ترجمتها سابقاً بجانب أفلامك سليمة كما هي.

</div>

---
---

<div dir="ltr">

## 🎬 Overview

**`mpv-live-subtrans`** is a self-contained, zero-dependency live streaming subtitle translator for **mpv**. It translates embedded, local external, or remote HTTP/HTTPS subtitles **in real time while you watch**, using **Google Gemini** by default or any OpenAI-compatible API (such as OpenAI, OpenRouter, Groq, DeepSeek, or local Ollama / LM Studio).

Translated cues begin appearing on screen within seconds of pressing **`Ctrl+t`** **right from your current playback position** (even if you jump straight to minute 50), and are saved automatically next to your video file as `.ar.srt` — or native `.ar.ass` automatically for anime ASS/SSA sources — ready for instant offline playback.

> **Privacy-First & Non-Destructive:** This plugin never modifies your video file and never overwrites your source subtitle track. It omits `env` from `mpv` subprocess spawns and scrubs API keys across both log messages and full Python exception tracebacks in `subtrans.debug.log` and IPC payloads.

### Key Highlights
- **Zero External Python Packages (`Zero pip dependencies`):** Runs purely on the Python `3.8+` standard library (`urllib`, `json`, `ssl`, `subprocess`, `hashlib`) — no `pip install` or virtual environment required.
- **Interruptible Seek-Aware Live Priority & Automatic Backfill:** Jump anywhere in a movie and press `Ctrl+t` — or seek live mid-stream; the engine immediately aborts the abandoned batch (preserving received cues), translates from your current scene forward, writes chronologically sorted output atomically so `mpv` displays subtitles within seconds, and automatically backfills earlier scenes in the background.
- **Native Blu-ray `.ass` Anime Engine (`output_format=auto`):** When the source track is `.ass` / `.ssa` (embedded or external), outputs native `.ar.ass` with a 165x-faster incremental render cache and a 5-layer passthrough filter that preserves `[Script Info]` (`WrapStyle: 2 -> 0` for Arabic), `[V4+ Styles]` (upgrading translated Arabic styles to `Encoding=-1`, `Spacing=0`, and `ass_arabic_font=auto` with visual Arabic font-size calibration enabled by default), vector sign background drawings (`\p1`) at zero LLM token cost, layout overrides (`\pos`, `\move`, `\fad`, `\an`), and `Actor` speaker hints.
- **Zero-Call LRU/Frequency Series Glossary (`glossary_scope=folder`):** Automatically locks recurring character names, organizations, transliterations, and grammatical gender (`(م)`/`(ث)`) across episodes in the same folder with **zero extra API calls**, retaining core main characters via frequency+LRU ranking with a one-click reset button in `uosc`.
- **Strict 1-to-1 NDJSON Synchronization, Dual Batch Cap & Lookahead:** Caps batches by both cue count (`<= 120`) and source length (`<= 3,500` chars) to prevent dialogue-heavy truncation, locks every cue by integer ID with 12-cue context and 2-cue lookahead, recovers dropped interior cues or verbatim echoes via targeted `Micro-Patch` requests, and retries prior fallback cues automatically on Smart Resume.
- **Pure-Dialogue SDH Filter, `Subs/` Auto-Discovery & Smart Legacy Encoding Detection:** Prefers clean dialogue tracks over SDH/CC, skips bitmap tracks (Blu-ray PGS/VobSub), automatically scans sibling `Subs/` and `Subtitles/` folders when no embedded text track exists, strips `[sighs]`, `(whispers)`, `SPEAKER:`, and `♪` music cues, and accurately detects `UTF-8`, `UTF-16` (with or without BOM), legacy Arabic `Windows-1256`, and Western `Windows-1252`.
- **Sparse Smart Checkpoint & Resume + Clean Process Lifecycle:** Pause or close `mpv` anytime; sparse `.partial` checkpoints validate full-content SHA-256 fingerprints, resume only untranslated gaps with zero 0-byte file leftovers, and cleanly terminate child `ffmpeg` processes on cancel or exit.
- **Fast-Rotating Two-Tier Circuit Breaker:** Permanently skips models on daily quota exhaustion (`PerDay`), `404`, or model-specific `400/422` errors, while per-minute `429 RPM` limits and transient `500–529` errors rotate **immediately with zero pause** to the next healthy fallback model and automatically return to the primary model once its cooldown expires (showing a live 1s OSD countdown only when all models are in cooldown).
- **Smart Arabic Polish, BiDi Isolation & Multilingual ISO 639-1/2 Support:** Applies `RLE+RLM...PDF` wrapping, isolates compound Latin/numeric tokens (`USB-C`, `C++`, `3:00 PM`) with `LRE...PDF`, normalizes Persian `ک`/`ی` and Arabic punctuation (`؟`, `،`, `؛`), and balances long single-line Arabic dialogue into 2 lines (`polish_arabic=yes`), while supporting any target language (`dest_lang=Spanish`, `French`, `German`, `Turkish`, `English`, etc.) with full ISO 639-1/2 target-track exclusion.

---

## ⚙️ Requirements

1. **[mpv](https://mpv.io/)** `0.36+` (`uosc` is completely optional).
2. **[Python](https://www.python.org/)** `3.8+` (or [`uv`](https://docs.astral.sh/uv/)) — standard library only.
3. **[FFmpeg](https://ffmpeg.org/)** *(only required for demuxing embedded tracks inside `MKV/MP4` video containers or rare `.sub/.smi/.ttml` files/URLs; **not needed** for `.srt / .vtt / .ass / .ssa` local files or `HTTP/HTTPS` URLs)*.
4. A free **Gemini API Key** from [Google AI Studio](https://aistudio.google.com/apikey) (or any OpenAI-compatible API key).

---

## 🚀 Installation

### Quick Install (Recommended — One-Line)

- **Windows (Modern Dark GUI Installer & Updater — Arabic RTL & English):** Open PowerShell and run:

```powershell
irm https://raw.githubusercontent.com/salem-m87/mpv-live-subtrans/main/install.ps1 | iex
```

> Auto-detects your standard or portable (`portable_config`) `mpv` folder, checks `Python` & `FFmpeg` (with one-click `winget` install), preserves your existing API key & settings during updates, and optionally adds the `uosc` toolbar button with one click.

- **Linux / macOS:** Open your terminal and run:

```bash
curl -fsSL https://raw.githubusercontent.com/salem-m87/mpv-live-subtrans/main/install.sh | bash
```

<details>
<summary><strong>Manual Installation & Advanced API Key Options (Optional)</strong></summary>

<br>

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
│       ├── subtrans.py
│       └── LICENSE
└── script-opts/
    └── llm_subtrans.conf
```

3. **Configure your API key:** Rename `script-opts/llm_subtrans.conf.example` to `llm_subtrans.conf` and paste your key (no spaces around `=`):

```ini
api_key=YOUR_GEMINI_API_KEY
```

> **Safe alternatives without storing the key directly in `.conf`:** Export an OS environment variable in precedence order: `LLM_SUBTRANS_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, or `GROQ_API_KEY` — or point `api_key_file=/path/to/key.txt` to a local key file. *(Security note: Avoid passing raw key values directly on the `mpv` CLI via `--script-opts=llm_subtrans-api_key=...`, because `mpv` itself logs raw command-line arguments when `--log-file` is enabled; use `llm_subtrans.conf` or `api_key_file` instead.)*

</details>

---

## ⌨️ Default Shortcuts

These shortcuts work out of the box with no `input.conf` edits required:

| Shortcut | Action |
|---|---|
| **`Ctrl+t`** | Start Seek-Aware live translation / Pause / Smart Resume / Activate saved translation (press twice within 4s when already active to force re-translate, backing up any pre-existing unmarked file in cache) |
| **`Alt+t`** | Toggle **dual subtitles** (translated primary below + source secondary above; available in `SRT` mode, disabled on `ASS` tracks to prevent overlapping text) |
| **`Ctrl+Shift+t`** | Open interactive `uosc` menu (when `uosc` is installed) or cycle configured models and persist selection |

<details>
<summary><strong>Custom Keybindings in <code>input.conf</code> & <code>uosc</code> Toolbar Button (Optional)</strong></summary>

<br>

```ini
Ctrl+t script-binding llm_subtrans/subtrans
Alt+t  script-binding llm_subtrans/dual_sub
Ctrl+T script-binding llm_subtrans/open_menu
# Optional bindings:
# Ctrl+Alt+t script-binding llm_subtrans/subtrans_force
# Alt+m      script-binding llm_subtrans/cycle_model
# Ctrl+Alt+g script-binding llm_subtrans/clear_glossary
```

If you use [`uosc`](https://github.com/tomasklaen/uosc), add `button:llm_subtrans` to `controls=` in `script-opts/uosc.conf` to show a live progress badge button (detected automatically regardless of script load order).

</details>

---

## 🛠️ Configuration Options (`script-opts/llm_subtrans.conf`)

Smart defaults work out of the box with just `api_key`. Expand below to customize models, target language, anime ASS output, or glossary behavior:

<details>
<summary><strong>View Full Configuration Table (21 options)</strong></summary>

<br>

| Option | Default | Description |
|---|---|---|
| `api_key` | *(empty — reads from env)* | Provider API key |
| `api_key_file` | *(empty)* | Path to a file containing the API key (safe alternative to raw CLI flags) |
| `dest_lang` | `Natural Cinematic Modern Standard Arabic (فصحى سينمائية سلسة)` | Target translation language & style |
| `target_lang_code` | *(auto, e.g. `ar`)* | Language code used for the output suffix (`.ar.srt` / `.ar.ass`) |
| `output_format` | `auto` | Output format: `auto` (native `.ass` for `ASS/SSA` sources, `.srt` otherwise), `srt`, or `ass` |
| `glossary_scope` | `folder` | Zero-call character/gender glossary scope: `folder` (shared across episodes in the same folder), `file`, or `off` |
| `ass_arabic_font` | `auto` | Font override for Arabic dialogue styles in native `.ass` output: `auto` (best installed Arabic font), a custom font name (e.g. `Cairo`), or `off` to keep the original style font |
| `model` | *(auto: `gemini-3-flash-preview`)* | Primary translation model |
| `fallback_models` | *(auto Gemini chain: `3 Flash`, `4 Helium`, `3.1 / 3.5 Flash-Lite`, `4 Hydrogen`)* | Comma-separated ordered fallback models |
| `base_url` | *(auto-detected from key prefix)* | OpenAI-compatible base URL (for DeepSeek keys in `.conf`, set `https://api.deepseek.com/v1`; for keyless local Ollama, `http://localhost:11434/v1`) |
| `first_batch_size` | `20` | Initial (and post-seek) batch size so cues appear within seconds |
| `batch_size` | `120` | Cue count per subsequent batch |
| `strip_sdh` | `yes` | Remove `[sighs]`, `(whispers)`, `SPEAKER:`, and `♪` music cues from dialogue (while preserving anime signs) |
| `polish_arabic` | `yes` | Conservative Arabic polish: converts `?`, `,`, `;` adjacent to Arabic letters to `؟`, `،`, `؛`, normalizes dialogue dashes, trims lone trailing periods, and wraps overly long single-line dialogue into 2 balanced lines |
| `save_next_to_video` | `yes` | Save translated `.srt` / `.ass` next to the video (falls back to `output_dir` when read-only) |
| `output_dir` | `~~/cache/llm_subtrans_subtitles` | Cache directory for IPC progress, `.partial` checkpoints, glossaries, and `.bak` backups |
| `extra_prompt` | *(empty)* | Extra instructions appended to the system prompt |
| `python_bin` / `ffmpeg_bin` | *(auto-detected)* | Custom path to Python/`uv` or `ffmpeg` if needed |
| `skip_env_check` | `no` | Skip initial Python probing when `python_bin` is set explicitly |
| `debug_log` | `no` | Write a fully sanitized diagnostic log (messages + tracebacks redacted) to `subtrans.debug.log` inside `output_dir` |

</details>

---

## 🩺 Troubleshooting & Notes

- **Bitmap Blu-ray Subtitles (`PGS / VobSub`):** Raw Blu-ray rips sometimes contain image-only subtitles. If a text track also exists, the plugin selects it automatically; otherwise load any external `.srt` or `.ass` file and press `Ctrl+t`.
- **Per-minute RPM rotation & cooldowns:** On Gemini's free tier, hitting `429 RPM` automatically rotates to the next fallback model without pausing your stream and returns to the primary model once its minute window resets. When using a single model, a live 1-second OSD countdown is displayed.
- **If a Gemini model name changes (`HTTP 404`):** The circuit breaker automatically skips unavailable models and rotates to the next fallback. You can override `model=` and `fallback_models=` anytime in `script-opts/llm_subtrans.conf` using any current model ID from [Google AI Studio](https://aistudio.google.com/) without waiting for a plugin update.
- **Diagnostics & Bug Reports:** Set `debug_log=yes` in `llm_subtrans.conf` and attach `cache/llm_subtrans_subtitles/subtrans.debug.log`. API keys and tracebacks are redacted automatically, but **never attach `llm_subtrans.conf`** — and note that debug logs may contain media filenames or dialogue lines.

## 🗑️ Uninstall

Delete `scripts/llm-subtrans`, `script-opts/llm_subtrans.conf` (and `cache/llm_subtrans_subtitles` if desired) from your `mpv` configuration folder. Previously generated `.srt` and `.ass` files next to your videos remain untouched.

---

## 📜 Credits & License

- Inspired by the live subtitle streaming concept of [sorz/mpv-llm-subtrans](https://github.com/sorz/mpv-llm-subtrans), independently engineered from scratch as a zero-dependency Seek-Aware NDJSON streaming engine.
- Demo screenshots feature *Tears of Steel* — © Blender Foundation | [mango.blender.org](https://mango.blender.org/) (CC-BY 3.0).
- Released under the [MIT License](LICENSE). See [SECURITY.md](SECURITY.md) for credential safety details.

</div>
