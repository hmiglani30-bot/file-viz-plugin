"""Tests for scripts/file_scanner.py — Intelligent File Visualization Phase 1."""

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts import file_scanner


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_tree(tmp_path: Path):
    """Build a small fixture tree covering several file types."""
    (tmp_path / "apmos").mkdir()
    (tmp_path / "FinanceOS").mkdir()
    (tmp_path / "towards-jarvis" / "scripts").mkdir(parents=True)

    # markdown
    (tmp_path / "apmos" / "anomaly-detection.md").write_text(
        "# Anomaly detection\n\nObservability metrics for production services."
    )
    # python code
    (tmp_path / "towards-jarvis" / "scripts" / "agent.py").write_text(
        "def run_agent():\n    return 'ambient agent loop'\n"
    )
    # csv
    (tmp_path / "FinanceOS" / "portfolio.csv").write_text(
        "ticker,price\nNVDA,800\nAAPL,200\n"
    )
    # txt with no domain hint, content-only
    (tmp_path / "loose-note.txt").write_text(
        "Random thoughts about portfolio rebalancing and earnings calls."
    )
    # binary placeholder (treated as binary)
    (tmp_path / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    # ignored dir
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "junk.js").write_text("console.log('x')")
    return tmp_path


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

def test_extract_text_for_text_file(tmp_path):
    p = tmp_path / "a.md"
    p.write_text("hello world")
    text, has_full = file_scanner.extract_text(p)
    assert has_full is True
    assert "hello" in text


def test_extract_text_returns_none_for_unknown_binary(tmp_path):
    p = tmp_path / "blob.xyz"
    p.write_bytes(b"\x00\x01\x02")
    text, has_full = file_scanner.extract_text(p)
    assert text is None
    assert has_full is False


def test_extract_pdf_handles_missing_file(tmp_path):
    # pdfplumber raises on a non-PDF; extractor must swallow it
    p = tmp_path / "fake.pdf"
    p.write_bytes(b"not a real pdf")
    text, has_full = file_scanner.extract_text(p)
    assert text is None
    assert has_full is False


# ---------------------------------------------------------------------------
# Domain detection
# ---------------------------------------------------------------------------

def test_domain_from_folder_apmos():
    assert file_scanner.detect_domain("apmos/anomaly.md", "anomaly metrics") == "APM"


def test_domain_from_folder_finance():
    assert file_scanner.detect_domain("FinanceOS/portfolio.csv", "ticker,price") == "FIN"


def test_domain_from_folder_jarvis():
    assert file_scanner.detect_domain("towards-jarvis/scripts/agent.py", "def run()") == "JARVIS"


def test_domain_from_content_when_folder_neutral():
    assert file_scanner.detect_domain("notes/random.txt", "earnings ticker portfolio") in {"FIN", "STOCKS"}


def test_domain_falls_back_to_top_folder():
    assert file_scanner.detect_domain("custom-area/file.md", "no hints here") == "CUSTOM-AREA"


def test_domain_misc_for_root_only_files():
    assert file_scanner.detect_domain("loose.txt", "nothing meaningful") == "MISC"


# ---------------------------------------------------------------------------
# Scan integration
# ---------------------------------------------------------------------------

def test_scan_directory_finds_expected_files(sample_tree):
    manifest = file_scanner.scan_directory(sample_tree)
    paths = {f["path"] for f in manifest["files"]}
    assert any("anomaly-detection.md" in p for p in paths)
    assert any("agent.py" in p for p in paths)
    assert any("portfolio.csv" in p for p in paths)
    assert any("loose-note.txt" in p for p in paths)
    # node_modules must be skipped
    assert not any("node_modules" in p for p in paths)


def test_scan_includes_binary_metadata_only(sample_tree):
    manifest = file_scanner.scan_directory(sample_tree)
    img = next(f for f in manifest["files"] if f["name"] == "image.png")
    assert img["has_full_text"] is False
    assert img["word_count"] == 0
    assert img["text_preview"] == ""
    assert img["kind"] == "image"


def test_scan_stats_aggregate(sample_tree):
    manifest = file_scanner.scan_directory(sample_tree)
    s = manifest["stats"]
    assert s["total_files"] == len(manifest["files"])
    assert ".md" in s["by_extension"]
    assert ".py" in s["by_extension"]
    assert s["total_words"] > 0
    # multiple domains assigned
    assert len(s["by_domain"]) >= 2


def test_scan_with_full_text_returns_sidecar(sample_tree):
    manifest, full = file_scanner.scan_with_full_text(sample_tree)
    assert isinstance(full, dict)
    md = next(f for f in manifest["files"] if f["name"] == "anomaly-detection.md")
    assert md["path"] in full
    assert "Observability" in full[md["path"]]


def test_scan_max_files_caps_output(sample_tree):
    manifest = file_scanner.scan_directory(sample_tree, max_files=2)
    assert len(manifest["files"]) == 2


def test_classify_kind_buckets():
    assert file_scanner._classify_kind(".py") == "code"
    assert file_scanner._classify_kind(".png") == "image"
    assert file_scanner._classify_kind(".pdf") == "document"
    assert file_scanner._classify_kind(".md") == "text"
    assert file_scanner._classify_kind(".bin") == "binary"


# ---------------------------------------------------------------------------
# CLI smoke
# ---------------------------------------------------------------------------

def test_cli_writes_manifest(sample_tree, tmp_path, monkeypatch, capsys):
    out = tmp_path / "manifest.json"
    monkeypatch.setattr(sys, "argv", [
        "file_scanner.py", str(sample_tree),
        "--out", str(out), "--quiet",
    ])
    rc = file_scanner.main()
    assert rc == 0
    assert out.exists()
    payload = json.loads(out.read_text())
    assert payload["stats"]["total_files"] >= 4
