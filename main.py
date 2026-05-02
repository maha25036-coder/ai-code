
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PySide6.QtCore import Qt, QThread, Signal, QProcess, QPropertyAnimation, QEasingCurve, QUrl, QObject, Slot, QTimer
from PySide6.QtGui import QFont, QColor, QTextCharFormat, QSyntaxHighlighter, QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QTextEdit, QLineEdit, QFileDialog, QLabel, QMessageBox, QListWidget,
    QListWidgetItem, QFrame, QCheckBox, QInputDialog, QTabWidget, QPlainTextEdit,
    QSplitter, QTreeWidget, QTreeWidgetItem, QScrollArea
)
try:
    from PySide6.QtWebChannel import QWebChannel
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWebEngineWidgets import QWebEngineView
    WEB_SPEECH_SUPPORTED = True
except Exception:
    QWebChannel = None
    QWebEnginePage = None
    QWebEngineView = None
    WEB_SPEECH_SUPPORTED = False

from storage import (
    load_projects, add_project, remove_project, load_chats, create_chat, save_chat, load_chat,
    delete_chat, delete_project_chats, load_memory, save_memory, append_memory, delete_memory
)
from local_ai import LocalAIClient, LocalAIConfig
from attachment_tools import read_attachment, format_attachments_for_prompt, collect_images
from agent import LocalAgent
from voice_tools import (
    VoiceRuntimeError,
    VoiceCaptureSession,
    SpeechTranscriber,
    SpeechSynthesizer,
    clean_text_for_speech,
    ensure_audio_dir,
)
from workspace_tools import (
    run_command, command_risk, git_status, git_diff, git_log, git_branch,
    git_revert_file, git_commit, detect_test_command, detect_dev_command,
    build_project_index, diff_for_write, write_text_file, read_text_file,
    list_project_files, search_text, create_backup, restore_backup, list_ports, kill_process_on_port,
    install_missing_package, create_flask_app, scaffold_project, git_diff, run_verification,
    summarize_project_state, compare_outputs, detect_xampp_root, xampp_status, xampp_control,
    apache_vhosts_path, apache_httpd_conf_path, windows_hosts_path, read_any_text_file,
    write_any_text_file, mysql_query
)

CONFIG_PATH = Path("config.json")
WEB_SPEECH_HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <script src="qrc:///qtwebchannel/qwebchannel.js"></script>
</head>
<body>
<script>
let bridge = null;
let recognition = null;
let recognitionDone = false;

new QWebChannel(qt.webChannelTransport, function(channel) {
  bridge = channel.objects.bridge;
});

function emitStatus(text) {
  if (bridge && bridge.onStatus) {
    bridge.onStatus(text);
  }
}

function emitError(text) {
  if (bridge && bridge.onError) {
    bridge.onError(text);
  }
}

window.startSpeechRecognition = function(config) {
  const SpeechRecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognitionCtor) {
    emitError("Web Speech API is not supported in this runtime.");
    return;
  }

  try {
    if (recognition) {
      recognition.abort();
      recognition = null;
    }

    const options = config || {};
    recognitionDone = false;
    recognition = new SpeechRecognitionCtor();
    recognition.lang = options.lang || "ar-EG";
    recognition.interimResults = false;
    recognition.continuous = false;
    recognition.maxAlternatives = 1;

    recognition.onstart = function() {
      emitStatus("Listening...");
    };

    recognition.onaudiostart = function() {
      emitStatus("Microphone ready...");
    };

    recognition.onspeechstart = function() {
      emitStatus("Hearing speech...");
    };

    recognition.onresult = function(event) {
      const parts = [];
      for (const result of event.results) {
        if (result && result[0] && result[0].transcript) {
          parts.push(result[0].transcript);
        }
      }
      recognitionDone = true;
      if (bridge && bridge.onTranscript) {
        bridge.onTranscript(parts.join(" ").trim());
      }
    };

    recognition.onerror = function(event) {
      const reason = (event && event.error) ? event.error : "unknown-error";
      emitError(reason);
    };

    recognition.onend = function() {
      if (bridge && bridge.onEnded) {
        bridge.onEnded(recognitionDone);
      }
      recognition = null;
    };

    emitStatus("Starting microphone...");
    recognition.start();
  } catch (error) {
    emitError(error && error.message ? error.message : String(error));
  }
};

window.stopSpeechRecognition = function() {
  if (!recognition) {
    return;
  }
  recognitionDone = true;
  try {
    recognition.abort();
  } catch (error) {
  }
  recognition = null;
};
</script>
</body>
</html>
"""
WEB_SPEECH_BROWSER_HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AI Local Voice Bridge</title>
  <style>
    body { font-family: Segoe UI, Arial, sans-serif; background:#0b1220; color:#edf3ff; margin:0; padding:24px; }
    .card { max-width: 780px; margin: 0 auto; background:#111827; border:1px solid #263449; border-radius:20px; padding:24px; }
    h1 { margin:0 0 8px; font-size:24px; }
    p { color:#9fb0c7; line-height:1.6; }
    #status { margin-top:16px; padding:14px 16px; border-radius:14px; background:#0f172a; border:1px solid #263449; }
    #heard { margin-top:16px; min-height:48px; padding:14px 16px; border-radius:14px; background:#07111d; border:1px solid #1f2f45; white-space:pre-wrap; }
  </style>
</head>
<body>
  <div class="card">
    <h1>Voice Bridge</h1>
    <p>سيب الصفحة دي مفتوحة. التطبيق هيبعت لها أوامر التسجيل، والمتصفح هيستخدم Web Speech API ويرجع النص للتطبيق.</p>
    <div id="status">Initializing...</div>
    <div id="heard"></div>
  </div>
<script>
const params = new URLSearchParams(window.location.search);
const token = params.get("token") || "";
let recognition = null;
let activeSession = "";
let pollTimer = null;

function setStatus(text) {
  document.getElementById("status").textContent = text;
}

function setHeard(text) {
  document.getElementById("heard").textContent = text || "";
}

async function postEvent(type, payload) {
  try {
    await fetch("/event", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, type, ...payload })
    });
  } catch (error) {
  }
}

function stopRecognition() {
  if (!recognition) return;
  try {
    recognition.abort();
  } catch (error) {
  }
  recognition = null;
}

function startRecognition(command) {
  const SpeechRecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognitionCtor) {
    setStatus("Web Speech API unsupported in this browser.");
    postEvent("error", { session: command.session, error: "Web Speech API is not supported in this browser." });
    return;
  }

  stopRecognition();
  activeSession = command.session;
  recognition = new SpeechRecognitionCtor();
  recognition.lang = command.lang || "ar-EG";
  recognition.interimResults = false;
  recognition.continuous = false;
  recognition.maxAlternatives = 1;

  recognition.onstart = function() {
    setStatus("Listening...");
    postEvent("status", { session: activeSession, text: "Listening..." });
  };

  recognition.onaudiostart = function() {
    setStatus("Microphone ready...");
    postEvent("status", { session: activeSession, text: "Microphone ready..." });
  };

  recognition.onspeechstart = function() {
    setStatus("Hearing speech...");
    postEvent("status", { session: activeSession, text: "Hearing speech..." });
  };

  recognition.onresult = function(event) {
    const parts = [];
    for (const result of event.results) {
      if (result && result[0] && result[0].transcript) {
        parts.push(result[0].transcript);
      }
    }
    const finalText = parts.join(" ").trim();
    setHeard(finalText);
    postEvent("transcript", { session: activeSession, text: finalText });
  };

  recognition.onerror = function(event) {
    const reason = (event && event.error) ? event.error : "unknown-error";
    setStatus("Error: " + reason);
    postEvent("error", { session: activeSession, error: reason });
  };

  recognition.onend = function() {
    recognition = null;
    postEvent("ended", { session: activeSession });
  };

  setStatus("Starting microphone...");
  recognition.start();
}

async function pollCommand() {
  try {
    const response = await fetch("/command?token=" + encodeURIComponent(token), { cache: "no-store" });
    const command = await response.json();
    await postEvent("ping", { session: command.session || "" });
    if (!command.active) {
      if (recognition) {
        setStatus("Stopped.");
        stopRecognition();
      }
      return;
    }
    if (command.session && command.session !== activeSession) {
      setHeard("");
      startRecognition(command);
    }
  } catch (error) {
    setStatus("Waiting for app...");
  }
}

window.addEventListener("beforeunload", function() {
  postEvent("closed", { session: activeSession });
});

setStatus("Waiting for app...");
postEvent("ready", { session: "" });
pollCommand();
pollTimer = setInterval(pollCommand, 800);
</script>
</body>
</html>
"""


def load_settings() -> dict:
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(Path("config.example.json").read_text(encoding="utf-8"), encoding="utf-8")
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def save_settings(settings: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")


STYLE = """
/* ═══════════════════════════════════════════════════════════════════
   CODEX PRO — Professional Dark Theme
   Inspired by OpenAI Codex / VS Code / Modern IDE aesthetics
   ═══════════════════════════════════════════════════════════════════ */

QMainWindow {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #050a15, stop:0.4 #0a1628, stop:1 #0d1117);
}
QWidget {
    background: transparent;
    color: #e6edf3;
    font-family: 'Segoe UI', 'SF Pro Display', 'Inter', system-ui, Arial, sans-serif;
    font-size: 13px;
}

/* ── Sidebar ────────────────────────────────────────────────────── */
QFrame#Sidebar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #0d1525, stop:1 #060d18);
    border-right: 1px solid rgba(99,110,130,0.15);
}
QFrame#SidebarInner {
    background: transparent;
}
QLabel#Brand {
    font-size: 20px;
    font-weight: 900;
    color: #ffffff;
    padding: 18px 14px 14px 14px;
    letter-spacing: 0.5px;
}
QLabel#BrandSub {
    font-size: 10px;
    color: #6e7a8a;
    padding: 0 14px 4px 14px;
    letter-spacing: 2px;
    font-weight: 700;
}
QLabel#Section {
    color: #5a6a7e;
    font-size: 10px;
    font-weight: 800;
    padding: 16px 10px 6px 10px;
    letter-spacing: 1.8px;
    text-transform: uppercase;
}

/* ── Buttons ────────────────────────────────────────────────────── */
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #6366f1, stop:1 #8b5cf6);
    color: #ffffff;
    border: none;
    border-radius: 10px;
    padding: 9px 16px;
    font-weight: 700;
    font-size: 12px;
    letter-spacing: 0.3px;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #818cf8, stop:1 #a78bfa);
}
QPushButton:pressed {
    background: #4f46e5;
}
QPushButton#Ghost {
    background: rgba(30,41,59,0.6);
    color: #94a3b8;
    border: 1px solid rgba(99,110,130,0.2);
    font-weight: 600;
}
QPushButton#Ghost:hover {
    background: rgba(30,41,59,0.9);
    color: #e2e8f0;
    border-color: rgba(129,140,248,0.3);
}
QPushButton#Danger {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #dc2626, stop:1 #ef4444);
    color: white;
    border: none;
}
QPushButton#Danger:hover {
    background: #ef4444;
}
QPushButton#Attach {
    background: rgba(15,23,42,0.7);
    color: #818cf8;
    border: 1px solid rgba(99,102,241,0.25);
    border-radius: 10px;
    padding: 9px 14px;
    font-size: 16px;
    font-weight: 800;
}
QPushButton#Attach:hover {
    background: rgba(99,102,241,0.15);
    border-color: rgba(129,140,248,0.5);
}
QPushButton#SidebarToggle {
    background: rgba(30,41,59,0.5);
    color: #64748b;
    border: 1px solid rgba(99,110,130,0.15);
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
}
QPushButton#SidebarToggle:hover {
    background: rgba(99,102,241,0.15);
    color: #a5b4fc;
}

/* ── Inputs ─────────────────────────────────────────────────────── */
QTextEdit, QPlainTextEdit {
    background: rgba(7,17,29,0.85);
    border: 1px solid rgba(99,110,130,0.15);
    border-radius: 14px;
    padding: 14px;
    color: #e6edf3;
    selection-background-color: rgba(99,102,241,0.4);
    font-family: 'JetBrains Mono', 'Cascadia Code', 'Fira Code', 'Consolas', monospace;
    font-size: 13px;
}
QTextEdit#ChatView {
    background: rgba(5,10,20,0.6);
    border: 1px solid rgba(99,110,130,0.1);
    border-radius: 16px;
    padding: 8px;
    font-family: 'Segoe UI', 'SF Pro Display', 'Inter', system-ui, Arial, sans-serif;
}
QLineEdit {
    background: rgba(15,23,42,0.8);
    border: 1px solid rgba(99,110,130,0.2);
    border-radius: 12px;
    padding: 12px 16px;
    color: #f1f5f9;
    font-size: 13px;
}
QLineEdit:focus {
    border: 1px solid rgba(129,140,248,0.6);
    background: rgba(15,23,42,0.95);
}

/* ── Lists & Trees ──────────────────────────────────────────────── */
QListWidget, QTreeWidget {
    background: transparent;
    border: none;
    outline: none;
    color: #cbd5e1;
}
QListWidget::item, QTreeWidget::item {
    padding: 8px 10px;
    border-radius: 8px;
    margin: 2px 4px;
    color: #94a3b8;
}
QListWidget::item:hover, QTreeWidget::item:hover {
    background: rgba(30,41,59,0.6);
    color: #e2e8f0;
}
QListWidget::item:selected, QTreeWidget::item:selected {
    background: rgba(99,102,241,0.15);
    color: #a5b4fc;
    border-left: 3px solid #818cf8;
}

/* ── Tabs ───────────────────────────────────────────────────────── */
QTabWidget::pane {
    border: 1px solid rgba(99,110,130,0.12);
    border-radius: 12px;
    background: rgba(7,17,29,0.5);
    top: -1px;
}
QTabBar {
    background: transparent;
}
QTabBar::tab {
    background: rgba(15,23,42,0.5);
    color: #64748b;
    padding: 10px 18px;
    margin-right: 2px;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    font-weight: 600;
    font-size: 12px;
    border: 1px solid transparent;
    border-bottom: none;
}
QTabBar::tab:hover {
    background: rgba(30,41,59,0.7);
    color: #94a3b8;
}
QTabBar::tab:selected {
    background: rgba(99,102,241,0.1);
    color: #a5b4fc;
    border: 1px solid rgba(99,102,241,0.2);
    border-bottom: 2px solid #818cf8;
}

/* ── Checkboxes ─────────────────────────────────────────────────── */
QCheckBox {
    color: #94a3b8;
    spacing: 8px;
    font-size: 12px;
}
QCheckBox:hover {
    color: #e2e8f0;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid rgba(99,110,130,0.3);
    background: rgba(15,23,42,0.6);
}
QCheckBox::indicator:checked {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #6366f1, stop:1 #8b5cf6);
    border-color: #818cf8;
}

/* ── Scrollbar ──────────────────────────────────────────────────── */
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 4px 2px;
}
QScrollBar::handle:vertical {
    background: rgba(99,110,130,0.25);
    border-radius: 4px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(99,110,130,0.45);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 2px 4px;
}
QScrollBar::handle:horizontal {
    background: rgba(99,110,130,0.25);
    border-radius: 4px;
    min-width: 30px;
}
QScrollBar::handle:horizontal:hover {
    background: rgba(99,110,130,0.45);
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}

/* ── Tooltips ───────────────────────────────────────────────────── */
QToolTip {
    background: #1e293b;
    color: #e2e8f0;
    border: 1px solid rgba(99,110,130,0.3);
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
}

/* ── MessageBox & Dialog ────────────────────────────────────────── */
QMessageBox, QInputDialog {
    background: #0d1525;
}

/* ── Splitter ───────────────────────────────────────────────────── */
QSplitter::handle {
    background: rgba(99,110,130,0.12);
    width: 2px;
}
QSplitter::handle:hover {
    background: rgba(129,140,248,0.4);
}
"""




def escape(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def make_format(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color))
    if bold:
        fmt.setFontWeight(QFont.Bold)
    if italic:
        fmt.setFontItalic(True)
    return fmt


class CodeHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.extension = ""
        self.styles = {
            "keyword": make_format("#7c9cff", bold=True),
            "string": make_format("#9fe870"),
            "comment": make_format("#6b7a90", italic=True),
            "number": make_format("#f6c177"),
            "function": make_format("#56d4dd"),
            "tag": make_format("#ff8ba7", bold=True),
            "attr": make_format("#c4b5fd"),
        }
        self.python_keywords = {
            "False", "None", "True", "and", "as", "assert", "async", "await",
            "break", "class", "continue", "def", "del", "elif", "else", "except",
            "finally", "for", "from", "global", "if", "import", "in", "is",
            "lambda", "nonlocal", "not", "or", "pass", "raise", "return",
            "try", "while", "with", "yield"
        }
        self.web_keywords = {
            "display", "position", "background", "color", "padding", "margin",
            "border", "flex", "grid", "font-size", "const", "let", "function", "return"
        }

    def set_extension(self, filename: str):
        self.extension = Path(filename or "").suffix.lower()
        self.rehighlight()

    def highlightBlock(self, text: str):
        if self.extension in {".py"}:
            self.highlight_python(text)
            return
        if self.extension in {".html", ".htm", ".xml"}:
            self.highlight_html(text)
            return
        if self.extension in {".css", ".scss"}:
            self.highlight_css(text)
            return
        if self.extension in {".js", ".ts", ".tsx", ".jsx", ".json"}:
            self.highlight_javascript(text)
            return

    def apply_regex(self, pattern: str, text: str, style: QTextCharFormat):
        for match in re.finditer(pattern, text):
            start, end = match.span()
            self.setFormat(start, end - start, style)

    def highlight_python(self, text: str):
        self.apply_regex(r"#.*$", text, self.styles["comment"])
        self.apply_regex(r'(\".*?\"|\'.*?\')', text, self.styles["string"])
        self.apply_regex(r"\b\d+(\.\d+)?\b", text, self.styles["number"])
        self.apply_regex(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?=\()", text, self.styles["function"])
        for kw in self.python_keywords:
            self.apply_regex(rf"\b{re.escape(kw)}\b", text, self.styles["keyword"])

    def highlight_html(self, text: str):
        self.apply_regex(r"<!--.*?-->", text, self.styles["comment"])
        self.apply_regex(r"</?[A-Za-z0-9:_-]+", text, self.styles["tag"])
        self.apply_regex(r"\b[A-Za-z-:]+(?==)", text, self.styles["attr"])
        self.apply_regex(r'(\".*?\"|\'.*?\')', text, self.styles["string"])

    def highlight_css(self, text: str):
        self.apply_regex(r"/\*.*?\*/", text, self.styles["comment"])
        self.apply_regex(r'(\".*?\"|\'.*?\')', text, self.styles["string"])
        self.apply_regex(r"\b\d+(\.\d+)?(px|rem|em|%)?\b", text, self.styles["number"])
        for kw in self.web_keywords:
            self.apply_regex(rf"\b{re.escape(kw)}\b", text, self.styles["keyword"])

    def highlight_javascript(self, text: str):
        self.apply_regex(r"//.*$", text, self.styles["comment"])
        self.apply_regex(r'(\".*?\"|\'.*?\'|\`.*?\`)', text, self.styles["string"])
        self.apply_regex(r"\b\d+(\.\d+)?\b", text, self.styles["number"])
        self.apply_regex(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?=\()", text, self.styles["function"])
        for kw in self.python_keywords.union({"const", "let", "var", "function", "export", "default"}):
            self.apply_regex(rf"\b{re.escape(kw)}\b", text, self.styles["keyword"])


class AgentWorker(QThread):
    log = Signal(str)
    final = Signal(str)
    pending = Signal(str)
    memory = Signal(str)
    failed = Signal(str)

    def __init__(self, agent: LocalAgent, settings: dict, prompt: str):
        super().__init__()
        self.agent = agent
        self.settings = settings
        self.prompt = prompt
        self.pending_command = None
        self.attachments = []
        self.experiments = []
        self.last_output = ""

    def run(self):
        try:
            action = self.agent.start(self.prompt)
            self.loop_from_action(action)
        except Exception as exc:
            self.failed.emit(str(exc))

    def loop_from_action(self, action):
        max_steps = int(self.settings.get("max_agent_steps", 28))
        autonomous = bool(self.settings.get("autonomous_mode", True))
        self.log.emit(
            "<div style='border-left:3px solid #00a884; padding-left:10px'>"
            "<b>Autonomous Solver started</b><br>"
            "<span style='color:#8696a0'>observe → hypothesize → execute → verify → compare → retry</span></div>"
        )
        initial_state = summarize_project_state(self.agent.project_root)
        self.log.emit("<pre>" + escape(initial_state[:10000]) + "</pre>")
        before_diff = git_diff(self.agent.project_root)
        for step in range(max_steps):
            mem = action.get("memory")
            if mem:
                self.memory.emit(mem)
            thought = action.get("thought", "")
            kind = action.get("action", "final")
            self.log.emit(
                f"<div style='border-left:3px solid #00a884; padding-left:10px'>"
                f"<b>Step {step+1}</b> — {escape(thought)}<br>"
                f"<span style='color:#8696a0'>Action: {kind}</span></div>"
            )

            local_obs = self.agent.local_tool(action)
            if local_obs is not None:
                if len(local_obs) > 5000 or "PROJECT_ROOT:" in local_obs or "project_index:" in local_obs:
                    self.log.emit(
                        "<div style='background:#0f172a; border:1px solid #334155; border-radius:14px; padding:10px'>"
                        "<b style='color:#a5b4fc'>تمت قراءة/تحليل بيانات كبيرة</b><br>"
                        "النتيجة مختصرة داخل الشات. افتح Files / Editor أو Search للمراجعة التفصيلية."
                        "<details><summary>Preview</summary><pre>" + escape(local_obs[:1200]) + "</pre></details></div>"
                    )
                else:
                    self.log.emit("<pre>" + escape(local_obs[:5000]) + "</pre>")
                if action.get("action") == "write_file":
                    after_diff = git_diff(self.agent.project_root)
                    comp = compare_outputs(before_diff, after_diff)
                    self.log.emit("<b>Diff comparison after write</b><pre>" + escape(comp[:5000]) + "</pre>")
                    if self.settings.get("auto_run_tests_after_fix", True):
                        verify = run_verification(self.agent.project_root)
                        self.log.emit("<b>Verification after write</b><pre>" + escape(verify[:5000]) + "</pre>")
                        local_obs += "\n\nDIFF_AFTER_WRITE:\n" + after_diff[:30000] + "\n\nVERIFICATION_AFTER_WRITE:\n" + verify
                action = self.agent.observe(local_obs)
                continue

            if kind == "shell":
                command = action.get("command", "").strip()
                risk = command_risk(command, self.settings.get("blocked_command_fragments", []), self.settings.get("safe_readonly_commands", []))
                if risk == "blocked":
                    action = self.agent.observe(f"Blocked command: {command}")
                    continue

                # Full autonomous mode: run everything except blocked commands.
                if autonomous or self.settings.get("auto_run_readonly", True):
                    code, output = run_command(
                        self.agent.project_root,
                        command,
                        int(self.settings.get("max_command_seconds", 90)),
                        self.settings.get("blocked_command_fragments", [])
                    )
                    obs = f"$ {command}\nexit_code={code}\n{output}"
                    self.last_output = obs
                    self.experiments.append({"command": command, "exit_code": code, "output": output[:4000]})
                    self.log.emit("<pre>" + escape(obs[:5000]) + "</pre>")
                    if code != 0 and self.settings.get("auto_open_traceback_files", True):
                        obs += "\n\nSOLVER_HINT: Command failed. Extract traceback locations, open relevant files, patch, then verify."
                    action = self.agent.observe(obs)
                    continue

                self.pending_command = command
                self.pending.emit(command)
                return

            if kind == "final":
                summary = action.get("final", "تم.")
                # If the model failed to follow JSON, do not stop with useless prose.
                if "الموديل لم يرجع JSON صالح" in thought or "الملفات المهمة" in summary:
                    dev_cmd = detect_dev_command(self.agent.project_root)
                    verify = run_verification(self.agent.project_root)
                    self.log.emit("<b>Fallback supervisor</b><br>الموديل خرج عن صيغة JSON، هكمل بخطة حتمية بدل الوقوف.")
                    self.log.emit("<pre>" + escape(f"DEV_COMMAND={dev_cmd}\n{verify}"[:5000]) + "</pre>")
                    if dev_cmd and any(w in self.prompt.lower() for w in ["شغل", "run", "start", "ابدأ"]):
                        self.final.emit("اكتشفت أمر التشغيل: " + dev_cmd + "\nاستخدم زر شغل أو تبويب Dev Server للتشغيل المباشر، أو اكتب شغل مرة أخرى.")
                        return
                    self.final.emit("تم تشغيل fallback supervisor والتحقق من المشروع. راجع نتائج التحقق أعلاه.")
                    return
                if self.settings.get("auto_summarize_experiments", True) and self.experiments:
                    lines = ["\n\nتقرير التجارب:"]
                    for i, exp in enumerate(self.experiments[-10:], 1):
                        lines.append(f"{i}. `{exp['command']}` → exit_code={exp['exit_code']}")
                    summary += "\n" + "\n".join(lines)
                self.final.emit(summary)
                return

            action = self.agent.observe(f"Unknown action: {kind}")

        self.final.emit("وصلت للحد الأقصى من خطوات الـ Autonomous. اكتب: كمّل.")


class PlainChatWorker(QThread):
    chunk = Signal(str)
    final = Signal(str)
    failed = Signal(str)

    def __init__(self, client, messages, model_override=None, enable_stream=False):
        super().__init__()
        self.client = client
        self.messages = messages
        self.model_override = model_override
        self.enable_stream = enable_stream
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def run(self):
        try:
            if self.enable_stream:
                parts = []
                for piece in self.client.chat_stream(self.messages, model_override=self.model_override):
                    if self.cancelled:
                        return
                    if not piece:
                        continue
                    parts.append(piece)
                    self.chunk.emit(piece)
                if self.cancelled:
                    return
                self.final.emit("".join(parts))
                return
            result = self.client.chat(self.messages, model_override=self.model_override)
            if self.cancelled:
                return
            self.final.emit(result)
        except Exception as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))


def resolve_web_speech_language(value: str) -> str:
    text = (value or "").strip().lower()
    mapping = {
        "ar": "ar-EG",
        "ar-eg": "ar-EG",
        "ar_sa": "ar-SA",
        "ar-sa": "ar-SA",
        "en": "en-US",
        "en-us": "en-US",
        "en-gb": "en-GB",
    }
    return mapping.get(text, value or "ar-EG")


def format_web_speech_error(error_text: str) -> str:
    reason = (error_text or "").strip()
    mapping = {
        "aborted": "Voice capture cancelled.",
        "audio-capture": "Microphone audio capture failed.",
        "network": "Speech recognition network error.",
        "not-allowed": "Microphone permission was denied.",
        "service-not-allowed": "Speech recognition service is not allowed.",
        "no-speech": "No speech detected from microphone.",
        "language-not-supported": "Selected speech language is not supported.",
        "Web Speech API is not supported in this runtime.": "Web Speech API is not supported in this runtime.",
        "Web Speech API is not supported in this browser.": "Web Speech API is not supported in this browser.",
        "Voice browser tab was closed.": "Voice browser tab was closed.",
    }
    return mapping.get(reason, f"Web Speech API error: {reason}")


def has_media_foundation() -> bool:
    windows_dir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    return (windows_dir / "System32" / "mf.dll").exists()


def media_foundation_voice_hint() -> str:
    if has_media_foundation():
        return ""
    return (
        " Media Foundation غير موجود في ويندوز (`mf.dll` مفقود). "
        "غالبًا هذه نسخة Windows N/KN وتحتاج تثبيت `Media Feature Pack` ثم إعادة تشغيل الجهاز."
    )


def voice_runtime_block_reason() -> str:
    return ""


def open_web_speech_browser(url: str) -> bool:
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return QProcess.startDetached(str(candidate), [url])
    return QDesktopServices.openUrl(QUrl(url))


class WebSpeechBridge(QObject):
    status = Signal(str)
    transcript = Signal(str)
    failed = Signal(str)
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.active = False
        self.completed = False

    def begin(self):
        self.active = True
        self.completed = False

    def cancel(self):
        if not self.active or self.completed:
            return
        self.active = False
        self.completed = True
        self.finished.emit()

    def complete(self):
        if self.completed:
            return
        self.active = False
        self.completed = True
        self.finished.emit()

    @Slot(str)
    def onStatus(self, text: str):
        if self.active and not self.completed:
            self.status.emit(text)

    @Slot(str)
    def onTranscript(self, text: str):
        if not self.active or self.completed:
            return
        final_text = (text or "").strip()
        if not final_text:
            self.failed.emit("No speech detected from microphone.")
            self.complete()
            return
        self.transcript.emit(final_text)
        self.complete()

    @Slot(str)
    def onError(self, error_text: str):
        if not self.active or self.completed:
            return
        message = format_web_speech_error(error_text)
        if "cancelled" not in message.lower():
            self.failed.emit(message)
        self.complete()

    @Slot(bool)
    def onEnded(self, has_result: bool):
        if not self.active or self.completed:
            return
        if not has_result:
            self.failed.emit("No speech detected from microphone.")
        self.complete()


class WebSpeechCaptureWorker(QObject):
    status = Signal(str)
    transcript = Signal(str)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, settings: dict, view, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.view = view
        self.page = view.page() if view is not None else None
        self.bridge = WebSpeechBridge()
        self.channel = None
        self.loaded = False
        self.running = False

        if self.page is not None and QWebChannel is not None:
            self.channel = QWebChannel(self.page)
            self.channel.registerObject("bridge", self.bridge)
            self.page.setWebChannel(self.channel)
            self.page.loadFinished.connect(self.on_page_loaded)
            if hasattr(self.page, "featurePermissionRequested"):
                self.page.featurePermissionRequested.connect(self.on_feature_permission_requested)

        self.bridge.status.connect(self.status)
        self.bridge.transcript.connect(self.transcript)
        self.bridge.failed.connect(self.failed)
        self.bridge.finished.connect(self.on_bridge_finished)

    def isRunning(self):
        return self.running

    def start(self):
        if not WEB_SPEECH_SUPPORTED or self.page is None:
            self.failed.emit("Qt WebEngine is not available. Install PySide6 WebEngine support to use Web Speech API.")
            self.finished.emit()
            return
        if self.running:
            return
        self.running = True
        self.bridge.begin()
        if self.loaded:
            self.run_capture()
            return
        self.status.emit("Preparing Web Speech API...")
        self.view.setHtml(WEB_SPEECH_HTML, QUrl("https://webspeech.local/"))

    def cancel(self):
        if not self.running:
            return
        self.page.runJavaScript("window.stopSpeechRecognition && window.stopSpeechRecognition();")
        self.bridge.cancel()

    def run_capture(self):
        options = json.dumps({"lang": resolve_web_speech_language(self.settings.get("voice_language", "ar"))}, ensure_ascii=True)
        self.page.runJavaScript(f"window.startSpeechRecognition({options});")

    def on_page_loaded(self, ok: bool):
        self.loaded = ok
        if not self.running:
            return
        if not ok:
            self.running = False
            self.failed.emit("Failed to initialize Web Speech API page.")
            self.finished.emit()
            return
        self.run_capture()

    def on_bridge_finished(self):
        was_running = self.running
        self.running = False
        if was_running:
            self.finished.emit()

    def on_feature_permission_requested(self, origin, feature):
        policy = getattr(QWebEnginePage, "PermissionGrantedByUser", None)
        if policy is None and hasattr(QWebEnginePage, "PermissionPolicy"):
            policy = QWebEnginePage.PermissionPolicy.PermissionGrantedByUser
        if policy is not None:
            self.page.setFeaturePermission(origin, feature, policy)


class LocalWebSpeechServer:
    def __init__(self):
        self.lock = threading.Lock()
        self.httpd = None
        self.thread = None
        self.port = None
        self.token = f"voice-{int(time.time() * 1000)}"
        self.session = ""
        self.lang = "ar-EG"
        self.active = False
        self.listener = None
        self.browser_last_seen = 0.0
        self.browser_url = ""

    def ensure_running(self):
        if self.httpd is not None:
            return
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _send_bytes(self, status_code: int, payload: bytes, content_type: str):
                self.send_response(status_code)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def _send_json(self, data: dict, status_code: int = 200):
                payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self._send_bytes(status_code, payload, "application/json; charset=utf-8")

            def log_message(self, format, *args):
                return

            def do_GET(self):
                parsed = urlparse(self.path)
                if parsed.path == "/":
                    payload = WEB_SPEECH_BROWSER_HTML.encode("utf-8")
                    self._send_bytes(200, payload, "text/html; charset=utf-8")
                    return
                if parsed.path == "/command":
                    params = parse_qs(parsed.query)
                    if params.get("token", [""])[0] != outer.token:
                        self._send_json({"error": "unauthorized"}, 403)
                        return
                    self._send_json(outer.get_command())
                    return
                self._send_json({"error": "not-found"}, 404)

            def do_POST(self):
                parsed = urlparse(self.path)
                if parsed.path != "/event":
                    self._send_json({"error": "not-found"}, 404)
                    return
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    data = json.loads(raw.decode("utf-8"))
                except Exception:
                    self._send_json({"error": "bad-json"}, 400)
                    return
                if data.get("token") != outer.token:
                    self._send_json({"error": "unauthorized"}, 403)
                    return
                outer.handle_event(data)
                self._send_json({"ok": True})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.browser_url = f"http://127.0.0.1:{self.port}/?token={self.token}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def get_command(self) -> dict:
        with self.lock:
            return {
                "session": self.session,
                "lang": self.lang,
                "active": self.active,
            }

    def begin_capture(self, lang: str, listener) -> str:
        self.ensure_running()
        with self.lock:
            self.session = str(int(time.time() * 1000))
            self.lang = lang
            self.active = True
            self.listener = listener
            return self.session

    def cancel_capture(self, session: str):
        with self.lock:
            if session and session != self.session:
                return
            self.active = False

    def ensure_browser_open(self):
        self.ensure_running()
        if time.time() - self.browser_last_seen > 4:
            open_web_speech_browser(self.browser_url)

    def handle_event(self, data: dict):
        event_type = data.get("type", "")
        session = str(data.get("session", "") or "")
        with self.lock:
            listener = self.listener
            current_session = self.session
            if event_type in {"ready", "ping", "status", "transcript", "error", "ended", "closed"}:
                self.browser_last_seen = time.time()
            if event_type == "closed":
                self.active = False
            if session and current_session and session != current_session and event_type not in {"ready", "ping"}:
                return
            if event_type in {"transcript", "error", "ended"}:
                self.active = False

        if listener is None:
            return
        listener.handle_browser_event(event_type, data)


LOCAL_WEB_SPEECH_SERVER = None


def get_local_web_speech_server() -> LocalWebSpeechServer:
    global LOCAL_WEB_SPEECH_SERVER
    if LOCAL_WEB_SPEECH_SERVER is None:
        LOCAL_WEB_SPEECH_SERVER = LocalWebSpeechServer()
    return LOCAL_WEB_SPEECH_SERVER


class BrowserWebSpeechCaptureWorker(QObject):
    status = Signal(str)
    transcript = Signal(str)
    failed = Signal(str)
    finished = Signal()

    def __init__(self, settings: dict, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.server = get_local_web_speech_server()
        self.running = False
        self.session = ""
        self.completed = False

    def isRunning(self):
        return self.running

    def start(self):
        if self.running:
            return
        self.completed = False
        self.running = True
        self.session = self.server.begin_capture(resolve_web_speech_language(self.settings.get("voice_language", "ar")), self)
        self.status.emit("Opening browser voice bridge...")
        self.server.ensure_browser_open()
        self.status.emit("Allow microphone access in the browser tab...")

    def cancel(self):
        if not self.running:
            return
        self.server.cancel_capture(self.session)
        self.running = False
        self.completed = True
        self.finished.emit()

    def complete(self):
        if self.completed:
            return
        self.completed = True
        self.running = False
        self.finished.emit()

    def handle_browser_event(self, event_type: str, data: dict):
        if self.completed:
            return
        if event_type == "status":
            self.status.emit(data.get("text", "Listening..."))
            return
        if event_type == "transcript":
            text = (data.get("text") or "").strip()
            if not text:
                self.failed.emit("No speech detected from microphone.")
            else:
                self.transcript.emit(text)
            self.complete()
            return
        if event_type == "error":
            self.failed.emit(format_web_speech_error(data.get("error", "")))
            self.complete()
            return
        if event_type == "ended":
            self.failed.emit("No speech detected from microphone.")
            self.complete()
            return
        if event_type == "closed":
            self.failed.emit("Voice browser tab was closed.")
            self.complete()


class VoiceCaptureWorker(QThread):
    status = Signal(str)
    transcript = Signal(str)
    failed = Signal(str)

    def __init__(self, settings: dict):
        super().__init__()
        self.settings = settings
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def run(self):
        try:
            self.status.emit("Listening...")
            audio_dir = ensure_audio_dir()
            audio_path = audio_dir / f"voice_{int(time.time() * 1000)}.wav"
            session = VoiceCaptureSession(self.settings, stop_flag=lambda: self.cancelled)
            recorded = session.capture_to_wav(str(audio_path))
            if self.cancelled:
                return
            self.status.emit("Transcribing...")
            self.status.emit("Loading speech model...")
            transcriber = SpeechTranscriber(self.settings)
            self.status.emit("Writing your exact words...")
            text = transcriber.transcribe_file(recorded)
            if self.cancelled:
                return
            self.transcript.emit(text)
        except VoiceRuntimeError as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))
        except Exception as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))


class VoiceModelWarmupWorker(QThread):
    ready = Signal()
    failed = Signal(str)

    def __init__(self, settings: dict):
        super().__init__()
        self.settings = settings

    def run(self):
        try:
            SpeechTranscriber(self.settings).warmup()
            self.ready.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


class VoiceSpeakWorker(QThread):
    finished_ok = Signal()
    failed = Signal(str)

    def __init__(self, settings: dict, text: str):
        super().__init__()
        self.settings = settings
        self.text = text
        self.cancelled = False
        self.synthesizer = None

    def cancel(self):
        self.cancelled = True
        if self.synthesizer is not None:
            self.synthesizer.stop()

    def run(self):
        try:
            self.synthesizer = SpeechSynthesizer(self.settings)
            self.synthesizer.speak(self.text)
            if self.cancelled:
                return
            self.finished_ok.emit()
        except VoiceRuntimeError as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))
        except Exception as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))


class PersistentTerminal(QWidget):
    def __init__(self, get_project_path):
        super().__init__()
        self.get_project_path = get_project_path
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.on_stdout)
        self.process.readyReadStandardError.connect(self.on_stderr)

        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        start_btn = QPushButton("  Start Shell")
        stop_btn = QPushButton("Stop")
        stop_btn.setObjectName("Ghost")
        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("Ghost")
        self.watch_errors = QCheckBox("  Live Error Watcher")
        self.watch_errors.setChecked(True)
        start_btn.clicked.connect(self.start_shell)
        stop_btn.clicked.connect(self.stop_shell)
        clear_btn.clicked.connect(lambda: self.output.clear())
        term_label = QLabel("Terminal")
        term_label.setStyleSheet("font-size: 14px; font-weight: 800; color: #a5b4fc;")
        row.addWidget(term_label)
        row.addStretch(1)
        row.addWidget(start_btn)
        row.addWidget(stop_btn)
        row.addWidget(self.watch_errors)
        row.addWidget(clear_btn)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(QFont("JetBrains Mono, Cascadia Code, Fira Code, Consolas", 11))
        self.input = QLineEdit()
        self.input.setPlaceholderText("Type a command...")
        self.input.returnPressed.connect(self.send_command)

        layout.addLayout(row)
        layout.addWidget(self.output, 1)
        layout.addWidget(self.input)

    def start_shell(self):
        root = self.get_project_path() or str(Path.cwd())
        if not root:
            QMessageBox.warning(self, "No project", "اختار مشروع الأول.")
            return
        if self.process.state() != QProcess.NotRunning:
            return
        if sys.platform.startswith("win"):
            self.process.setProgram("powershell.exe")
            self.process.setArguments(["-NoProfile", "-ExecutionPolicy", "Bypass"])
        else:
            self.process.setProgram("/bin/bash")
            self.process.setArguments([])
        self.process.setWorkingDirectory(root)
        self.process.start()
        self.output.appendPlainText(f"[shell started in {root}]")

    def execute_command(self, text: str):
        text = (text or "").strip()
        if not text:
            return
        if self.process.state() == QProcess.NotRunning:
            self.start_shell()
        self.output.appendPlainText("$ " + text)
        self.process.write((text + "\n").encode())

    def stop_shell(self):
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            self.output.appendPlainText("[shell stopped]")

    def send_command(self):
        text = self.input.text()
        if not text:
            return
        self.input.clear()
        self.execute_command(text)

    def on_stdout(self):
        self.output.appendPlainText(bytes(self.process.readAllStandardOutput()).decode(errors="replace").rstrip())

    def on_stderr(self):
        data = bytes(self.process.readAllStandardError()).decode(errors="replace").rstrip()
        self.output.appendPlainText(data)
        if self.watch_errors.isChecked() and (
            "error" in data.lower()
            or "traceback" in data.lower()
            or "modulenotfounderror" in data.lower()
        ):
            self.output.appendPlainText("[watcher] Error detected. Ask Agent: Fix Automatically.")


class DevServerWidget(QWidget):
    state_changed = Signal(bool)
    output_received = Signal(str)
    url_detected = Signal(str)

    def __init__(self, get_project_path):
        super().__init__()
        self.get_project_path = get_project_path
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.on_out)
        self.process.readyReadStandardError.connect(self.on_err)
        self.process.started.connect(lambda: self.state_changed.emit(True))
        self.process.finished.connect(lambda *_: self.state_changed.emit(False))
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.command = QLineEdit()
        self.command.setPlaceholderText("npm run dev / flask run / python app.py")
        detect_btn = QPushButton("Detect")
        start_btn = QPushButton("Start")
        stop_btn = QPushButton("Stop")
        stop_btn.setObjectName("Danger")
        self.watch_errors = QCheckBox("Live Error Watcher")
        self.watch_errors.setChecked(True)
        detect_btn.clicked.connect(self.detect)
        start_btn.clicked.connect(self.start)
        stop_btn.clicked.connect(self.stop)
        row.addWidget(self.command, 1)
        row.addWidget(detect_btn)
        row.addWidget(start_btn)
        row.addWidget(stop_btn)
        row.addWidget(self.watch_errors)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.logs.setFont(QFont("Consolas", 10))
        layout.addLayout(row)
        layout.addWidget(self.logs, 1)

    def detect(self):
        r = self.get_project_path()
        if r:
            self.command.setText(detect_dev_command(r))

    def start_command(self, cmd: str):
        r = self.get_project_path()
        if not r or not cmd:
            return
        if self.process.state() != QProcess.NotRunning:
            self.logs.appendPlainText("[dev server already running]")
            return
        self.command.setText(cmd)
        if sys.platform.startswith("win"):
            self.process.setProgram("powershell.exe")
            self.process.setArguments(["-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd])
        else:
            self.process.setProgram("/bin/bash")
            self.process.setArguments(["-lc", cmd])
        self.process.setWorkingDirectory(r)
        self.logs.appendPlainText("$ " + cmd)
        self.output_received.emit("$ " + cmd)
        self.process.start()

    def start(self):
        self.start_command(self.command.text().strip())

    def stop(self):
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            self.logs.appendPlainText("[dev server stopped]")
            self.output_received.emit("[dev server stopped]")
            self.state_changed.emit(False)

    def is_running(self) -> bool:
        return self.process.state() != QProcess.NotRunning

    def on_out(self):
        data = bytes(self.process.readAllStandardOutput()).decode(errors="replace").rstrip()
        if not data:
            return
        self.logs.appendPlainText(data)
        self.output_received.emit(data)
        self.detect_url(data)

    def on_err(self):
        data = bytes(self.process.readAllStandardError()).decode(errors="replace").rstrip()
        if not data:
            return
        self.logs.appendPlainText(data)
        self.output_received.emit(data)
        self.detect_url(data)
        if self.watch_errors.isChecked() and ("error" in data.lower() or "traceback" in data.lower() or "modulenotfounderror" in data.lower()):
            self.logs.appendPlainText("[watcher] Error detected. Ask Agent: Fix Automatically.")
            self.output_received.emit("[watcher] Error detected. Ask Agent: Fix Automatically.")

    def detect_url(self, text: str):
        match = re.search(r"(https?://(?:127\.0\.0\.1|localhost|0\.0\.0\.0)(?::\d+)?(?:/\S*)?)", text)
        if match:
            url = match.group(1).replace("0.0.0.0", "127.0.0.1")
            self.url_detected.emit(url)


class GitWidget(QWidget):
    def __init__(self, get_project_path):
        super().__init__()
        self.get_project_path = get_project_path
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        for label, handler in [
            ("Status", self.show_status), ("Diff", self.show_diff), ("Log", self.show_log),
            ("Branch", self.show_branch), ("Revert File", self.revert_file), ("Commit", self.commit)
        ]:
            btn = QPushButton(label)
            if label not in {"Status", "Diff"}:
                btn.setObjectName("Ghost")
            btn.clicked.connect(handler)
            row.addWidget(btn)
        row.addStretch(1)
        self.viewer = QPlainTextEdit()
        self.viewer.setReadOnly(True)
        self.viewer.setFont(QFont("Consolas", 10))
        layout.addLayout(row)
        layout.addWidget(self.viewer, 1)

    def root(self):
        path = self.get_project_path()
        if not path:
            QMessageBox.warning(self, "No project", "اختار مشروع الأول.")
            return None
        return path

    def set_text(self, text):
        self.viewer.setPlainText(text)

    def show_status(self):
        r = self.root()
        if r: self.set_text(git_status(r))

    def show_diff(self):
        r = self.root()
        if r: self.set_text(git_diff(r) or "No diff.")

    def show_log(self):
        r = self.root()
        if r: self.set_text(git_log(r))

    def show_branch(self):
        r = self.root()
        if r: self.set_text(git_branch(r))

    def revert_file(self):
        r = self.root()
        if not r: return
        path, ok = QInputDialog.getText(self, "Revert file", "Relative file path:")
        if ok and path.strip():
            confirm = QMessageBox.question(self, "Confirm revert", f"Revert:\n{path}", QMessageBox.Yes | QMessageBox.No)
            if confirm == QMessageBox.Yes:
                self.set_text(git_revert_file(r, path.strip()))

    def commit(self):
        r = self.root()
        if not r: return
        msg, ok = QInputDialog.getText(self, "Commit", "Commit message:")
        if ok and msg.strip():
            self.set_text(git_commit(r, msg.strip()))


class CodeExplorer(QWidget):
    def __init__(self, get_project_path, run_project_callback=None, stop_project_callback=None, is_project_running=None):
        super().__init__()
        self.get_project_path = get_project_path
        self.run_project_callback = run_project_callback
        self.stop_project_callback = stop_project_callback
        self.is_project_running = is_project_running
        self.current_file = None
        self.last_url = ""

        layout = QHBoxLayout(self)
        splitter = QSplitter(Qt.Horizontal)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        row = QHBoxLayout()
        refresh = QPushButton("Refresh")
        save = QPushButton("Save")
        self.run_btn = QPushButton("Run Project")
        self.run_btn.setObjectName("Ghost")
        refresh.clicked.connect(self.load_tree)
        save.clicked.connect(self.save_file)
        self.run_btn.clicked.connect(self.run_project)
        row.addWidget(QLabel("Files"))
        row.addStretch(1)
        row.addWidget(self.run_btn)
        row.addWidget(refresh)
        row.addWidget(save)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemDoubleClicked.connect(self.open_item)
        left_layout.addLayout(row)
        left_layout.addWidget(self.tree, 1)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_splitter = QSplitter(Qt.Vertical)

        editor_wrap = QWidget()
        editor_layout = QVBoxLayout(editor_wrap)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        self.file_label = QLabel("No file opened")
        self.editor = QPlainTextEdit()
        self.editor.setFont(QFont("Consolas", 11))
        self.highlighter = CodeHighlighter(self.editor.document())
        editor_layout.addWidget(self.file_label)
        editor_layout.addWidget(self.editor, 1)

        terminal_wrap = QWidget()
        terminal_layout = QVBoxLayout(terminal_wrap)
        terminal_layout.setContentsMargins(0, 0, 0, 0)
        terminal_row = QHBoxLayout()
        self.terminal_title = QLabel("Run Console")
        self.open_link_btn = QPushButton("Open Link")
        self.open_link_btn.setObjectName("Ghost")
        self.copy_link_btn = QPushButton("Copy Link")
        self.copy_link_btn.setObjectName("Ghost")
        self.clear_console_btn = QPushButton("Clear")
        self.clear_console_btn.setObjectName("Ghost")
        self.open_link_btn.clicked.connect(self.open_last_url)
        self.copy_link_btn.clicked.connect(self.copy_last_url)
        self.clear_console_btn.clicked.connect(lambda: self.run_console.clear())
        self.open_link_btn.setEnabled(False)
        self.copy_link_btn.setEnabled(False)
        terminal_row.addWidget(self.terminal_title)
        terminal_row.addStretch(1)
        terminal_row.addWidget(self.open_link_btn)
        terminal_row.addWidget(self.copy_link_btn)
        terminal_row.addWidget(self.clear_console_btn)
        self.run_console = QPlainTextEdit()
        self.run_console.setReadOnly(True)
        self.run_console.setFont(QFont("Consolas", 10))
        terminal_layout.addLayout(terminal_row)
        terminal_layout.addWidget(self.run_console, 1)

        right_splitter.addWidget(editor_wrap)
        right_splitter.addWidget(terminal_wrap)
        right_splitter.setSizes([760, 240])
        right_layout.addWidget(right_splitter, 1)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setSizes([350, 900])
        layout.addWidget(splitter)

    def load_tree(self):
        root = self.get_project_path()
        self.tree.clear()
        if not root:
            return
        files = list_project_files(root, max_files=1600)
        nodes = {}
        for rel in files:
            parts = rel.split("/")
            parent = self.tree
            path_acc = []
            for i, part in enumerate(parts):
                path_acc.append(part)
                key = "/".join(path_acc)
                if key not in nodes:
                    item = QTreeWidgetItem([part])
                    item.setData(0, Qt.UserRole, key)
                    nodes[key] = item
                    if i == 0:
                        self.tree.addTopLevelItem(item)
                    else:
                        nodes["/".join(path_acc[:-1])].addChild(item)

    def open_item(self, item, col):
        root = self.get_project_path()
        rel = item.data(0, Qt.UserRole)
        if not root or not rel:
            return
        content = read_text_file(root, rel, 500000)
        if content.startswith("ERROR:"):
            return
        self.current_file = rel
        self.file_label.setText(rel)
        self.editor.setPlainText(content)
        self.highlighter.set_extension(rel)

    def save_file(self):
        root = self.get_project_path()
        if not root or not self.current_file:
            return
        diff = diff_for_write(root, self.current_file, self.editor.toPlainText())
        ok = QMessageBox.question(self, "Diff before save", "Save changes? Diff will be printed in chat/console if available.", QMessageBox.Yes | QMessageBox.No)
        if ok == QMessageBox.Yes:
            result = write_text_file(root, self.current_file, self.editor.toPlainText())
            QMessageBox.information(self, "Saved", result)

    def run_project(self):
        root = self.get_project_path()
        if not root:
            QMessageBox.warning(self, "No project", "اختار مشروع الأول.")
            return
        if callable(self.is_project_running) and self.is_project_running():
            if callable(self.stop_project_callback):
                self.stop_project_callback()
            return
        cmd = detect_dev_command(root)
        if not cmd:
            QMessageBox.information(self, "No run command", "لم أجد أمر تشغيل تلقائي لهذا المشروع.")
            return
        if callable(self.run_project_callback):
            self.run_project_callback(cmd)

    def update_run_button(self, running: bool):
        self.run_btn.setText("Stop Project" if running else "Run Project")
        self.run_btn.setObjectName("Danger" if running else "Ghost")
        self.run_btn.style().unpolish(self.run_btn)
        self.run_btn.style().polish(self.run_btn)

    def append_run_output(self, text: str):
        if text:
            self.run_console.appendPlainText(text.rstrip())

    def set_last_url(self, url: str):
        self.last_url = (url or "").strip()
        has_url = bool(self.last_url)
        self.open_link_btn.setEnabled(has_url)
        self.copy_link_btn.setEnabled(has_url)
        title = f"Run Console  |  {self.last_url}" if has_url else "Run Console"
        self.terminal_title.setText(title)

    def open_last_url(self):
        if self.last_url:
            QDesktopServices.openUrl(QUrl(self.last_url))

    def copy_last_url(self):
        if self.last_url:
            QApplication.clipboard().setText(self.last_url)


class MemoryWidget(QWidget):
    def __init__(self, get_project_id):
        super().__init__()
        self.get_project_id = get_project_id
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        load_btn = QPushButton("Load")
        save_btn = QPushButton("Save")
        load_btn.clicked.connect(self.load)
        save_btn.clicked.connect(self.save)
        row.addWidget(load_btn)
        row.addWidget(save_btn)
        row.addStretch(1)
        self.editor = QPlainTextEdit()
        layout.addLayout(row)
        layout.addWidget(self.editor, 1)

    def load(self):
        pid = self.get_project_id()
        if pid:
            self.editor.setPlainText(load_memory(pid))

    def save(self):
        pid = self.get_project_id()
        if pid:
            save_memory(pid, self.editor.toPlainText())



class SearchWidget(QWidget):
    def __init__(self, get_project_path, open_file_callback):
        super().__init__()
        self.get_project_path = get_project_path
        self.open_file_callback = open_file_callback
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search inside project files...")
        btn = QPushButton("Search")
        btn.clicked.connect(self.run_search)
        row.addWidget(self.query, 1)
        row.addWidget(btn)
        self.results = QListWidget()
        self.results.itemDoubleClicked.connect(self.open_result)
        layout.addLayout(row)
        layout.addWidget(self.results, 1)

    def run_search(self):
        root = self.get_project_path()
        if not root:
            return
        self.results.clear()
        out = search_text(root, self.query.text().strip(), max_results=200)
        for line in out.splitlines():
            self.results.addItem(line)

    def open_result(self, item):
        text = item.text()
        path = text.split(":", 1)[0]
        self.open_file_callback(path)


class PortsWidget(QWidget):
    def __init__(self, get_project_path):
        super().__init__()
        self.get_project_path = get_project_path
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        refresh = QPushButton("Refresh Ports")
        kill = QPushButton("Kill Port")
        kill.setObjectName("Danger")
        self.port_input = QLineEdit()
        self.port_input.setPlaceholderText("Port number e.g. 5000")
        refresh.clicked.connect(self.refresh)
        kill.clicked.connect(self.kill)
        row.addWidget(refresh)
        row.addWidget(self.port_input)
        row.addWidget(kill)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(QFont("Consolas", 10))
        layout.addLayout(row)
        layout.addWidget(self.output, 1)

    def refresh(self):
        root = self.get_project_path()
        if root:
            self.output.setPlainText(list_ports(root))

    def kill(self):
        root = self.get_project_path()
        port = self.port_input.text().strip()
        if root and port:
            self.output.setPlainText(kill_process_on_port(root, port))


class PackagesWidget(QWidget):
    def __init__(self, get_project_path):
        super().__init__()
        self.get_project_path = get_project_path
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.package = QLineEdit()
        self.package.setPlaceholderText("Package name: flask / requests / axios...")
        install = QPushButton("Install Package")
        install.clicked.connect(self.install)
        row.addWidget(self.package, 1)
        row.addWidget(install)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(QFont("Consolas", 10))
        layout.addLayout(row)
        layout.addWidget(self.output, 1)

    def install(self):
        root = self.get_project_path()
        pkg = self.package.text().strip()
        if root and pkg:
            self.output.setPlainText(install_missing_package(root, pkg))


class BackupWidget(QWidget):
    def __init__(self, get_project_path):
        super().__init__()
        self.get_project_path = get_project_path
        self.last_backup = ""
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        backup = QPushButton("Create Backup")
        restore = QPushButton("Restore Last Backup")
        restore.setObjectName("Danger")
        backup.clicked.connect(self.backup)
        restore.clicked.connect(self.restore)
        row.addWidget(backup)
        row.addWidget(restore)
        row.addStretch(1)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        layout.addLayout(row)
        layout.addWidget(self.output, 1)

    def backup(self):
        root = self.get_project_path()
        if root:
            self.last_backup = create_backup(root)
            self.output.setPlainText(f"Backup created:\n{self.last_backup}")

    def restore(self):
        root = self.get_project_path()
        if root and self.last_backup:
            ok = QMessageBox.question(self, "Restore", "Restore last backup? This overwrites files.", QMessageBox.Yes | QMessageBox.No)
            if ok == QMessageBox.Yes:
                self.output.setPlainText(restore_backup(root, self.last_backup))



class SystemControlWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.current_system_file = ""
        layout = QVBoxLayout(self)

        xampp_row = QHBoxLayout()
        self.xampp_label = QLabel("XAMPP: detecting...")
        detect_btn = QPushButton("Detect XAMPP")
        detect_btn.setObjectName("Ghost")
        apache_start = QPushButton("Start Apache")
        apache_stop = QPushButton("Stop Apache")
        apache_stop.setObjectName("Danger")
        mysql_start = QPushButton("Start MySQL")
        mysql_stop = QPushButton("Stop MySQL")
        mysql_stop.setObjectName("Danger")
        status_btn = QPushButton("Refresh Status")
        status_btn.setObjectName("Ghost")
        detect_btn.clicked.connect(self.refresh_xampp)
        apache_start.clicked.connect(lambda: self.control_service("apache", "start"))
        apache_stop.clicked.connect(lambda: self.control_service("apache", "stop"))
        mysql_start.clicked.connect(lambda: self.control_service("mysql", "start"))
        mysql_stop.clicked.connect(lambda: self.control_service("mysql", "stop"))
        status_btn.clicked.connect(self.show_status)
        xampp_row.addWidget(self.xampp_label, 1)
        xampp_row.addWidget(detect_btn)
        xampp_row.addWidget(apache_start)
        xampp_row.addWidget(apache_stop)
        xampp_row.addWidget(mysql_start)
        xampp_row.addWidget(mysql_stop)
        xampp_row.addWidget(status_btn)
        layout.addLayout(xampp_row)

        file_row = QHBoxLayout()
        hosts_btn = QPushButton("Open hosts")
        vhosts_btn = QPushButton("Open vhosts")
        httpd_btn = QPushButton("Open httpd.conf")
        save_btn = QPushButton("Save System File")
        save_btn.setObjectName("Ghost")
        hosts_btn.clicked.connect(lambda: self.open_system_file(windows_hosts_path()))
        vhosts_btn.clicked.connect(lambda: self.open_system_file(apache_vhosts_path()))
        httpd_btn.clicked.connect(lambda: self.open_system_file(apache_httpd_conf_path()))
        save_btn.clicked.connect(self.save_system_file)
        file_row.addWidget(hosts_btn)
        file_row.addWidget(vhosts_btn)
        file_row.addWidget(httpd_btn)
        file_row.addStretch(1)
        file_row.addWidget(save_btn)
        layout.addLayout(file_row)

        db_row = QHBoxLayout()
        self.db_name = QLineEdit()
        self.db_name.setPlaceholderText("Database (optional)")
        self.db_query = QLineEdit()
        self.db_query.setPlaceholderText("MySQL query... e.g. SHOW DATABASES;")
        query_btn = QPushButton("Run MySQL Query")
        query_btn.clicked.connect(self.run_mysql_query)
        db_row.addWidget(self.db_name)
        db_row.addWidget(self.db_query, 1)
        db_row.addWidget(query_btn)
        layout.addLayout(db_row)

        splitter = QSplitter(Qt.Vertical)
        top = QWidget()
        top_layout = QVBoxLayout(top)
        self.system_file_label = QLabel("No system file opened")
        self.system_editor = QPlainTextEdit()
        self.system_editor.setFont(QFont("Consolas", 10))
        self.system_highlighter = CodeHighlighter(self.system_editor.document())
        top_layout.addWidget(self.system_file_label)
        top_layout.addWidget(self.system_editor, 1)

        bottom = QWidget()
        bottom_layout = QVBoxLayout(bottom)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setFont(QFont("Consolas", 10))
        bottom_layout.addWidget(QLabel("System Output"))
        bottom_layout.addWidget(self.output, 1)

        splitter.addWidget(top)
        splitter.addWidget(bottom)
        splitter.setSizes([420, 260])
        layout.addWidget(splitter, 1)
        self.refresh_xampp()
        self.show_status()

    def refresh_xampp(self):
        root = detect_xampp_root()
        self.xampp_label.setText(f"XAMPP: {root}" if root else "XAMPP: not found")

    def append_output(self, text: str):
        self.output.setPlainText(text)

    def show_status(self):
        self.refresh_xampp()
        self.append_output(xampp_status())

    def control_service(self, service: str, action: str):
        self.append_output(xampp_control(service, action))
        self.refresh_xampp()

    def open_system_file(self, path: str):
        if not path:
            self.append_output("System file path not found.")
            return
        content = read_any_text_file(path)
        self.current_system_file = path
        self.system_file_label.setText(path)
        self.system_editor.setPlainText("" if content.startswith("ERROR:") else content)
        self.system_highlighter.set_extension(path)
        self.append_output(content if content.startswith("ERROR:") else f"Opened {path}")

    def save_system_file(self):
        if not self.current_system_file:
            QMessageBox.information(self, "No file", "افتح ملف نظام أولًا.")
            return
        self.append_output(write_any_text_file(self.current_system_file, self.system_editor.toPlainText()))

    def run_mysql_query(self):
        query = self.db_query.text().strip()
        if not query:
            QMessageBox.information(self, "No query", "اكتب MySQL query أولًا.")
            return
        self.append_output(mysql_query(query, self.db_name.text().strip()))


class SolverWidget(QWidget):
    def __init__(self, run_solver_callback):
        super().__init__()
        self.run_solver_callback = run_solver_callback
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 24, 24, 24)

        title = QLabel("Autonomous Solver")
        title.setStyleSheet(
            "font-size: 22px; font-weight: 900; color: #a5b4fc; "
            "letter-spacing: 0.5px;"
        )
        desc = QLabel("observe → hypothesize → execute → verify → compare → retry")
        desc.setStyleSheet(
            "color: #64748b; font-size: 12px; font-weight: 600; "
            "letter-spacing: 0.5px; padding: 4px 0;"
        )
        desc2 = QLabel("يجرب، يقرأ النتائج، يقارن، يصلح، ويعيد الاختبار تلقائيًا.")
        desc2.setStyleSheet("color: #94a3b8; font-size: 13px; padding: 2px 0;")

        self.prompt = QLineEdit()
        self.prompt.setPlaceholderText("مثال: شغل المشروع وحل أي مشكلة لحد ما يشتغل")
        self.prompt.setText("شغل المشروع، شوف الأخطاء، افتح الملفات المتعلقة، صلح، قارن، وجرب تاني لحد ما يشتغل")

        start = QPushButton("  Start Deep Solve")
        start.setStyleSheet(
            "QPushButton { padding: 12px 28px; font-size: 14px; font-weight: 800; "
            "border-radius: 12px; letter-spacing: 0.3px; }"
        )
        start.clicked.connect(self.start)

        layout.addWidget(title)
        layout.addWidget(desc)
        layout.addWidget(desc2)
        layout.addSpacing(8)
        layout.addWidget(self.prompt)
        layout.addWidget(start)
        layout.addStretch(1)

    def start(self):
        self.run_solver_callback(self.prompt.text().strip())

class SettingsWidget(QWidget):
    def __init__(self, settings, save_callback):
        super().__init__()
        self.settings = settings
        self.save_callback = save_callback

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setSpacing(12)
        layout.setContentsMargins(24, 20, 24, 20)

        page_title = QLabel("Settings")
        page_title.setStyleSheet(
            "font-size: 22px; font-weight: 900; color: #f1f5f9; letter-spacing: 0.3px;"
        )
        page_sub = QLabel("Configure models, agent behavior, and voice settings")
        page_sub.setStyleSheet("color: #64748b; font-size: 12px; padding-bottom: 8px;")
        layout.addWidget(page_title)
        layout.addWidget(page_sub)

        def section_label(text):
            lbl = QLabel(text)
            lbl.setStyleSheet(
                "color: #818cf8; font-size: 11px; font-weight: 800; "
                "letter-spacing: 1.5px; padding: 12px 0 4px 0; text-transform: uppercase;"
            )
            return lbl

        def field_label(text):
            lbl = QLabel(text)
            lbl.setStyleSheet("color: #94a3b8; font-size: 12px; font-weight: 600; padding: 2px 0;")
            return lbl

        layout.addWidget(section_label("MODEL CONFIGURATION"))
        layout.addWidget(field_label("Default / Code Execution Model"))
        self.model = QLineEdit(settings.get("model", ""))
        self.model.setPlaceholderText("e.g. qwen3-coder:latest")
        layout.addWidget(self.model)

        layout.addWidget(field_label("Chat Model"))
        self.chat_model = QLineEdit(settings.get("chat_model", ""))
        self.chat_model.setPlaceholderText("e.g. qwen3.5:27b")
        layout.addWidget(self.chat_model)

        layout.addWidget(field_label("Code Model"))
        self.code_model = QLineEdit(settings.get("code_model", ""))
        self.code_model.setPlaceholderText("e.g. qwen3-coder:latest")
        layout.addWidget(self.code_model)

        layout.addWidget(field_label("Vision / Image Model"))
        self.vision_model = QLineEdit(settings.get("vision_model", ""))
        self.vision_model.setPlaceholderText("e.g. qwen2.5vl:7b")
        layout.addWidget(self.vision_model)

        layout.addWidget(field_label("Embeddings Model"))
        self.embedding_model = QLineEdit(settings.get("embedding_model", ""))
        self.embedding_model.setPlaceholderText("e.g. nomic-embed-text:latest")
        layout.addWidget(self.embedding_model)

        layout.addWidget(field_label("Ollama Base URL"))
        self.base_url = QLineEdit(settings.get("base_url", ""))
        self.base_url.setPlaceholderText("http://127.0.0.1:11434")
        layout.addWidget(self.base_url)

        layout.addWidget(section_label("AGENT BEHAVIOR"))
        layout.addWidget(field_label("Max Command Timeout (seconds)"))
        self.max_command_seconds = QLineEdit(str(settings.get("max_command_seconds", 90)))
        layout.addWidget(self.max_command_seconds)

        layout.addWidget(field_label("Max Agent Steps"))
        self.max_agent_steps = QLineEdit(str(settings.get("max_agent_steps", 28)))
        layout.addWidget(self.max_agent_steps)

        layout.addWidget(field_label("Max File Read Characters"))
        self.max_file_read_chars = QLineEdit(str(settings.get("max_file_read_chars", 26000)))
        layout.addWidget(self.max_file_read_chars)

        layout.addWidget(field_label("Temperature"))
        self.temperature = QLineEdit(str(settings.get("temperature", 0.1)))
        layout.addWidget(self.temperature)

        self.autonomous = QCheckBox("  Autonomous full access (no confirmation needed)")
        self.autonomous.setChecked(bool(settings.get("autonomous_mode", True)))
        self.live_response = QCheckBox("  Live response streaming")
        self.live_response.setChecked(bool(settings.get("live_response", True)))
        self.require_write_confirm = QCheckBox("  Require confirmation for file writes")
        self.require_write_confirm.setChecked(bool(settings.get("require_confirmation_for_write", False)))
        layout.addWidget(self.autonomous)
        layout.addWidget(self.live_response)
        layout.addWidget(self.require_write_confirm)

        layout.addWidget(section_label("VOICE & SPEECH"))
        self.voice_output = QCheckBox("  Speak assistant replies (TTS)")
        self.voice_output.setChecked(bool(settings.get("voice_output_enabled", True)))
        self.voice_live = QCheckBox("  Keep live voice loop active")
        self.voice_live.setChecked(bool(settings.get("voice_live_enabled", False)))
        layout.addWidget(self.voice_output)
        layout.addWidget(self.voice_live)

        layout.addWidget(field_label("Voice Recognition Language"))
        self.voice_language = QLineEdit(settings.get("voice_language", "ar-EG"))
        layout.addWidget(self.voice_language)

        layout.addWidget(field_label("Voice TTS Rate"))
        self.voice_tts_rate = QLineEdit(str(settings.get("voice_tts_rate", 175)))
        layout.addWidget(self.voice_tts_rate)

        layout.addWidget(field_label("Voice TTS Voice Hint"))
        self.voice_tts_voice_hint = QLineEdit(settings.get("voice_tts_voice_hint", "arab"))
        layout.addWidget(self.voice_tts_voice_hint)

        layout.addSpacing(12)
        save = QPushButton("  Save Settings")
        save.setStyleSheet(
            "QPushButton { padding: 12px 32px; font-size: 14px; font-weight: 800; "
            "border-radius: 12px; letter-spacing: 0.3px; }"
        )
        save.clicked.connect(self.save)
        layout.addWidget(save)
        layout.addStretch(1)

        scroll.setWidget(container)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def save(self):
        self.settings["model"] = self.model.text().strip()
        self.settings["base_url"] = self.base_url.text().strip()
        self.settings["chat_model"] = self.chat_model.text().strip()
        self.settings["code_model"] = self.code_model.text().strip()
        self.settings["vision_model"] = self.vision_model.text().strip()
        self.settings["embedding_model"] = self.embedding_model.text().strip()
        self.settings["max_command_seconds"] = int(self.max_command_seconds.text().strip() or "90")
        self.settings["max_agent_steps"] = int(self.max_agent_steps.text().strip() or "28")
        self.settings["max_file_read_chars"] = int(self.max_file_read_chars.text().strip() or "26000")
        try:
            self.settings["temperature"] = float(self.temperature.text().strip() or "0.1")
        except ValueError:
            self.settings["temperature"] = 0.1
        self.settings["autonomous_mode"] = self.autonomous.isChecked()
        self.settings["live_response"] = self.live_response.isChecked()
        self.settings["require_confirmation_for_write"] = self.require_write_confirm.isChecked()
        self.settings["voice_output_enabled"] = self.voice_output.isChecked()
        self.settings["voice_live_enabled"] = self.voice_live.isChecked()
        self.settings["voice_language"] = self.voice_language.text().strip() or "ar-EG"
        self.settings["voice_tts_rate"] = int(self.voice_tts_rate.text().strip() or "175")
        self.settings["voice_tts_voice_hint"] = self.voice_tts_voice_hint.text().strip() or "arab"
        self.settings["require_confirmation_for_shell"] = not self.autonomous.isChecked()
        save_settings(self.settings)
        self.save_callback()



class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Codex Pro — AI Coding Assistant")
        self.resize(1600, 950)
        self.setStyleSheet(STYLE)

        self.settings = load_settings()
        self.projects = load_projects()
        self.current_project = self.projects[0] if self.projects else None
        self.current_chat = None
        self.agent = None
        self.agent_chat_id = None
        self.worker = None
        self.pending_command = None
        self.attachments = []
        self.streaming_assistant_text = None
        self.voice_capture_worker = None
        self.voice_model_warmup_worker = None
        self.voice_speak_worker = None
        self.voice_response_pending = False
        self.voice_live_enabled = bool(self.settings.get("voice_live_enabled", False))
        self.voice_retry_requested = False
        self.voice_capture_after_warmup = False
        self.last_voice_error_text = ""
        self.stop_requested = False
        self.sidebar_expanded = True
        self.sidebar_width_expanded = 310
        self.sidebar_width_collapsed = 72

        self.build_ui()
        self.refresh_projects()
        self.refresh_chats()
        if self.current_project:
            self.select_project_by_id(self.current_project["id"])
        else:
            self.open_empty_workspace(initial=True)
        self.refresh_live_voice_button()
        self.prepare_voice_model_in_background()
        if self.voice_live_enabled:
            self.start_voice_capture()

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setMinimumWidth(self.sidebar_width_collapsed)
        self.sidebar.setMaximumWidth(self.sidebar_width_expanded)
        self.sidebar.setFixedWidth(self.sidebar_width_expanded)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(10, 10, 10, 10)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        self.sidebar_toggle = QPushButton("◀")
        self.sidebar_toggle.setObjectName("SidebarToggle")
        self.sidebar_toggle.clicked.connect(self.toggle_sidebar)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        brand = QLabel("Codex Pro")
        brand.setObjectName("Brand")
        brand_sub = QLabel("AI CODING ASSISTANT")
        brand_sub.setObjectName("BrandSub")
        brand_col.addWidget(brand)
        brand_col.addWidget(brand_sub)
        top_row.addLayout(brand_col, 1)
        top_row.addWidget(self.sidebar_toggle)
        side.addLayout(top_row)

        self.sidebar_content = QFrame()
        self.sidebar_content.setObjectName("SidebarInner")
        content_layout = QVBoxLayout(self.sidebar_content)
        content_layout.setContentsMargins(0, 4, 0, 0)
        content_layout.setSpacing(4)

        add_project_btn = QPushButton("  + Add Project")
        add_project_btn.clicked.connect(self.add_project_dialog)
        empty_workspace_btn = QPushButton("  Empty Workspace")
        empty_workspace_btn.setObjectName("Ghost")
        empty_workspace_btn.clicked.connect(self.open_empty_workspace)
        new_chat_btn = QPushButton("  + New Chat")
        new_chat_btn.setObjectName("Ghost")
        new_chat_btn.clicked.connect(self.new_chat)
        remove_project_btn = QPushButton("  Remove Project")
        remove_project_btn.setObjectName("Ghost")
        remove_project_btn.clicked.connect(self.remove_current_project)
        delete_chat_btn = QPushButton("  Delete Chat")
        delete_chat_btn.setObjectName("Ghost")
        delete_chat_btn.clicked.connect(self.delete_current_chat)
        archive_btn = QPushButton("  Clear Archive")
        archive_btn.setObjectName("Ghost")
        archive_btn.clicked.connect(self.clear_project_archive)
        content_layout.addWidget(add_project_btn)
        content_layout.addWidget(empty_workspace_btn)
        content_layout.addWidget(new_chat_btn)
        content_layout.addWidget(remove_project_btn)
        content_layout.addWidget(delete_chat_btn)
        content_layout.addWidget(archive_btn)

        content_layout.addWidget(QLabel("PROJECTS", objectName="Section"))
        self.project_list = QListWidget()
        self.project_list.itemClicked.connect(self.on_project_clicked)
        content_layout.addWidget(self.project_list, 2)

        content_layout.addWidget(QLabel("CHATS", objectName="Section"))
        self.chat_list = QListWidget()
        self.chat_list.itemClicked.connect(self.on_chat_clicked)
        content_layout.addWidget(self.chat_list, 3)
        side.addWidget(self.sidebar_content, 1)
        root.addWidget(self.sidebar)

        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(18, 14, 18, 14)

        header = QHBoxLayout()
        header.setSpacing(12)
        self.title_label = QLabel("No project selected")
        self.title_label.setStyleSheet("font-size: 18px; font-weight: 800; color: #f1f5f9; letter-spacing: 0.3px;")
        self.model_label = QLabel(f"Model: {self.settings.get('model')}")
        self.model_label.setStyleSheet(
            "color: #64748b; font-size: 11px; font-weight: 600; "
            "background: rgba(30,41,59,0.5); padding: 5px 12px; border-radius: 8px; "
            "border: 1px solid rgba(99,110,130,0.15);"
        )
        reload_btn = QPushButton("Reload")
        reload_btn.setObjectName("Ghost")
        reload_btn.clicked.connect(self.reload_config)

        self.auto_mode = QCheckBox("Autonomous")
        self.auto_mode.setChecked(bool(self.settings.get("autonomous_mode", True)))
        self.auto_mode.stateChanged.connect(self.toggle_auto_mode)
        self.auto_mode.setToolTip("Grant full autonomous access: execute, read, write without confirmation")

        self.agent_mode_toggle = QCheckBox("Agent")
        self.agent_mode_toggle.setChecked(False)
        self.agent_mode_toggle.setToolTip("Force every message into project agent mode instead of casual chat")

        header.addWidget(self.title_label)
        header.addStretch(1)
        header.addWidget(self.auto_mode)
        header.addWidget(self.agent_mode_toggle)
        header.addWidget(self.model_label)
        header.addWidget(reload_btn)
        main_layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.build_chat_tab(), "Chat")
        self.solver_widget = SolverWidget(self.run_solver_prompt)
        self.tabs.addTab(self.solver_widget, "Autonomous Solver")
        self.explorer = CodeExplorer(
            self.get_project_path,
            self.run_project_from_editor,
            self.stop_project_from_editor,
            self.is_project_running,
        )
        self.tabs.addTab(self.explorer, "Files / Editor")
        self.search_widget = SearchWidget(self.get_project_path, self.open_file_in_editor)
        self.tabs.addTab(self.search_widget, "Search")
        self.terminal = PersistentTerminal(self.get_project_path)
        self.tabs.addTab(self.terminal, "Terminal")
        self.git = GitWidget(self.get_project_path)
        self.tabs.addTab(self.git, "Git")
        self.dev_server_widget = DevServerWidget(self.get_project_path)
        self.dev_server_widget.state_changed.connect(self.explorer.update_run_button)
        self.dev_server_widget.output_received.connect(self.explorer.append_run_output)
        self.dev_server_widget.url_detected.connect(self.explorer.set_last_url)
        self.tabs.addTab(self.dev_server_widget, "Dev Server")
        self.explorer.update_run_button(False)
        self.ports_widget = PortsWidget(self.get_project_path)
        self.tabs.addTab(self.ports_widget, "Ports")
        self.packages_widget = PackagesWidget(self.get_project_path)
        self.tabs.addTab(self.packages_widget, "Packages")
        self.backup_widget = BackupWidget(self.get_project_path)
        self.tabs.addTab(self.backup_widget, "Backup")
        self.system_control_widget = SystemControlWidget()
        self.tabs.addTab(self.system_control_widget, "Full Control")
        self.memory_widget = MemoryWidget(self.get_project_id)
        self.tabs.addTab(self.memory_widget, "Memory")
        self.settings_widget = SettingsWidget(self.settings, self.reload_config)
        self.tabs.addTab(self.settings_widget, "Settings")

        main_layout.addWidget(self.tabs, 1)
        root.addWidget(main, 1)

    def build_chat_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(8)
        self.chat_view = QTextEdit()
        self.chat_view.setObjectName("ChatView")
        self.chat_view.setReadOnly(True)
        layout.addWidget(self.chat_view, 1)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(8, 0, 8, 0)
        self.status_label = QLabel("<span style='color:#64748b'>Ready</span>")
        self.status_label.setStyleSheet(
            "padding: 4px 14px; font-size: 11px; font-weight: 600; "
            "background: rgba(15,23,42,0.5); border-radius: 6px; "
            "border: 1px solid rgba(99,110,130,0.1);"
        )
        status_row.addWidget(self.status_label)
        status_row.addStretch(1)
        layout.addLayout(status_row)

        self.attachment_label = QLabel("")
        self.attachment_label.setStyleSheet("color:#64748b; padding: 0 12px; font-size: 11px;")
        layout.addWidget(self.attachment_label)

        self.attachment_preview_scroll = QScrollArea()
        self.attachment_preview_scroll.setWidgetResizable(True)
        self.attachment_preview_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.attachment_preview_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.attachment_preview_scroll.setFrameShape(QFrame.NoFrame)
        self.attachment_preview_scroll.setFixedHeight(330)
        self.attachment_preview_scroll.hide()

        self.attachment_preview_host = QWidget()
        self.attachment_preview_layout = QHBoxLayout(self.attachment_preview_host)
        self.attachment_preview_layout.setContentsMargins(12, 4, 12, 4)
        self.attachment_preview_layout.setSpacing(12)
        self.attachment_preview_layout.addStretch(1)
        self.attachment_preview_scroll.setWidget(self.attachment_preview_host)
        layout.addWidget(self.attachment_preview_scroll)

        self.voice_web_view = None
        if WEB_SPEECH_SUPPORTED:
            self.voice_web_view = QWebEngineView()
            self.voice_web_view.setFixedHeight(1)
            self.voice_web_view.hide()
            layout.addWidget(self.voice_web_view)

        bottom = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("اكتب عادي أو أمر تنفيذ: هاي، شغل، عدل، افتح app.py، صلح المشكلة...")
        self.input.returnPressed.connect(self.send)
        attach_btn = QPushButton("＋")
        attach_btn.setObjectName("Attach")
        attach_btn.setToolTip("Attach files: images, Excel, PDF, text, code")
        attach_btn.clicked.connect(self.attach_files)
        voice_btn = QPushButton("Talk")
        voice_btn.setObjectName("Ghost")
        voice_btn.setToolTip("Record one voice request and send it automatically")
        voice_btn.clicked.connect(self.start_voice_once)
        self.live_voice_btn = QPushButton("Live Voice: Off")
        self.live_voice_btn.setObjectName("Ghost")
        self.live_voice_btn.setToolTip("Continuous voice assistant: listen, respond, speak, then listen again")
        self.live_voice_btn.clicked.connect(self.toggle_live_voice)
        self.stop_voice_btn = QPushButton("Stop")
        self.stop_voice_btn.setObjectName("Danger")
        self.stop_voice_btn.setToolTip("Stop listening, speaking, and ignore the current voice/chat result")
        self.stop_voice_btn.clicked.connect(self.stop_voice_assistant)
        self.refresh_live_voice_button()

        send_btn = QPushButton("Send")
        send_btn.clicked.connect(self.send)
        approve_btn = QPushButton("Approve")
        approve_btn.setObjectName("Ghost")
        approve_btn.clicked.connect(self.run_pending)
        fix_btn = QPushButton("Fix Automatically")
        fix_btn.clicked.connect(self.fix_automatically)
        bottom.addWidget(self.input, 1)
        bottom.addWidget(attach_btn)
        bottom.addWidget(voice_btn)
        bottom.addWidget(self.live_voice_btn)
        bottom.addWidget(self.stop_voice_btn)
        bottom.addWidget(send_btn)
        bottom.addWidget(fix_btn)
        bottom.addWidget(approve_btn)
        layout.addLayout(bottom)
        return page

    def get_project_path(self):
        return self.current_project["path"] if self.current_project else None

    def get_project_id(self):
        return self.current_project["id"] if self.current_project else None

    def is_project_running(self) -> bool:
        return hasattr(self, "dev_server_widget") and self.dev_server_widget.is_running()

    def run_project_from_editor(self, command: str):
        if not self.current_project:
            QMessageBox.warning(self, "No project", "اختار مشروع الأول.")
            return
        self.explorer.set_last_url("")
        self.dev_server_widget.start_command(command)
        self.set_status("Project started from Files / Editor", busy=True)
        self.append_system(f"Project started: {command}")

    def stop_project_from_editor(self):
        if not self.current_project:
            return
        self.dev_server_widget.stop()
        self.set_status("Project stopped")
        self.append_system("Project stopped.")

    def update_window_context(self):
        if self.current_project:
            self.title_label.setText(self.current_project["name"])
        else:
            self.title_label.setText("Empty Workspace")

    def toggle_sidebar(self):
        start = self.sidebar.width()
        end = self.sidebar_width_collapsed if self.sidebar_expanded else self.sidebar_width_expanded
        self.sidebar_animation = QPropertyAnimation(self.sidebar, b"minimumWidth")
        self.sidebar_animation.setDuration(220)
        self.sidebar_animation.setStartValue(start)
        self.sidebar_animation.setEndValue(end)
        self.sidebar_animation.setEasingCurve(QEasingCurve.OutCubic)
        self.sidebar_animation.valueChanged.connect(lambda value: self.sidebar.setFixedWidth(int(value)))
        self.sidebar_animation.finished.connect(lambda: self.sidebar.setMaximumWidth(end))
        self.sidebar_animation.start()
        self.sidebar_expanded = not self.sidebar_expanded
        self.sidebar_content.setVisible(self.sidebar_expanded)
        self.sidebar_toggle.setText("◀" if self.sidebar_expanded else "▶")

    def open_empty_workspace(self, initial=False):
        self.current_project = None
        self.current_chat = None
        self.agent = None
        self.agent_chat_id = None
        self.pending_command = None
        self.chat_view.clear()
        self.project_list.clearSelection()
        self.update_window_context()
        self.refresh_chats()
        self.explorer.tree.clear()
        self.explorer.editor.clear()
        self.explorer.file_label.setText("No file opened")
        self.memory_widget.editor.setPlainText("# Project Memory\n\nNo project selected.")
        if not initial:
            self.append_system("Switched to empty workspace.")

    def make_client(self):
        timeout_value = self.settings.get("request_timeout_seconds")
        request_timeout = None if timeout_value in (None, "", 0, "0") else float(timeout_value)
        cfg = LocalAIConfig(
            provider=self.settings["provider"],
            base_url=self.settings["base_url"],
            model=self.settings["model"],
            temperature=float(self.settings.get("temperature", 0.10)),
            request_timeout=request_timeout
        )
        return LocalAIClient(cfg)

    def make_agent(self):
        memory = load_memory(self.current_project["id"]) if self.current_project else ""
        return LocalAgent(
            self.make_client(),
            self.settings,
            self.current_project["path"],
            memory,
            self.chat_history_text(),
        )

    def chat_history_text(self, max_messages: int = 20, max_chars: int = 1200) -> str:
        if not self.current_chat:
            return ""
        lines = []
        for msg in self.current_chat.get("messages", [])[-max_messages:]:
            role = "User" if msg.get("role") == "user" else "Assistant"
            content = (msg.get("content") or "").strip().replace("\r", " ").replace("\n", " ")
            if len(content) > max_chars:
                content = content[:max_chars] + "..."
            lines.append(f"{role}: {content}")
        return "\n".join(lines)

    def plain_chat_messages(self):
        messages = [
            {
                "role": "system",
                "content": (
                    "أنت مساعد AI محلي. رد بالمصري العامية بشكل طبيعي وواضح، إلا لو المستخدم طلب فصحى أو إنجليزي. افهم الأخطاء الكتابية. "
                    "تذكّر سياق هذا الشات من الرسائل السابقة، وابنِ على آخر جلسة بدل البدء من جديد. "
                    "لو المستخدم يطلب أوامر Windows فاكتب PowerShell. "
                    "اكتب كلام مختصر ومفيد، ولو كانت الرسالة تحية قصيرة مثل هاي أو هلا فرد بتحية مصرية مهذبة."
                ),
            }
        ]
        if self.current_chat:
            for msg in self.current_chat.get("messages", [])[-20:]:
                role = "assistant" if msg.get("role") == "assistant" else "user"
                messages.append({"role": role, "content": msg.get("content", "")})
        return messages

    def ensure_agent_for_current_chat(self, force_reset: bool = False):
        if not self.current_project:
            self.agent = None
            self.agent_chat_id = None
            return
        current_chat_id = self.current_chat["id"] if self.current_chat else None
        if force_reset or not self.agent or self.agent_chat_id != current_chat_id:
            self.agent = self.make_agent()
            self.agent_chat_id = current_chat_id

    def refresh_projects(self):
        self.project_list.clear()
        self.projects = load_projects()
        for p in self.projects:
            item = QListWidgetItem(f"{p['name']}\n{p['path']}")
            item.setData(Qt.UserRole, p["id"])
            self.project_list.addItem(item)
        if self.current_project:
            self.highlight_project_item(self.current_project["id"])

    def highlight_project_item(self, project_id: str):
        for i in range(self.project_list.count()):
            item = self.project_list.item(i)
            if item and item.data(Qt.UserRole) == project_id:
                self.project_list.setCurrentItem(item)
                self.project_list.scrollToItem(item)
                return

    def refresh_chats(self):
        self.chat_list.clear()
        for c in load_chats():
            if self.current_project and c.get("project_id") != self.current_project["id"]:
                continue
            if not self.current_project and c.get("project_id") != "plain-chat":
                continue
            item = QListWidgetItem(c.get("title", "Chat"))
            item.setData(Qt.UserRole, c["id"])
            self.chat_list.addItem(item)

    def select_project_by_id(self, pid: str):
        for p in load_projects():
            if p["id"] == pid:
                self.current_project = p
                self.current_chat = None
                self.update_window_context()
                self.highlight_project_item(pid)
                self.agent = None
                self.agent_chat_id = None
                self.refresh_chats()
                self.memory_widget.load()
                self.explorer.load_tree()
                self.chat_view.clear()
                self.append_system(f"Project selected: {p['path']}")
                return

    def on_project_clicked(self, item):
        self.select_project_by_id(item.data(Qt.UserRole))

    def on_chat_clicked(self, item):
        self.current_chat = load_chat(item.data(Qt.UserRole))
        self.ensure_agent_for_current_chat(force_reset=True)
        self.streaming_assistant_text = None
        self.render_chat_view()

    def add_project_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose Project Folder")
        if not folder:
            return
        p = add_project(folder)
        self.refresh_projects()
        self.select_project_by_id(p["id"])

    def remove_current_project(self):
        if not self.current_project:
            QMessageBox.information(self, "No project", "لا يوجد مشروع محدد.")
            return
        project = self.current_project
        answer = QMessageBox.question(
            self,
            "Remove Project",
            f"سيتم حذف المشروع من البرنامج فقط بدون حذف الملفات:\n{project['path']}\n\nمتأكد؟"
        )
        if answer != QMessageBox.Yes:
            return
        remove_project(project["id"])
        self.refresh_projects()
        self.open_empty_workspace()
        self.append_system(f"Removed project from app only: {project['name']}")

    def delete_current_chat(self):
        if not self.current_chat:
            QMessageBox.information(self, "No chat", "اختار شات الأول.")
            return
        chat = self.current_chat
        answer = QMessageBox.question(
            self,
            "Delete Chat",
            f"سيتم حذف الشات نهائيًا:\n{chat.get('title', 'Chat')}\n\nمتأكد؟"
        )
        if answer != QMessageBox.Yes:
            return
        delete_chat(chat["id"])
        self.current_chat = None
        self.chat_view.clear()
        self.refresh_chats()
        self.append_system("Chat deleted.")

    def clear_project_archive(self):
        if self.current_project:
            target_id = self.current_project["id"]
            label = self.current_project["name"]
        else:
            target_id = "plain-chat"
            label = "empty workspace chats"
        answer = QMessageBox.question(
            self,
            "Clear Archive",
            f"سيتم حذف كل الشاتات الخاصة بـ {label}.\nلن يتم حذف ملفات المشروع.\n\nمتأكد؟"
        )
        if answer != QMessageBox.Yes:
            return
        deleted = delete_project_chats(target_id)
        if self.current_project:
            delete_memory(target_id)
            self.memory_widget.load()
        self.current_chat = None
        self.chat_view.clear()
        self.refresh_chats()
        self.append_system(f"Archive cleared. Deleted {deleted} chats.")

    def new_chat(self):
        if not self.current_project:
            title = "Chat"
            project_id = "plain-chat"
        else:
            title = "New Chat"
            project_id = self.current_project["id"]
        title, ok = QInputDialog.getText(self, "New Chat", "Chat title:", text=title)
        if not ok or not title.strip():
            title = "New Chat"
        self.current_chat = create_chat(project_id, title.strip())
        self.ensure_agent_for_current_chat(force_reset=True)
        self.chat_view.clear()
        self.refresh_chats()
        self.append_system("New chat started.")

    def rich_text(self, text: str) -> str:
        safe = escape(text or "")
        return safe.replace("\n", "<br>")

    def is_probably_arabic(self, text: str) -> bool:
        return any("\u0600" <= ch <= "\u06ff" for ch in (text or ""))

    def bubble(self, who, text, align="left", bg="#111827", fg="#edf3ff", meta=""):
        outer_align = "right" if align == "right" else "left"
        margin = "margin-left: 220px;" if align == "right" else "margin-right: 220px;"
        radius = "16px 16px 4px 16px" if align == "right" else "16px 16px 16px 4px"
        if align == "right":
            accent = "#a78bfa"
            border_color = "rgba(167,139,250,0.15)"
            bg = "rgba(99,102,241,0.08)"
            icon = "You"
        else:
            accent = "#38bdf8"
            border_color = "rgba(56,189,248,0.12)"
            icon = who
        plain_text = re.sub(r"<br\\s*/?>", "\n", text or "", flags=re.I)
        plain_text = re.sub(r"<[^>]+>", " ", plain_text)
        is_arabic = self.is_probably_arabic(unescape(plain_text))
        direction = "rtl" if is_arabic else "ltr"
        text_align = "right" if is_arabic else "left"
        meta_html = (
            f"<div style='color:#475569; font-size:10px; margin-top:8px; "
            f"text-align:{text_align}; letter-spacing:0.3px'>{meta}</div>"
        ) if meta else ""
        return (
            f"<div style='text-align:{outer_align}; margin-top:8px; margin-bottom:8px; {margin}'>"
            f"<div style='color:{accent}; font-weight:800; font-size:11px; margin-bottom:4px; "
            f"text-align:{outer_align}; letter-spacing:0.5px; text-transform:uppercase'>{icon}</div>"
            f"<div style='display:inline-block; max-width:100%; background:{bg}; color:{fg}; padding:14px 18px; "
            f"border-radius:{radius}; border:1px solid {border_color}; "
            f"direction:{direction}; text-align:{text_align};'>"
            f"<div style='line-height:1.75; white-space:normal; word-break:break-word; font-size:13px'>{text}</div>"
            f"{meta_html}</div></div>"
        )

    def thinking_card(self, text="أفكر وأحلل المشروع"):
        return (
            "<div style='margin-right:220px; background:rgba(15,23,42,0.7); color:#e6edf3; "
            "padding:16px 20px; border-radius:16px 16px 16px 4px; margin-top:8px; "
            "margin-bottom:8px; border:1px solid rgba(56,189,248,0.12);'>"
            "<div style='color:#38bdf8; font-weight:800; font-size:11px; margin-bottom:6px; "
            "letter-spacing:0.5px; text-transform:uppercase'>AGENT</div>"
            "<div style='font-size:13px'>"
            "<span style='color:#22c55e; font-size:8px'>&#11044;</span> " + escape(text) + "</div>"
            "<div style='margin-top:10px; display:flex; gap:4px'>"
            "<span style='color:#64748b; font-size:10px; background:rgba(30,41,59,0.6); "
            "padding:3px 8px; border-radius:4px; border:1px solid rgba(99,110,130,0.1)'>planning</span>"
            "<span style='color:#64748b; font-size:10px; padding:3px 4px'>&#8594;</span>"
            "<span style='color:#64748b; font-size:10px; background:rgba(30,41,59,0.6); "
            "padding:3px 8px; border-radius:4px; border:1px solid rgba(99,110,130,0.1)'>reading</span>"
            "<span style='color:#64748b; font-size:10px; padding:3px 4px'>&#8594;</span>"
            "<span style='color:#64748b; font-size:10px; background:rgba(30,41,59,0.6); "
            "padding:3px 8px; border-radius:4px; border:1px solid rgba(99,110,130,0.1)'>executing</span>"
            "<span style='color:#64748b; font-size:10px; padding:3px 4px'>&#8594;</span>"
            "<span style='color:#818cf8; font-size:10px; background:rgba(99,102,241,0.1); "
            "padding:3px 8px; border-radius:4px; border:1px solid rgba(129,140,248,0.2)'>verifying</span>"
            "</div></div>"
        )

    def chat_thinking_card(self, text="يفكر الآن..."):
        return (
            "<div style='margin-right:220px; text-align:left; margin-top:8px; margin-bottom:8px'>"
            "<div style='color:#38bdf8; font-weight:800; font-size:11px; margin-bottom:4px; "
            "letter-spacing:0.5px; text-transform:uppercase'>AI</div>"
            "<div style='display:inline-block; background:rgba(15,23,42,0.7); color:#e6edf3; "
            "padding:12px 18px; border-radius:16px 16px 16px 4px; "
            "border:1px solid rgba(56,189,248,0.12);'>"
            f"<span style='color:#22c55e; font-size:8px'>&#11044;</span> "
            f"<span style='font-size:13px'>{escape(text)}</span>"
            "</div></div>"
        )

    def set_status(self, text, busy=False):
        if hasattr(self, "status_label"):
            if busy:
                self.status_label.setText(
                    f"<span style='color:#818cf8; font-weight:700'>"
                    f"<span style='color:#22c55e; font-size:8px'>&#11044;</span> {escape(text)}</span>"
                )
            else:
                color = "#ef4444" if "error" in text.lower() else "#64748b"
                self.status_label.setText(f"<span style='color:{color}'>{escape(text)}</span>")

    def append_html(self, html):
        self.chat_view.append(html)
        self.chat_view.append("<br>")

    def append_system(self, text):
        self.append_html(
            f"<div style='text-align:center; color:#475569; padding:6px 0; font-size:11px; "
            f"font-weight:600; letter-spacing:0.3px'>{escape(text)}</div>"
        )

    def refresh_live_voice_button(self):
        if hasattr(self, "live_voice_btn"):
            self.live_voice_btn.setText("Live Voice: On" if self.voice_live_enabled else "Live Voice: Off")

    def report_voice_error_once(self, text: str):
        message = (text or "").strip()
        if not message or message == self.last_voice_error_text:
            return
        self.last_voice_error_text = message
        self.append_system("Voice error: " + message)

    def check_voice_runtime_ready(self, announce: bool = True) -> bool:
        reason = voice_runtime_block_reason()
        if not reason:
            self.last_voice_error_text = ""
            return True
        self.voice_live_enabled = False
        self.voice_retry_requested = False
        self.settings["voice_live_enabled"] = False
        save_settings(self.settings)
        self.refresh_live_voice_button()
        self.set_status("Voice unavailable")
        if announce:
            self.report_voice_error_once(reason)
        return False

    def ensure_voice_capture_worker(self) -> bool:
        if self.voice_capture_worker and self.voice_capture_worker.isRunning():
            return True
        self.voice_capture_worker = VoiceCaptureWorker(self.settings)
        self.voice_capture_worker.status.connect(lambda text: self.set_status(text, busy=True))
        self.voice_capture_worker.transcript.connect(self.on_voice_transcript)
        self.voice_capture_worker.failed.connect(self.on_voice_capture_failed)
        self.voice_capture_worker.finished.connect(self.on_voice_capture_finished)
        return True

    def prepare_voice_model_in_background(self, start_capture_after: bool = False):
        if SpeechTranscriber.is_loaded(self.settings):
            if start_capture_after and not self.stop_requested:
                self.start_voice_capture()
            return
        if start_capture_after:
            self.voice_capture_after_warmup = True
            self.set_status("Preparing voice model...", busy=True)
        if self.voice_model_warmup_worker and self.voice_model_warmup_worker.isRunning():
            return
        self.voice_model_warmup_worker = VoiceModelWarmupWorker(self.settings)
        self.voice_model_warmup_worker.ready.connect(self.on_voice_model_ready)
        self.voice_model_warmup_worker.failed.connect(self.on_voice_model_failed)
        self.voice_model_warmup_worker.start()

    def on_voice_model_ready(self):
        self.voice_model_warmup_worker = None
        if self.stop_requested:
            self.voice_capture_after_warmup = False
            return
        if self.voice_capture_after_warmup:
            self.voice_capture_after_warmup = False
            self.start_voice_capture()

    def on_voice_model_failed(self, error_text: str):
        self.voice_model_warmup_worker = None
        self.voice_capture_after_warmup = False
        if not self.stop_requested:
            self.set_status("Voice error")
            self.report_voice_error_once(error_text)

    def start_voice_once(self):
        self.stop_requested = False
        self.voice_live_enabled = False
        self.voice_retry_requested = False
        self.settings["voice_live_enabled"] = False
        save_settings(self.settings)
        self.refresh_live_voice_button()
        self.start_voice_capture()

    def toggle_live_voice(self):
        self.stop_requested = False
        self.voice_live_enabled = not self.voice_live_enabled
        self.settings["voice_live_enabled"] = self.voice_live_enabled
        save_settings(self.settings)
        self.refresh_live_voice_button()
        if self.voice_live_enabled:
            self.voice_retry_requested = False
            self.append_system("Live voice started.")
            self.start_voice_capture()
        else:
            self.voice_retry_requested = False
            self.stop_voice_capture()
            self.append_system("Live voice stopped.")

    def stop_voice_capture(self):
        if self.voice_capture_worker and self.voice_capture_worker.isRunning():
            self.voice_capture_worker.cancel()

    def stop_voice_speaking(self):
        if self.voice_speak_worker and self.voice_speak_worker.isRunning():
            self.voice_speak_worker.cancel()

    def stop_active_chat_worker(self):
        if self.worker and hasattr(self.worker, "cancel") and self.worker.isRunning():
            self.worker.cancel()

    def stop_voice_assistant(self):
        self.stop_requested = True
        self.voice_live_enabled = False
        self.voice_retry_requested = False
        self.voice_capture_after_warmup = False
        self.voice_response_pending = False
        self.settings["voice_live_enabled"] = False
        save_settings(self.settings)
        self.refresh_live_voice_button()
        self.stop_voice_capture()
        self.stop_voice_speaking()
        self.stop_active_chat_worker()
        self.streaming_assistant_text = None
        self.render_chat_view()
        self.set_status("Stopped")
        self.append_system("Voice assistant stopped.")

    def start_voice_capture(self):
        if self.stop_requested:
            return
        if not SpeechTranscriber.is_loaded(self.settings):
            self.prepare_voice_model_in_background(start_capture_after=True)
            return
        if not self.ensure_voice_capture_worker():
            self.set_status("Voice unavailable")
            self.report_voice_error_once("Voice input failed to initialize.")
            return
        if self.voice_capture_worker and self.voice_capture_worker.isRunning():
            return
        if self.voice_speak_worker and self.voice_speak_worker.isRunning():
            return
        self.voice_capture_worker.start()

    def on_voice_capture_finished(self):
        self.voice_capture_worker = None
        if self.stop_requested:
            return
        if self.voice_retry_requested and self.voice_live_enabled:
            self.voice_retry_requested = False
            self.start_voice_capture()
            return
        if not self.voice_response_pending and not self.voice_live_enabled:
            self.set_status("Ready")

    def on_voice_capture_failed(self, error_text: str):
        if self.stop_requested:
            return
        if "missing dependency" in error_text.lower():
            self.voice_live_enabled = False
            self.voice_retry_requested = False
            self.settings["voice_live_enabled"] = False
            save_settings(self.settings)
            self.refresh_live_voice_button()
        if "cancelled" not in error_text.lower():
            self.report_voice_error_once(error_text)
        if self.voice_live_enabled:
            self.voice_retry_requested = True
            self.set_status("Live voice retrying...", busy=True)
        else:
            self.set_status("Ready")

    def on_voice_transcript(self, text: str):
        if self.stop_requested:
            return
        self.append_html(self.bubble("Voice", self.rich_text(text), align="right", bg="#132033", fg="#f8fbff", meta="heard حرفيًا"))
        self.save_message("user", text)
        self.voice_response_pending = True
        self.submit_voice_prompt(text)

    def submit_voice_prompt(self, text: str):
        previous_last = self.get_last_assistant_message()
        self.input.setText(text)
        self.send(skip_user_append=True)
        worker_running = bool(self.worker and self.worker.isRunning())
        if not worker_running:
            latest = self.get_last_assistant_message()
            if latest and latest != previous_last:
                self.handle_completed_response(latest)
            else:
                self.voice_response_pending = False
                if self.voice_live_enabled:
                    self.start_voice_capture()

    def get_last_assistant_message(self):
        if not self.current_chat:
            return ""
        for message in reversed(self.current_chat.get("messages", [])):
            if message.get("role") == "assistant":
                return message.get("content", "")
        return ""

    def handle_completed_response(self, text: str):
        if self.stop_requested:
            self.voice_response_pending = False
            return
        if not self.voice_response_pending:
            return
        self.voice_response_pending = False
        spoken = clean_text_for_speech(text)
        allow_tts_in_live = bool(self.settings.get("voice_tts_during_live", False))
        should_speak = bool(self.settings.get("voice_output_enabled", True)) and spoken
        if self.voice_live_enabled and not allow_tts_in_live:
            should_speak = False
        if should_speak:
            self.start_voice_speaking(spoken)
            return
        if self.voice_live_enabled:
            self.start_voice_capture()

    def start_voice_speaking(self, text: str):
        if self.stop_requested:
            return
        self.voice_speak_worker = VoiceSpeakWorker(self.settings, text)
        self.voice_speak_worker.finished_ok.connect(self.on_voice_speaking_finished)
        self.voice_speak_worker.failed.connect(self.on_voice_speaking_failed)
        self.voice_speak_worker.start()

    def on_voice_speaking_finished(self):
        self.voice_speak_worker = None
        if self.stop_requested:
            return
        if self.voice_live_enabled:
            QTimer.singleShot(1200, self.start_voice_capture)

    def on_voice_speaking_failed(self, error_text: str):
        self.voice_speak_worker = None
        if self.stop_requested:
            return
        if "missing dependency" in error_text.lower():
            self.settings["voice_output_enabled"] = False
            save_settings(self.settings)
        self.append_system("Voice output error: " + error_text)
        if self.voice_live_enabled:
            QTimer.singleShot(800, self.start_voice_capture)

    def on_plain_chat_final_stream(self, text: str):
        if self.stop_requested:
            self.set_status("Stopped")
            return
        self.set_status("Ready")
        self.finish_streaming_reply(text)
        self.handle_completed_response(text)

    def on_plain_chat_final(self, text: str):
        if self.stop_requested:
            self.set_status("Stopped")
            return
        self.set_status("Ready")
        self.append_assistant_chat(text)
        self.handle_completed_response(text)

    def on_plain_chat_failed(self, error_text: str):
        if self.stop_requested:
            self.set_status("Stopped")
            return
        self.set_status("Error")
        message = "ERROR: " + str(error_text)
        if self.streaming_assistant_text is not None:
            self.fail_streaming_reply(message)
        else:
            self.append_assistant_chat(message)
        self.voice_response_pending = False
        if self.voice_live_enabled:
            self.start_voice_capture()

    def render_chat_view(self):
        self.chat_view.clear()
        if self.current_chat:
            for message in self.current_chat.get("messages", []):
                if message.get("role") == "user":
                    self.append_html(self.bubble("You", self.rich_text(message.get("content", "")), align="right", bg="#1f2937", fg="#f8fbff", meta="sent"))
                else:
                    display = self.compact_agent_html(message.get("content", ""))
                    self.append_html(self.bubble("Agent", display, align="left", bg="#111827", fg="#eaf1ff", meta="local autonomous"))
        if self.streaming_assistant_text is not None:
            self.append_html(self.bubble("AI", self.rich_text(self.streaming_assistant_text), align="left", bg="#111827", fg="#eaf1ff"))

    def start_streaming_reply(self, initial_text="..."):
        self.streaming_assistant_text = initial_text
        self.render_chat_view()

    def update_streaming_reply(self, chunk: str):
        base = self.streaming_assistant_text or ""
        if base == "...":
            base = ""
        self.streaming_assistant_text = base + chunk
        self.render_chat_view()

    def finish_streaming_reply(self, text: str):
        self.streaming_assistant_text = None
        self.append_assistant_chat(text)

    def fail_streaming_reply(self, error_text: str):
        self.streaming_assistant_text = None
        self.render_chat_view()
        self.append_assistant_chat(error_text)

    def append_user(self, text, save=True):
        self.append_html(self.bubble("You", self.rich_text(text), align="right", bg="#1f2937", fg="#f8fbff", meta="sent"))
        if save:
            self.save_message("user", text)

    def append_assistant_chat(self, text, save=True):
        self.append_html(self.bubble("AI", self.rich_text(text), align="left", bg="#111827", fg="#eaf1ff"))
        if save:
            self.save_message("assistant", text)


    def compact_agent_html(self, text: str) -> str:
        raw = text or ""
        lowered = raw.lower()
        if len(raw) > 6000 or "project_root:" in lowered or "files:" in lowered or "project_index:" in lowered:
            preview = escape(raw[:1200])
            return (
                "<div style='background:rgba(15,23,42,0.6); border:1px solid rgba(99,110,130,0.15); "
                "border-radius:12px; padding:14px 16px'>"
                "<div style='color:#a5b4fc; font-weight:700; font-size:12px; margin-bottom:6px'>"
                "Analysis Complete</div>"
                "<div style='color:#94a3b8; font-size:12px; line-height:1.6'>"
                "Large data analyzed. Use <b style='color:#818cf8'>Files / Editor</b> or "
                "<b style='color:#818cf8'>Search</b> tabs to browse.</div>"
                f"<details style='margin-top:10px; color:#64748b; font-size:11px'>"
                f"<summary style='cursor:pointer; color:#818cf8'>Show preview</summary>"
                f"<pre style='margin-top:6px; padding:10px; background:rgba(0,0,0,0.3); "
                f"border-radius:8px; font-size:11px; color:#94a3b8; overflow-x:auto'>{preview}</pre></details>"
                "</div>"
            )
        if raw.strip().startswith("<"):
            return raw
        return self.rich_text(raw)

    def action_summary(self, title: str, body: str = ""):
        html = (
            "<div style='background:rgba(15,23,42,0.6); border:1px solid rgba(99,110,130,0.12); "
            "border-radius:12px; padding:14px 16px'>"
            f"<div style='color:#22d3ee; font-weight:700; font-size:12px; letter-spacing:0.3px'>"
            f"{escape(title)}</div>"
        )
        if body:
            html += f"<div style='color:#94a3b8; margin-top:6px; font-size:12px; line-height:1.6'>{escape(body)}</div>"
        html += "</div>"
        self.append_agent(html, save=False)


    def append_agent(self, text, save=True):
        display = self.compact_agent_html(text)
        self.append_html(self.bubble("Agent", display, align="left", bg="#111827", fg="#eaf1ff", meta="local autonomous"))
        if save:
            self.save_message("assistant", text)

    def append_thinking(self, text="أفكر وأحلل قبل التنفيذ..."):
        self.append_html(self.thinking_card(text))
        self.set_status(text, busy=True)

    def canned_casual_reply(self, prompt: str) -> str | None:
        text = (prompt or "").strip().lower()
        greeting_prompts = {"هاي", "hi", "hello", "hey", "هلا", "اهلا", "أهلا", "السلام عليكم"}
        thanks_prompts = {"شكرا", "شكرًا", "تسلم", "ميرسي", "thanks", "thank you"}
        identity_prompts = {"مين انت", "انت مين", "اسمك اي", "اسمك ايه", "اسمك إيه", "who are you", "what is your name"}
        if text in greeting_prompts:
            return "أهلا، أقدر أساعدك في إيه؟"
        if text in thanks_prompts:
            return "العفو، تحت أمرك."
        if text in identity_prompts:
            return "أنا Codex Pro، مساعد برمجة ذكي جوه التطبيق للشات، الأوامر، وتشغيل المشاريع بأي لغة برمجة."
        return None

    def save_message(self, role, content):
        if not self.current_chat:
            project_id = self.current_project["id"] if self.current_project else "plain-chat"
            self.current_chat = create_chat(project_id, content[:45] or "Chat")
            self.refresh_chats()
        if self.current_chat:
            self.current_chat["messages"].append({"role": role, "content": content})
            if role == "user" and self.current_chat.get("title") == "New Chat":
                self.current_chat["title"] = content[:50]
            save_chat(self.current_chat)
            self.refresh_chats()

    def normalize_arabic_command(self, text: str) -> str:
        t = text.strip().lower()
        replacements = {
            "شغل": "run", "شغّل": "run", "شغل المشروع": "run", "شغّل المشروع": "run",
            "اشتغل": "run", "ابدأ": "run", "اقفل": "stop", "وقف": "stop", "وقّف": "stop",
            "اختبر": "test", "تست": "test", "راجع": "git", "البورت": "port", "بورت": "port",
            "افتح الملفات": "files", "الملفات": "files", "عدل": "edit", "تعديل": "edit", "فيكس": "fix", "صلح": "fix", "حل": "fix", "ثبت": "packages", "باكدج": "packages"
        }
        return replacements.get(t, "")

    def run_in_terminal(self, command: str, announce: str | None = None):
        cmd = (command or "").strip()
        if not cmd:
            return False
        self.tabs.setCurrentWidget(self.terminal)
        self.terminal.execute_command(cmd)
        if announce:
            self.append_agent(announce, save=False)
        else:
            self.append_agent(f"نفذت الأمر في PowerShell:<pre>{escape(cmd)}</pre>", save=False)
        return True

    def extract_terminal_command(self, prompt: str) -> str:
        text = (prompt or "").strip()
        lowered = text.lower()
        prefixes = ["نفذ ", "شغل الأمر ", "شغّل الأمر ", "run command ", "execute "]
        for prefix in prefixes:
            if lowered.startswith(prefix):
                return text[len(prefix):].strip()
        return ""

    def extract_port_action(self, prompt: str) -> tuple[str, str] | None:
        text = (prompt or "").strip().lower()
        match = re.search(r"\b(\d{2,5})\b", text)
        if not match:
            return None
        port = match.group(1)
        open_words = ["افتح", "فتح", "open", "allow"]
        close_words = ["اقفل", "اغلق", "أغلق", "قفل", "close", "block"]
        if ("port" in text or "بورت" in text or "البورت" in text) and any(word in text for word in open_words):
            cmd = f'netsh advfirewall firewall add rule name="AI Local Open Port {port}" dir=in action=allow protocol=TCP localport={port}'
            note = f"نفذت فتح البورت {port} في PowerShell:<pre>{escape(cmd)}</pre>"
            return cmd, note
        if ("port" in text or "بورت" in text or "البورت" in text) and any(word in text for word in close_words):
            cmd = f'netsh advfirewall firewall delete rule name="AI Local Open Port {port}"'
            note = f"نفذت غلق البورت {port} في PowerShell:<pre>{escape(cmd)}</pre>"
            return cmd, note
        return None

    def handle_quick_command(self, prompt: str) -> bool:
        direct_terminal = self.extract_terminal_command(prompt)
        if direct_terminal:
            return self.run_in_terminal(direct_terminal)

        port_action = self.extract_port_action(prompt)
        if port_action:
            command, note = port_action
            return self.run_in_terminal(command, announce=note)

        cmd = self.normalize_arabic_command(prompt)
        if not cmd:
            return False
        if cmd == "edit":
            self.tabs.setCurrentWidget(self.explorer)
            if self.current_project:
                self.explorer.load_tree()
            self.append_agent("فتحت لك تبويب الملفات. اختار الملف وعدّل واحفظ، أو اكتب: افتح app.py")
            return True
        if cmd == "fix":
            self.fix_automatically()
            return True
        if cmd == "packages":
            self.tabs.setCurrentWidget(self.packages_widget)
            return True
        if cmd == "files":
            self.tabs.setCurrentWidget(self.explorer)
            if self.current_project:
                self.explorer.load_tree()
            return True
        if not self.current_project:
            self.append_agent("اختار مشروع الأول عشان أنفذ أوامر على الملفات. كشات عادي، اسألني براحتك.")
            return True
        if cmd == "run":
            dev_cmd = detect_dev_command(self.current_project["path"])
            if not dev_cmd:
                # Last-resort PHP detection from file list.
                files = list_project_files(self.current_project["path"], max_files=300)
                if "public/index.php" in files:
                    dev_cmd = "php -S localhost:8000 -t public"
            if not dev_cmd:
                self.append_agent("مش لاقي أمر تشغيل تلقائي. هحاول أكتشفه بالـ Agent.")
                return False
            self.tabs.setCurrentWidget(self.dev_server_widget)
            self.dev_server_widget.start_command(dev_cmd)
            self.append_agent(f"شغّلت المشروع:<pre>{escape(dev_cmd)}</pre>تابع Dev Server.")
            return True
        if cmd == "stop":
            self.dev_server_widget.stop()
            self.append_agent("قفلت Dev Server لو كان شغال.")
            return True
        if cmd == "test":
            test_cmd = detect_test_command(self.current_project["path"])
            if not test_cmd:
                self.append_agent("مش لاقي أمر اختبار تلقائي.")
                return True
            code, output = run_command(self.current_project["path"], test_cmd, int(self.settings.get("max_command_seconds", 90)), self.settings.get("blocked_command_fragments", []))
            self.append_agent(f"<pre>$ {escape(test_cmd)}\nexit_code={code}\n{escape(output[:5000])}</pre>")
            return True
        if cmd == "git":
            self.append_agent("<pre>" + escape(git_status(self.current_project["path"])) + "</pre>", save=False)
            self.append_agent("<pre>" + escape(git_diff(self.current_project["path"])[:5000]) + "</pre>")
            return True
        if cmd == "port":
            ps_cmd = "Get-NetTCPConnection -State Listen | Select-Object LocalAddress,LocalPort,OwningProcess | Sort-Object LocalPort"
            code, output = run_command(self.current_project["path"], ps_cmd, int(self.settings.get("max_command_seconds", 90)), self.settings.get("blocked_command_fragments", []))
            self.append_agent(f"<pre>$ {escape(ps_cmd)}\nexit_code={code}\n{escape(output[:5000])}</pre>")
            return True
        return False


    def auto_drive_prompt(self, prompt: str) -> bool:
        """Deterministic supervisor: acts directly for broad Arabic commands without waiting for JSON from the model."""
        if not self.current_project:
            return False

        text = (prompt or "").strip().lower()
        action_words = [
            "نفذ", "شغل", "شغّل", "صلح", "حل", "مشكلة", "خطأ", "error",
            "اقتراحات", "التعديلات", "اعمل", "ظبط", "جهز", "run", "fix", "start"
        ]
        if not any(w in text for w in action_words):
            return False

        root_path = self.current_project["path"]
        files = list_project_files(root_path, max_files=500)
        dev_cmd = detect_dev_command(root_path)
        test_cmd = detect_test_command(root_path)

        self.append_agent(
            "<div style='background:#0f172a; border:1px solid #334155; border-radius:16px; padding:12px'>"
            "<b style='color:#22d3ee'>AutoDrive بدأ</b><br>"
            "هتصرف مباشرة: أقرأ نوع المشروع، أجهّز المطلوب، أتحقق، وأشغّل لو فيه أمر تشغيل."
            "</div>",
            save=False
        )

        # PHP/XAMPP project setup.
        if "public/index.php" in files or "index.php" in files or any(f.endswith(".php") for f in files):
            actions = []

            # Create .env from .env.example if needed.
            if ".env.example" in files and ".env" not in files:
                env_text = read_text_file(root_path, ".env.example", 200000)
                if not env_text.startswith("ERROR:"):
                    write_text_file(root_path, ".env", env_text)
                    actions.append("نسخت .env.example إلى .env")

            # Ensure common storage directories.
            for folder in ["storage", "storage/logs", "storage/audio"]:
                try:
                    Path(root_path, folder).mkdir(parents=True, exist_ok=True)
                    actions.append(f"تأكدت من وجود {folder}")
                except Exception as exc:
                    actions.append(f"تعذر إنشاء {folder}: {exc}")

            # Run PHP lint/verification.
            verify = run_verification(root_path)
            self.append_agent(
                "<b>تحقق PHP</b><pre>" + escape(verify[:5000]) + "</pre>",
                save=False
            )

            if not dev_cmd:
                dev_cmd = "php -S localhost:8000 -t public" if "public/index.php" in files else "php -S localhost:8000"

            # If user asked run/start, start in Dev Server tab.
            if any(w in text for w in ["شغل", "شغّل", "run", "start", "ابدأ"]):
                self.tabs.setCurrentWidget(self.dev_server_widget)
                self.dev_server_widget.start_command(dev_cmd)
                actions.append(f"شغلت Dev Server بالأمر: {dev_cmd}")

            # If user asked suggestions/execute amendments, don't hallucinate; do safe project hardening.
            if any(w in text for w in ["اقتراحات", "التعديلات", "نفذ", "ظبط", "جهز"]):
                # Add basic .gitignore if missing.
                if ".gitignore" not in files:
                    gitignore = "storage/logs/*.jsonl\nstorage/audio/*\n.env\n.DS_Store\nThumbs.db\n"
                    write_text_file(root_path, ".gitignore", gitignore)
                    actions.append("أضفت .gitignore آمن للمشروع")
                # Add README run note if README exists and lacks php command.
                if "README.md" in files:
                    readme = read_text_file(root_path, "README.md", 200000)
                    if "php -S localhost:8000 -t public" not in readme:
                        readme += "\n\n## Local run\n\nRun with:\n\n```powershell\nphp -S localhost:8000 -t public\n```\n\nOpen http://localhost:8000\n"
                        write_text_file(root_path, "README.md", readme)
                        actions.append("حدّثت README بطريقة التشغيل المحلية")
                actions.append("لم أعدل منطق التطبيق بدون سبب محدد؛ اكتفيت بتجهيزات آمنة قابلة للمراجعة")

            diff = git_diff(root_path)
            self.append_agent(
                "<div style='background:#0f172a; border:1px solid #334155; border-radius:16px; padding:12px'>"
                "<b style='color:#a5b4fc'>AutoDrive خلص</b><br>"
                + "<br>".join("• " + escape(a) for a in actions)
                + "</div>",
                save=True
            )
            if diff and not diff.startswith("Git diff failed"):
                self.append_agent("<b>التغييرات للمراجعة</b><pre>" + escape(diff[:5000]) + "</pre>", save=False)
            return True

        # Generic project fallback.
        if dev_cmd and any(w in text for w in ["شغل", "شغّل", "run", "start"]):
            self.tabs.setCurrentWidget(self.dev_server_widget)
            self.dev_server_widget.start_command(dev_cmd)
            self.append_agent(f"شغلت المشروع:<pre>{escape(dev_cmd)}</pre>", save=True)
            return True

        verify = run_verification(root_path)
        self.append_agent("<b>تحقق عام</b><pre>" + escape(verify[:5000]) + "</pre>", save=True)
        return True


    def attach_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Attach files",
            "",
            "All supported files (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.xlsx *.xlsm *.csv *.pdf *.txt *.md *.py *.js *.ts *.php *.json *.html *.css *.log);;All files (*.*)"
        )
        if not paths:
            return

        max_chars = int(self.settings.get("max_attachment_chars", 60000))
        max_img = int(self.settings.get("max_image_bytes", 12000000))
        added = []
        for path in paths:
            item = read_attachment(path, max_chars=max_chars, max_image_bytes=max_img)
            self.attachments.append(item)
            added.append(item.get("name", path))

        self.update_attachment_label()
        self.append_agent("أضفت المرفقات: " + ", ".join(escape(x) for x in added), save=False)

    def update_attachment_label(self):
        if hasattr(self, "attachment_label"):
            if not self.attachments:
                self.attachment_label.setText("")
            else:
                names = [a.get("name", "file") for a in self.attachments[-5:]]
                more = "" if len(self.attachments) <= 5 else f" +{len(self.attachments)-5} more"
                self.attachment_label.setText("Attachments: " + "، ".join(names) + more)
        self.refresh_attachment_previews()

    def refresh_attachment_previews(self):
        if not hasattr(self, "attachment_preview_layout"):
            return
        while self.attachment_preview_layout.count():
            item = self.attachment_preview_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if not self.attachments:
            self.attachment_preview_scroll.hide()
            return
        self.attachment_preview_scroll.show()
        for index, item in enumerate(self.attachments):
            self.attachment_preview_layout.addWidget(self.build_attachment_preview_card(item, index))
        self.attachment_preview_layout.addStretch(1)

    def build_attachment_preview_card(self, item, index: int):
        card = QFrame()
        card.setFixedSize(300, 300)
        card.setStyleSheet(
            "QFrame { background:rgba(15,23,42,0.7); border:1px solid rgba(99,110,130,0.15); border-radius:14px; }"
            "QLabel { border:none; }"
        )

        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        kind = QLabel("Image" if item.get("images") else (item.get("type", "file") or "file").upper())
        kind.setStyleSheet("color:#818cf8; font-size:11px; font-weight:800; letter-spacing:0.5px;")
        remove_btn = QPushButton("×")
        remove_btn.setObjectName("Ghost")
        remove_btn.setFixedSize(30, 30)
        remove_btn.clicked.connect(lambda _=False, i=index: self.remove_attachment(i))
        top.addWidget(kind)
        top.addStretch(1)
        top.addWidget(remove_btn)
        layout.addLayout(top)

        preview = QLabel()
        preview.setFixedSize(280, 180)
        preview.setAlignment(Qt.AlignCenter)
        preview.setWordWrap(True)
        preview.setStyleSheet(
            "background:rgba(7,17,29,0.8); border:1px solid rgba(99,110,130,0.15); "
            "border-radius:10px; color:#94a3b8;"
        )
        path = item.get("path", "")
        if item.get("images") and path:
            pixmap = QPixmap(path)
            if not pixmap.isNull():
                preview.setPixmap(pixmap.scaled(280, 180, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                preview.setText("Image preview unavailable")
        else:
            preview.setText(self.attachment_preview_text(item))
        layout.addWidget(preview, alignment=Qt.AlignCenter)

        name = QLabel(item.get("name", "file"))
        name.setWordWrap(True)
        name.setStyleSheet("color:#e2e8f0; font-weight:700; font-size:12px;")
        layout.addWidget(name)

        details = QLabel(self.attachment_detail_text(item))
        details.setWordWrap(True)
        details.setStyleSheet("color:#64748b; font-size:11px;")
        layout.addWidget(details)
        layout.addStretch(1)
        return card

    def attachment_preview_text(self, item) -> str:
        if item.get("error"):
            return item["error"]
        text = (item.get("text") or "").strip()
        if not text:
            return "No preview available"
        compact = " ".join(text.split())
        return compact[:140] + ("..." if len(compact) > 140 else "")

    def attachment_detail_text(self, item) -> str:
        path = Path(item.get("path", ""))
        try:
            size = path.stat().st_size
            size_text = f"{size / 1024:.1f} KB" if size < 1024 * 1024 else f"{size / (1024 * 1024):.2f} MB"
        except Exception:
            size_text = "Unknown size"
        kind = item.get("type", "file") or "file"
        return f"{kind} • {size_text}"

    def remove_attachment(self, index: int):
        if 0 <= index < len(self.attachments):
            del self.attachments[index]
            self.update_attachment_label()

    def consume_attachments_for_prompt(self, prompt: str):
        items = self.attachments
        self.attachments = []
        self.update_attachment_label()
        if not items:
            return prompt, [], False

        text_context = format_attachments_for_prompt(items)
        images = collect_images(items)
        has_images = bool(images)
        return prompt + text_context, images, has_images


    def send_plain_chat(self, prompt: str, images=None, use_vision=False):
        canned = self.canned_casual_reply(prompt) if not images else None
        if canned:
            self.set_status("Ready")
            self.append_assistant_chat(canned)
            self.handle_completed_response(canned)
            return
        thinking_text = "تم رفع الصورة، جاري تحليلها الآن..." if images else "يفكر الآن..."
        self.set_status(thinking_text, busy=True)
        messages = self.plain_chat_messages()
        # Ensure current prompt includes attachment text even if the saved chat only contains the short visible prompt.
        if messages and messages[-1].get("role") == "user":
            messages[-1]["content"] = prompt
        else:
            messages.append({"role": "user", "content": prompt})
        if images:
            messages[-1]["images"] = images
        model_override = self.settings.get("vision_model", "qwen2.5vl:7b") if use_vision else self.settings.get("chat_model") or None
        live_response = bool(self.settings.get("live_response", True))
        if live_response:
            self.start_streaming_reply("...")
        else:
            self.append_html(self.chat_thinking_card(thinking_text))
        self.worker = PlainChatWorker(self.make_client(), messages, model_override=model_override, enable_stream=live_response)
        if live_response:
            self.worker.chunk.connect(self.update_streaming_reply)
            self.worker.final.connect(self.on_plain_chat_final_stream)
            self.worker.failed.connect(self.on_plain_chat_failed)
        else:
            self.worker.final.connect(self.on_plain_chat_final)
            self.worker.failed.connect(self.on_plain_chat_failed)
        self.worker.start()

    def open_file_in_editor(self, rel_path: str):
        if hasattr(self, "explorer"):
            self.tabs.setCurrentWidget(self.explorer)
            # Ensure tree loaded, then open directly in editor.
            root = self.get_project_path()
            if root:
                content = read_text_file(root, rel_path, 500000)
                if not content.startswith("ERROR:"):
                    self.explorer.current_file = rel_path
                    self.explorer.file_label.setText(rel_path)
                    self.explorer.editor.setPlainText(content)
                    self.append_agent(f"فتحت الملف: <pre>{escape(rel_path)}</pre>", save=False)
                else:
                    self.append_agent(content, save=False)

    def looks_like_file_reference(self, value: str) -> bool:
        rel = (value or "").strip().lower()
        if not rel:
            return False
        blocked_prefixes = ("port ", "بورت ", "البورت ", "http://", "https://", "localhost", "127.0.0.1")
        if rel.startswith(blocked_prefixes):
            return False
        if rel.isdigit():
            return False
        file_markers = ["/", "\\", ".", "_", "-"]
        file_exts = (
            ".py", ".js", ".ts", ".tsx", ".jsx", ".php", ".html", ".css", ".json", ".md",
            ".txt", ".yml", ".yaml", ".xml", ".env", ".ini", ".sql", ".sh", ".bat"
        )
        if any(rel.endswith(ext) for ext in file_exts):
            return True
        if any(marker in rel for marker in file_markers):
            return True
        words = rel.split()
        if len(words) == 1 and re.fullmatch(r"[a-z0-9\u0600-\u06ff]+", words[0]):
            return False
        return False

    def maybe_open_file_command(self, prompt: str) -> bool:
        t = prompt.strip()
        for prefix in ["افتح ", "open "]:
            if t.lower().startswith(prefix):
                rel = t[len(prefix):].strip()
                if rel and self.looks_like_file_reference(rel):
                    self.open_file_in_editor(rel)
                    return True
        return False

    def extract_project_name(self, prompt: str) -> str:
        text = (prompt or "").strip()
        quoted = re.search(r'["\']([^"\']{3,80})["\']', text)
        if quoted:
            return quoted.group(1).strip()
        named = re.search(r"(?:اسم(?:ه| المشروع)?|called|name(?:d)?)\s+([A-Za-z0-9_\-\s\u0600-\u06FF]{3,80})", text, flags=re.I)
        if named:
            return named.group(1).strip()
        words = re.findall(r"[A-Za-z0-9\u0600-\u06FF]+", text)
        filtered = [
            w for w in words
            if w.lower() not in {
                "اعمل", "انشئ", "أنشئ", "سوي", "سو", "create", "make", "build",
                "project", "مشروع", "ويب", "موقع", "flask", "python", "احترافي",
                "جديد", "لي", "ليا", "ليّ", "app", "application"
            }
        ]
        return "-".join(filtered[:4]) if filtered else "new-project"

    def looks_like_project_creation_request(self, prompt: str) -> bool:
        lowered = (prompt or "").strip().lower()
        create_tokens = [
            "create", "make", "build", "generate", "scaffold",
            "انشئ", "أنشئ", "اعمل", "سوي", "سو", "ابني", "ابنى", "اعمللي", "اعمل لي"
        ]
        project_tokens = [
            "project", "app", "website", "site", "dashboard", "landing", "portfolio",
            "مشروع", "تطبيق", "موقع", "ويب", "لوحة", "صفحة", "متجر"
        ]
        return any(token in lowered for token in create_tokens) and any(token in lowered for token in project_tokens)

    def create_project_from_prompt(self, prompt: str) -> bool:
        text = (prompt or "").strip()
        lowered = text.lower()
        wants_create = self.looks_like_project_creation_request(text)
        wants_project = wants_create
        if wants_create and wants_project:
            project_name = self.extract_project_name(text)
            template = "python"
            if any(token in lowered for token in ["flask", "web", "website", "site", "landing", "dashboard", "html", "css", "ويب", "موقع", "واجهة", "متجر", "page"]):
                template = "flask"
            generated_root = Path.cwd() / "generated_projects"
            info = scaffold_project(str(generated_root), project_name, template=template)
            project = add_project(info["path"])
            self.refresh_projects()
            self.select_project_by_id(project["id"])
            self.current_chat = create_chat(project["id"], f"Build {project['name']}")
            self.refresh_chats()
            self.append_agent(
                "<b>تم إنشاء مشروع جديد بنجاح.</b>"
                f"<br>الاسم: <b>{escape(project['name'])}</b>"
                f"<br>المسار: <pre>{escape(info['path'])}</pre>"
                f"<br>أمر التشغيل: <pre>{escape(info['dev_command'])}</pre>"
                + (f"<br>رابط الفتح بعد التشغيل: <a href='{info['url']}'>{info['url']}</a>" if info.get("url") else "")
            )
            if info.get("install_command"):
                install_code, install_out = run_command(
                    info["path"],
                    info["install_command"],
                    int(self.settings.get("max_command_seconds", 90)),
                    self.settings.get("blocked_command_fragments", [])
                )
                self.append_agent(
                    f"<b>تجهيز المشروع</b><pre>$ {escape(info['install_command'])}\nexit_code={install_code}\n{escape(install_out[:5000])}</pre>",
                    save=False
                )
            self.tabs.setCurrentWidget(self.dev_server_widget)
            self.dev_server_widget.start_command(info["dev_command"])
            self.append_agent("أشغّل المشروع الآن وأستخدم كل الصلاحيات المتاحة لإصلاح أي مشكلة تظهر تلقائيًا.")
            self.run_solver_prompt(
                "راجع المشروع الذي أنشأته الآن، ثبّت أي نواقص، شغّل السيرفر، أصلح أي خطأ، وتحقق أن التشغيل نجح ثم لخص النتيجة مع مسار المشروع والرابط المحلي."
            )
            return True
        if "flask" in lowered and ("اعمل" in text or "انشئ" in text or "create" in lowered):
            if not self.current_project:
                generated_root = Path.cwd() / "generated_projects"
                info = scaffold_project(str(generated_root), self.extract_project_name(text), template="flask")
                project = add_project(info["path"])
                self.refresh_projects()
                self.select_project_by_id(project["id"])
                self.append_agent(f"تم إنشاء مشروع Flask جديد في:<pre>{escape(info['path'])}</pre>")
                return True
            result = create_flask_app(self.current_project["path"])
            self.explorer.load_tree()
            self.append_agent(result)
            return True
        return False

    def fix_automatically(self):
        if not self.current_project:
            self.append_agent("اختار مشروع الأول.")
            return
        self.input.setText("شغّل المشروع بأمر التشغيل المكتشف، لو PHP استخدم php -S localhost:8000 -t public، اقرأ أي خطأ، أصلحه، وثبّت أي مكتبات ناقصة ثم تحقق")
        self.send()


    def is_casual_chat(self, prompt: str) -> bool:
        text = (prompt or "").strip().lower()
        if not text:
            return True

        # Explicit project/action words should go to the agent.
        force_words = self.settings.get("force_agent_words", [])
        if any(w.lower() in text for w in force_words):
            return False

        casual_exact = {
            "هاي", "hi", "hello", "hey", "هلا", "اهلا", "أهلا", "ازيك",
            "عامل ايه", "عامل إيه", "السلام عليكم", "صباح الخير", "مساء الخير",
            "تمام", "شكرا", "تسلم", "مين انت", "انت مين"
        }
        if text in {x.lower() for x in casual_exact}:
            return True

        # Short messages without action verbs are chat.
        if len(text) <= 25 and not any(ch in text for ch in ["/", "\\", ".", ":", ";"]):
            return True

        chat_starters = [
            "اشرح", "يعني ايه", "ما معنى", "ايه الفرق", "قل لي", "قول لي",
            "اكتبلي رسالة", "ترجم", "لخص", "فكرة", "نصيحة"
        ]
        if any(text.startswith(s) for s in chat_starters):
            return True

        return False

    def should_use_agent_for_prompt(self, prompt: str) -> bool:
        if self.agent_mode_toggle.isChecked():
            if self.canned_casual_reply(prompt):
                return False
            return True
        if not self.settings.get("smart_intent_router", True):
            return bool(self.current_project)
        return not self.is_casual_chat(prompt)


    def run_solver_prompt(self, prompt: str):
        if not prompt:
            prompt = "شغل المشروع، شوف الأخطاء، افتح الملفات المتعلقة، صلح، قارن، وجرب تاني لحد ما يشتغل"
        self.input.setText(prompt)
        self.send()

    def send(self, skip_user_append: bool = False):
        self.stop_requested = False
        prompt = self.input.text().strip()
        if not prompt and not self.attachments:
            return
        if not prompt:
            prompt = "اقرأ المرفقات واشرح محتواها"
        self.input.clear()
        self.pending_command = None

        prompt_with_attachments, images, use_vision = self.consume_attachments_for_prompt(prompt)

        if not skip_user_append:
            self.append_user(prompt)
        if self.maybe_open_file_command(prompt):
            return
        if self.create_project_from_prompt(prompt_with_attachments):
            return
        if self.handle_quick_command(prompt):
            return

        if self.auto_drive_prompt(prompt_with_attachments):
            return

        # Smart router: casual messages stay normal chat even when a project is selected.
        if not self.current_project or not self.should_use_agent_for_prompt(prompt):
            self.send_plain_chat(prompt_with_attachments, images=images, use_vision=use_vision)
            return

        self.ensure_agent_for_current_chat()
        self.append_thinking("أبدأ Solver: أجرب، أقارن، أصلح، وأتحقق...")
        self.worker = AgentWorker(self.agent, self.settings, prompt_with_attachments)
        self.worker.log.connect(lambda html: self.append_agent(html, save=False))
        self.worker.final.connect(self.on_final)
        self.worker.pending.connect(self.on_pending)
        self.worker.memory.connect(self.on_memory)
        self.worker.failed.connect(lambda e: (self.set_status("Error"), self.append_agent("ERROR: " + str(e))))
        self.worker.start()

    def on_memory(self, text):
        if self.current_project:
            append_memory(self.current_project["id"], "- " + text)
            self.memory_widget.load()

    def on_final(self, text):
        self.set_status("Done")
        self.append_agent(text)
        self.handle_completed_response(text)
        if self.current_project:
            self.explorer.load_tree()

    def on_pending(self, command):
        self.set_status("Waiting for approval")
        self.pending_command = command
        self.append_agent(f"<b>Pending command:</b><pre>{escape(command)}</pre>")

    def run_pending(self):
        if not self.pending_command:
            QMessageBox.information(self, "No pending", "لا يوجد أمر منتظر.")
            return
        command = self.pending_command
        code, output = run_command(self.current_project["path"], command, int(self.settings.get("max_command_seconds", 90)), self.settings.get("blocked_command_fragments", []))
        obs = f"$ {command}\nexit_code={code}\n{output}"
        self.append_agent("<pre>" + escape(obs[:5000]) + "</pre>", save=False)
        self.pending_command = None
        try:
            action = self.agent.observe(obs)
            self.worker = AgentWorker(self.agent, self.settings, "continue")
            self.worker.loop_from_action(action)
        except Exception as exc:
            self.append_agent("ERROR: " + str(exc))

    def reload_config(self):
        self.settings = load_settings()
        self.model_label.setText(f"Model: {self.settings.get('model')}")
        self.auto_mode.setChecked(bool(self.settings.get("autonomous_mode", True)))
        self.voice_live_enabled = bool(self.settings.get("voice_live_enabled", False))
        self.refresh_live_voice_button()
        self.prepare_voice_model_in_background()
        if self.current_project:
            self.ensure_agent_for_current_chat(force_reset=True)
        self.append_system("Config reloaded.")

    def toggle_auto_mode(self):
        self.settings["autonomous_mode"] = bool(self.auto_mode.isChecked())
        self.settings["require_confirmation_for_shell"] = not self.settings["autonomous_mode"]
        save_settings(self.settings)


def main():
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
