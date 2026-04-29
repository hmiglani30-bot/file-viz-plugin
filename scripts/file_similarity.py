#!/usr/bin/env python3
"""Intelligent File Visualization — Phase 1: cross-file similarity engine.

Loads `_data/file_manifest.json` plus the sidecar full-text bundle written
by file_scanner.py, builds TF-IDF vectors over the extracted text, computes
pairwise cosine similarity, and writes a sparse connection list to
`_data/similarity_matrix.json` filtered by a configurable threshold.

Also surfaces the top-N cross-domain connections (files from different
domains that are surprisingly similar).

Usage:
    python3 file_similarity.py [--manifest PATH] [--threshold 0.15] [--top-cross 5]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def _load_manifest(manifest_path: Path) -> Dict[str, Any]:
    if not manifest_path.exists():
        raise FileNotFoundError(f"manifest not found: {manifest_path}")
    return json.loads(manifest_path.read_text())


def _load_full_text(sidecar: Path, manifest: Dict[str, Any]) -> Dict[str, str]:
    if sidecar.exists():
        return json.loads(sidecar.read_text())
    # Fallback: use just the previews
    return {
        f["path"]: f.get("text_preview", "")
        for f in manifest["files"]
        if f.get("text_preview")
    }


def _shared_terms(vec_a: np.ndarray, vec_b: np.ndarray, vocab: List[str], top: int = 5) -> List[str]:
    """Top terms common to both TF-IDF vectors (by elementwise min)."""
    if vec_a.ndim > 1:
        vec_a = vec_a.ravel()
    if vec_b.ndim > 1:
        vec_b = vec_b.ravel()
    overlap = np.minimum(vec_a, vec_b)
    if overlap.sum() == 0:
        return []
    idx = np.argsort(overlap)[::-1][:top]
    return [vocab[i] for i in idx if overlap[i] > 0]


def compute_similarity(
    manifest: Dict[str, Any],
    full_text: Dict[str, str],
    threshold: float = 0.15,
    top_cross_domain: int = 5,
) -> Dict[str, Any]:
    # Only files that actually have extractable text are eligible
    eligible: List[Dict[str, Any]] = []
    docs: List[str] = []
    for f in manifest["files"]:
        text = full_text.get(f["path"]) or f.get("text_preview", "")
        if text and len(text.split()) >= 5:
            eligible.append(f)
            docs.append(text)

    if len(eligible) < 2:
        return {
            "threshold": threshold,
            "files_indexed": len(eligible),
            "connections": [],
            "top_cross_domain": [],
        }

    vectorizer = TfidfVectorizer(
        max_features=5000,
        stop_words="english",
        ngram_range=(1, 2),
        min_df=1,
        max_df=0.85,
        token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z]{2,}\b",
    )
    matrix = vectorizer.fit_transform(docs)
    vocab: List[str] = vectorizer.get_feature_names_out().tolist()
    sims = cosine_similarity(matrix)

    dense = matrix.toarray()

    connections: List[Dict[str, Any]] = []
    n = len(eligible)
    for i in range(n):
        for j in range(i + 1, n):
            sim = float(sims[i, j])
            if sim < threshold:
                continue
            shared = _shared_terms(dense[i], dense[j], vocab)
            connections.append({
                "source": eligible[i]["path"],
                "target": eligible[j]["path"],
                "source_domain": eligible[i].get("domain", "MISC"),
                "target_domain": eligible[j].get("domain", "MISC"),
                "similarity": round(sim, 4),
                "shared_terms": shared,
            })

    connections.sort(key=lambda c: c["similarity"], reverse=True)

    cross = [c for c in connections if c["source_domain"] != c["target_domain"]]
    top_cross = cross[:top_cross_domain]

    return {
        "threshold": threshold,
        "files_indexed": len(eligible),
        "connections": connections,
        "top_cross_domain": top_cross,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    plugin_root = Path(__file__).resolve().parent.parent
    default_manifest = plugin_root / "_data" / "file_manifest.json"
    default_sidecar = plugin_root / "_data" / "file_full_text.json"
    default_out = plugin_root / "_data" / "similarity_matrix.json"

    ap = argparse.ArgumentParser(description="Compute cross-file TF-IDF similarity.")
    ap.add_argument("--manifest", default=str(default_manifest))
    ap.add_argument("--full-text", default=str(default_sidecar))
    ap.add_argument("--out", default=str(default_out))
    ap.add_argument("--threshold", type=float, default=0.15)
    ap.add_argument("--top-cross", type=int, default=5)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    manifest_path = Path(args.manifest)
    full_text_path = Path(args.full_text)

    try:
        manifest = _load_manifest(manifest_path)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    full_text = _load_full_text(full_text_path, manifest)

    result = compute_similarity(
        manifest, full_text,
        threshold=args.threshold,
        top_cross_domain=args.top_cross,
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2, default=str))

    if not args.quiet:
        print(f"indexed {result['files_indexed']} files")
        print(f"{len(result['connections'])} connections ≥ {args.threshold}")
        print(f"top cross-domain: {len(result['top_cross_domain'])}")
        print(f"matrix → {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
