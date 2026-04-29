#!/usr/bin/env python3
"""Intelligent File Visualization — Phase 1: file scanner & text extractor.

Walks a directory tree, extracts text from a wide range of file types
(markdown, code, prose, PDF, DOCX, PPTX), classifies each file's domain
from folder/content heuristics, and writes a JSON manifest at
`_data/file_manifest.json`.

The manifest is the input to file_similarity.py and generate_viz.py.

Usage:
    python3 file_scanner.py [path] [--out PATH] [--max-files N] [--quiet]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PREVIEW_CHARS = 500
MAX_FULL_TEXT_BYTES = 5 * 1024 * 1024  # 5 MB cap on extracted text per file

# File extensions whose contents we read directly as text
TEXT_EXTENSIONS = {
    ".md", ".txt", ".html", ".htm", ".py", ".ts", ".tsx", ".js", ".jsx",
    ".json", ".csv", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".sh",
    ".rs", ".go", ".java", ".c", ".cpp", ".h", ".hpp", ".rb", ".php",
    ".swift", ".kt", ".scala", ".sql", ".xml", ".tex", ".rst",
}

# Extensions that need specialized extractors
PDF_EXTENSIONS = {".pdf"}
DOCX_EXTENSIONS = {".docx"}
PPTX_EXTENSIONS = {".pptx"}

# Image / binary extensions: metadata-only
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".tiff", ".ico", ".heic"}

# Directories we skip during scan
SKIP_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv",
    ".idea", ".vscode", "dist", "build", ".next", ".turbo", ".cache",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "_data",
}

# Domain detection: folder-name fragments → domain code
DOMAIN_FOLDER_HINTS: List[Tuple[str, str]] = [
    ("apmos", "APM"),
    ("apm",   "APM"),
    ("financeos", "FIN"),
    ("finance", "FIN"),
    ("towards-jarvis", "JARVIS"),
    ("jarvis", "JARVIS"),
    ("vault-control-plane", "JARVIS"),
    ("obsidian/vault", "VAULT"),
    ("obsidian", "VAULT"),
    ("80_stocks", "STOCKS"),
    ("70_sessions", "SESSION"),
    ("50_decisions", "DECISION"),
    ("60_patterns", "PATTERN"),
    ("30_resources", "RESOURCE"),
    ("10_projects", "PROJECT"),
    ("20_areas", "AREA"),
    ("00_inbox", "INBOX"),
    ("docs", "DOCS"),
    ("scripts", "CODE"),
    ("tests", "CODE"),
    ("src", "CODE"),
    ("lib", "CODE"),
]

# Content-keyword fallback: keyword → domain
DOMAIN_CONTENT_HINTS: List[Tuple[str, str]] = [
    ("portfolio", "FIN"),
    ("ticker", "STOCKS"),
    ("earnings", "STOCKS"),
    ("anomaly detection", "APM"),
    ("observability", "APM"),
    ("metric", "APM"),
    ("ambient", "JARVIS"),
    ("agent", "JARVIS"),
]


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------

def _read_text_file(path: Path) -> Optional[str]:
    try:
        with open(path, "rb") as f:
            raw = f.read(MAX_FULL_TEXT_BYTES)
        # Decode best-effort: utf-8, fallback latin-1
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("latin-1", errors="replace")
    except (OSError, IOError):
        return None


def _extract_pdf(path: Path) -> Optional[str]:
    try:
        import pdfplumber
    except ImportError:
        return None
    try:
        chunks: List[str] = []
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                t = page.extract_text() or ""
                chunks.append(t)
                if sum(len(c) for c in chunks) > MAX_FULL_TEXT_BYTES:
                    break
        return "\n".join(chunks)
    except Exception:
        return None


def _extract_docx(path: Path) -> Optional[str]:
    try:
        import docx  # python-docx
    except ImportError:
        return None
    try:
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs if p.text]
        for table in d.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text:
                        parts.append(cell.text)
        return "\n".join(parts)
    except Exception:
        return None


def _extract_pptx(path: Path) -> Optional[str]:
    try:
        from pptx import Presentation  # python-pptx
    except ImportError:
        return None
    try:
        prs = Presentation(str(path))
        parts: List[str] = []
        for slide in prs.slides:
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        for run in para.runs:
                            if run.text:
                                parts.append(run.text)
        return "\n".join(parts)
    except Exception:
        return None


def extract_text(path: Path) -> Tuple[Optional[str], bool]:
    """Return (text or None, has_full_text). Binaries return (None, False)."""
    ext = path.suffix.lower()
    if ext in TEXT_EXTENSIONS:
        text = _read_text_file(path)
        return text, text is not None
    if ext in PDF_EXTENSIONS:
        text = _extract_pdf(path)
        return text, text is not None
    if ext in DOCX_EXTENSIONS:
        text = _extract_docx(path)
        return text, text is not None
    if ext in PPTX_EXTENSIONS:
        text = _extract_pptx(path)
        return text, text is not None
    return None, False


# ---------------------------------------------------------------------------
# Domain detection
# ---------------------------------------------------------------------------

def detect_domain(rel_path: str, text: Optional[str]) -> str:
    rel_lc = rel_path.lower().replace(os.sep, "/")
    for fragment, domain in DOMAIN_FOLDER_HINTS:
        if fragment in rel_lc:
            return domain
    if text:
        sample = text[:2000].lower()
        for keyword, domain in DOMAIN_CONTENT_HINTS:
            if keyword in sample:
                return domain
    parts = [p for p in rel_lc.split("/") if p]
    if len(parts) > 1:
        return parts[0].upper()[:12]
    return "MISC"


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------

def _word_count(text: Optional[str]) -> int:
    if not text:
        return 0
    return sum(1 for _ in text.split())


def _classify_kind(ext: str) -> str:
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in {".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java",
               ".c", ".cpp", ".h", ".hpp", ".rb", ".php", ".swift", ".kt",
               ".scala", ".sh", ".sql"}:
        return "code"
    if ext in PDF_EXTENSIONS | DOCX_EXTENSIONS | PPTX_EXTENSIONS:
        return "document"
    if ext in TEXT_EXTENSIONS:
        return "text"
    return "binary"


def scan_directory(root: Path, max_files: Optional[int] = None) -> Dict[str, Any]:
    files: List[Dict[str, Any]] = []
    by_extension: Counter = Counter()
    by_domain: Counter = Counter()
    total_words = 0

    for dirpath, dirnames, filenames in os.walk(root):
        # Prune skip dirs in-place
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for fname in filenames:
            if fname.startswith("."):
                continue
            full = Path(dirpath) / fname
            if not full.is_file():
                continue
            try:
                stat = full.stat()
            except OSError:
                continue
            ext = full.suffix.lower()
            rel = str(full.relative_to(root))

            text, has_full = extract_text(full)
            preview = ""
            if text:
                preview = text[:PREVIEW_CHARS]
            wc = _word_count(text)
            domain = detect_domain(rel, text)

            entry = {
                "path": rel,
                "name": fname,
                "extension": ext,
                "kind": _classify_kind(ext),
                "size_bytes": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "domain": domain,
                "text_preview": preview,
                "word_count": wc,
                "has_full_text": has_full,
            }
            files.append(entry)
            by_extension[ext] += 1
            by_domain[domain] += 1
            total_words += wc

            if max_files is not None and len(files) >= max_files:
                break
        if max_files is not None and len(files) >= max_files:
            break

    return {
        "scan_date": datetime.now(timezone.utc).isoformat(),
        "root_path": str(root.resolve()),
        "files": files,
        "stats": {
            "total_files": len(files),
            "by_extension": dict(by_extension),
            "by_domain": dict(by_domain),
            "total_words": total_words,
        },
    }


# ---------------------------------------------------------------------------
# Manifest with full text (kept separate from the slim manifest written to
# disk so the public manifest stays small but similarity.py can use full text)
# ---------------------------------------------------------------------------

def scan_with_full_text(root: Path, max_files: Optional[int] = None) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Return (manifest, full_text_by_path). Full text is NOT stored on disk."""
    files: List[Dict[str, Any]] = []
    full_text: Dict[str, str] = {}
    by_extension: Counter = Counter()
    by_domain: Counter = Counter()
    total_words = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for fname in filenames:
            if fname.startswith("."):
                continue
            full = Path(dirpath) / fname
            if not full.is_file():
                continue
            try:
                stat = full.stat()
            except OSError:
                continue
            ext = full.suffix.lower()
            rel = str(full.relative_to(root))

            text, has_full = extract_text(full)
            preview = (text or "")[:PREVIEW_CHARS]
            wc = _word_count(text)
            domain = detect_domain(rel, text)

            entry = {
                "path": rel,
                "name": fname,
                "extension": ext,
                "kind": _classify_kind(ext),
                "size_bytes": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "domain": domain,
                "text_preview": preview,
                "word_count": wc,
                "has_full_text": has_full,
            }
            files.append(entry)
            if text:
                full_text[rel] = text
            by_extension[ext] += 1
            by_domain[domain] += 1
            total_words += wc

            if max_files is not None and len(files) >= max_files:
                break
        if max_files is not None and len(files) >= max_files:
            break

    manifest = {
        "scan_date": datetime.now(timezone.utc).isoformat(),
        "root_path": str(root.resolve()),
        "files": files,
        "stats": {
            "total_files": len(files),
            "by_extension": dict(by_extension),
            "by_domain": dict(by_domain),
            "total_words": total_words,
        },
    }
    return manifest, full_text


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Scan a directory and produce a file manifest.")
    ap.add_argument("path", nargs="?", default=".", help="Directory to scan (default: cwd)")
    ap.add_argument("--out", default=None, help="Manifest output path (default: <plugin>/_data/file_manifest.json)")
    ap.add_argument("--full-text-out", default=None, help="Optional path to write full extracted text (JSON)")
    ap.add_argument("--max-files", type=int, default=None, help="Cap on number of files to scan")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2

    manifest, full_text = scan_with_full_text(root, max_files=args.max_files)

    plugin_root = Path(__file__).resolve().parent.parent
    out = Path(args.out) if args.out else plugin_root / "_data" / "file_manifest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2, default=str))

    if args.full_text_out:
        ft_path = Path(args.full_text_out)
        ft_path.parent.mkdir(parents=True, exist_ok=True)
        ft_path.write_text(json.dumps(full_text, default=str))
    else:
        # Default sidecar so similarity.py can find it
        ft_default = out.parent / "file_full_text.json"
        ft_default.write_text(json.dumps(full_text, default=str))

    if not args.quiet:
        s = manifest["stats"]
        print(f"scanned {s['total_files']} files, {s['total_words']} words")
        print(f"manifest → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
