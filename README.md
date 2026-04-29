# file-viz-plugin

Universal file ecosystem visualizer. Point it at any folder, get back an
interactive force-directed map of how every file in that folder relates to
every other file by content similarity.

It is shipped both as:

- a **standalone CLI tool** (three Python scripts you can run directly), and
- a **Claude Code plugin** with a `/vault-map` slash command.

## What it does

Three stages, run end-to-end by `/vault-map` (or by hand):

1. **Scan** — walk a directory tree and extract text from every supported
   file type:
   - **Text + code** read directly: `.md`, `.txt`, `.html`, `.py`, `.ts`,
     `.js`, `.json`, `.csv`, `.yaml`, `.toml`, `.sh`, `.rs`, `.go`, and ~30
     more.
   - **Documents** via specialized extractors: `.pdf` (pdfplumber),
     `.docx` (python-docx), `.pptx` (python-pptx).
   - **Images / binaries** indexed metadata-only: `.png`, `.jpg`, `.gif`,
     `.svg`, etc.
   - Auto-skips `.git`, `node_modules`, `__pycache__`, `.venv`, `dist`,
     `build`, `.next`, `.cache`, and other build/cache dirs.
2. **Similarity** — build TF-IDF vectors over the extracted text, compute
   pairwise cosine similarity, filter by a configurable threshold (default
   `0.15`), and surface the top cross-domain links — files from different
   parts of your tree that are surprisingly similar.
3. **Render** — emit a single self-contained HTML file (`vault_map.html`)
   with a D3 v7 force-directed graph: nodes sized by word count, colored by
   auto-detected domain, shaped by file kind (circle = text, square = image,
   diamond = code), with a domain filter, a search box, hover tooltips, and
   a click-to-inspect side panel showing the top 3 most similar files for
   any node.

## Install

```bash
git clone https://github.com/hmiglani30-bot/file-viz-plugin.git
cd file-viz-plugin
pip install -r requirements.txt
```

Optional extractor deps (`pdfplumber`, `python-docx`, `python-pptx`) are
listed in `requirements.txt` but are loaded lazily — if a given extractor
isn't installed, files of that type fall back to metadata-only.

## Use as a CLI

End-to-end on any directory:

```bash
# 1. scan and extract text
python3 scripts/file_scanner.py ~/Documents/my-folder --max-files 500

# 2. compute TF-IDF similarity (threshold defaults to 0.15)
python3 scripts/file_similarity.py --threshold 0.15

# 3. render the HTML
python3 scripts/generate_viz.py

# 4. open it
open _data/vault_map.html
```

Outputs land in `_data/`:

| File | Purpose |
| --- | --- |
| `_data/file_manifest.json` | every scanned file with metadata + 500-char preview |
| `_data/file_full_text.json` | sidecar with full extracted text (input to similarity) |
| `_data/similarity_matrix.json` | pairwise connections above threshold + top cross-domain |
| `_data/vault_map.html` | single self-contained HTML (D3 from CDN), dark theme |

The `_data/` directory is gitignored.

### Flags

| Script | Useful flags |
| --- | --- |
| `file_scanner.py` | `[path]` (default `.`), `--max-files N`, `--out PATH`, `--full-text-out PATH`, `--quiet` |
| `file_similarity.py` | `--threshold 0.15`, `--top-cross 5`, `--manifest PATH`, `--full-text PATH`, `--out PATH`, `--quiet` |
| `generate_viz.py` | `--manifest PATH`, `--matrix PATH`, `--out PATH`, `--quiet` |

## Use as a Claude Code plugin

The repo root is a valid plugin: it has `.claude-plugin/plugin.json` plus a
`commands/vault-map.md` slash command and the `scripts/` it shells out to.

To install it locally:

```bash
# from any Claude Code session
/plugin install /path/to/file-viz-plugin
```

Then run `/vault-map [path]` from inside a session. The slash command:

1. Calls `file_scanner.py` on the path you give it (default
   `~/Documents/Obsidian/Vault`).
2. Calls `file_similarity.py` at the threshold you pass (`--threshold 0.15`
   by default).
3. Calls `generate_viz.py` to produce `_data/vault_map.html`.
4. Prints a one-screen summary: files scanned, total words, edges above
   threshold, top extensions, top 3 cross-domain similarity links, and the
   path to the HTML.

Slash command flags:

```
/vault-map [path] [--refresh] [--threshold 0.15] [--max-files 500]
```

## Domain auto-detection

When a folder doesn't already partition cleanly, the scanner falls back to
heuristics:

1. **Folder fragments** first — e.g. `apmos`/`apm` → `APM`, `financeos` →
   `FIN`, `obsidian` → `VAULT`, Obsidian numeric prefixes
   (`10_projects` → `PROJECT`, `70_sessions` → `SESSION`, etc).
2. **Content keywords** as fallback — e.g. files mentioning `portfolio`,
   `ticker`, `earnings`, `anomaly detection`, `observability` get tagged
   accordingly.
3. **Top-level folder name** as last resort.
4. `MISC` for files at the root with no signal.

You can tune these in `scripts/file_scanner.py` (`DOMAIN_FOLDER_HINTS` and
`DOMAIN_CONTENT_HINTS`).

## Tests

```bash
pip install -r requirements.txt
pytest tests/ -v
```

Currently 26 tests covering the scanner (extraction per type, domain
detection, scan integration, CLI smoke) and the similarity engine
(threshold filtering, sort order, cross-domain selection, sparse-doc
handling, CLI smoke).

## License

MIT — see `LICENSE`.
