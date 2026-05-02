\
import os
import difflib
import subprocess
import tempfile
import re
from pathlib import Path
from typing import List, Tuple, Dict
import sys


TEXT_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".md", ".txt", ".html",
    ".css", ".scss", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".java", ".cs",
    ".go", ".rs", ".php", ".rb", ".sql", ".sh", ".bat", ".ps1", ".env", ".vue",
    ".svelte", ".xml", ".gradle"
}

IGNORED_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build",
    ".next", ".turbo", ".cache", "coverage", ".idea", ".vscode"
}

COMMON_XAMPP_ROOTS = [
    r"C:\xampp",
    r"D:\xampp",
    r"E:\xampp",
]


def list_project_files(project_root: str, max_files: int = 1200) -> List[str]:
    root = Path(project_root)
    result: List[str] = []
    if not root.exists():
        return result
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        for name in filenames:
            path = Path(dirpath) / name
            try:
                rel = path.relative_to(root).as_posix()
            except Exception:
                continue
            result.append(rel)
            if len(result) >= max_files:
                return result
    return result


def safe_target(project_root: str, rel_path: str) -> Path:
    root = Path(project_root).resolve()
    target = (root / rel_path).resolve()
    if root not in target.parents and root != target:
        raise ValueError("path outside project root")
    return target


def read_text_file(project_root: str, rel_path: str, max_chars: int = 26000) -> str:
    try:
        target = safe_target(project_root, rel_path)
    except Exception:
        return "ERROR: path outside project root."
    if not target.exists() or not target.is_file():
        return "ERROR: file does not exist."
    if target.suffix.lower() not in TEXT_EXTENSIONS and target.name.lower() not in {"dockerfile", "makefile"}:
        return "ERROR: unsupported or binary file."
    content = target.read_text(encoding="utf-8", errors="replace")
    if len(content) > max_chars:
        content = content[:max_chars] + "\n...[truncated]..."
    return content


def write_text_file(project_root: str, rel_path: str, content: str) -> str:
    try:
        target = safe_target(project_root, rel_path)
    except Exception:
        return "ERROR: path outside project root."
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"OK: wrote {rel_path}"


def diff_for_write(project_root: str, rel_path: str, new_content: str) -> str:
    try:
        target = safe_target(project_root, rel_path)
    except Exception:
        return "ERROR: path outside project root."
    old = ""
    if target.exists():
        old = target.read_text(encoding="utf-8", errors="replace")
    return "".join(difflib.unified_diff(
        old.splitlines(True),
        new_content.splitlines(True),
        fromfile=f"a/{rel_path}",
        tofile=f"b/{rel_path}"
    ))


def apply_unified_patch(project_root: str, patch_text: str) -> Tuple[int, str]:
    root = Path(project_root).resolve()
    with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", suffix=".patch") as f:
        f.write(patch_text)
        patch_path = f.name
    try:
        return run_command(str(root), f'git apply "{patch_path}"', 30, [])
    finally:
        try:
            os.unlink(patch_path)
        except Exception:
            pass


def search_text(project_root: str, query: str, max_results: int = 80) -> str:
    root = Path(project_root)
    results = []
    q = query.lower()
    for rel in list_project_files(project_root, max_files=1800):
        path = root / rel
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for i, line in enumerate(text.splitlines(), start=1):
            if q in line.lower():
                results.append(f"{rel}:{i}: {line[:300]}")
                if len(results) >= max_results:
                    return "\n".join(results)
    return "\n".join(results) if results else "No matches."


def build_project_index(project_root: str) -> str:
    lines = []
    files = list_project_files(project_root, max_files=2500)
    lines.append(f"Total indexed files: {len(files)}")
    by_ext: Dict[str, int] = {}
    for rel in files:
        ext = Path(rel).suffix.lower() or "(no ext)"
        by_ext[ext] = by_ext.get(ext, 0) + 1
    lines.append("Extensions:")
    for ext, count in sorted(by_ext.items(), key=lambda x: x[1], reverse=True)[:30]:
        lines.append(f"- {ext}: {count}")
    lines.append("\nFiles:")
    lines.extend(files[:1200])
    return "\n".join(lines)


def command_risk(command: str, blocked_fragments: List[str], safe_readonly_commands: List[str]) -> str:
    low = command.lower().strip()
    for frag in blocked_fragments:
        if frag.lower() in low:
            return "blocked"
    if not low:
        return "blocked"

    for safe in safe_readonly_commands:
        if low == safe.lower() or low.startswith(safe.lower() + " "):
            if not any(x in low for x in [">", "&&", ";", "|", "`"]):
                return "safe"

    first = low.split()[0]
    safe_first = {cmd.split()[0].lower() for cmd in safe_readonly_commands}
    if first in safe_first and not any(x in low for x in [">", "&&", ";", "|", "`"]):
        return "safe"
    return "needs_confirmation"


def run_command(project_root: str, command: str, timeout: int, blocked_fragments: List[str]) -> Tuple[int, str]:
    low = command.lower().strip()
    for frag in blocked_fragments:
        if frag.lower() in low:
            return 126, f"Blocked command for safety: {frag}"

    root = Path(project_root).resolve()
    if not root.exists() or not root.is_dir():
        return 1, "Invalid project root."

    try:
        if sys.platform.startswith("win"):
            completed = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                cwd=str(root),
                shell=False,
                text=True,
                capture_output=True,
                timeout=timeout
            )
        else:
            completed = subprocess.run(
                command,
                cwd=str(root),
                shell=True,
                text=True,
                capture_output=True,
                timeout=timeout
            )
        out = ""
        if completed.stdout:
            out += completed.stdout
        if completed.stderr:
            out += "\n[stderr]\n" + completed.stderr
        if len(out) > 60000:
            out = out[:60000] + "\n...[output truncated]..."
        return completed.returncode, out.strip()
    except subprocess.TimeoutExpired:
        return 124, f"Command timed out after {timeout} seconds."
    except Exception as exc:
        return 1, f"Command failed: {exc}"


def git_status(project_root: str) -> str:
    code, out = run_command(project_root, "git status --short --branch", 20, [])
    return out if code == 0 else f"Git status failed:\n{out}"


def git_diff(project_root: str) -> str:
    code, out = run_command(project_root, "git diff -- .", 30, [])
    return out if code == 0 else f"Git diff failed:\n{out}"


def git_log(project_root: str) -> str:
    code, out = run_command(project_root, "git log --oneline -30", 20, [])
    return out if code == 0 else f"Git log failed:\n{out}"


def git_branch(project_root: str) -> str:
    code, out = run_command(project_root, "git branch --show-current", 20, [])
    return out if code == 0 else f"Git branch failed:\n{out}"


def git_revert_file(project_root: str, rel_path: str) -> str:
    if not rel_path.strip():
        return "No file path provided."
    code, out = run_command(project_root, f'git checkout -- "{rel_path}"', 20, [])
    return "Reverted " + rel_path if code == 0 else out


def git_commit(project_root: str, message: str) -> str:
    msg = message.replace('"', "'").strip() or "AI Local changes"
    code1, out1 = run_command(project_root, "git add .", 30, [])
    if code1 != 0:
        return out1
    code2, out2 = run_command(project_root, f'git commit -m "{msg}"', 40, [])
    return out2


def detect_test_command(project_root: str) -> str:
    root = Path(project_root)

    if (root / "composer.json").exists():
        text = (root / "composer.json").read_text(encoding="utf-8", errors="replace")
        if "phpunit" in text.lower():
            if (root / "vendor" / "bin" / "phpunit").exists():
                return "php vendor/bin/phpunit"
            return "vendor\\bin\\phpunit"
        if '"test"' in text:
            return "composer test"

    if (root / "phpunit.xml").exists() or (root / "phpunit.xml.dist").exists():
        return "php vendor/bin/phpunit"

    if (root / "package.json").exists():
        text = (root / "package.json").read_text(encoding="utf-8", errors="replace")
        if '"test"' in text:
            return "npm test"
        if '"dev"' in text:
            return "npm run build"

    if (root / "pytest.ini").exists() or (root / "pyproject.toml").exists() or any(root.glob("test*.py")):
        return "python -m pytest"
    if (root / "manage.py").exists():
        return "python manage.py test"
    if (root / "pom.xml").exists():
        return "mvn test"
    if (root / "gradlew").exists():
        return "./gradlew test"
    return ""


def detect_dev_command(project_root: str) -> str:
    root = Path(project_root)

    # PHP projects, especially XAMPP htdocs projects.
    if (root / "public" / "index.php").exists():
        return "php -S localhost:8000 -t public"
    if (root / "index.php").exists():
        return "php -S localhost:8000"
    if (root / "artisan").exists():
        return "php artisan serve --host=127.0.0.1 --port=8000"

    if (root / "composer.json").exists():
        # Generic PHP fallback.
        if (root / "public").exists():
            return "php -S localhost:8000 -t public"
        return "php -S localhost:8000"

    if (root / "package.json").exists():
        text = (root / "package.json").read_text(encoding="utf-8", errors="replace")
        if '"dev"' in text:
            return "npm run dev"
        if '"start"' in text:
            return "npm start"

    if (root / "manage.py").exists():
        return "python manage.py runserver"
    if (root / "app.py").exists():
        return "python app.py"
    return ""


def docker_run_command(project_root: str, command: str) -> str:
    # Requires Docker installed. Mounts project read-write in /workspace.
    safe = command.replace('"', '\\"')
    docker_cmd = f'docker run --rm -v "{Path(project_root).resolve()}:/workspace" -w /workspace python:3.11-slim bash -lc "{safe}"'
    code, out = run_command(project_root, docker_cmd, 300, [])
    return out if code == 0 else f"Docker command failed with code {code}:\n{out}"


def file_tree(project_root: str, max_files: int = 1400) -> str:
    files = list_project_files(project_root, max_files=max_files)
    return "\n".join(files)


def create_backup(project_root: str) -> str:
    import shutil, time
    root = Path(project_root).resolve()
    backup_dir = root.parent / f"{root.name}_backup_{int(time.time())}"
    ignore = shutil.ignore_patterns(".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build")
    shutil.copytree(root, backup_dir, ignore=ignore)
    return str(backup_dir)


def restore_backup(project_root: str, backup_path: str) -> str:
    import shutil
    root = Path(project_root).resolve()
    backup = Path(backup_path).resolve()
    if not backup.exists() or not backup.is_dir():
        return "Backup not found."
    for item in root.iterdir():
        if item.name == ".git":
            continue
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()
    for item in backup.iterdir():
        dest = root / item.name
        if item.is_dir():
            shutil.copytree(item, dest)
        else:
            shutil.copy2(item, dest)
    return f"Restored from {backup}"


def kill_process_on_port(project_root: str, port: str) -> str:
    safe_port = "".join(ch for ch in str(port) if ch.isdigit())
    if not safe_port:
        return "Invalid port."
    cmd = (
        "$p=(Get-NetTCPConnection -LocalPort " + safe_port + " -ErrorAction SilentlyContinue | "
        "Select-Object -First 1 -ExpandProperty OwningProcess); "
        "if ($p) { Stop-Process -Id $p -Force; Write-Output ('Killed PID ' + $p + ' on port " + safe_port + "') } "
        "else { Write-Output 'No process found on port " + safe_port + "' }"
    )
    code, out = run_command(project_root, cmd, 30, [])
    return out



def list_ports(project_root: str) -> str:
    cmd = "Get-NetTCPConnection -State Listen | Select-Object LocalAddress,LocalPort,OwningProcess | Sort-Object LocalPort"
    code, out = run_command(project_root, cmd, 30, [])
    return out


def install_missing_package(project_root: str, package: str) -> str:
    root = Path(project_root)
    if (root / "package.json").exists():
        cmd = f"npm install {package}"
    else:
        cmd = f"pip install {package}"
    code, out = run_command(project_root, cmd, 240, [])
    return f"$ {cmd}\nexit_code={code}\n{out}"


def run_system_command(command: str, timeout: int = 60) -> Tuple[int, str]:
    return run_command(str(Path.cwd()), command, timeout, [])


def detect_xampp_root() -> str:
    for path in COMMON_XAMPP_ROOTS:
        root = Path(path)
        if (root / "apache").exists() and (root / "mysql").exists():
            return str(root)
    return ""


def apache_vhosts_path(xampp_root: str = "") -> str:
    root = Path(xampp_root or detect_xampp_root())
    return str(root / "apache" / "conf" / "extra" / "httpd-vhosts.conf") if root.exists() else ""


def apache_httpd_conf_path(xampp_root: str = "") -> str:
    root = Path(xampp_root or detect_xampp_root())
    return str(root / "apache" / "conf" / "httpd.conf") if root.exists() else ""


def windows_hosts_path() -> str:
    return str(Path(r"C:\Windows\System32\drivers\etc\hosts"))


def read_any_text_file(path: str, max_chars: int = 120000) -> str:
    try:
        target = Path(path)
        if not target.exists() or not target.is_file():
            return "ERROR: file does not exist."
        content = target.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            content = content[:max_chars] + "\n...[truncated]..."
        return content
    except Exception as exc:
        return f"ERROR: {exc}"


def write_any_text_file(path: str, content: str) -> str:
    try:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"OK: wrote {target}"
    except Exception as exc:
        return f"ERROR: {exc}"


def xampp_shell(command: str, timeout: int = 120) -> str:
    root = detect_xampp_root()
    if not root:
        return "XAMPP root not found."
    code, out = run_command(root, command, timeout, [])
    return f"$ {command}\nexit_code={code}\n{out}"


def xampp_control(service: str, action: str) -> str:
    root = detect_xampp_root()
    if not root:
        return "XAMPP root not found."
    svc = service.lower().strip()
    act = action.lower().strip()
    if svc not in {"apache", "mysql"} or act not in {"start", "stop"}:
        return "Invalid service or action."
    exe = Path(root) / f"{svc}_{act}.bat"
    if not exe.exists():
        return f"Command file not found: {exe}"
    code, out = run_command(root, f'& "{exe}"', 120, [])
    return f"$ {exe.name}\nexit_code={code}\n{out}"


def xampp_status() -> str:
    root = detect_xampp_root()
    if not root:
        return "XAMPP root not found."
    commands = [
        ('Apache', "Get-Process httpd -ErrorAction SilentlyContinue | Select-Object Id, ProcessName, Path | Format-Table -AutoSize"),
        ('MySQL', "Get-Process mysqld -ErrorAction SilentlyContinue | Select-Object Id, ProcessName, Path | Format-Table -AutoSize"),
    ]
    parts = [f"XAMPP_ROOT={root}"]
    for label, cmd in commands:
        code, out = run_command(root, cmd, 30, [])
        parts.append(f"\n[{label}]\nexit_code={code}\n{out or 'Not running.'}")
    return "\n".join(parts)


def mysql_query(query: str, database: str = "", user: str = "root", password: str = "", timeout: int = 60) -> str:
    root = detect_xampp_root()
    if not root:
        return "XAMPP root not found."
    mysql_exe = Path(root) / "mysql" / "bin" / "mysql.exe"
    if not mysql_exe.exists():
        return "mysql.exe not found in XAMPP."
    db_part = f' "{database}"' if database.strip() else ""
    pwd_part = f" -p{password}" if password else ""
    safe_query = query.replace('"', '\\"')
    cmd = f'& "{mysql_exe}" -u {user}{pwd_part}{db_part} -e "{safe_query}"'
    code, out = run_command(root, cmd, timeout, [])
    return f"$ mysql -u {user}{db_part} -e ...\nexit_code={code}\n{out}"


def create_flask_app(project_root: str) -> str:
    root = Path(project_root)
    (root / "app.py").write_text("""from flask import Flask\n\napp = Flask(__name__)\n\n@app.route('/')\ndef home():\n    return 'Hello from AI Local Flask app!'\n\nif __name__ == '__main__':\n    app.run(debug=True, host='0.0.0.0', port=5000)\n""", encoding="utf-8")
    (root / "requirements.txt").write_text("flask\n", encoding="utf-8")
    return "Created app.py and requirements.txt"


def slugify_project_name(name: str) -> str:
    cleaned = re.sub(r"[^\w\s-]", "", (name or "").strip(), flags=re.UNICODE)
    cleaned = re.sub(r"[\s_]+", "-", cleaned).strip("-").lower()
    return cleaned or "new-project"


def scaffold_project(base_dir: str, name: str, template: str = "flask") -> Dict[str, str]:
    root = Path(base_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    project_name = slugify_project_name(name)
    project_path = root / project_name
    suffix = 2
    while project_path.exists():
        project_path = root / f"{project_name}-{suffix}"
        suffix += 1
    project_path.mkdir(parents=True, exist_ok=False)

    if template == "flask":
        (project_path / "templates").mkdir(parents=True, exist_ok=True)
        (project_path / "static").mkdir(parents=True, exist_ok=True)
        (project_path / "app.py").write_text(
            """from flask import Flask, render_template

app = Flask(__name__)


@app.route("/")
def home():
    return render_template("index.html")


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
""",
            encoding="utf-8",
        )
        (project_path / "requirements.txt").write_text("flask\n", encoding="utf-8")
        (project_path / "templates" / "index.html").write_text(
            """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>AI Local Project</title>
  <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
</head>
<body>
  <main class="shell">
    <section class="hero">
      <span class="eyebrow">Generated locally</span>
      <h1>Professional starter project</h1>
      <p>Clean Flask starter with a polished landing page, organized folders, and room to grow.</p>
      <div class="actions">
        <a href="#" class="button primary">Explore</a>
        <a href="#" class="button secondary">Documentation</a>
      </div>
    </section>
  </main>
</body>
</html>
""",
            encoding="utf-8",
        )
        (project_path / "static" / "style.css").write_text(
            """:root {
  --bg: #0b1020;
  --panel: #121a2b;
  --line: #24324a;
  --text: #eef2ff;
  --muted: #9aa8c7;
  --accent: #5b7cff;
  --accent-2: #7c3aed;
}

* { box-sizing: border-box; }
body {
  margin: 0;
  min-height: 100vh;
  font-family: "Segoe UI", Arial, sans-serif;
  color: var(--text);
  background:
    radial-gradient(circle at top, rgba(91, 124, 255, 0.20), transparent 35%),
    linear-gradient(180deg, #0b1020 0%, #090d16 100%);
}
.shell {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 32px;
}
.hero {
  width: min(760px, 100%);
  background: rgba(18, 26, 43, 0.88);
  border: 1px solid var(--line);
  border-radius: 28px;
  padding: 40px;
  box-shadow: 0 30px 80px rgba(0, 0, 0, 0.28);
}
.eyebrow {
  display: inline-block;
  margin-bottom: 14px;
  color: #c6d0ff;
  font-size: 13px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
h1 {
  margin: 0 0 14px;
  font-size: clamp(36px, 7vw, 64px);
  line-height: 0.95;
}
p {
  margin: 0;
  max-width: 56ch;
  color: var(--muted);
  font-size: 18px;
  line-height: 1.8;
}
.actions {
  display: flex;
  gap: 14px;
  margin-top: 28px;
  flex-wrap: wrap;
}
.button {
  text-decoration: none;
  border-radius: 999px;
  padding: 13px 20px;
  font-weight: 700;
}
.button.primary {
  background: linear-gradient(135deg, var(--accent), var(--accent-2));
  color: white;
}
.button.secondary {
  color: var(--text);
  border: 1px solid var(--line);
  background: rgba(255, 255, 255, 0.02);
}
""",
            encoding="utf-8",
        )
        (project_path / "README.md").write_text(
            f"# {name}\n\nGenerated by AI Local Desktop.\n\n## Run\n\n```powershell\npip install -r requirements.txt\npython app.py\n```\n",
            encoding="utf-8",
        )
        return {
            "template": "flask",
            "path": str(project_path),
            "name": project_path.name,
            "dev_command": "python app.py",
            "install_command": "pip install -r requirements.txt",
            "url": "http://127.0.0.1:5000",
        }

    (project_path / "main.py").write_text(
        """def main():
    print("Hello from your new AI Local Python project.")


if __name__ == "__main__":
    main()
""",
        encoding="utf-8",
    )
    (project_path / "README.md").write_text(
        f"# {name}\n\nGenerated by AI Local Desktop.\n\n## Run\n\n```powershell\npython main.py\n```\n",
        encoding="utf-8",
    )
    return {
        "template": "python",
        "path": str(project_path),
        "name": project_path.name,
        "dev_command": "python main.py",
        "install_command": "",
        "url": "",
    }


def extract_traceback_locations(output: str) -> str:
    import re
    matches = []
    # Python traceback: File "path", line N
    for path, line in re.findall(r'File "([^"]+)", line (\d+)', output or ""):
        matches.append(f"{path}:{line}")
    # JS/TS style: at ... (path:line:col)
    for path, line, col in re.findall(r'\(([^()]+?):(\d+):(\d+)\)', output or ""):
        matches.append(f"{path}:{line}:{col}")
    # Generic path:line
    for path, line in re.findall(r'([A-Za-z0-9_./\\\\-]+\\.(?:py|js|ts|tsx|jsx|java|cs|go|rs|php|rb)):(\d+)', output or ""):
        matches.append(f"{path}:{line}")
    seen = []
    for m in matches:
        if m not in seen:
            seen.append(m)
    return "\n".join(seen[:20]) if seen else "No traceback locations found."


def read_traceback_files(project_root: str, output: str, radius: int = 35) -> str:
    import re
    root = Path(project_root).resolve()
    locations = extract_traceback_locations(output).splitlines()
    chunks = []
    for loc in locations[:8]:
        parts = loc.replace("\\\\", "/").split(":")
        if len(parts) < 2:
            continue
        raw_path, line_s = parts[0], parts[1]
        try:
            line_no = int(line_s)
        except Exception:
            continue
        p = Path(raw_path)
        if p.is_absolute():
            try:
                rel = p.resolve().relative_to(root).as_posix()
            except Exception:
                continue
        else:
            rel = raw_path
        text = read_text_file(project_root, rel, 120000)
        if text.startswith("ERROR:"):
            continue
        lines = text.splitlines()
        start = max(1, line_no - radius)
        end = min(len(lines), line_no + radius)
        numbered = []
        for i in range(start, end + 1):
            marker = ">>" if i == line_no else "  "
            numbered.append(f"{marker} {i}: {lines[i-1]}")
        chunks.append(f"--- TRACEBACK CONTEXT {rel}:{line_no} ---\n" + "\n".join(numbered))
    return "\n\n".join(chunks) if chunks else "No readable traceback files."


def compare_outputs(before: str, after: str) -> str:
    import difflib
    return "".join(difflib.unified_diff(
        (before or "").splitlines(True),
        (after or "").splitlines(True),
        fromfile="before",
        tofile="after"
    ))[:50000]


def php_lint_project(project_root: str) -> str:
    root = Path(project_root)
    php_files = []
    for p in root.rglob("*.php"):
        if any(part in IGNORED_DIRS for part in p.parts):
            continue
        php_files.append(p)
        if len(php_files) >= 80:
            break

    if not php_files:
        return "No PHP files found."

    outputs = []
    failed = 0
    for p in php_files:
        rel = p.relative_to(root).as_posix()
        code, out = run_command(project_root, f'php -l "{rel}"', 30, [])
        if code != 0:
            failed += 1
            outputs.append(f"[FAIL] {rel}\n{out}")
        else:
            outputs.append(f"[OK] {rel}")
    return "\n".join(outputs[:120]) + (f"\n\nFAILED={failed}" if failed else "\n\nFAILED=0")


def summarize_project_state(project_root: str) -> str:
    test_cmd = detect_test_command(project_root)
    dev_cmd = detect_dev_command(project_root)
    status = git_status(project_root)
    return f"DEV_COMMAND={dev_cmd}\nTEST_COMMAND={test_cmd}\nGIT_STATUS:\n{status}"


def run_verification(project_root: str) -> str:
    root = Path(project_root)
    test_cmd = detect_test_command(project_root)
    if test_cmd:
        code, out = run_command(project_root, test_cmd, 240, [])
        return f"VERIFICATION_COMMAND={test_cmd}\nexit_code={code}\n{out}"

    # PHP fallback: lint files if no test command exists.
    if (root / "public" / "index.php").exists() or any(root.rglob("*.php")):
        return "VERIFICATION_COMMAND=php -l project php files\n" + php_lint_project(project_root)

    code, out = run_command(project_root, "git status --short", 30, [])
    return f"NO_TEST_COMMAND_FOUND\nGIT_STATUS exit_code={code}\n{out}"


