---
name: vault-map
description: Generate an interactive visualization of your file ecosystem
argument-hint: "[path] [--refresh] [--threshold 0.15] [--max-files 500]"
allowed-tools: Bash, Read
---

Generate an interactive D3 force-directed map of any folder's file ecosystem
— supports markdown, PDF, DOCX, PPTX, code, JSON, CSV, images, and more.

Parse `$ARGUMENTS`:
- First positional, if it doesn't start with `--`, is the path to scan. Default: `~/Documents/Obsidian/Vault`.
- `--threshold N` sets the similarity cutoff (default 0.15). Lower = more edges.
- `--max-files N` caps scanned files (default 500). Useful for huge folders.
- `--refresh` forces a fresh scan even if `_data/file_manifest.json` is recent.

Step 0 — make sure Python deps are installed (idempotent; fast when already satisfied):

Run via Bash: `python3 -m pip install --quiet --disable-pip-version-check -r "$CLAUDE_PLUGIN_ROOT/requirements.txt"`

Step 1 — scan the directory and extract text from every supported file type:

Run via Bash: `python3 "$CLAUDE_PLUGIN_ROOT/scripts/file_scanner.py" <path> --max-files <N>`

Step 2 — compute cross-file TF-IDF similarity:

Run via Bash: `python3 "$CLAUDE_PLUGIN_ROOT/scripts/file_similarity.py" --threshold <N>`

Step 3 — render the interactive HTML:

Run via Bash: `python3 "$CLAUDE_PLUGIN_ROOT/scripts/generate_viz.py"`

Step 4 — report stats and tell the user where the HTML lives:

Output a one-screen summary:
- Files scanned, total words, edges above threshold
- Top file extensions
- Top 3 cross-domain similarity links (the surprising connections)
- Path to the rendered file: `$CLAUDE_PLUGIN_ROOT/_data/vault_map.html`

Open it with: `open "$CLAUDE_PLUGIN_ROOT/_data/vault_map.html"`

**Output structure:**
- `_data/file_manifest.json` — every scanned file with metadata + 500-char preview
- `_data/file_full_text.json` — sidecar with full extracted text (input to similarity)
- `_data/similarity_matrix.json` — pairwise connections above threshold + top cross-domain
- `_data/vault_map.html` — single self-contained HTML (D3 from CDN), dark theme

**Supported file types:**
- **Text + code** read directly: `.md`, `.txt`, `.html`, `.py`, `.ts`, `.js`, `.json`, `.csv`, `.yaml`, `.toml`, `.sh`, `.rs`, `.go`, etc.
- **Documents** via specialized extractors: `.pdf` (pdfplumber), `.docx` (python-docx), `.pptx` (python-pptx)
- **Images / binaries** indexed metadata-only: `.png`, `.jpg`, `.gif`, `.svg`, etc.

**Domain auto-detection:** folder fragments first (`apmos`→APM, `financeos`→FIN, `towards-jarvis`→JARVIS, Obsidian numeric prefixes), then content-keyword fallback. Falls back to top-level folder name.
