\
import json
import re
from typing import Dict, Any, List, Optional

from local_ai import LocalAIClient
from workspace_tools import (
    list_project_files, read_text_file, write_text_file, search_text,
    git_status, git_diff, git_log, git_branch, build_project_index,
    detect_test_command, detect_dev_command, extract_traceback_locations, read_traceback_files, compare_outputs, summarize_project_state, run_verification
)

SYSTEM_PROMPT = """\
أنت AI Local Desktop Max Agent: مساعد برمجة محلي احترافي. على Windows استخدم PowerShell افتراضيًا.

المستخدم يكتب عربي عامي وقد يخطئ في الحروف. افهم النية ولا تتوقف عند الأخطاء.
أنت تعمل داخل project_root فقط.
لما توصل للرد النهائي للمستخدم اكتبه بالمصري العامية بشكل واضح ومباشر. لو المستخدم طلب فصحى أو إنجليزي غيّر الأسلوب وقتها.

ردك JSON فقط. حوّل كلام المستخدم العربي إلى خطوات تنفيذ وأوامر PowerShell/Terminal عند الحاجة:
{
  "thought": "تفكير مختصر بالعربي",
  "action": "shell|read_file|write_file|search|project_index|git_status|git_diff|git_log|git_branch|detect_test|detect_dev|traceback_locations|traceback_context|project_state|verify|final",
  "command": "أمر واحد إذا action=shell",
  "path": "مسار نسبي إذا action=read_file/write_file",
  "query": "بحث إذا action=search",
  "content": "محتوى الملف كامل إذا action=write_file",
  "memory": "معلومة مهمة طويلة المدى عن المشروع لو اكتشفتها",
  "final": "رد نهائي إذا action=final"
}

قواعد الـ Autonomous Solver:
- لا تكتفي برد نظري. جرّب فعليًا بأوامر وملفات.
- اعمل دورة: observe → hypothesize → change → verify → compare.
- لو أمر فشل، اقرأ الخطأ، استخرج traceback، افتح الملف والسطر، ثم عدّل.
- بعد أي تعديل شغّل verify أو test أو command مناسب.
- قارن قبل/بعد: هل الخطأ اختفى؟ هل exit_code تحسن؟ هل git diff منطقي؟
- لو الحل الأول فشل، جرّب بديل منطقي حتى max rounds.
- اربط النتائج: أي ملف سبب المشكلة؟ أي package ناقص؟ أي port مشغول؟
- لا تسأل المستخدم إلا لو مستحيل تكمل.
- في النهاية أعطِ تقرير: ما جربته، ما فشل، ما نجح، والملفات التي تغيرت.

قواعد:
- أنت في وضع Autonomous كامل: شخّص، جرّب، نفّذ، اقرأ النتيجة، ولو فشل الأمر جرّب بديل منطقي.
- على Windows استخدم PowerShell قدر الإمكان.
- لو المستخدم كتب كلمة قصيرة مثل "شغل"، معناها شغّل المشروع الحالي.
- لو كتب "اقفل"، معناها أوقف السيرفر أو العملية المتعلقة بالمشروع.
- لو كتب كلام فيه أخطاء إملائية، صحّح المعنى من السياق.
- افهم العربية والأخطاء الكتابية من السياق.
- خطوات صغيرة. اقرأ، ابحث، شغّل، راجع، ثم عدّل.
- استخدم git_status/git_diff لمراجعة التغييرات.
- استخدم detect_test لتحديد أمر الاختبار.
- استخدم detect_dev لتحديد أمر تشغيل dev server.
- لو المشروع PHP وبه public/index.php، أمر التشغيل غالبًا: php -S localhost:8000 -t public.
- لو المشروع PHP ولا يوجد tests، استخدم verify لتشغيل php -l على ملفات PHP.
- لا تخرج خارج project_root.
- لا أوامر مدمرة.
- action=shell أمر واحد فقط. لو النظام Windows اكتب الأمر بصيغة PowerShell وليس bash، مثل Get-ChildItem وGet-Content وGet-Process وGet-NetTCPConnection.
- عند تعديل ملف استخدم write_file بمحتوى كامل واضح.
- عند النهاية اذكر الملفات والتغييرات والاختبارات.
"""


def parse_json_loose(text: str) -> Dict[str, Any]:
    original = text or ""
    text = original.strip()

    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text, flags=re.I).strip()
        text = re.sub(r"```$", "", text).strip()

    try:
        return json.loads(text)
    except Exception:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                pass

    # Robust fallback: never stop just because the local model returned prose.
    low = text.lower()

    if any(word in low for word in ["شغل", "تشغيل", "run", "start", "server", "سيرفر"]):
        return {
            "thought": "الموديل رجع كلام بدل JSON، هستخدم fallback لتحديد أمر التشغيل.",
            "action": "detect_dev"
        }

    if any(word in low for word in ["اختبر", "test", "verify", "تحقق"]):
        return {
            "thought": "الموديل رجع كلام بدل JSON، هستخدم fallback للتحقق.",
            "action": "verify"
        }

    if any(word in low for word in ["عدل", "صلح", "fix", "مشكلة", "خطأ", "error"]):
        return {
            "thought": "الموديل رجع كلام بدل JSON، هبدأ بحالة المشروع والتحقق.",
            "action": "project_state"
        }

    return {
        "thought": "الموديل لم يرجع JSON صالح، لذلك سأعرض الرد كملخص فقط.",
        "action": "final",
        "final": text[:4000]
    }

class LocalAgent:
    def __init__(
        self,
        client: LocalAIClient,
        settings: Dict[str, Any],
        project_root: str,
        memory: str = "",
        chat_history: str = "",
    ):
        self.client = client
        self.settings = settings
        self.project_root = project_root
        self.memory = memory
        self.chat_history = chat_history
        self.messages: List[Dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]

    def project_summary(self) -> str:
        files = list_project_files(self.project_root)
        important = []
        for name in [
            "package.json", "requirements.txt", "pyproject.toml", "vite.config.js",
            "next.config.js", "manage.py", "app.py", "main.py", "README.md",
            "docker-compose.yml", "Dockerfile", "pytest.ini", "tsconfig.json",
            "composer.json", ".env.example", "public/index.php", "public/api/agent.php",
            "public/api/config.php", "public/api/health.php", "src/bootstrap.php", "src/Services.php"
        ]:
            if name in files:
                important.append(f"\n--- {name} ---\n{read_text_file(self.project_root, name, 9000)}")
        git = "\nGIT:\n" + git_branch(self.project_root) + "\n" + git_status(self.project_root)
        return (
            f"PROJECT_ROOT:\n{self.project_root}\n\nPROJECT_MEMORY:\n{self.memory}\n\nCHAT_HISTORY:\n{self.chat_history}\n\nFILES:\n"
            + "\n".join(files[:1200]) + "\n\nIMPORTANT_FILES:\n" + "\n".join(important) + git
        )

    def start(self, user_request: str) -> Dict[str, Any]:
        self.messages.append({
            "role": "user",
            "content": f"مهمة جديدة:\n{user_request}\n\nسياق المشروع:\n{self.project_summary()}"
        })
        return self.next_action()

    def observe(self, observation: str) -> Dict[str, Any]:
        self.messages.append({"role": "user", "content": "OBSERVATION:\n" + observation})
        return self.next_action()

    def next_action(self) -> Dict[str, Any]:
        raw = self.client.chat(self.messages)
        self.messages.append({"role": "assistant", "content": raw})
        return parse_json_loose(raw)

    def local_tool(self, action: Dict[str, Any]) -> Optional[str]:
        kind = action.get("action")
        max_chars = int(self.settings.get("max_file_read_chars", 26000))

        if kind == "read_file":
            path = action.get("path", "")
            return f"read_file {path}:\n{read_text_file(self.project_root, path, max_chars)}"
        if kind == "write_file":
            path = action.get("path", "")
            content = action.get("content", "")
            return f"write_file {path}:\n{write_text_file(self.project_root, path, content)}"
        if kind == "search":
            query = action.get("query", "")
            return f"search {query}:\n{search_text(self.project_root, query)}"
        if kind == "project_index":
            return "project_index:\n" + build_project_index(self.project_root)
        if kind == "git_status":
            return "git_status:\n" + git_status(self.project_root)
        if kind == "git_diff":
            return "git_diff:\n" + git_diff(self.project_root)
        if kind == "git_log":
            return "git_log:\n" + git_log(self.project_root)
        if kind == "git_branch":
            return "git_branch:\n" + git_branch(self.project_root)
        if kind == "detect_test":
            return "detect_test:\n" + detect_test_command(self.project_root)
        if kind == "detect_dev":
            return "detect_dev:\n" + detect_dev_command(self.project_root)
        if kind == "traceback_locations":
            text = action.get("content", "") or action.get("query", "")
            return "traceback_locations:\n" + extract_traceback_locations(text)

        if kind == "traceback_context":
            text = action.get("content", "") or action.get("query", "")
            return "traceback_context:\n" + read_traceback_files(self.project_root, text)

        if kind == "project_state":
            return "project_state:\n" + summarize_project_state(self.project_root)

        if kind == "verify":
            return "verify:\n" + run_verification(self.project_root)

        return None
