"""Tests for scripts/file_similarity.py — Intelligent File Visualization Phase 1."""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts import file_similarity


def _mini_manifest():
    return {
        "scan_date": "2026-04-28T00:00:00+00:00",
        "root_path": "/fixture",
        "files": [
            {"path": "apm/anomaly.md",      "name": "anomaly.md",  "extension": ".md",
             "kind": "text", "size_bytes": 100, "modified": "2026-04-28T00:00:00+00:00",
             "domain": "APM", "text_preview": "anomaly detection metrics observability",
             "word_count": 4, "has_full_text": True},
            {"path": "apm/metrics.md",      "name": "metrics.md",  "extension": ".md",
             "kind": "text", "size_bytes": 100, "modified": "2026-04-28T00:00:00+00:00",
             "domain": "APM", "text_preview": "metrics observability anomaly tracing",
             "word_count": 4, "has_full_text": True},
            {"path": "fin/portfolio.md",    "name": "portfolio.md", "extension": ".md",
             "kind": "text", "size_bytes": 100, "modified": "2026-04-28T00:00:00+00:00",
             "domain": "FIN", "text_preview": "portfolio rebalancing earnings dividends",
             "word_count": 4, "has_full_text": True},
            {"path": "fin/cross.md",        "name": "cross.md",    "extension": ".md",
             "kind": "text", "size_bytes": 100, "modified": "2026-04-28T00:00:00+00:00",
             "domain": "FIN", "text_preview": "anomaly detection in portfolio earnings metrics",
             "word_count": 7, "has_full_text": True},
        ],
        "stats": {"total_files": 4, "by_extension": {".md": 4},
                  "by_domain": {"APM": 2, "FIN": 2}, "total_words": 19},
    }


def _mini_full_text():
    return {
        "apm/anomaly.md":   "anomaly detection metrics observability for production services tracing latency",
        "apm/metrics.md":   "metrics observability anomaly tracing for distributed services and latency monitoring",
        "fin/portfolio.md": "portfolio rebalancing earnings dividends quarterly returns",
        "fin/cross.md":     "anomaly detection observability in portfolio earnings metrics tracing services",
    }


# ---------------------------------------------------------------------------
# Core compute_similarity
# ---------------------------------------------------------------------------

def test_compute_similarity_returns_connections_above_threshold():
    result = file_similarity.compute_similarity(_mini_manifest(), _mini_full_text(), threshold=0.1)
    assert result["files_indexed"] == 4
    # The two APM notes share heavy vocabulary — should connect
    pairs = {(c["source"], c["target"]) for c in result["connections"]}
    assert ("apm/anomaly.md", "apm/metrics.md") in pairs


def test_threshold_filters_low_similarity():
    result_low  = file_similarity.compute_similarity(_mini_manifest(), _mini_full_text(), threshold=0.05)
    result_high = file_similarity.compute_similarity(_mini_manifest(), _mini_full_text(), threshold=0.95)
    assert len(result_low["connections"]) > len(result_high["connections"])
    assert all(c["similarity"] >= 0.95 for c in result_high["connections"])


def test_connections_sorted_descending():
    result = file_similarity.compute_similarity(_mini_manifest(), _mini_full_text(), threshold=0.05)
    sims = [c["similarity"] for c in result["connections"]]
    assert sims == sorted(sims, reverse=True)


def test_top_cross_domain_only_includes_different_domains():
    result = file_similarity.compute_similarity(_mini_manifest(), _mini_full_text(), threshold=0.05)
    for c in result["top_cross_domain"]:
        assert c["source_domain"] != c["target_domain"]


def test_top_cross_domain_capped():
    result = file_similarity.compute_similarity(_mini_manifest(), _mini_full_text(),
                                                threshold=0.0, top_cross_domain=2)
    assert len(result["top_cross_domain"]) <= 2


def test_shared_terms_are_present_in_both_docs():
    result = file_similarity.compute_similarity(_mini_manifest(), _mini_full_text(), threshold=0.1)
    for c in result["connections"]:
        src_text = _mini_full_text()[c["source"]].lower()
        tgt_text = _mini_full_text()[c["target"]].lower()
        for term in c["shared_terms"]:
            # term may be a bigram; check at least the leading unigram
            head = term.split()[0]
            assert head in src_text and head in tgt_text


def test_handles_too_few_documents():
    manifest = {"files": [_mini_manifest()["files"][0]], "stats": {}}
    full = {"apm/anomaly.md": "anomaly detection"}
    result = file_similarity.compute_similarity(manifest, full, threshold=0.1)
    assert result["connections"] == []
    assert result["top_cross_domain"] == []


def test_skips_documents_with_too_little_text():
    manifest = {
        "files": [
            {"path": "a.md", "name": "a.md", "extension": ".md", "kind": "text",
             "domain": "X", "text_preview": "tiny", "word_count": 1, "has_full_text": True},
            {"path": "b.md", "name": "b.md", "extension": ".md", "kind": "text",
             "domain": "X", "text_preview": "more meaningful text content here for tfidf",
             "word_count": 7, "has_full_text": True},
        ],
        "stats": {},
    }
    full = {"a.md": "tiny", "b.md": "more meaningful text content here for tfidf to work"}
    result = file_similarity.compute_similarity(manifest, full, threshold=0.05)
    # 'a.md' is filtered (< 5 tokens), so only one doc remains, no pairs
    assert result["files_indexed"] == 1
    assert result["connections"] == []


# ---------------------------------------------------------------------------
# CLI integration
# ---------------------------------------------------------------------------

def test_cli_writes_matrix(tmp_path, monkeypatch):
    manifest_path = tmp_path / "manifest.json"
    full_path = tmp_path / "full.json"
    out_path = tmp_path / "matrix.json"
    manifest_path.write_text(json.dumps(_mini_manifest()))
    full_path.write_text(json.dumps(_mini_full_text()))
    monkeypatch.setattr(sys, "argv", [
        "file_similarity.py",
        "--manifest", str(manifest_path),
        "--full-text", str(full_path),
        "--out", str(out_path),
        "--threshold", "0.1",
        "--quiet",
    ])
    rc = file_similarity.main()
    assert rc == 0
    payload = json.loads(out_path.read_text())
    assert "connections" in payload
    assert "top_cross_domain" in payload
    assert payload["threshold"] == 0.1


def test_cli_errors_on_missing_manifest(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [
        "file_similarity.py",
        "--manifest", str(tmp_path / "nope.json"),
        "--quiet",
    ])
    rc = file_similarity.main()
    assert rc == 2
