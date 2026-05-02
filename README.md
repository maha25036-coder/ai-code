# Codex Pro — AI Coding Assistant

نسخة أكبر من المشروع المحلي:
- واجهة احترافية Dark
- Projects + Chats sidebar
- Agent Chat
- Patch/Diff review داخل الواجهة
- Git panel
- Terminal بجلسة مستمرة عبر QProcess
- Dev Server panel لتشغيل ومراقبة logs
- Test Runner ذكي بسيط
- Project Memory محفوظة لكل مشروع
- Project Index نصي سريع
- Docker/Sandbox runner اختياري لو Docker موجود
- فهم عربي وأخطاء كتابة بقدر قوة الموديل المحلي

## التشغيل

```bash
pip install -r requirements.txt
cp config.example.json config.json
python main.py
```

Windows:

```powershell
pip install -r requirements.txt
copy config.example.json config.json
python main.py
```

## Ollama

```bash
ollama pull qwen2.5-coder:7b
ollama run qwen2.5-coder:7b
```

## ملاحظات صريحة
هذه ليست Codex الرسمي. أضفت هيكل وميزات عملية كثيرة، لكن:
- LSP الحقيقي غير مدمج بالكامل، فقط Diagnostics/Test runner أساسي.
- Embeddings vector index غير مضاف بمكتبة خارجية؛ الموجود index/search نصي.
- Sandbox Docker اختياري ويحتاج Docker مثبت.


## تحديث V2

أوامر طبيعية مباشرة:
- `شغل` أو `شغّل` → يشغل المشروع تلقائيًا في Dev Server.
- `اقفل` أو `وقف` → يقفل Dev Server.
- `اختبر` أو `تست` → يكتشف أمر الاختبارات ويشغله.
- `راجع` → يعرض Git status وdiff.
- لو مفيش مشروع مختار، يعمل كشات عادي بدل رسالة خطأ.



## تحديث PowerShell

- على Windows التطبيق يستخدم PowerShell بدل cmd.
- الـ Agent يحاول ترجمة كلامك العربي لأوامر PowerShell.
- أمثلة:
  - `شغل` → يشغّل المشروع.
  - `اقفل` → يقفل Dev Server.
  - `البورت` → يفحص البورتات المفتوحة بـ Get-NetTCPConnection.
  - `حل مشكلة البورت` → الـ Agent يشخّص بأوامر PowerShell ويكمل حسب النتائج.
- الأوامر الحساسة ما زالت تحتاج موافقة عشان أمان جهازك.



## إصدار Autonomous + WhatsApp UI + Editor

الجديد:
- وضع Autonomous كامل: ينفذ بدون Approve إلا لو الأمر blocked صراحة.
- شكل شات يمين/شمال قريب من WhatsApp.
- تبويب Files / Editor: يعرض ملفات المشروع ويتيح فتحها وتعديلها وحفظها.
- PowerShell افتراضي على Windows.
- أوامر طبيعية: شغل، اقفل، اختبر، راجع، البورت، الملفات.
- عند إضافة مشروع تظهر الملفات في File Explorer داخل التطبيق.

ملاحظة أمان:
الوضع Autonomous قوي وخطير؛ لا تشغّله على مشاريع مهمة بدون Git backup.


## إصدار Everything

أضيف:
- Fix Automatically button.
- فتح ملف من الشات: `افتح app.py`.
- Search tab للبحث داخل الملفات.
- Diff confirmation قبل الحفظ.
- Backup/Restore tab.
- Ports Manager.
- Live Error Watcher في Dev Server logs.
- Package installer.
- إنشاء Flask app من الشات: `اعمل Flask app`.
- Settings tab بدل تعديل config.json يدويًا.



## إصدار Codex-like Pro UI

أضيف:
- شكل شات أجمل يمين/شمال مع كروت احترافية.
- حالة تفكير داخل الشات قبل التنفيذ.
- Status line يوضح: Ready / Thinking / Done / Error.
- عرض خطوات الـ Agent بشكل منظم: planning → reading → executing → verifying.

تنبيه صريح:
الوصول إلى جودة Codex 100% لا يتحقق بالواجهة فقط؛ يعتمد على موديل Codex/OpenAI نفسه، sandbox رسمي، ونظام أدوات ناضج. هذه النسخة تقرب تجربة الواجهة والسلوك، لكنها ليست Codex الرسمي.


## إصدار Autonomous Solver

أضيف:
- حلقة تجارب: observe → hypothesize → execute → verify → compare → retry.
- يقرأ حالة المشروع في البداية.
- يقارن git diff قبل/بعد.
- بعد تعديل الملفات يشغل verification/tests تلقائيًا.
- لو أمر فشل يضيف hint لاستخراج traceback وفتح الملفات.
- actions جديدة للـ Agent:
  - project_state
  - verify
  - traceback_locations
  - traceback_context
- تبويب Autonomous Solver لتشغيل حل عميق بضغطة واحدة.

ملاحظة:
سيظل مستوى الذكاء النهائي مرتبطًا بقوة الموديل المحلي. موديل صغير قد لا ينجح في كل المشاريع، لكن النظام الآن يعطيه الأدوات والدورة اللازمة للتجربة والمقارنة والإصلاح.


## تحديث Intent Router

تم إصلاح مشكلة أن أي كلمة مثل `هاي` كانت تدخل وضع الـ Agent.

الجديد:
- Smart Intent Router:
  - `هاي` / `hello` / أسئلة عامة → Chat عادي.
  - `شغل` / `صلح` / `افتح app.py` / `البورت` / `اختبر` → Agent ينفذ على المشروع.
- Checkbox جديد في الأعلى: `Agent mode`
  - لو شغّلته: أي رسالة تدخل Agent mode.
  - لو أطفأته: الرسائل العادية تظل Chat عادي.



## تحديث Polish + Syntax Fix

تم إصلاح:
- SyntaxError في `workspace_tools.py` داخل `kill_process_on_port`.
- تحسين شكل الشات بخلفية احترافية وكروت أنظف.
- منع عرض المشروع كله داخل الشات عند أوامر مثل `عدل`.
- عند تحليل بيانات كبيرة يظهر ملخص فقط، والتفاصيل تكون في تبويبات `Files / Editor` و`Search`.
- أمر `عدل` يفتح محرر الملفات بدل رمي كل المشروع في الشات.


## Hotfix PHP/XAMPP

تم إصلاح مشاكل:
- اكتشاف مشاريع PHP التي تحتوي على `public/index.php`.
- أمر التشغيل أصبح `php -S localhost:8000 -t public`.
- عدم الوقوف عند `الموديل لم يرجع JSON صالح`؛ يوجد fallback الآن.
- التحقق من مشاريع PHP عبر `php -l` عند عدم وجود test command.
- تحسين أمر `شغل` ليشغل المشروع مباشرة بدل تدوير بلا نتيجة.


## AutoDrive Supervisor

هذا التحديث يقلل الاعتماد على أن الموديل يرجع JSON صحيح.
لو المستخدم كتب أوامر عامة مثل:
- شغل
- نفذ التعديلات
- نفذ الاقتراحات
- صلح المشكلة
- جهز المشروع

فالبرنامج يتصرف مباشرة:
- يكتشف نوع المشروع.
- في PHP/XAMPP يستخدم `php -S localhost:8000 -t public`.
- ينسخ `.env.example` إلى `.env` إذا كانت ناقصة.
- ينشئ مجلدات storage/logs و storage/audio إذا احتاجها المشروع.
- يعمل تحقق PHP lint.
- يضيف `.gitignore` آمن عند طلب تجهيز/تنفيذ اقتراحات.
- يحدّث README بطريقة التشغيل عند الحاجة.


## تحديث UI + Attachments Pro

الجديد:
- تحسين خلفية الشات والكروت لتكون أقرب لتصميم مودرن احترافي.
- زر `＋` بجوار مربع الكتابة لإضافة مرفقات.
- قراءة ملفات:
  - صور: png/jpg/jpeg/webp/bmp/gif عبر موديل الرؤية.
  - Excel: xlsx/xlsm.
  - CSV.
  - PDF.
  - ملفات نص وكود.
- إعدادات موديلات مناسبة لقائمة Ollama التي لديك:
  - `model`: qwen3-coder:latest
  - `chat_model`: qwen3.5:27b
  - `vision_model`: qwen2.5vl:7b
  - `embedding_model`: nomic-embed-text:latest

ملاحظات:
- لتحليل الصور استخدم موديل رؤية مثل `qwen2.5vl:7b` أو `llava:latest`.
- لو أضفت صورة وسألت عنها، التطبيق يرسلها تلقائيًا لموديل الرؤية المحدد في الإعدادات.


## Models Settings Update

تمت إضافة الموديلات في الإعدادات والواجهة:

- Default / Code execution model: `qwen3-coder:latest`
- Code model: `qwen3-coder:latest`
- Strong chat model: `qwen3.5:27b`
- Vision / image model: `qwen2.5vl:7b`
- Embeddings model: `nomic-embed-text:latest`

افتح تبويب Settings لتعديلهم من الواجهة بدون فتح `config.json`.


## إصدار Codex Pro V2 — Professional UI Overhaul

تم تحديث التصميم بالكامل ليكون أقرب لتصميم OpenAI Codex الاحترافي:

### التصميم الجديد:
- **Gradient Background**: خلفية متدرجة احترافية بدل اللون الثابت.
- **Glassmorphism Effects**: تأثيرات شفافة حديثة على الكروت والأزرار.
- **Modern Sidebar**: سايدبار محسّن مع تصنيف Codex Pro وأيقونات واضحة.
- **Professional Chat Bubbles**: كروت شات محسّنة بتصميم أنيق مع تأثيرات حدود خفيفة.
- **Step Indicators**: عرض خطوات Agent بتصميم badges: planning → reading → executing → verifying.
- **Modern Tabs**: تصميم تبويبات عصري مع تأثير hover وبوردر سفلي للتبويب المحدد.
- **Professional Status Bar**: شريط حالة احترافي بألوان وأيقونات واضحة.
- **Refined Scrollbars**: سكرول بار حديث رفيع بتأثير hover.
- **Modern Checkboxes**: تشيك بوكس بتصميم gradient لما يكون محدد.
- **Tooltips Redesign**: تولتيب بتصميم حديث مع حدود ناعمة.

### إعدادات محسّنة:
- قسم **Model Configuration** منظم: Default Model، Chat Model، Code Model، Vision Model، Embeddings Model.
- قسم **Agent Behavior**: Temperature، Max Steps، Timeouts، Autonomous toggle.
- قسم **Voice & Speech**: TTS، Live Voice، Language settings.
- كل قسم بعنوان واضح بلون مميز.
- أزرار حفظ أكبر وأوضح.

### اقتراحات للتطوير المستقبلي:
1. **Multi-language Code Runner**: دعم تنفيذ أكواد بأي لغة (Python, JS, PHP, Rust, Go, etc.) مع بيئة sandbox.
2. **Real-time Code Collaboration**: مشاركة المشروع مع أشخاص تانيين وتعديل في نفس الوقت.
3. **AI Model Marketplace**: اختيار من بين موديلات مختلفة حسب المهمة.
4. **Built-in Git GUI**: واجهة Git كاملة بدل أوامر فقط (branches graph، merge conflicts UI).
5. **Plugin System**: نظام إضافات لتوسيع إمكانيات البرنامج.
6. **Cloud Deployment**: نشر المشاريع مباشرة من البرنامج على خدمات سحابية.
7. **AI Code Review**: مراجعة أوتوماتيكية للكود مع اقتراحات تحسين.
8. **Project Templates**: قوالب مشاريع جاهزة (React, Django, Laravel, etc.).
