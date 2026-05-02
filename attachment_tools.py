from __future__ import annotations

import base64
import csv
import os
from pathlib import Path
from typing import Any, Dict, List

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QImageReader


TEXT_EXTS = {
    ".txt", ".md", ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".html", ".css", ".scss",
    ".php", ".rb", ".go", ".rs", ".java", ".cs", ".cpp", ".c", ".h", ".hpp", ".xml",
    ".yml", ".yaml", ".toml", ".ini", ".cfg", ".env", ".sql", ".sh", ".bat", ".ps1",
    ".log", ".csv"
}

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def is_image(path: str) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTS


def optimize_image_bytes(path: Path, max_side: int = 1280, jpeg_quality: int = 82) -> bytes:
    original = path.read_bytes()
    try:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            return original

        if image.width() > max_side or image.height() > max_side:
            image = image.scaled(
                max_side,
                max_side,
                aspectMode=1,  # Qt.KeepAspectRatio
                transformMode=1,  # Qt.SmoothTransformation
            )

        has_alpha = image.hasAlphaChannel()
        out = QByteArray()
        buffer = QBuffer(out)
        buffer.open(QIODevice.WriteOnly)
        fmt = b"PNG" if has_alpha else b"JPG"
        quality = -1 if has_alpha else jpeg_quality
        ok = image.save(buffer, fmt.decode("ascii"), quality)
        buffer.close()
        optimized = bytes(out)
        if ok and optimized and len(optimized) < len(original):
            return optimized
    except Exception:
        return original
    return original


def read_attachment(path: str, max_chars: int = 60000, max_image_bytes: int = 12000000) -> Dict[str, Any]:
    p = Path(path)
    ext = p.suffix.lower()
    result: Dict[str, Any] = {
        "path": str(p),
        "name": p.name,
        "type": ext.lstrip(".") or "file",
        "text": "",
        "images": [],
        "error": ""
    }

    try:
        if ext in IMAGE_EXTS:
            data = optimize_image_bytes(p)
            if len(data) > max_image_bytes:
                result["error"] = f"Image too large: {len(data)} bytes"
                return result
            result["images"] = [base64.b64encode(data).decode("ascii")]
            size_kb = max(1, round(len(data) / 1024))
            result["text"] = f"[Image attachment: {p.name}, optimized size: {size_kb} KB]"
            return result

        if ext in {".xlsx", ".xlsm"}:
            try:
                import openpyxl
            except Exception as exc:
                result["error"] = f"openpyxl not installed: {exc}"
                return result
            wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
            chunks: List[str] = []
            for ws in wb.worksheets[:10]:
                chunks.append(f"--- SHEET: {ws.title} ---")
                for r_i, row in enumerate(ws.iter_rows(values_only=True), start=1):
                    if r_i > 200:
                        chunks.append("...[sheet truncated at 200 rows]...")
                        break
                    vals = ["" if v is None else str(v) for v in row[:30]]
                    if any(vals):
                        chunks.append("\t".join(vals))
            result["text"] = trim("\n".join(chunks), max_chars)
            return result

        if ext == ".csv":
            # Keep CSV readable and bounded.
            rows = []
            with p.open("r", encoding="utf-8", errors="replace", newline="") as f:
                reader = csv.reader(f)
                for i, row in enumerate(reader, start=1):
                    if i > 300:
                        rows.append("...[csv truncated at 300 rows]...")
                        break
                    rows.append("\t".join(row[:50]))
            result["text"] = trim("\n".join(rows), max_chars)
            return result

        if ext == ".pdf":
            try:
                from pypdf import PdfReader
            except Exception as exc:
                result["error"] = f"pypdf not installed: {exc}"
                return result
            reader = PdfReader(str(p))
            chunks = []
            for i, page in enumerate(reader.pages[:30], start=1):
                chunks.append(f"--- PAGE {i} ---")
                chunks.append(page.extract_text() or "")
            result["text"] = trim("\n".join(chunks), max_chars)
            return result

        if ext in TEXT_EXTS or p.stat().st_size < 2_000_000:
            result["text"] = trim(p.read_text(encoding="utf-8", errors="replace"), max_chars)
            return result

        result["error"] = "Unsupported file type or file too large."
        return result

    except Exception as exc:
        result["error"] = str(exc)
        return result


def trim(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n...[attachment truncated]..."


def format_attachments_for_prompt(items: List[Dict[str, Any]]) -> str:
    if not items:
        return ""
    chunks = ["\n\nالمرفقات المضافة:"]
    for item in items:
        chunks.append(f"\n--- ATTACHMENT: {item.get('name')} ({item.get('type')}) ---")
        if item.get("error"):
            chunks.append(f"ERROR: {item['error']}")
        elif item.get("text"):
            chunks.append(item["text"])
        if item.get("images"):
            chunks.append("[Image data attached separately for vision model]")
    return "\n".join(chunks)


def collect_images(items: List[Dict[str, Any]]) -> List[str]:
    images: List[str] = []
    for item in items:
        images.extend(item.get("images") or [])
    return images
