#!/usr/bin/env python3
"""Intelligent File Visualization — Phase 1: interactive vault map.

Reads the manifest + similarity matrix produced by the earlier two scripts
and renders a single self-contained HTML file (D3.js loaded from CDN) with:

    - Force-directed graph: nodes = files, edges = similarity connections
    - Sized by word count, colored by domain, shaped by file kind
    - Domain filter, search, hover/click panels, top cross-domain stats
    - Dark AWS-flavored theme

Usage:
    python3 generate_viz.py [--manifest PATH] [--matrix PATH] [--out PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List


def _build_payload(manifest: Dict[str, Any], matrix: Dict[str, Any]) -> Dict[str, Any]:
    files = manifest["files"]
    by_path = {f["path"]: f for f in files}

    # Only show nodes that participate in the graph OR have meaningful content
    connections = matrix.get("connections", [])
    connected = set()
    for c in connections:
        connected.add(c["source"])
        connected.add(c["target"])

    nodes: List[Dict[str, Any]] = []
    for f in files:
        # Keep all files for the side panel + filter, but mark whether they're connected
        nodes.append({
            "id": f["path"],
            "name": f["name"],
            "ext": f["extension"],
            "kind": f.get("kind", "text"),
            "domain": f.get("domain", "MISC"),
            "size_bytes": f.get("size_bytes", 0),
            "word_count": f.get("word_count", 0),
            "preview": f.get("text_preview", "")[:300],
            "modified": f.get("modified", ""),
            "connected": f["path"] in connected,
        })

    edges: List[Dict[str, Any]] = []
    for c in connections:
        edges.append({
            "source": c["source"],
            "target": c["target"],
            "similarity": c["similarity"],
            "shared_terms": c.get("shared_terms", []),
        })

    domains = sorted({n["domain"] for n in nodes})

    # Per-node, top-3 similar links for the click panel
    top_similar: Dict[str, List[Dict[str, Any]]] = {}
    for c in connections:
        for src, tgt in ((c["source"], c["target"]), (c["target"], c["source"])):
            top_similar.setdefault(src, []).append({
                "path": tgt,
                "similarity": c["similarity"],
                "shared_terms": c.get("shared_terms", []),
            })
    for k in top_similar:
        top_similar[k].sort(key=lambda x: x["similarity"], reverse=True)
        top_similar[k] = top_similar[k][:3]

    return {
        "scan_date": manifest.get("scan_date"),
        "root_path": manifest.get("root_path"),
        "stats": manifest.get("stats", {}),
        "domains": domains,
        "nodes": nodes,
        "edges": edges,
        "top_similar": top_similar,
        "top_cross_domain": matrix.get("top_cross_domain", []),
        "threshold": matrix.get("threshold"),
    }


# ---------------------------------------------------------------------------
# HTML template
# ---------------------------------------------------------------------------

def _render_html(payload: Dict[str, Any]) -> str:
    # Embed JSON safely: escape closing-script sequences
    data_json = json.dumps(payload, default=str).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Vault Map — {payload.get('root_path', '')}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<script src="https://d3js.org/d3.v7.min.js"></script>
<style>
  :root {{
    --bg: #0f1b2a;
    --panel: #16243a;
    --panel-2: #1d3050;
    --accent: #539fe5;
    --accent-2: #8ab4ff;
    --text: #e7eef9;
    --muted: #8ea4c2;
    --border: #25395a;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; padding: 0; height: 100%; background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif; }}
  #app {{ display: grid; grid-template-columns: 280px 1fr 320px; height: 100vh; }}
  .pane {{ overflow: auto; padding: 14px 16px; }}
  .pane.left  {{ background: var(--panel); border-right: 1px solid var(--border); }}
  .pane.right {{ background: var(--panel); border-left:  1px solid var(--border); }}
  #graph {{ position: relative; background:
    radial-gradient(ellipse at center, #142239 0%, var(--bg) 80%); }}
  svg {{ width: 100%; height: 100%; display: block; }}
  h1 {{ font-size: 14px; font-weight: 600; margin: 0 0 6px 0; color: var(--accent-2); letter-spacing: 0.04em; }}
  h2 {{ font-size: 11px; font-weight: 600; margin: 14px 0 6px 0; color: var(--muted);
        text-transform: uppercase; letter-spacing: 0.1em; }}
  .meta {{ font-size: 11px; color: var(--muted); margin-bottom: 12px; word-break: break-all; }}
  input[type=search], input[type=text] {{
    width: 100%; background: var(--panel-2); color: var(--text);
    border: 1px solid var(--border); border-radius: 4px; padding: 6px 8px; font-size: 12px;
  }}
  .domain-row {{ display: flex; align-items: center; gap: 6px; padding: 3px 0; cursor: pointer;
    font-size: 12px; user-select: none; }}
  .domain-row .swatch {{ width: 10px; height: 10px; border-radius: 50%; flex-shrink: 0; }}
  .domain-row .count {{ margin-left: auto; color: var(--muted); font-variant-numeric: tabular-nums; }}
  .domain-row.off {{ opacity: 0.4; }}
  .stat-row {{ display: flex; justify-content: space-between; font-size: 12px; padding: 2px 0; }}
  .stat-row .k {{ color: var(--muted); }}
  .stat-row .v {{ color: var(--text); font-variant-numeric: tabular-nums; }}
  .cross-link {{ font-size: 11px; padding: 6px 0; border-bottom: 1px dashed var(--border); }}
  .cross-link .terms {{ color: var(--muted); }}
  .cross-link .sim {{ color: var(--accent); font-variant-numeric: tabular-nums; }}
  #node-detail {{ font-size: 12px; line-height: 1.45; }}
  #node-detail .field {{ margin-bottom: 6px; }}
  #node-detail .label {{ color: var(--muted); font-size: 10px; text-transform: uppercase;
    letter-spacing: 0.08em; display: block; }}
  #node-detail pre {{ background: var(--panel-2); border: 1px solid var(--border); border-radius: 4px;
    padding: 8px; font-size: 11px; max-height: 200px; overflow: auto; white-space: pre-wrap;
    word-break: break-word; color: var(--text); }}
  .similar-link {{ font-size: 11px; padding: 4px 0; border-bottom: 1px dashed var(--border);
    cursor: pointer; }}
  .similar-link:hover {{ color: var(--accent); }}
  .empty {{ color: var(--muted); font-style: italic; font-size: 12px; }}
  .tooltip {{ position: absolute; background: var(--panel-2); border: 1px solid var(--border);
    border-radius: 4px; padding: 6px 8px; font-size: 11px; pointer-events: none;
    box-shadow: 0 4px 12px rgba(0,0,0,0.4); max-width: 260px; z-index: 10; }}
  .legend {{ position: absolute; bottom: 12px; left: 12px; background: rgba(22,36,58,0.85);
    border: 1px solid var(--border); border-radius: 4px; padding: 8px 10px; font-size: 11px;
    color: var(--muted); }}
  .legend .line {{ display: flex; align-items: center; gap: 6px; margin: 2px 0; }}
  .legend svg {{ width: 14px; height: 14px; }}
  .controls {{ position: absolute; top: 12px; left: 12px; display: flex; gap: 6px; }}
  .controls button {{ background: var(--panel-2); border: 1px solid var(--border); color: var(--text);
    border-radius: 4px; padding: 4px 10px; font-size: 11px; cursor: pointer; }}
  .controls button:hover {{ border-color: var(--accent); color: var(--accent); }}
  .node {{ cursor: pointer; }}
  .node:hover {{ stroke: var(--accent-2); stroke-width: 2px; }}
  .node.selected {{ stroke: var(--accent); stroke-width: 3px; }}
  .link {{ stroke: var(--accent); stroke-opacity: 0.25; }}
  .link.highlighted {{ stroke-opacity: 0.9; stroke-width: 2px; }}
  .label-text {{ font-size: 9px; fill: var(--muted); pointer-events: none; }}
</style>
</head>
<body>
<div id="app">
  <aside class="pane left">
    <h1>VAULT MAP</h1>
    <div class="meta" id="root-meta"></div>

    <h2>Search</h2>
    <input type="search" id="search" placeholder="filename or content…">

    <h2>Domains</h2>
    <div id="domain-filter"></div>

    <h2>Stats</h2>
    <div id="stats"></div>

    <h2>Top cross-domain links</h2>
    <div id="cross-domain"></div>
  </aside>

  <main id="graph">
    <div class="controls">
      <button id="reset-zoom">Reset zoom</button>
      <button id="toggle-labels">Toggle labels</button>
    </div>
    <svg></svg>
    <div class="legend">
      <div class="line"><svg viewBox="-6 -6 12 12"><circle r="5" fill="#888"/></svg> text</div>
      <div class="line"><svg viewBox="-6 -6 12 12"><rect x="-5" y="-5" width="10" height="10" fill="#888"/></svg> image</div>
      <div class="line"><svg viewBox="-7 -7 14 14"><polygon points="0,-6 6,0 0,6 -6,0" fill="#888"/></svg> code</div>
      <div class="line">size = log(words)</div>
    </div>
  </main>

  <aside class="pane right">
    <h1>FILE DETAIL</h1>
    <div id="node-detail"><div class="empty">Click a node to inspect.</div></div>
  </aside>
</div>

<script id="data" type="application/json">{data_json}</script>
<script>
const DATA = JSON.parse(document.getElementById('data').textContent);

// ---- DOM helpers ----
const $ = sel => document.querySelector(sel);
const create = (tag, attrs={{}}) => {{
  const el = document.createElement(tag);
  for (const k in attrs) {{ if (k === 'text') el.textContent = attrs[k]; else el.setAttribute(k, attrs[k]); }}
  return el;
}};

// ---- Color palette per domain ----
const PALETTE = ['#539fe5','#8ab4ff','#f5a623','#7ed321','#bd10e0','#50e3c2',
                 '#f8e71c','#ff6b6b','#9013fe','#4a90e2','#ff9f43','#26de81'];
const domainColor = {{}};
DATA.domains.forEach((d, i) => {{ domainColor[d] = PALETTE[i % PALETTE.length]; }});

// ---- Header meta ----
$('#root-meta').textContent = (DATA.root_path || '') + '\\n' + (DATA.scan_date || '');

// ---- Domain filter ----
const activeDomains = new Set(DATA.domains);
const domainCounts = {{}};
DATA.nodes.forEach(n => {{ domainCounts[n.domain] = (domainCounts[n.domain] || 0) + 1; }});
const domainFilter = $('#domain-filter');
DATA.domains.forEach(d => {{
  const row = create('div', {{class: 'domain-row'}});
  row.appendChild(create('span', {{class: 'swatch'}})).style.background = domainColor[d];
  row.appendChild(create('span', {{text: d}}));
  row.appendChild(create('span', {{class: 'count', text: String(domainCounts[d] || 0)}}));
  row.addEventListener('click', () => {{
    if (activeDomains.has(d)) {{ activeDomains.delete(d); row.classList.add('off'); }}
    else {{ activeDomains.add(d); row.classList.remove('off'); }}
    applyFilters();
  }});
  domainFilter.appendChild(row);
}});

// ---- Stats ----
const statsBox = $('#stats');
const stats = DATA.stats || {{}};
const statRow = (k, v) => {{
  const r = create('div', {{class: 'stat-row'}});
  r.appendChild(create('span', {{class: 'k', text: k}}));
  r.appendChild(create('span', {{class: 'v', text: String(v)}}));
  return r;
}};
statsBox.appendChild(statRow('files', stats.total_files || 0));
statsBox.appendChild(statRow('words', (stats.total_words || 0).toLocaleString()));
statsBox.appendChild(statRow('edges', DATA.edges.length));
statsBox.appendChild(statRow('threshold', DATA.threshold));
const byExt = stats.by_extension || {{}};
const topExt = Object.entries(byExt).sort((a,b)=>b[1]-a[1]).slice(0,6);
topExt.forEach(([k,v]) => statsBox.appendChild(statRow(k || '(none)', v)));

// ---- Cross-domain links ----
const crossBox = $('#cross-domain');
if (!DATA.top_cross_domain.length) {{
  crossBox.appendChild(create('div', {{class: 'empty', text: '(none above threshold)'}}));
}}
DATA.top_cross_domain.forEach(c => {{
  const row = create('div', {{class: 'cross-link'}});
  row.innerHTML = '<div><span class="sim">' + c.similarity.toFixed(2) + '</span> '
    + '<strong>' + c.source_domain + '</strong> ↔ <strong>' + c.target_domain + '</strong></div>'
    + '<div>' + escape(c.source.split('/').pop()) + ' / ' + escape(c.target.split('/').pop()) + '</div>'
    + '<div class="terms">' + (c.shared_terms || []).slice(0,4).join(', ') + '</div>';
  crossBox.appendChild(row);
}});

// ---- Force graph ----
const svgEl = document.querySelector('svg');
const width  = svgEl.clientWidth || 800;
const height = svgEl.clientHeight || 600;
const svg = d3.select('svg');
const root = svg.append('g');

// Zoom
const zoom = d3.zoom().scaleExtent([0.1, 8]).on('zoom', (e) => root.attr('transform', e.transform));
svg.call(zoom);
$('#reset-zoom').onclick = () => svg.transition().duration(400).call(zoom.transform, d3.zoomIdentity);

const linkLayer = root.append('g').attr('class', 'links');
const nodeLayer = root.append('g').attr('class', 'nodes');
const labelLayer = root.append('g').attr('class', 'labels');

let labelsOn = false;
$('#toggle-labels').onclick = () => {{ labelsOn = !labelsOn; updateLabels(); }};

// Map node id -> object
const nodeById = new Map();
DATA.nodes.forEach(n => {{
  n.r = Math.max(3, Math.min(20, 3 + Math.log2((n.word_count || 0) + 2)));
  nodeById.set(n.id, n);
}});

const linkObjs = DATA.edges.map(e => ({{
  source: e.source, target: e.target, sim: e.similarity, shared_terms: e.shared_terms
}}));

const sim = d3.forceSimulation(DATA.nodes)
  .force('charge', d3.forceManyBody().strength(-50))
  .force('link', d3.forceLink(linkObjs).id(d => d.id)
    .distance(d => 60 + (1 - d.sim) * 90).strength(d => Math.min(1, d.sim)))
  .force('center', d3.forceCenter(width/2, height/2))
  .force('collide', d3.forceCollide().radius(d => d.r + 2))
  .force('cluster', alpha => {{
    // Mild domain clustering: pull nodes toward per-domain centroid
    const centroids = {{}};
    DATA.nodes.forEach(n => {{
      const c = centroids[n.domain] = centroids[n.domain] || {{x:0,y:0,n:0}};
      c.x += n.x || 0; c.y += n.y || 0; c.n++;
    }});
    for (const d in centroids) {{ centroids[d].x /= centroids[d].n; centroids[d].y /= centroids[d].n; }}
    DATA.nodes.forEach(n => {{
      const c = centroids[n.domain];
      n.vx += (c.x - n.x) * 0.03 * alpha;
      n.vy += (c.y - n.y) * 0.03 * alpha;
    }});
  }});

const linkSel = linkLayer.selectAll('line')
  .data(linkObjs).enter().append('line')
  .attr('class', 'link')
  .attr('stroke-width', d => 0.5 + d.sim * 2);

const nodeSel = nodeLayer.selectAll('g.node')
  .data(DATA.nodes).enter().append('g').attr('class', 'node')
  .call(d3.drag()
    .on('start', (e,d) => {{ if (!e.active) sim.alphaTarget(0.3).restart(); d.fx=d.x; d.fy=d.y; }})
    .on('drag',  (e,d) => {{ d.fx=e.x; d.fy=e.y; }})
    .on('end',   (e,d) => {{ if (!e.active) sim.alphaTarget(0); d.fx=null; d.fy=null; }}));

// Shape per kind
nodeSel.each(function(d) {{
  const g = d3.select(this);
  const fill = domainColor[d.domain] || '#888';
  if (d.kind === 'image') {{
    g.append('rect').attr('x', -d.r).attr('y', -d.r).attr('width', d.r*2).attr('height', d.r*2)
      .attr('fill', fill).attr('stroke', '#000').attr('stroke-opacity', 0.4);
  }} else if (d.kind === 'code') {{
    const r = d.r;
    g.append('polygon').attr('points', `0,${{-r}} ${{r}},0 0,${{r}} ${{-r}},0`)
      .attr('fill', fill).attr('stroke', '#000').attr('stroke-opacity', 0.4);
  }} else {{
    g.append('circle').attr('r', d.r)
      .attr('fill', fill).attr('stroke', '#000').attr('stroke-opacity', 0.4);
  }}
}});

const labelSel = labelLayer.selectAll('text')
  .data(DATA.nodes).enter().append('text')
  .attr('class', 'label-text').attr('dx', 6).attr('dy', 3)
  .text(d => d.name);

function updateLabels() {{
  labelSel.style('display', labelsOn ? null : 'none');
}}
updateLabels();

// Tooltip
const tooltip = create('div', {{class: 'tooltip'}});
tooltip.style.display = 'none';
document.body.appendChild(tooltip);
nodeSel.on('mouseenter', (e, d) => {{
  tooltip.innerHTML = '<strong>' + escape(d.name) + '</strong><br>'
    + '<span style="color:var(--muted)">' + escape(d.domain) + ' • ' + escape(d.kind) + ' • '
    + (d.word_count || 0) + ' words</span>';
  tooltip.style.display = 'block';
}}).on('mousemove', (e) => {{
  tooltip.style.left = (e.clientX + 14) + 'px';
  tooltip.style.top  = (e.clientY + 14) + 'px';
}}).on('mouseleave', () => {{ tooltip.style.display = 'none'; }})
  .on('click', (e, d) => selectNode(d));

sim.on('tick', () => {{
  linkSel.attr('x1', d => d.source.x).attr('y1', d => d.source.y)
         .attr('x2', d => d.target.x).attr('y2', d => d.target.y);
  nodeSel.attr('transform', d => `translate(${{d.x}},${{d.y}})`);
  labelSel.attr('x', d => d.x).attr('y', d => d.y);
}});

// ---- Selection / detail panel ----
let selectedId = null;
function selectNode(d) {{
  selectedId = d.id;
  nodeSel.classed('selected', n => n.id === d.id);
  linkSel.classed('highlighted', l => l.source.id === d.id || l.target.id === d.id);
  const panel = $('#node-detail');
  panel.innerHTML = '';
  panel.appendChild(field('PATH', d.id));
  panel.appendChild(field('DOMAIN', d.domain + ' • ' + d.kind));
  panel.appendChild(field('SIZE', (d.size_bytes || 0).toLocaleString() + ' bytes'));
  panel.appendChild(field('WORDS', (d.word_count || 0).toLocaleString()));
  panel.appendChild(field('MODIFIED', (d.modified || '').replace('T', ' ').slice(0, 19)));
  if (d.preview) {{
    const wrap = create('div', {{class: 'field'}});
    wrap.appendChild(create('span', {{class: 'label', text: 'PREVIEW'}}));
    const pre = create('pre');
    pre.textContent = d.preview;
    wrap.appendChild(pre);
    panel.appendChild(wrap);
  }}
  const sims = (DATA.top_similar || {{}})[d.id] || [];
  const wrap = create('div', {{class: 'field'}});
  wrap.appendChild(create('span', {{class: 'label', text: 'TOP 3 SIMILAR'}}));
  if (!sims.length) wrap.appendChild(create('div', {{class: 'empty', text: '(no connections above threshold)'}}));
  sims.forEach(s => {{
    const link = create('div', {{class: 'similar-link'}});
    link.innerHTML = '<span class="sim" style="color:var(--accent)">' + s.similarity.toFixed(2) + '</span> '
      + escape(s.path);
    link.onclick = () => {{ const n = nodeById.get(s.path); if (n) selectNode(n); }};
    wrap.appendChild(link);
  }});
  panel.appendChild(wrap);
}}

function field(label, value) {{
  const w = create('div', {{class: 'field'}});
  w.appendChild(create('span', {{class: 'label', text: label}}));
  w.appendChild(create('div', {{text: value}}));
  return w;
}}

// ---- Search + filter ----
let query = '';
$('#search').addEventListener('input', e => {{ query = e.target.value.toLowerCase(); applyFilters(); }});

function applyFilters() {{
  nodeSel.style('display', d => visible(d) ? null : 'none');
  labelSel.style('display', d => (labelsOn && visible(d)) ? null : 'none');
  linkSel.style('display', l => (visible(l.source) && visible(l.target)) ? null : 'none');
}}
function visible(n) {{
  if (!activeDomains.has(n.domain)) return false;
  if (query) {{
    const hay = (n.name + ' ' + (n.preview || '') + ' ' + n.id).toLowerCase();
    if (!hay.includes(query)) return false;
  }}
  return true;
}}

function escape(s) {{
  return String(s).replace(/[&<>"']/g, c =>
    ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}})[c]);
}}
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    plugin_root = Path(__file__).resolve().parent.parent
    default_manifest = plugin_root / "_data" / "file_manifest.json"
    default_matrix = plugin_root / "_data" / "similarity_matrix.json"
    default_out = plugin_root / "_data" / "vault_map.html"

    ap = argparse.ArgumentParser(description="Render an interactive vault map HTML.")
    ap.add_argument("--manifest", default=str(default_manifest))
    ap.add_argument("--matrix", default=str(default_matrix))
    ap.add_argument("--out", default=str(default_out))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    manifest_path = Path(args.manifest)
    matrix_path = Path(args.matrix)
    if not manifest_path.exists():
        print(f"error: manifest not found: {manifest_path}", file=sys.stderr)
        return 2
    if not matrix_path.exists():
        print(f"error: similarity matrix not found: {matrix_path}", file=sys.stderr)
        return 2

    manifest = json.loads(manifest_path.read_text())
    matrix = json.loads(matrix_path.read_text())
    payload = _build_payload(manifest, matrix)
    html = _render_html(payload)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)

    if not args.quiet:
        n_nodes = len(payload["nodes"])
        n_edges = len(payload["edges"])
        print(f"rendered {n_nodes} nodes, {n_edges} edges → {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
