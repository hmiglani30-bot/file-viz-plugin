# file-viz-plugin

Point it at any folder. Get an interactive force-directed map of how every file in that folder relates to every other file by content similarity.

## Quick Start

```bash
# 1. Clone
git clone https://github.com/hmiglani30-bot/file-viz-plugin.git

# 2. Install as a Claude Code plugin (from any Claude Code session)
/plugin install /path/to/file-viz-plugin

# 3. Run on any folder
/vault-map ~/path/to/your/folder
```

The slash command scans, computes similarity, renders the HTML, and prints the path to open. That's it.

## What it does

Walks the directory you point it at, extracts text from every supported file (markdown, code, PDF, DOCX, PPTX, JSON, CSV, plus image/binary metadata), builds **TF-IDF vectors** over the extracted text, computes **pairwise cosine similarity**, filters by a threshold, and renders an **interactive D3.js force-directed graph** as a single self-contained HTML file.

## Requirements

- Python 3.8+
- `scikit-learn`, `numpy` — auto-installed from `requirements.txt`
- Optional: `pdfplumber`, `python-docx`, `python-pptx` for PDF/DOCX/PPTX extraction (loaded lazily — missing extractors fall back to metadata-only)

## Output

A single file: **`_data/vault_map.html`**.

- Force-directed graph — nodes sized by word count, colored by auto-detected domain, shaped by file kind (circle = text, square = image, diamond = code)
- **Search box** to find any file by name
- **Domain filter** to isolate one part of the tree
- **Click-to-inspect side panel** showing the top 3 most similar files for any node
- Dark theme, D3 v7 from CDN, no build step

## Example

Point it at your own codebase:

```
/vault-map ~/code/my-project
```

Or pass flags:

```
/vault-map ~/Documents/notes --threshold 0.2 --max-files 1000
```

| Flag | Default | What it does |
| --- | --- | --- |
| `--threshold N` | `0.15` | Minimum cosine similarity to draw an edge. Lower = more edges. |
| `--max-files N` | `500` | Cap scanned files. Useful for huge folders. |
| `--refresh` | off | Force a fresh scan even if `_data/file_manifest.json` is recent. |

## Use without Claude Code

The three Python scripts also run standalone:

```bash
python3 scripts/file_scanner.py ~/code/my-project --max-files 500
python3 scripts/file_similarity.py --threshold 0.15
python3 scripts/generate_viz.py
open _data/vault_map.html
```

## Tests

```bash
pip install -r requirements.txt
pytest tests/ -v
```

## License

MIT — see `LICENSE`.
