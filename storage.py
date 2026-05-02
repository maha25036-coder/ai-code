\
import json
import time
import uuid
from pathlib import Path
from typing import Dict, List, Any

APP_DIR = Path.home() / ".ailocal_desktop_max"
PROJECTS_FILE = APP_DIR / "projects.json"
CHATS_DIR = APP_DIR / "chats"
MEMORY_DIR = APP_DIR / "memory"


def ensure_storage() -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    CHATS_DIR.mkdir(parents=True, exist_ok=True)
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    if not PROJECTS_FILE.exists():
        PROJECTS_FILE.write_text("[]", encoding="utf-8")


def load_projects() -> List[Dict[str, Any]]:
    ensure_storage()
    try:
        return json.loads(PROJECTS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_projects(projects: List[Dict[str, Any]]) -> None:
    ensure_storage()
    PROJECTS_FILE.write_text(json.dumps(projects, indent=2, ensure_ascii=False), encoding="utf-8")


def add_project(path: str) -> Dict[str, Any]:
    normalized_path = str(Path(path).resolve())
    projects = load_projects()
    name = Path(normalized_path).name or normalized_path
    for p in projects:
        if str(Path(p["path"]).resolve()) == normalized_path:
            return p
    project = {"id": str(uuid.uuid4()), "name": name, "path": normalized_path, "created_at": time.time()}
    projects.append(project)
    save_projects(projects)
    return project


def remove_project(project_id: str) -> None:
    projects = [p for p in load_projects() if p.get("id") != project_id]
    save_projects(projects)


def chat_file(chat_id: str) -> Path:
    ensure_storage()
    return CHATS_DIR / f"{chat_id}.json"


def load_chats() -> List[Dict[str, Any]]:
    ensure_storage()
    chats = []
    for path in CHATS_DIR.glob("*.json"):
        try:
            chats.append(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            pass
    return sorted(chats, key=lambda c: c.get("updated_at", 0), reverse=True)


def create_chat(project_id: str, title: str = "New Chat") -> Dict[str, Any]:
    chat = {
        "id": str(uuid.uuid4()),
        "project_id": project_id,
        "title": title,
        "created_at": time.time(),
        "updated_at": time.time(),
        "messages": []
    }
    save_chat(chat)
    return chat


def save_chat(chat: Dict[str, Any]) -> None:
    chat["updated_at"] = time.time()
    chat_file(chat["id"]).write_text(json.dumps(chat, indent=2, ensure_ascii=False), encoding="utf-8")


def load_chat(chat_id: str) -> Dict[str, Any]:
    return json.loads(chat_file(chat_id).read_text(encoding="utf-8"))


def delete_chat(chat_id: str) -> None:
    path = chat_file(chat_id)
    if path.exists():
        path.unlink()


def delete_project_chats(project_id: str) -> int:
    deleted = 0
    for chat in load_chats():
        if chat.get("project_id") == project_id:
            delete_chat(chat["id"])
            deleted += 1
    return deleted


def memory_file(project_id: str) -> Path:
    ensure_storage()
    return MEMORY_DIR / f"{project_id}.md"


def load_memory(project_id: str) -> str:
    p = memory_file(project_id)
    if not p.exists():
        p.write_text("# Project Memory\n\n", encoding="utf-8")
    return p.read_text(encoding="utf-8")


def save_memory(project_id: str, text: str) -> None:
    memory_file(project_id).write_text(text, encoding="utf-8")


def append_memory(project_id: str, text: str) -> None:
    current = load_memory(project_id)
    memory_file(project_id).write_text(current.rstrip() + "\n\n" + text.strip() + "\n", encoding="utf-8")


def delete_memory(project_id: str) -> None:
    path = memory_file(project_id)
    if path.exists():
        path.unlink()
