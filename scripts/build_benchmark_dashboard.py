"""Build self-contained HTML benchmark dashboard.

Reads JSON from ``reports/`` and inlines them into a single HTML file
so the dashboard works offline (no CORS issues from file://).

Outputs ``reports/benchmark_dashboard.html``. Run after every benchmark
change to refresh data. Open the file directly in a browser.

Usage::

    uv run python scripts/build_benchmark_dashboard.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"
OUT_PATH = REPORTS / "benchmark_dashboard.html"


def load(rel: str) -> object | None:
    p = ROOT / rel
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> None:
    data = {
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "compound_agg": load("reports/compound_aggregated.json"),
        "compound_runs": [load(f"reports/runs/compound_run{i}.json") for i in (1, 2, 3)],
        "planner_agg": load("reports/planner_aggregated.json"),
        "planner_runs": [load(f"reports/runs/planner_run{i}.json") for i in (1, 2, 3)],
        "spider_slice": load("reports/slice_spider.json"),
        "bird_slice": load("reports/slice_bird.json"),
    }

    json_blob = json.dumps(data, ensure_ascii=False)
    html = TEMPLATE.replace("/*DATA_PLACEHOLDER*/", json_blob)
    OUT_PATH.write_text(html, encoding="utf-8")
    print(f"Built dashboard → {OUT_PATH}")
    print(f"Open in browser: file:///{OUT_PATH.as_posix()}")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<title>Benchmark Dashboard — SQL Agents</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.0/dist/mermaid.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/marked@12.0.2/lib/marked.umd.min.js"></script>
<style>
  :root {
    --bg: #0b0e14;
    --panel: #131722;
    --panel2: #1c2030;
    --border: #2a2f42;
    --text: #d6dceb;
    --muted: #7c829a;
    --accent: #c8aa6e;
    --accent2: #d4bf81;
    --green: #4ade80;
    --red: #f87171;
    --yellow: #fbbf24;
    --blue: #60a5fa;
    --purple: #a78bfa;
  }
  * { box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    margin: 0; background: var(--bg); color: var(--text); font-size: 14px;
  }
  header {
    background: linear-gradient(180deg, #0f1320 0%, var(--bg) 100%);
    border-bottom: 1px solid var(--border);
    padding: 16px 24px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  header h1 {
    margin: 0; font-size: 18px; font-weight: 600;
    color: var(--accent);
    letter-spacing: 0.02em;
  }
  header .meta { color: var(--muted); font-size: 12px; }
  nav.tabs {
    display: flex; gap: 4px;
    background: var(--panel);
    padding: 0 24px;
    border-bottom: 1px solid var(--border);
    overflow-x: auto;
  }
  nav.tabs button {
    background: transparent;
    border: none;
    color: var(--muted);
    padding: 14px 18px;
    cursor: pointer;
    font-size: 13px;
    border-bottom: 2px solid transparent;
    white-space: nowrap;
    transition: all 0.15s;
  }
  nav.tabs button:hover { color: var(--text); }
  nav.tabs button.active {
    color: var(--accent);
    border-bottom-color: var(--accent);
  }
  main { padding: 24px; max-width: 1400px; margin: 0 auto; }
  .panel {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 20px;
    margin-bottom: 20px;
  }
  .panel h2 { margin: 0 0 12px; font-size: 16px; color: var(--accent2); }
  .panel h3 { margin: 16px 0 8px; font-size: 13px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }
  .grid { display: grid; gap: 16px; }
  .grid-2 { grid-template-columns: 1fr 1fr; }
  .grid-3 { grid-template-columns: 1fr 1fr 1fr; }
  .grid-4 { grid-template-columns: repeat(4, 1fr); }
  .card {
    background: var(--panel2);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 16px;
  }
  .card .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; }
  .card .value { font-size: 24px; font-weight: 600; color: var(--text); margin-top: 4px; }
  .card .delta { font-size: 12px; margin-top: 4px; }
  .card .delta.pos { color: var(--green); }
  .card .delta.neg { color: var(--red); }
  table {
    width: 100%; border-collapse: collapse; font-size: 13px;
  }
  table th, table td {
    padding: 8px 12px; text-align: left;
    border-bottom: 1px solid var(--border);
  }
  table th {
    color: var(--muted); font-weight: 500; font-size: 11px;
    text-transform: uppercase; letter-spacing: 0.05em;
    background: var(--panel2);
  }
  table tr:hover td { background: var(--panel2); }
  table .num { text-align: right; font-variant-numeric: tabular-nums; }
  table .pos { color: var(--green); }
  table .neg { color: var(--red); }
  .pill {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    background: var(--panel2);
    color: var(--muted);
  }
  .pill.green { background: rgba(74,222,128,0.15); color: var(--green); }
  .pill.red { background: rgba(248,113,113,0.15); color: var(--red); }
  .pill.yellow { background: rgba(251,191,36,0.15); color: var(--yellow); }
  .pill.blue { background: rgba(96,165,250,0.15); color: var(--blue); }
  .heatmap-grid {
    display: grid;
    gap: 2px;
    margin-top: 12px;
  }
  .heatmap-cell {
    height: 28px;
    display: flex; align-items: center; justify-content: center;
    border-radius: 3px;
    font-size: 11px;
    cursor: pointer;
    transition: transform 0.1s;
  }
  .heatmap-cell:hover { transform: scale(1.05); z-index: 2; }
  .heatmap-cell.hit { background: rgba(74,222,128,0.85); color: #052e16; font-weight: 600; }
  .heatmap-cell.partial { background: rgba(251,191,36,0.7); color: #422006; font-weight: 600; }
  .heatmap-cell.miss { background: rgba(248,113,113,0.6); color: #450a0a; }
  .heatmap-cell.empty { background: var(--panel2); color: var(--muted); }
  .heatmap-row-label, .heatmap-col-label {
    color: var(--muted); font-size: 11px; padding: 4px 6px;
    display: flex; align-items: center;
  }
  .heatmap-col-label { justify-content: center; }
  .heatmap-row-label { justify-content: flex-end; text-align: right; }
  .qid-detail {
    margin-top: 16px;
    padding: 16px;
    background: var(--panel2);
    border-left: 3px solid var(--accent);
    border-radius: 0 6px 6px 0;
    display: none;
  }
  .qid-detail.visible { display: block; }
  .qid-detail .question {
    font-size: 14px;
    color: var(--text);
    margin-bottom: 12px;
    line-height: 1.5;
  }
  .qid-detail .answer-block {
    background: var(--panel);
    border: 1px solid var(--border);
    padding: 10px 12px;
    border-radius: 4px;
    margin-top: 8px;
    font-size: 12px;
    color: var(--muted);
    white-space: pre-wrap;
    max-height: 200px;
    overflow-y: auto;
  }
  .qid-detail .answer-header {
    font-size: 11px;
    color: var(--accent2);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-top: 12px;
  }
  .legend {
    display: flex; gap: 12px; margin-top: 8px;
    font-size: 11px; color: var(--muted);
  }
  .legend .item { display: flex; align-items: center; gap: 4px; }
  .legend .swatch { width: 12px; height: 12px; border-radius: 2px; }
  .filter-bar {
    display: flex; gap: 8px; align-items: center;
    margin-bottom: 12px;
    flex-wrap: wrap;
  }
  .filter-bar input, .filter-bar select {
    background: var(--panel2);
    border: 1px solid var(--border);
    color: var(--text);
    padding: 6px 10px;
    border-radius: 4px;
    font-size: 13px;
    font-family: inherit;
  }
  .filter-bar label { color: var(--muted); font-size: 12px; }
  .source-files {
    color: var(--muted); font-size: 11px;
    margin-top: 16px; padding-top: 12px;
    border-top: 1px dashed var(--border);
  }
  .source-files code { background: var(--panel2); padding: 1px 6px; border-radius: 3px; }
  .chart-wrap { position: relative; height: 380px; }
  .narrative {
    background: rgba(168,139,250,0.06);
    border-left: 3px solid var(--purple);
    padding: 12px 16px;
    border-radius: 0 6px 6px 0;
    margin: 12px 0;
    font-size: 13px;
    line-height: 1.6;
  }
  .narrative strong { color: var(--accent2); }
  .empty-state {
    color: var(--muted); padding: 40px;
    text-align: center; font-style: italic;
  }
  button.primary {
    background: var(--accent); color: #1a1408; border: none;
    padding: 8px 16px; border-radius: 4px; cursor: pointer; font-weight: 600;
    font-size: 13px; transition: background 0.15s;
  }
  button.primary:hover { background: var(--accent2); }
  button.primary:disabled { opacity: 0.4; cursor: not-allowed; }
  button.ghost {
    background: transparent; color: var(--text); border: 1px solid var(--border);
    padding: 8px 14px; border-radius: 4px; cursor: pointer; font-size: 13px;
  }
  button.ghost:hover { background: var(--panel); }
  /* Runner tab */
  .runner-card {
    background: var(--panel2);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 16px;
    margin-bottom: 12px;
  }
  .runner-card h3 { margin: 0 0 6px; color: var(--accent2); font-size: 14px; text-transform: none; letter-spacing: 0; }
  .runner-card p { margin: 0 0 12px; color: var(--muted); font-size: 12px; line-height: 1.5; }
  .runner-card .controls { display: flex; gap: 10px; align-items: center; }
  .runner-card .controls input[type="number"] {
    background: var(--bg); border: 1px solid var(--border); color: var(--text);
    padding: 6px 10px; border-radius: 4px; width: 60px; font-family: inherit;
  }
  .runner-card button.primary {
    background: var(--accent); color: #1a1408; border: none;
    padding: 8px 16px; border-radius: 4px; cursor: pointer; font-weight: 600;
    font-size: 13px; transition: background 0.15s;
  }
  .runner-card button.primary:hover { background: var(--accent2); }
  .runner-card button.primary:disabled { opacity: 0.4; cursor: not-allowed; }
  .runner-card button.ghost {
    background: transparent; color: var(--text); border: 1px solid var(--border);
    padding: 8px 14px; border-radius: 4px; cursor: pointer; font-size: 13px;
  }
  .runner-card button.ghost:hover { background: var(--panel); }
  .job-row {
    background: var(--panel2); border: 1px solid var(--border); border-radius: 6px;
    padding: 12px 16px; margin-bottom: 8px;
    display: grid; grid-template-columns: auto 1fr auto auto auto; gap: 12px; align-items: center;
  }
  .job-row .job-status {
    padding: 3px 10px; border-radius: 999px; font-size: 11px;
    text-transform: uppercase; letter-spacing: 0.04em; font-weight: 600;
  }
  .job-row .job-status.pending  { background: rgba(125,125,125,0.2); color: var(--muted); }
  .job-row .job-status.running  { background: rgba(96,165,250,0.2);  color: var(--blue); }
  .job-row .job-status.completed{ background: rgba(74,222,128,0.2);  color: var(--green); }
  .job-row .job-status.failed   { background: rgba(248,113,113,0.2); color: var(--red); }
  .job-row .job-status.cancelled{ background: rgba(251,191,36,0.2);  color: var(--yellow); }
  .job-row .job-meta { color: var(--muted); font-size: 11px; }
  .job-row button.danger {
    background: transparent; color: var(--red); border: 1px solid var(--red);
    padding: 4px 10px; border-radius: 4px; cursor: pointer; font-size: 11px;
  }
  .job-row button.danger:hover { background: rgba(248,113,113,0.15); }
  /* Toast for auto-reload notification */
  #auto-reload-toast {
    position: fixed; top: 16px; right: 16px;
    background: var(--panel2);
    border: 1px solid var(--accent);
    border-radius: 6px;
    padding: 14px 18px;
    box-shadow: 0 4px 16px rgba(0,0,0,0.4);
    z-index: 9999;
    max-width: 380px;
    color: var(--text);
    font-size: 13px;
    display: none;
  }
  #auto-reload-toast.visible { display: block; }
  #auto-reload-toast .title {
    color: var(--green); font-weight: 600; margin-bottom: 6px;
    font-size: 14px;
  }
  #auto-reload-toast .meta { color: var(--muted); font-size: 12px; margin-bottom: 10px; }
  #auto-reload-toast .actions { display: flex; gap: 8px; justify-content: flex-end; }
  #auto-reload-toast .actions button {
    padding: 6px 12px; border-radius: 4px; font-size: 12px; cursor: pointer;
    border: none;
  }
  #auto-reload-toast .actions .primary {
    background: var(--accent); color: #1a1408; font-weight: 600;
  }
  #auto-reload-toast .actions .ghost {
    background: transparent; color: var(--muted); border: 1px solid var(--border);
  }
  #auto-reload-toast .actions .ghost:hover { color: var(--text); background: var(--panel); }
  #auto-reload-toast .countdown { color: var(--accent); font-weight: 600; }
  .job-row code { font-size: 11px; color: var(--accent2); }
  .log-viewer {
    background: #05080f; border: 1px solid var(--border); border-radius: 6px;
    padding: 12px 16px; margin-top: 12px; font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 11px; line-height: 1.5; color: #b5c0d6;
    max-height: 400px; overflow-y: auto; white-space: pre-wrap;
  }
  .log-viewer .log-meta { color: var(--accent2); font-size: 11px; margin-bottom: 8px; }
  .pulse {
    display: inline-block; width: 8px; height: 8px; border-radius: 50%;
    background: var(--blue); margin-right: 6px;
    animation: pulse 1.4s infinite;
  }
  @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.3; } }
  /* Spec deep-dive UI */
  .spec-tabs {
    display: flex; gap: 4px; margin-bottom: 12px;
    border-bottom: 1px solid var(--border);
  }
  .spec-tabs button {
    background: transparent; border: none; color: var(--muted);
    padding: 8px 14px; cursor: pointer; font-size: 12px;
    border-bottom: 2px solid transparent;
  }
  .spec-tabs button.active {
    color: var(--accent); border-bottom-color: var(--accent);
  }
  .info-md {
    line-height: 1.7; font-size: 13px;
  }
  .info-md h2 { color: var(--accent2); font-size: 15px; margin: 16px 0 8px; }
  .info-md h3 { color: var(--text); font-size: 13px; margin: 12px 0 6px; }
  .info-md table { font-size: 12px; margin: 8px 0; }
  .info-md th, .info-md td { padding: 6px 10px; }
  .info-md code { background: var(--panel2); padding: 1px 6px; border-radius: 3px; font-size: 11px; }
  .info-md blockquote {
    border-left: 3px solid var(--accent);
    padding: 4px 12px;
    margin: 12px 0;
    background: rgba(200,170,110,0.05);
    color: var(--text);
  }
  .info-md ul, .info-md ol { padding-left: 22px; }
  .mermaid-wrap {
    background: #fafafa; border-radius: 6px; padding: 16px;
    margin-top: 8px; text-align: center;
    overflow-x: auto;
  }
  .mermaid-wrap svg { max-width: 100%; height: auto; }
  .arch-list {
    display: grid;
    gap: 18px;
  }
  .arch-header {
    display: flex;
    justify-content: space-between;
    gap: 16px;
    align-items: flex-start;
    flex-wrap: wrap;
  }
  .arch-title {
    margin: 0;
  }
  .arch-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .arch-meta .pill {
    margin: 0;
    white-space: nowrap;
  }
  .arch-notes {
    margin: 10px 0 0;
    padding-left: 18px;
    color: var(--muted);
    font-size: 12px;
    line-height: 1.6;
  }
  .arch-note-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 12px;
    margin-top: 12px;
  }
  .arch-note {
    background: var(--panel2);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 12px;
    font-size: 12px;
    line-height: 1.55;
    color: var(--muted);
  }
  .arch-note strong {
    display: block;
    color: var(--text);
    margin-bottom: 4px;
  }
  .knob-row {
    display: grid;
    grid-template-columns: 180px 1fr;
    gap: 12px;
    margin-bottom: 10px;
    align-items: start;
  }
  .knob-row label { color: var(--text); font-size: 13px; padding-top: 6px; }
  .knob-row .help { color: var(--muted); font-size: 11px; margin-top: 4px; }
  .knob-row input[type="text"], .knob-row select, .knob-row input[type="number"] {
    background: var(--bg); border: 1px solid var(--border); color: var(--text);
    padding: 6px 10px; border-radius: 4px; width: 100%;
    font-family: inherit; font-size: 13px;
  }
  .knob-row .checkbox-wrap {
    display: flex; align-items: center; gap: 8px;
    padding-top: 6px;
  }
  .preview-cmd {
    background: #05080f; padding: 10px; border-radius: 4px;
    font-family: "JetBrains Mono", Consolas, monospace; font-size: 11px;
    color: #b5c0d6; margin-top: 10px;
    word-break: break-all;
  }
  /* Sample trace timeline */
  .trace-phase {
    background: var(--panel2);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 14px 18px;
    margin-bottom: 14px;
  }
  .trace-phase > h3 {
    margin: 0 0 4px;
    color: var(--accent);
    font-size: 14px;
    text-transform: none;
    letter-spacing: 0;
  }
  .trace-phase > .ph-desc { color: var(--muted); font-size: 12px; margin-bottom: 12px; }
  .trace-item {
    border-left: 3px solid var(--border);
    padding: 8px 12px;
    margin-bottom: 8px;
    background: var(--panel);
    border-radius: 0 4px 4px 0;
  }
  .trace-item.system_message  { border-left-color: #7c829a; }
  .trace-item.human_message   { border-left-color: var(--blue); }
  .trace-item.ai_message      { border-left-color: var(--purple); }
  .trace-item.ai_with_tools   { border-left-color: var(--accent); }
  .trace-item.tool_message    { border-left-color: var(--green); }
  .trace-item .ti-head {
    display: flex; justify-content: space-between; align-items: center;
    font-size: 11px;
    color: var(--muted);
    margin-bottom: 6px;
  }
  .trace-item .ti-type {
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }
  .trace-item.system_message .ti-type  { color: #7c829a; }
  .trace-item.human_message  .ti-type  { color: var(--blue); }
  .trace-item.ai_message     .ti-type  { color: var(--purple); }
  .trace-item.ai_with_tools  .ti-type  { color: var(--accent); }
  .trace-item.tool_message   .ti-type  { color: var(--green); }
  .trace-item .ti-body {
    white-space: pre-wrap;
    word-break: break-word;
    font-size: 12px;
    line-height: 1.6;
    color: var(--text);
    max-height: 220px;
    overflow-y: auto;
    background: rgba(255,255,255,0.02);
    padding: 8px 10px;
    border-radius: 3px;
    font-family: "JetBrains Mono", Consolas, monospace;
  }
  .trace-item .ti-body.collapsed { max-height: 70px; }
  .trace-item .ti-toggle {
    color: var(--accent2); cursor: pointer; font-size: 10px;
    margin-left: 8px;
  }
  .trace-item .tool-call-pill {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 10px;
    background: rgba(200,170,110,0.15);
    color: var(--accent);
    margin-right: 4px;
    font-family: "JetBrains Mono", Consolas, monospace;
  }
  .trace-args {
    background: #05080f;
    padding: 6px 10px;
    border-radius: 3px;
    font-size: 11px;
    color: #b5c0d6;
    margin-top: 4px;
    font-family: "JetBrains Mono", Consolas, monospace;
    max-height: 120px;
    overflow-y: auto;
  }
  .sample-header {
    background: var(--panel2); border: 1px solid var(--border);
    border-radius: 6px; padding: 14px 18px; margin-bottom: 14px;
  }
  .sample-header .row { display: flex; gap: 18px; flex-wrap: wrap; font-size: 12px; color: var(--muted); }
  .sample-header .row strong { color: var(--accent2); margin-right: 4px; }
  .question-text {
    color: var(--text); font-size: 14px;
    background: rgba(96,165,250,0.05);
    padding: 10px 14px; border-left: 3px solid var(--blue);
    border-radius: 0 4px 4px 0; margin: 10px 0;
  }
</style>
</head>
<body>
<header>
  <h1>📊 Benchmark Dashboard — SQL Agents Thesis</h1>
  <span class="meta">Generated: <span id="meta-generated"></span></span>
</header>
<nav class="tabs" id="tabs"></nav>
<main id="main"></main>

<div id="auto-reload-toast" role="alert">
  <div class="title">✅ Benchmark hoàn tất</div>
  <div class="meta" id="auto-reload-meta">Job <code id="auto-reload-jobid"></code> đã xong. Page sẽ reload trong <span class="countdown" id="auto-reload-countdown">5</span>s để cập nhật data tabs.</div>
  <div class="actions">
    <button class="ghost" id="auto-reload-cancel">Để sau</button>
    <button class="primary" id="auto-reload-now">↻ Reload ngay</button>
  </div>
</div>

<script>
const DATA = /*DATA_PLACEHOLDER*/;
document.getElementById("meta-generated").textContent = DATA.generated_at;

// ------------ Helpers --------------
function fmtPct(v, decimals=1) {
  if (v === null || v === undefined) return "—";
  return (v * 100).toFixed(decimals) + "%";
}
function fmtPP(v, decimals=1) {
  if (v === null || v === undefined) return "—";
  const s = (v * 100).toFixed(decimals);
  return (v >= 0 ? "+" : "") + s + "pp";
}
function fmtUSD(v, decimals=2) {
  if (v === null || v === undefined) return "—";
  return "$" + Number(v).toFixed(decimals);
}
function fmtNum(v, decimals=0) {
  if (v === null || v === undefined) return "—";
  return Number(v).toLocaleString(undefined, {maximumFractionDigits: decimals});
}
function fmtSec(v, decimals=2) {
  if (v === null || v === undefined) return "—";
  return Number(v).toFixed(decimals) + "s";
}
function meanStdCell(metric) {
  if (!metric) return "—";
  const mean = metric.mean;
  const std = metric.std || 0;
  return `<span>${fmtCell(metric.mean, true)}</span> <span style="color:var(--muted);font-size:11px">± ${fmtCell(std, false)}</span>`;
}
function fmtCell(v, isMean) {
  // We don't know the unit — leave caller to format
  return v.toFixed(4);
}

function el(tag, cls, html) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (html !== undefined) e.innerHTML = html;
  return e;
}

// ------------- Tab system -------------
const TABS = [
  {id: "architecture", label: "🏗️ Kiến trúc"},
  {id: "overview", label: "🏆 Overview & Pareto"},
  {id: "compound", label: "🔬 Compound (BIRD financial 14q)"},
  {id: "planner",  label: "🧭 Planner (BIRD multi-step 6q)"},
  {id: "spider",   label: "🕸️ Spider 60q"},
  {id: "bird",     label: "🐦 BIRD 112q"},
  {id: "runner",   label: "🚀 Run Benchmarks"},
];
let currentTab = "overview";

// ------------- Server detection -------------
// Static-mode (file://) → runner shows offline notice.
// Server-mode (via dashboard_server.py) → runner is functional.
const SERVER_MODE = location.protocol.startsWith("http");
let activeJobId = null;
let pollTimer = null;
// Track last-seen status per job_id to detect running→done transitions.
const _jobLastStatus = {};
let _autoReloadTimer = null;
let _autoReloadDeadline = 0;

function renderTabs() {
  const nav = document.getElementById("tabs");
  nav.innerHTML = "";
  TABS.forEach(t => {
    const b = el("button", t.id === currentTab ? "active" : "");
    b.textContent = t.label;
    b.onclick = () => { currentTab = t.id; renderTabs(); renderMain(); };
    nav.appendChild(b);
  });
}

function renderMain() {
  const main = document.getElementById("main");
  main.innerHTML = "";
  const fn = {
    architecture: renderArchitecture,
    overview: renderOverview,
    compound: renderCompound,
    planner: renderPlanner,
    spider: renderSpider,
    bird: renderBird,
    runner: renderRunner,
  }[currentTab];
  if (fn) fn(main);
}

// ============== System Architecture tab ==============
const SYSTEM_ARCHITECTURES = [
  {
    id: "benchmark-harness",
    title: "Benchmark harness",
    subtitle: "Luồng chung từ câu hỏi đến JSONL, aggregate và dashboard.",
    tags: ["mọi benchmark", "runner/evaluator", "reports"],
    notes: [
      "Spider/BIRD: evaluator so sánh kết quả execute predicted SQL với gold SQL.",
      "Compound/planner: aggregate từ manual runs, tập trung vào routing, final answer, cost và latency.",
      "Dashboard này đọc trực tiếp reports/*.json và reports/runs/*.json."
    ],
    diagram: `
flowchart LR
  CFG["Cấu hình experiment"]:::input --> RUN["Benchmark runner"]:::agent
  Q["Tập câu hỏi"]:::input --> RUN
  DB["SQLite database"]:::schema --> RUN
  RUN --> SYS{"Chọn system"}:::decision
  SYS -->|baseline| B["baseline_v1"]:::agent
  SYS -->|agent| A["agent profile"]:::agent
  SYS -->|manual compound| M["script analysis/planner thủ công"]:::agent
  B --> RAW["JSONL / run JSON"]:::out
  A --> RAW
  M --> RAW
  RAW --> EVAL["evaluate.py / aggregate_runs.py / slice_analysis.py"]:::exec
  EVAL --> REP["reports/*.json"]:::out
  REP --> UI["benchmark_dashboard.html"]:::metric
  classDef input fill:#dbeafe,stroke:#2563eb,color:#111827
  classDef schema fill:#dcfce7,stroke:#16a34a,color:#111827
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#111827
  classDef decision fill:#fef3c7,stroke:#d97706,color:#111827
  classDef exec fill:#fee2e2,stroke:#dc2626,color:#111827
  classDef out fill:#f3f4f6,stroke:#6b7280,color:#111827
  classDef metric fill:#fff7ed,stroke:#ea580c,color:#111827
`.trim()
  },
  {
    id: "baseline-v1",
    title: "baseline_v1",
    subtitle: "Single LLM zero-shot: schema markdown được inject thẳng vào prompt, không dùng tool.",
    tags: ["một lần gọi LLM", "tool_calls = 0", "Spider/BIRD"],
    notes: [
      "Nhận schema đã lọc theo DB/question, tạo một prompt duy nhất và yêu cầu sinh SQL.",
      "Không có schema exploration, không retry, không execute_sql trong agent.",
      "Benchmark lấy SQL text, chạy safe_execute, rồi so sánh rows với gold SQL."
    ],
    diagram: `
flowchart LR
  Q["Câu hỏi"]:::input --> PB["Tạo prompt zero-shot"]:::prompt
  SC["Schema markdown<br/>chỉ các bảng được phép"]:::schema --> PB
  PB --> LLM["ChatOpenAI<br/>một lần gọi"]:::llm
  LLM --> SQL["SQL dự đoán"]:::sql
  SQL --> PEX["safe_execute(predicted)"]:::exec
  GSQL["Gold SQL"]:::gold --> GEX["safe_execute(gold)"]:::exec
  PEX --> CMP["So sánh result rows<br/>execution_match"]:::metric
  GEX --> CMP
  CMP --> OUT["Dòng JSONL<br/>tool_calls=0"]:::out
  classDef input fill:#dbeafe,stroke:#2563eb,color:#111827
  classDef schema fill:#dcfce7,stroke:#16a34a,color:#111827
  classDef prompt fill:#fef3c7,stroke:#d97706,color:#111827
  classDef llm fill:#ede9fe,stroke:#7c3aed,color:#111827
  classDef sql fill:#e0f2fe,stroke:#0284c7,color:#111827
  classDef exec fill:#fee2e2,stroke:#dc2626,color:#111827
  classDef gold fill:#f3f4f6,stroke:#6b7280,color:#111827
  classDef metric fill:#fff7ed,stroke:#ea580c,color:#111827
  classDef out fill:#f3f4f6,stroke:#6b7280,color:#111827
`.trim()
  },
  {
    id: "sql-agent-starter",
    title: "sql_agent_starter",
    subtitle: "ReAct SQL agent với 2 tool: get_schema(table_filter) và execute_sql(query).",
    tags: ["vòng ReAct", "schema tool", "execute tool"],
    notes: [
      "Agent có thể tự hỏi schema liên quan thay vì nhận toàn bộ schema trong prompt.",
      "execute_sql được gọi trong vòng ReAct; benchmark trích last execute_sql làm predicted_sql.",
      "Phù hợp user-facing SQL chat, nhưng nếu SQL lỗi thì không có vòng sửa lỗi riêng."
    ],
    diagram: `
flowchart LR
  Q["Câu hỏi"]:::input --> A["sql_agent_starter<br/>vòng ReAct"]:::agent
  A --> GS["tool: get_schema(table_filter)"]:::tool
  GS --> SCH["Schema liên quan"]:::schema
  SCH --> A
  A --> EX["tool: execute_sql(query)"]:::tool
  EX --> RES["Rows hoặc lỗi SQL"]:::exec
  RES --> A
  A --> MSG["Messages + final answer"]:::out
  MSG --> PICK["Trích last execute_sql<br/>làm predicted_sql"]:::metric
  PICK --> EVAL["Evaluator execute + so sánh"]:::exec
  classDef input fill:#dbeafe,stroke:#2563eb,color:#111827
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#111827
  classDef tool fill:#dcfce7,stroke:#16a34a,color:#111827
  classDef schema fill:#ecfccb,stroke:#65a30d,color:#111827
  classDef exec fill:#fee2e2,stroke:#dc2626,color:#111827
  classDef out fill:#f3f4f6,stroke:#6b7280,color:#111827
  classDef metric fill:#fff7ed,stroke:#ea580c,color:#111827
`.trim()
  },
  {
    id: "sql-agent-with-retry",
    title: "sql_agent_with_retry",
    subtitle: "sql_agent_starter được bọc bằng outer LangGraph validate -> retry nếu execute_sql lỗi.",
    tags: ["tự sửa lỗi", "tối đa 3 lần retry", "Spider/BIRD"],
    notes: [
      "Lần đầu vẫn chạy starter agent như bình thường.",
      "Nếu last execute_sql trả về lỗi, graph thêm reminder rõ lỗi và cho agent thử lại.",
      "Nếu hết giới hạn retry hoặc không có lỗi SQL, output được đưa sang evaluator."
    ],
    diagram: `
flowchart TD
  Q["Câu hỏi"]:::input --> G["Outer retry graph"]:::agent
  G --> INNER["Chạy sql_agent_starter"]:::agent
  INNER --> LAST{"Last execute_sql có lỗi?"}:::decision
  LAST -->|không| OUT["Trả messages"]:::out
  LAST -->|có| LIMIT{"Còn lượt retry?"}:::decision
  LIMIT -->|có| REM["Thêm reminder lỗi SQL rõ ràng<br/>retry_count + 1"]:::prompt
  REM --> INNER
  LIMIT -->|không| OUT
  OUT --> PICK["Trích last SQL"]:::metric
  PICK --> EVAL["Evaluator execute + so sánh"]:::exec
  classDef input fill:#dbeafe,stroke:#2563eb,color:#111827
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#111827
  classDef decision fill:#fef3c7,stroke:#d97706,color:#111827
  classDef prompt fill:#fff7ed,stroke:#ea580c,color:#111827
  classDef out fill:#f3f4f6,stroke:#6b7280,color:#111827
  classDef metric fill:#e0f2fe,stroke:#0284c7,color:#111827
  classDef exec fill:#fee2e2,stroke:#dc2626,color:#111827
`.trim()
  },
  {
    id: "analysis-agent",
    title: "analysis_agent variants",
    subtitle: "Dùng cho compound analytical benchmark, không phải Spider/BIRD single-SQL.",
    tags: ["tools_off", "tools_on", "tools_on_few_shot"],
    notes: [
      "Cùng một agent code, khác nhau ở enable_analysis_tools và enable_few_shot.",
      "Specialized tools đo routing: detect_anomalies, compare_periods, decompose_change.",
      "Metric chính là routing_accuracy, specialized_tool usage, answer rate, cost và latency."
    ],
    diagram: `
flowchart LR
  Q["Câu hỏi compound"]:::input --> CFG{"Variant flags"}:::decision
  CFG -->|tools_off| A["analysis_agent<br/>ReAct loop"]:::agent
  CFG -->|tools_on| A
  CFG -->|tools_on_few_shot| FS["Ví dụ few-shot routing"]:::prompt
  FS --> A
  A --> GS["get_schema"]:::tool
  GS --> A
  A --> SQL["execute_sql"]:::tool
  SQL --> A
  A --> CH["make_chart"]:::tool
  CH --> A
  A --> SP["specialized analysis tools<br/>detect_anomalies / compare_periods / decompose_change"]:::tool
  SP --> A
  A --> OUT["Final answer dạng insight"]:::out
  OUT --> MET["Metrics<br/>routing_accuracy<br/>tool usage<br/>cost latency"]:::metric
  classDef input fill:#dbeafe,stroke:#2563eb,color:#111827
  classDef decision fill:#fef3c7,stroke:#d97706,color:#111827
  classDef prompt fill:#fff7ed,stroke:#ea580c,color:#111827
  classDef agent fill:#ede9fe,stroke:#7c3aed,color:#111827
  classDef tool fill:#dcfce7,stroke:#16a34a,color:#111827
  classDef out fill:#f3f4f6,stroke:#6b7280,color:#111827
  classDef metric fill:#e0f2fe,stroke:#0284c7,color:#111827
`.trim()
  },
  {
    id: "planner-agent",
    title: "planner_agent",
    subtitle: "Mẫu supervisor: lập kế hoạch -> chạy các specialist step -> tổng hợp final answer.",
    tags: ["multi-step", "sql + analysis specialists", "planner benchmark"],
    notes: [
      "Planner LLM tách câu hỏi thành JSON plan gồm nhiều step.",
      "Dispatcher đưa step SQL sang sql_agent_with_retry, step analysis sang analysis_agent_few_shot.",
      "Aggregator LLM tổng hợp step_results thành final answer; metric đo plan_count, agent_mix, answer rate, cost và latency."
    ],
    diagram: `
flowchart TD
  Q["Câu hỏi multi-step"]:::input --> PL["planner_agent<br/>planner LLM"]:::planner
  PL --> PLAN["JSON plan<br/>N step có thể chạy"]:::plan
  PLAN --> DISP["execute_steps dispatcher"]:::agent
  DISP -->|agent_type = sql| SQL["sql_agent_with_retry"]:::agent
  DISP -->|agent_type = analysis| ANA["analysis_agent_few_shot"]:::agent
  SQL --> STEP["step_results"]:::out
  ANA --> STEP
  STEP --> AGG["Aggregator LLM<br/>tổng hợp final answer"]:::planner
  AGG --> OUT["Final answer"]:::out
  OUT --> MET["Metrics<br/>plan_count_match<br/>agent_mix_match<br/>cost latency"]:::metric
  classDef input fill:#dbeafe,stroke:#2563eb,color:#111827
  classDef planner fill:#ede9fe,stroke:#7c3aed,color:#111827
  classDef plan fill:#fef3c7,stroke:#d97706,color:#111827
  classDef agent fill:#dcfce7,stroke:#16a34a,color:#111827
  classDef out fill:#f3f4f6,stroke:#6b7280,color:#111827
  classDef metric fill:#e0f2fe,stroke:#0284c7,color:#111827
`.trim()
  }
];

function renderArchitecture(main) {
  const intro = el("div", "panel");
  intro.appendChild(el("h2", "", "Kiến trúc hệ thống"));
  intro.appendChild(el("div", "narrative",
    "Tab này vẽ luồng benchmark ở mức system, khác với sample trace là luồng thực tế của một câu hỏi cụ thể. " +
    "Dùng nó để nhìn nhanh system nào là single-call, system nào có tool, retry, hoặc supervisor planner."
  ));
  const notes = el("div", "arch-note-grid");
  notes.innerHTML = `
    <div class="arch-note"><strong>Loại A: Spider/BIRD</strong>So sánh predicted SQL với gold SQL bằng execution_match. Các system chính: <code>baseline_v1</code>, <code>sql_agent_starter</code>, <code>sql_agent_with_retry</code>.</div>
    <div class="arch-note"><strong>Loại B: compound</strong>Đo routing và khả năng gọi đúng analysis tools. Variant là <code>tools_off</code>, <code>tools_on</code>, <code>tools_on_few_shot</code>.</div>
    <div class="arch-note"><strong>Planner</strong>Đo chi phí của supervisor pattern: planner tách bước, specialist thực thi, aggregator tổng hợp.</div>
  `;
  intro.appendChild(notes);
  main.appendChild(intro);

  const list = el("div", "arch-list");
  SYSTEM_ARCHITECTURES.forEach(item => {
    const panel = el("section", "panel");
    const header = el("div", "arch-header");
    header.innerHTML = `
      <div>
        <h2 class="arch-title">${escapeHtml(item.title)}</h2>
        <div class="help">${escapeHtml(item.subtitle)}</div>
      </div>
      <div class="arch-meta">${item.tags.map(t => `<span class="pill">${escapeHtml(t)}</span>`).join("")}</div>
    `;
    panel.appendChild(header);

    const wrap = el("div", "mermaid-wrap");
    wrap.id = `arch-diagram-${item.id}`;
    wrap.textContent = item.diagram;
    panel.appendChild(wrap);

    const ul = el("ul", "arch-notes");
    ul.innerHTML = item.notes.map(n => `<li>${escapeHtml(n)}</li>`).join("");
    panel.appendChild(ul);
    list.appendChild(panel);
  });
  main.appendChild(list);

  setTimeout(() => {
    if (window.mermaid) {
      mermaid.initialize({startOnLoad: false, theme: "neutral", flowchart: {curve: "basis"}});
    }
    SYSTEM_ARCHITECTURES.forEach(item => {
      renderMermaid(item.diagram, `arch-diagram-${item.id}`, `arch-${item.id}`);
    });
  }, 0);
}

// ============== Overview tab ==============
function renderOverview(main) {
  // Compute Pareto points across all benchmarks
  const points = [];
  function addAgg(agg, dataset, accuracyKey) {
    if (!agg) return;
    agg.conditions.forEach(c => {
      const m = c.metrics_agg;
      const acc = (m[accuracyKey] || m.final_answer_rate || {}).mean;
      const cost = (m.cost_per_1k_queries_usd || {}).mean;
      const lat = (m.avg_elapsed_seconds || {}).mean;
      if (acc != null && cost != null) {
        points.push({label: c.condition, dataset, accuracy: acc * 100, cost, latency: lat});
      }
    });
  }
  addAgg(DATA.compound_agg, "BIRD financial 14q (compound)", "routing_accuracy");
  addAgg(DATA.planner_agg, "BIRD financial 6q (multi-step)", "final_answer_rate");

  // Slice JSONs (Spider/BIRD single-SQL) — compute cost from token counts
  function addSlice(slice, dataset) {
    if (!slice) return;
    Object.entries(slice.global || {}).forEach(([sname, st]) => {
      const total = st.total || 0;
      if (!total) return;
      const acc = st.correct / total;
      const inToks = st.avg_input_tokens || 0;
      const outToks = st.avg_output_tokens || 0;
      const fallbackCost = ((inToks / 1e6) * 0.15 + (outToks / 1e6) * 0.60) * 1000;
      const cost = st.cost_per_1k_queries_usd ?? fallbackCost;
      points.push({
        label: sname,
        dataset,
        accuracy: acc * 100,
        cost,
        latency: (st.avg_latency_ms || 0) / 1000,
      });
    });
  }
  addSlice(DATA.spider_slice, "Spider 60q (single-SQL)");
  addSlice(DATA.bird_slice, "BIRD 112q (single-SQL)");

  // Mark Pareto-optimal per dataset
  const byDs = {};
  points.forEach(p => { (byDs[p.dataset] ||= []).push(p); });
  Object.values(byDs).forEach(arr => {
    arr.forEach(p => {
      p.pareto = !arr.some(q =>
        q !== p &&
        q.accuracy >= p.accuracy && q.cost <= p.cost &&
        (q.accuracy > p.accuracy || q.cost < p.cost)
      );
    });
  });

  // Summary cards
  const cards = el("div", "grid grid-4");
  Object.entries(byDs).forEach(([ds, arr]) => {
    const winner = arr.find(p => p.pareto && p.accuracy === Math.max(...arr.filter(x => x.pareto).map(x => x.accuracy)));
    if (!winner) return;
    const c = el("div", "card");
    c.innerHTML = `
      <div class="label">${ds}</div>
      <div class="value">${winner.label}</div>
      <div class="delta pos">${winner.accuracy.toFixed(1)}% • ${fmtUSD(winner.cost)}/1k</div>
    `;
    cards.appendChild(c);
  });
  const cardsPanel = el("div", "panel");
  cardsPanel.appendChild(el("h2", "", "🏆 Pareto-optimal system per dataset"));
  cardsPanel.appendChild(cards);
  main.appendChild(cardsPanel);

  // Pareto chart
  const chartPanel = el("div", "panel");
  chartPanel.appendChild(el("h2", "", "📈 Accuracy vs Cost (per dataset)"));
  chartPanel.appendChild(el("div", "narrative",
    "Mỗi dataset 1 màu. Điểm có viền vàng là <strong>Pareto-optimal</strong> trong dataset đó (không có system nào vừa accuracy ≥ vừa cost ≤). " +
    "Dataset Spider/BIRD single-SQL: <strong>baseline_v1 dominate</strong> (10x rẻ hơn + accuracy cao hơn). Multi-step: planner bị dominate bởi few-shot baseline."
  ));
  const wrap = el("div", "chart-wrap");
  const canvas = el("canvas");
  wrap.appendChild(canvas);
  chartPanel.appendChild(wrap);
  main.appendChild(chartPanel);

  const dsColors = {
    "BIRD financial 14q (compound)": "#a78bfa",
    "BIRD financial 6q (multi-step)": "#fbbf24",
    "Spider 60q (single-SQL)": "#60a5fa",
    "BIRD 112q (single-SQL)": "#4ade80",
  };
  const datasets = Object.keys(byDs).map(ds => ({
    label: ds,
    data: byDs[ds].map(p => ({x: p.cost, y: p.accuracy, raw: p})),
    backgroundColor: dsColors[ds] || "#7c829a",
    pointBorderColor: byDs[ds].map(p => p.pareto ? "#c8aa6e" : "rgba(0,0,0,0)"),
    pointBorderWidth: byDs[ds].map(p => p.pareto ? 3 : 0),
    pointRadius: 8,
    pointHoverRadius: 10,
  }));
  new Chart(canvas, {
    type: "scatter",
    data: { datasets },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: "#d6dceb" } },
        tooltip: {
          callbacks: {
            label: ctx => {
              const p = ctx.raw.raw;
              return `${p.label} • ${p.accuracy.toFixed(1)}% • $${p.cost.toFixed(2)}/1k${p.pareto ? " • PARETO" : ""}`;
            }
          }
        }
      },
      scales: {
        x: {
          title: { display: true, text: "Cost / 1k queries (USD)", color: "#7c829a" },
          ticks: { color: "#7c829a", callback: v => "$" + v.toFixed(2) },
          grid: { color: "#2a2f42" },
        },
        y: {
          title: { display: true, text: "Accuracy (%)", color: "#7c829a" },
          ticks: { color: "#7c829a", callback: v => v + "%" },
          grid: { color: "#2a2f42" },
          min: 0, max: 100,
        }
      }
    }
  });

  // Sortable Pareto table
  const tablePanel = el("div", "panel");
  tablePanel.appendChild(el("h2", "", "📋 Detailed metrics"));
  const tbl = el("table");
  tbl.innerHTML = `
    <thead><tr>
      <th>Dataset</th><th>System / Condition</th>
      <th class="num">Accuracy</th>
      <th class="num">Cost / 1k</th>
      <th class="num">Latency</th>
      <th>Pareto</th>
    </tr></thead><tbody></tbody>
  `;
  const tbody = tbl.querySelector("tbody");
  points.sort((a, b) => a.dataset.localeCompare(b.dataset) || b.accuracy - a.accuracy);
  points.forEach(p => {
    const tr = el("tr");
    tr.innerHTML = `
      <td>${p.dataset}</td>
      <td><code>${p.label}</code></td>
      <td class="num">${p.accuracy.toFixed(1)}%</td>
      <td class="num">${fmtUSD(p.cost)}</td>
      <td class="num">${fmtSec(p.latency)}</td>
      <td>${p.pareto ? '<span class="pill green">✅ optimal</span>' : '<span class="pill">dominated</span>'}</td>
    `;
    tbody.appendChild(tr);
  });
  tablePanel.appendChild(tbl);
  main.appendChild(tablePanel);

  const sources = el("div", "source-files");
  sources.innerHTML = "Source: <code>compound_aggregated.json</code>, <code>planner_aggregated.json</code>, <code>slice_spider.json</code>, <code>slice_bird.json</code>. Cost cho Spider/BIRD dùng <code>cost_per_1k_queries_usd</code> nếu có; nếu thiếu thì fallback từ token averages × $0.15/$0.60 per 1M.";
  main.appendChild(sources);
}

// ============== Compound tab ==============
function renderCompound(main) {
  if (!DATA.compound_agg) {
    main.appendChild(el("div", "empty-state", "No compound data."));
    return;
  }
  const agg = DATA.compound_agg;
  renderAggregateMetrics(main, agg, "Compound (BIRD financial 14q × 3 conditions × 3 runs)",
    "<strong>Headline</strong>: tools_on +62pp routing vs tools_off, std 4pp với 3 runs + temp=0.0. " +
    "Few-shot delta +4.8pp ± 6pp → <strong>không decisively significant</strong> (overlap intervals). " +
    "Tất cả 3 conditions đều Pareto-optimal trên frontier accuracy-vs-cost của dataset này."
  );

  // Per-question heatmap
  renderPerQuestionHeatmap(main, agg, DATA.compound_runs, "compound");
}

// ============== Planner tab ==============
function renderPlanner(main) {
  if (!DATA.planner_agg) {
    main.appendChild(el("div", "empty-state", "No planner data."));
    return;
  }
  const agg = DATA.planner_agg;
  renderAggregateMetrics(main, agg, "Planner (BIRD multi-step 6q × 2 conditions × 3 runs)",
    "<strong>Outcome B confirmed</strong>: planner 100% answer rate (tied baseline) nhưng tốn <strong>+37% cost</strong> ($6.70 vs $4.88 / 1k) + <strong>+70% latency</strong>. " +
    "Plan match 94.4% ± 9.6pp (1 miss out of 18 plans). Pareto-DOMINATED bởi <code>analysis_agent_few_shot</code>."
  );

  renderPerQuestionHeatmap(main, agg, DATA.planner_runs, "planner");
}

// ============== Spider tab ==============
function renderSpider(main) { renderSliceTab(main, DATA.spider_slice, "Spider", "spider"); }

// ============== BIRD tab ==============
function renderBird(main)   { renderSliceTab(main, DATA.bird_slice, "BIRD", "bird"); }

function renderSliceTab(main, slice, name, runnerKind) {
  if (!slice) {
    main.appendChild(el("div", "empty-state", `No ${name} slice data.`));
    renderRunBenchmarkCta(main, runnerKind, name);
    return;
  }

  const sysNames = Object.keys(slice.global);
  const baseline = slice.baseline || sysNames[0];

  // Headline cards
  const cards = el("div", "grid grid-3");
  sysNames.forEach(s => {
    const st = slice.global[s];
    const acc = st.total ? (st.correct / st.total) : 0;
    const c = el("div", "card");
    c.innerHTML = `
      <div class="label">${s}${s === baseline ? " (baseline)" : ""}</div>
      <div class="value">${(acc * 100).toFixed(1)}%</div>
      <div class="delta">${st.correct}/${st.total} correct • ${fmtNum(st.avg_latency_ms)}ms avg</div>
    `;
    cards.appendChild(c);
  });
  const headlinePanel = el("div", "panel");
  headlinePanel.appendChild(el("h2", "", `${name} — Global accuracy (${slice.n_questions} questions)`));
  headlinePanel.appendChild(cards);
  main.appendChild(headlinePanel);
  renderRunBenchmarkCta(main, runnerKind, name);

  // By difficulty
  if (slice.by_difficulty && Object.keys(slice.by_difficulty[baseline] || {}).length) {
    const panel = el("div", "panel");
    panel.appendChild(el("h2", "", `By difficulty`));
    panel.appendChild(el("div", "narrative",
      `Slice analysis tiết lộ <strong>WHERE</strong> agent thắng/thua, không chỉ average. ` +
      `${name === "BIRD" ? "<strong>Inverse pattern</strong>: agents thắng <code>simple</code> (+5.9pp) nhưng thua <code>moderate</code> (-16.7pp). Agent over-think hơn baseline." : ""}`
    ));
    const difficulties = Array.from(new Set(sysNames.flatMap(s => Object.keys(slice.by_difficulty[s] || {}))));
    const tbl = el("table");
    let header = "<tr><th>System</th>";
    difficulties.forEach(d => header += `<th class="num">${d}</th>`);
    header += "</tr>";
    tbl.innerHTML = "<thead>" + header + "</thead>";
    const tbody = el("tbody");
    sysNames.forEach(s => {
      const tr = el("tr");
      let row = `<td><code>${s}</code></td>`;
      difficulties.forEach(d => {
        const b = (slice.by_difficulty[s] || {})[d] || {total:0, correct:0};
        if (b.total === 0) { row += '<td class="num">—</td>'; return; }
        const acc = b.correct / b.total;
        const baseAcc = ((slice.by_difficulty[baseline] || {})[d] || {total:0, correct:0});
        const baseAccVal = baseAcc.total ? baseAcc.correct / baseAcc.total : 0;
        const delta = (acc - baseAccVal) * 100;
        const cls = (s === baseline) ? "" : (delta > 0 ? "pos" : delta < 0 ? "neg" : "");
        const deltaStr = (s === baseline) ? "" : ` <span style="font-size:11px">(${(delta >= 0 ? "+" : "") + delta.toFixed(1)}pp)</span>`;
        row += `<td class="num ${cls}">${(acc * 100).toFixed(1)}%${deltaStr}</td>`;
      });
      tr.innerHTML = row;
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    panel.appendChild(tbl);
    main.appendChild(panel);
  }

  // By db_id
  if (slice.by_db && Object.keys(slice.by_db[baseline] || {}).length > 1) {
    const panel = el("div", "panel");
    panel.appendChild(el("h2", "", "By db_id (per-schema breakdown)"));
    const dbs = Array.from(new Set(sysNames.flatMap(s => Object.keys(slice.by_db[s] || {})))).sort();
    const tbl = el("table");
    let header = "<tr><th>System</th>";
    dbs.forEach(d => header += `<th class="num">${d}</th>`);
    header += "</tr>";
    tbl.innerHTML = "<thead>" + header + "</thead>";
    const tbody = el("tbody");
    sysNames.forEach(s => {
      const tr = el("tr");
      let row = `<td><code>${s}</code></td>`;
      dbs.forEach(d => {
        const b = (slice.by_db[s] || {})[d] || {total:0, correct:0};
        if (b.total === 0) { row += '<td class="num">—</td>'; return; }
        const acc = b.correct / b.total;
        row += `<td class="num">${(acc * 100).toFixed(1)}% <span style="color:var(--muted);font-size:11px">(${b.correct}/${b.total})</span></td>`;
      });
      tr.innerHTML = row;
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    panel.appendChild(tbl);
    main.appendChild(panel);
  }

  // Per-question delta (recovered/lost)
  if (slice.delta_vs_baseline) {
    const panel = el("div", "panel");
    panel.appendChild(el("h2", "", `Per-question delta vs ${baseline}`));
    panel.appendChild(el("div", "narrative",
      "Mỗi system phi-baseline phân chia questions thành 4 bucket: <strong>recovered</strong> (system thắng), <strong>lost</strong> (system thua), both_correct, both_wrong. " +
      "Click 1 question để xem chi tiết question text."
    ));
    Object.entries(slice.delta_vs_baseline).forEach(([sname, buckets]) => {
      const sub = el("div");
      const rec = (buckets.recovered || []).length;
      const lost = (buckets.lost || []).length;
      const bc = (buckets.both_correct || []).length;
      const bw = (buckets.both_wrong || []).length;
      const net = rec - lost;
      sub.innerHTML = `<h3><code>${sname}</code> vs <code>${baseline}</code> — <span class="pill green">recovered ${rec}</span> <span class="pill red">lost ${lost}</span> <span class="pill">both_correct ${bc}</span> <span class="pill">both_wrong ${bw}</span> <span class="pill ${net >= 0 ? 'green' : 'red'}">net ${net >= 0 ? '+' : ''}${net}</span></h3>`;
      const tbl = el("table");
      tbl.innerHTML = `<thead><tr><th>Status</th><th>db</th><th>qid</th><th>Question</th></tr></thead><tbody></tbody>`;
      const tbody = tbl.querySelector("tbody");
      ["recovered", "lost"].forEach(bucket => {
        (buckets[bucket] || []).forEach(q => {
          const tr = el("tr");
          tr.innerHTML = `
            <td><span class="pill ${bucket === 'recovered' ? 'green' : 'red'}">${bucket}</span></td>
            <td><code>${q.db_id}</code></td>
            <td>Q${q.question_id}</td>
            <td style="color:var(--muted)">${q.question || ''}</td>
          `;
          tbody.appendChild(tr);
        });
      });
      sub.appendChild(tbl);
      panel.appendChild(sub);
    });
    main.appendChild(panel);
  }

  const sources = el("div", "source-files");
  sources.innerHTML = `Source: <code>reports/slice_${name.toLowerCase()}.json</code>. Generated by <code>scripts/benchmark/slice_analysis.py</code>.`;
  main.appendChild(sources);
}

function renderRunBenchmarkCta(main, runnerKind, name) {
  if (!runnerKind) return;
  const manifest = runnerKind === "bird"
    ? "scripts/benchmark/experiments/bird_smoke.toml"
    : "scripts/benchmark/experiments/spider_retry_ablation.toml";
  const label = runnerKind === "bird" ? "BIRD smoke" : "Spider retry ablation";
  const approx = runnerKind === "bird" ? "~10-15 phút" : "~5-10 phút";
  const panel = el("div", "panel");
  if (SERVER_MODE) {
    panel.innerHTML = `
      <h2>🚀 Chạy benchmark ${name}</h2>
      <div class="narrative">
        Dùng job server để chạy <code>${label}</code>, sau đó server tự chạy aggregate/slice analysis,
        cập nhật Pareto và rebuild dashboard. Manifest mặc định: <code>${manifest}</code>.
      </div>
      <div style="margin-top:14px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
        <button class="primary" id="open-runner-${runnerKind}" type="button">⚙️ Mở cấu hình runner</button>
        <button class="ghost" id="launch-default-${runnerKind}" type="button">▶ Chạy ${label} ngay</button>
        <span id="launch-msg-${runnerKind}" style="color:var(--muted);font-size:12px">${approx} mỗi run.</span>
      </div>
    `;
    main.appendChild(panel);
    document.getElementById(`open-runner-${runnerKind}`).onclick = () => openRunnerBenchmark(runnerKind);
    document.getElementById(`launch-default-${runnerKind}`).onclick = () => launchDefaultBenchmark(runnerKind, `launch-msg-${runnerKind}`);
  } else {
    panel.innerHTML = `
      <h2>🚀 Chạy benchmark ${name}</h2>
      <div class="narrative">
        Dashboard đang mở bằng <code>file://</code>, nên không thể start job từ UI.
        Chạy server rồi mở <code>http://localhost:5099</code> để dùng nút Run Benchmark:
        <pre style="background:var(--bg);padding:10px;border-radius:4px;margin:8px 0;color:var(--accent2)">uv run python scripts/benchmark/dashboard_server.py</pre>
        CLI tương đương:
        <pre style="background:var(--bg);padding:10px;border-radius:4px;margin:8px 0;color:var(--accent2)">uv run python -m scripts.benchmark.run_experiment --manifest ${manifest}</pre>
      </div>
    `;
    main.appendChild(panel);
  }
}

function openRunnerBenchmark(kind) {
  currentTab = "runner";
  _activeSpecKind = kind;
  _activeSubTab = "config";
  renderTabs();
  renderMain();
}

async function launchDefaultBenchmark(kind, msgId) {
  const msg = document.getElementById(msgId);
  if (!msg) return;
  msg.textContent = "Launching…";
  msg.style.color = "var(--muted)";
  try {
    const r = await fetch("/api/runs", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({kind, n_runs: 1, opts: {}}),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({detail: r.statusText}));
      throw new Error(err.detail || r.statusText);
    }
    const j = await r.json();
    activeJobId = j.job_id;
    msg.textContent = `Started job ${j.job_id}`;
    msg.style.color = "var(--green)";
  } catch (e) {
    msg.textContent = "Error: " + e.message;
    msg.style.color = "var(--red)";
  }
}

// ============== Runner tab ==============
let _specsCache = null;
let _activeSpecKind = null;
let _activeSubTab = "info"; // "info" | "flow" | "config"

async function renderRunner(main) {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }

  if (!SERVER_MODE) {
    const panel = el("div", "panel");
    panel.innerHTML = `
      <h2>🚀 Run Benchmarks</h2>
      <div class="narrative">
        <strong>Offline mode (file://)</strong> — để chạy benchmark từ UI, khởi động server:
        <pre style="background:var(--bg);padding:10px;border-radius:4px;margin:8px 0;color:var(--accent2)">uv run python scripts/benchmark/dashboard_server.py</pre>
        Sau đó truy cập <code>http://localhost:5099</code> (hoặc port server bumped tới).
      </div>
    `;
    main.appendChild(panel);
    return;
  }

  // Fetch specs
  if (!_specsCache) {
    try {
      const r = await fetch("/api/specs");
      _specsCache = await r.json();
    } catch (e) {
      main.appendChild(el("div", "empty-state", "Không kết nối được server: " + e.message));
      return;
    }
  }
  const kinds = Object.keys(_specsCache);
  if (!_activeSpecKind || !kinds.includes(_activeSpecKind)) _activeSpecKind = kinds[0];

  // -------- Top: spec selector strip --------
  const selectorPanel = el("div", "panel");
  selectorPanel.appendChild(el("h2", "", "🎯 Chọn benchmark"));
  const strip = el("div");
  strip.style.display = "flex";
  strip.style.gap = "10px";
  strip.style.flexWrap = "wrap";
  kinds.forEach(k => {
    const s = _specsCache[k];
    const card = el("div");
    card.style.cssText = `
      flex: 1; min-width: 280px; cursor: pointer;
      background: ${k === _activeSpecKind ? 'var(--panel2)' : 'transparent'};
      border: 2px solid ${k === _activeSpecKind ? 'var(--accent)' : 'var(--border)'};
      border-radius: 6px; padding: 14px; transition: all 0.15s;
    `;
    card.innerHTML = `
      <div style="font-weight:600;color:${k === _activeSpecKind ? 'var(--accent)' : 'var(--text)'};font-size:14px">${s.label}</div>
      <div style="color:var(--muted);font-size:11px;margin-top:6px;line-height:1.5">${s.description}</div>
    `;
    card.onclick = () => { _activeSpecKind = k; renderMain(); };
    strip.appendChild(card);
  });
  selectorPanel.appendChild(strip);
  main.appendChild(selectorPanel);

  const spec = _specsCache[_activeSpecKind];

  // -------- Sub-tab nav: Info / Flow / Config / Sample --------
  const subPanel = el("div", "panel");
  const subNav = el("div", "spec-tabs");
  const subtabs = [
    {id: "info",   label: "📚 Giải thích benchmark"},
    {id: "flow",   label: "🌊 Luồng (flow diagram)"},
    {id: "config", label: "⚙️ Cấu hình & Run"},
  ];
  if (["compound", "planner"].includes(_activeSpecKind)) {
    subtabs.push({id: "sample", label: "🔍 Sample trace (1 câu)"});
  } else if (_activeSubTab === "sample") {
    _activeSubTab = "config";
  }
  subtabs.forEach(t => {
    const b = el("button", t.id === _activeSubTab ? "active" : "");
    b.textContent = t.label;
    b.onclick = () => { _activeSubTab = t.id; renderMain(); };
    subNav.appendChild(b);
  });
  subPanel.appendChild(subNav);

  // -------- Sub-tab body --------
  const body = el("div");
  body.id = "spec-body";
  subPanel.appendChild(body);
  main.appendChild(subPanel);

  if (_activeSubTab === "info") {
    body.classList.add("info-md");
    body.innerHTML = window.marked ? marked.parse(spec.info_md) : `<pre>${spec.info_md}</pre>`;
  } else if (_activeSubTab === "flow") {
    const wrap = el("div", "mermaid-wrap");
    wrap.id = `mermaid-${_activeSpecKind}`;
    wrap.textContent = spec.flow_mermaid;
    body.appendChild(wrap);
    // Render diagram
    try {
      if (window.mermaid) {
        mermaid.initialize({startOnLoad: false, theme: "neutral", flowchart: {curve: "basis"}});
        const id = `mer-${_activeSpecKind}-${Date.now()}`;
        const {svg} = await mermaid.render(id, spec.flow_mermaid);
        wrap.innerHTML = svg;
      }
    } catch (e) {
      wrap.innerHTML = `<pre style="text-align:left;color:var(--red)">${e.message}\n\n--- source ---\n${spec.flow_mermaid}</pre>`;
    }
  } else if (_activeSubTab === "config") {
    renderConfigTab(body, _activeSpecKind, spec);
  } else if (_activeSubTab === "sample") {
    renderSampleTab(body, _activeSpecKind);
  }

  // -------- Bottom: jobs panel (always visible) --------
  const jobsPanel = el("div", "panel");
  jobsPanel.id = "jobs-panel";
  jobsPanel.innerHTML = `
    <h2>📋 Jobs <button class="ghost" id="refresh-jobs" style="float:right;font-size:11px;padding:4px 10px">↻ refresh</button></h2>
    <div id="jobs-list"></div>
    <div id="active-log"></div>
  `;
  main.appendChild(jobsPanel);
  document.getElementById("refresh-jobs").onclick = refreshJobs;

  await refreshJobs();
  pollTimer = setInterval(() => {
    if (currentTab === "runner") refreshJobs();
    else { clearInterval(pollTimer); pollTimer = null; }
  }, 2500);
}

function renderConfigTab(body, kind, spec) {
  const formId = `runner-form-${kind}`;
  let knobsHtml = "";
  spec.knobs.forEach(k => {
    let input = "";
    if (k.type === "text") {
      input = `<input type="text" id="knob-${kind}-${k.id}" value="${k.default}">`;
    } else if (k.type === "number") {
      input = `<input type="number" id="knob-${kind}-${k.id}" value="${k.default}" ${k.min !== null ? `min="${k.min}"` : ""} ${k.max !== null ? `max="${k.max}"` : ""}>`;
    } else if (k.type === "checkbox") {
      input = `<div class="checkbox-wrap"><input type="checkbox" id="knob-${kind}-${k.id}" ${k.default ? "checked" : ""}><label for="knob-${kind}-${k.id}" style="color:var(--muted);font-size:12px">enabled</label></div>`;
    } else if (k.type === "select") {
      const opts = (k.options || []).map(o => `<option value="${o.value}" ${o.value === k.default ? "selected" : ""}>${o.label}</option>`).join("");
      input = `<select id="knob-${kind}-${k.id}">${opts}</select>`;
    }
    knobsHtml += `
      <div class="knob-row">
        <label for="knob-${kind}-${k.id}"><strong>${k.label}</strong></label>
        <div>
          ${input}
          ${k.help ? `<div class="help">${k.help}</div>` : ""}
        </div>
      </div>
    `;
  });

  body.innerHTML = `
    <form id="${formId}" onsubmit="return false">
      <div class="knob-row">
        <label><strong>N runs</strong></label>
        <div>
          <input type="number" id="knob-${kind}-_nruns" value="${spec.n_runs_default}" min="1" max="10">
          <div class="help">Số lần chạy lặp (cùng input). N≥3 cho mean ± std defendable.</div>
        </div>
      </div>
      ${knobsHtml}
      <div style="margin-top:16px;display:flex;gap:10px;align-items:center">
        <button class="primary" id="btn-launch-${kind}" type="button">▶ Launch benchmark</button>
        <button class="ghost" id="btn-preview-${kind}" type="button">👁 Preview command</button>
        <span id="msg-${kind}" style="color:var(--muted);font-size:12px"></span>
      </div>
      <div id="preview-${kind}"></div>
    </form>
  `;
  document.getElementById(`btn-launch-${kind}`).onclick = () => launchFromForm(kind, spec);
  document.getElementById(`btn-preview-${kind}`).onclick = () => previewCommand(kind, spec);
}

function collectKnobValues(kind, spec) {
  const out = {};
  spec.knobs.forEach(k => {
    const inp = document.getElementById(`knob-${kind}-${k.id}`);
    if (!inp) return;
    if (k.type === "checkbox") out[k.id] = inp.checked;
    else if (k.type === "number") out[k.id] = parseFloat(inp.value);
    else out[k.id] = inp.value;
  });
  return out;
}

async function launchFromForm(kind, spec) {
  const nruns = parseInt(document.getElementById(`knob-${kind}-_nruns`).value || `${spec.n_runs_default}`, 10);
  const opts = collectKnobValues(kind, spec);
  const msg = document.getElementById(`msg-${kind}`);
  const btn = document.getElementById(`btn-launch-${kind}`);
  btn.disabled = true;
  msg.textContent = "Launching…";
  try {
    const r = await fetch("/api/runs", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({kind, n_runs: nruns, opts}),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({detail: r.statusText}));
      throw new Error(err.detail || r.statusText);
    }
    const j = await r.json();
    msg.textContent = `Started job ${j.job_id}`;
    msg.style.color = "var(--green)";
    activeJobId = j.job_id;
    document.getElementById(`preview-${kind}`).innerHTML = `<div class="preview-cmd">Run 1 cmd: $ ${(j.preview_cmd || []).join(" ")}</div>`;
    await refreshJobs();
  } catch (e) {
    msg.textContent = "Error: " + e.message;
    msg.style.color = "var(--red)";
  } finally {
    btn.disabled = false;
  }
}

async function previewCommand(kind, spec) {
  // Just show the locally-computed shape; server returns actual cmd on launch.
  const opts = collectKnobValues(kind, spec);
  const nruns = parseInt(document.getElementById(`knob-${kind}-_nruns`).value || `${spec.n_runs_default}`, 10);
  const tgt = document.getElementById(`preview-${kind}`);
  tgt.innerHTML = `<div class="preview-cmd">N runs: ${nruns}<br>opts: ${JSON.stringify(opts, null, 2)}</div>`;
}

// ============== Sample trace sub-tab ==============
const _sampleCache = {};   // kind → {questions, conditions}
let _activeSampleId = null;
let _samplePollTimer = null;

async function renderSampleTab(body, kind) {
  body.innerHTML = `
    <div style="font-size:13px;color:var(--text);margin-bottom:14px">
      Chạy <strong>1 câu hỏi</strong> qua benchmark và xem full trace: system prompt được inject,
      mỗi tool call agent gọi, mỗi tool result agent nhận, AI thinking giữa các bước, và final answer.
      Giúp hiểu cụ thể agent "nghĩ" và "làm" gì cho 1 câu.
    </div>
    <div id="sample-form-${kind}"></div>
    <div id="sample-result-${kind}"></div>
  `;
  await loadSampleQuestions(kind);
  renderSampleForm(kind);
}

async function loadSampleQuestions(kind) {
  if (_sampleCache[kind]) return _sampleCache[kind];
  try {
    const r = await fetch(`/api/sample/questions?kind=${kind}`);
    if (!r.ok) throw new Error("fetch failed: " + r.status);
    _sampleCache[kind] = await r.json();
  } catch (e) {
    _sampleCache[kind] = {kind, questions: [], conditions: [], error: e.message};
  }
  return _sampleCache[kind];
}

function renderSampleForm(kind) {
  const data = _sampleCache[kind];
  const tgt = document.getElementById(`sample-form-${kind}`);
  if (!tgt) return;
  if (data.error) {
    tgt.innerHTML = `<div class="empty-state">Lỗi load questions: ${data.error}</div>`;
    return;
  }

  const condOpts = data.conditions.map(c => `<option value="${c}">${c}</option>`).join("");
  const qOpts = data.questions.map(q => {
    const meta = q.expected_tool ? ` [${q.expected_tool}]` : (q.expected_steps ? ` [${q.expected_steps.length}-step]` : "");
    return `<option value="${q.id}">Q${q.id}${meta} — ${q.text.substring(0, 70)}…</option>`;
  }).join("");

  const placeholderByKind = {
    compound: "vd: Tài khoản nào có balance trung bình cao bất thường trên bảng trans? Dùng zscore với ngưỡng 3.",
    planner: "vd: Trên bảng `trans`, tổng amount của tháng cao nhất là tháng nào, và loại `k_symbol` nào đóng góp lớn nhất so với tháng trước?",
  };

  tgt.innerHTML = `
    <div class="runner-card">
      <h3>Pick 1 question + condition → run sample</h3>
      <p>Subprocess sẽ invoke 1 agent với câu này, capture toàn bộ messages + tool calls, render dưới dạng timeline.
      Compound mất ~10-20s, Planner ~30-60s.</p>

      <div class="knob-row">
        <label><strong>Condition</strong></label>
        <div>
          <select id="sample-cond-${kind}">${condOpts}</select>
          <div class="help">${kind === 'compound' ? 'tools_off = ablation baseline; tools_on_few_shot = production system.' : 'planner_agent = supervisor; analysis_agent_few_shot = single-agent baseline.'}</div>
        </div>
      </div>

      <div class="knob-row">
        <label><strong>Question mode</strong></label>
        <div>
          <div style="display:flex;gap:18px;align-items:center;padding-top:4px">
            <label style="display:flex;align-items:center;gap:6px;cursor:pointer;color:var(--text);font-size:13px">
              <input type="radio" name="sample-mode-${kind}" value="preset" checked> 📋 Preset từ dataset
            </label>
            <label style="display:flex;align-items:center;gap:6px;cursor:pointer;color:var(--text);font-size:13px">
              <input type="radio" name="sample-mode-${kind}" value="custom"> ✏️ Custom (gõ tự do)
            </label>
          </div>
          <div class="help">Preset có ground truth (expected_tool / expected_steps). Custom chỉ chạy trace, không đo routing.</div>
        </div>
      </div>

      <div class="knob-row" id="preset-row-${kind}">
        <label><strong>Question (preset)</strong></label>
        <div>
          <select id="sample-qid-${kind}">${qOpts}</select>
          <div class="help">${kind === 'compound' ? '14 câu BIRD financial. Tag [...] = expected_tool.' : '6 câu compound 2-step. Tag [N-step] = số bước expected.'}</div>
        </div>
      </div>

      <div class="knob-row" id="custom-row-${kind}" style="display:none">
        <label><strong>Question (custom)</strong></label>
        <div>
          <textarea id="sample-qtext-${kind}" rows="3"
            style="width:100%;background:var(--bg);border:1px solid var(--border);color:var(--text);
                   padding:8px 10px;border-radius:4px;font-family:inherit;font-size:13px;resize:vertical"
            placeholder="${placeholderByKind[kind]}"></textarea>
          <div class="help">Câu sẽ chạy trực tiếp trên BIRD financial DB. Trong custom mode KHÔNG đo routing_correct (không có expected_tool ground truth).</div>
        </div>
      </div>

      <div style="margin-top:14px;display:flex;gap:10px;align-items:center">
        <button class="primary" id="sample-launch-${kind}">▶ Run sample</button>
        <span id="sample-msg-${kind}" style="color:var(--muted);font-size:12px"></span>
      </div>
    </div>
  `;
  document.getElementById(`sample-launch-${kind}`).onclick = () => launchSample(kind);
  // Wire mode toggle
  document.querySelectorAll(`input[name="sample-mode-${kind}"]`).forEach(r => {
    r.onchange = () => {
      const isCustom = document.querySelector(`input[name="sample-mode-${kind}"]:checked`).value === "custom";
      document.getElementById(`preset-row-${kind}`).style.display = isCustom ? "none" : "grid";
      document.getElementById(`custom-row-${kind}`).style.display = isCustom ? "grid" : "none";
    };
  });
}

async function launchSample(kind) {
  const cond = document.getElementById(`sample-cond-${kind}`).value;
  const modeEl = document.querySelector(`input[name="sample-mode-${kind}"]:checked`);
  const isCustom = modeEl && modeEl.value === "custom";
  const btn = document.getElementById(`sample-launch-${kind}`);
  const msg = document.getElementById(`sample-msg-${kind}`);

  let body;
  if (isCustom) {
    const qtext = (document.getElementById(`sample-qtext-${kind}`).value || "").trim();
    if (!qtext) { msg.textContent = "Hãy gõ câu hỏi trước."; msg.style.color = "var(--red)"; return; }
    body = {kind, condition: cond, question_text: qtext};
  } else {
    const qid = parseInt(document.getElementById(`sample-qid-${kind}`).value, 10);
    body = {kind, condition: cond, question_id: qid};
  }

  btn.disabled = true;
  msg.textContent = "Launching subprocess…";
  msg.style.color = "var(--muted)";
  try {
    const r = await fetch("/api/sample", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({detail: r.statusText}));
      throw new Error(err.detail || r.statusText);
    }
    const j = await r.json();
    _activeSampleId = j.sample_id;
    msg.textContent = `Running… sample_id=${j.sample_id}`;
    if (_samplePollTimer) clearInterval(_samplePollTimer);
    _samplePollTimer = setInterval(() => pollSample(kind, j.sample_id), 2000);
  } catch (e) {
    msg.textContent = "Error: " + e.message;
    msg.style.color = "var(--red)";
    btn.disabled = false;
  }
}

async function pollSample(kind, sampleId) {
  try {
    const r = await fetch(`/api/sample/${sampleId}`);
    const d = await r.json();
    if (d.status === "running") return;
    if (_samplePollTimer) { clearInterval(_samplePollTimer); _samplePollTimer = null; }
    document.getElementById(`sample-launch-${kind}`).disabled = false;
    const msg = document.getElementById(`sample-msg-${kind}`);
    if (d.status === "failed") {
      msg.textContent = "Failed: " + (d.error || "unknown");
      msg.style.color = "var(--red)";
      return;
    }
    msg.textContent = `Done (${d.trace.elapsed_seconds}s, ${d.trace.total_input_tokens + d.trace.total_output_tokens} tokens)`;
    msg.style.color = "var(--green)";
    renderSampleTrace(kind, d.trace);
  } catch (e) {
    if (_samplePollTimer) { clearInterval(_samplePollTimer); _samplePollTimer = null; }
  }
}

function renderSampleTrace(kind, trace) {
  const tgt = document.getElementById(`sample-result-${kind}`);
  if (!tgt) return;
  const totalItems = trace.phases.reduce((s, p) => s + p.items.length, 0);
  const meta = trace.result_meta || {};
  let resultLine = "";
  if (kind === "compound") {
    const ok = meta.routing_correct ? '<span class="pill green">routing correct</span>' : '<span class="pill red">routing wrong</span>';
    resultLine = `${ok} • expected: <code>${meta.expected_tool}</code> • called: <code>${(meta.tools_called || []).join(", ") || "(none)"}</code>`;
  } else {
    resultLine = `expected steps: <code>${meta.expected_step_count || 0}</code> • expected agents: <code>${(meta.expected_agent_types || []).join(", ") || "(none)"}</code>`;
  }

  let html = `
    <div class="sample-header">
      <div style="font-size:14px;color:var(--accent2);font-weight:600;margin-bottom:8px">
        🔍 Trace: Q${trace.question_id} • ${trace.kind} • <code>${trace.condition}</code>
      </div>
      <div class="question-text">${escapeHtml(trace.question_text)}</div>
      <div class="row">
        <span><strong>Phases:</strong>${trace.phases.length}</span>
        <span><strong>Items:</strong>${totalItems}</span>
        <span><strong>Tokens:</strong>${trace.total_input_tokens} in / ${trace.total_output_tokens} out</span>
        <span><strong>Cost:</strong>$${(trace.cost_usd || 0).toFixed(4)}</span>
        <span><strong>Elapsed:</strong>${trace.elapsed_seconds}s</span>
        <span><strong>Model:</strong><code>${trace.model_name}</code></span>
      </div>
      <div class="row" style="margin-top:6px">${resultLine}</div>
    </div>
    <div class="panel" style="padding:14px 16px;background:var(--panel2)">
      <h3 style="margin:0 0 8px;color:var(--accent2);font-size:13px">🔁 Sequence diagram — thời gian, ai gọi ai, inject gì</h3>
      <div class="mermaid-wrap" id="seq-wrap-${trace.kind}"></div>
    </div>
    <div class="panel" style="padding:14px 16px;background:var(--panel2)">
      <h3 style="margin:0 0 8px;color:var(--accent2);font-size:13px">🌐 Activity flow graph — đường đi thực tế của run này</h3>
      <div class="mermaid-wrap" id="flow-wrap-${trace.kind}"></div>
    </div>
    <div class="grid grid-2">
      <div class="panel" style="padding:14px 16px;background:var(--panel2);margin-bottom:0">
        <h3 style="margin:0 0 8px;color:var(--accent2);font-size:13px">📊 Token usage per phase</h3>
        <div style="position:relative;height:240px"><canvas id="tok-chart-${trace.kind}"></canvas></div>
      </div>
      <div class="panel" style="padding:14px 16px;background:var(--panel2);margin-bottom:0">
        <h3 style="margin:0 0 8px;color:var(--accent2);font-size:13px">🥧 Content size by item type</h3>
        <div style="position:relative;height:240px"><canvas id="pie-chart-${trace.kind}"></canvas></div>
      </div>
    </div>
    <div class="panel" style="padding:14px 16px;background:var(--panel2)">
      <h3 style="margin:0 0 8px;color:var(--accent2);font-size:13px">📜 Full timeline (drill-in)</h3>
      <div id="timeline-${trace.kind}"></div>
    </div>
  `;
  tgt.innerHTML = html;

  // Render sequence diagram
  if (window.mermaid) {
    mermaid.initialize({startOnLoad: false, theme: "neutral", sequence: {showSequenceNumbers: true, mirrorActors: false, boxMargin: 8}, flowchart: {curve: "basis"}});
  }
  renderMermaid(buildSequenceDiagram(trace), `seq-wrap-${trace.kind}`, `seq-${trace.kind}`);
  renderMermaid(buildFlowGraph(trace), `flow-wrap-${trace.kind}`, `flow-${trace.kind}`);

  // Render charts
  renderTokenChart(trace, `tok-chart-${trace.kind}`);
  renderPieChart(trace, `pie-chart-${trace.kind}`);

  // Render timeline (text drill-in)
  const tl = document.getElementById(`timeline-${trace.kind}`);
  let tlHtml = "";
  trace.phases.forEach((ph, idx) => {
    tlHtml += `<div class="trace-phase">
      <h3>${escapeHtml(ph.title)}</h3>
      <div class="ph-desc">${escapeHtml(ph.description || "")}</div>
      <div>${renderItems(ph.items)}</div>
    </div>`;
  });
  tl.innerHTML = tlHtml;

  // Wire collapse toggles
  tgt.querySelectorAll(".ti-toggle").forEach(t => {
    t.onclick = (e) => {
      const body = e.target.closest(".trace-item").querySelector(".ti-body");
      body.classList.toggle("collapsed");
      e.target.textContent = body.classList.contains("collapsed") ? "show more ▾" : "show less ▴";
    };
  });
  tgt.scrollIntoView({behavior: "smooth", block: "start"});
}

// Build a Mermaid sequenceDiagram source from the trace.
// Shows: User → Agent → Tools → back to Agent → final reply.
function buildSequenceDiagram(trace) {
  const lines = ["sequenceDiagram"];
  lines.push("    autonumber");

  if (trace.kind === "compound") {
    lines.push("    participant U as 👤 User");
    lines.push("    participant AG as 🤖 Analysis Agent");
    // Collect unique tool names called
    const toolNames = new Set();
    trace.phases.forEach(ph => ph.items.forEach(it => {
      if (it.type === "ai_message" && it.tool_calls) {
        it.tool_calls.forEach(tc => toolNames.add(tc.name));
      }
    }));
    toolNames.forEach(t => lines.push(`    participant T_${t} as 🔧 ${t}`));
    // Build sequence
    const items = trace.phases[0].items;
    lines.push("    Note over AG: System prompt injected (" + items.find(x => x.type === "system_message").content.length + " chars)");
    const human = items.find(x => x.type === "human_message");
    if (human) {
      const txt = abbrev(human.content, 60);
      lines.push(`    U->>+AG: ${escMer(txt)}`);
    }
    // Pair AI tool_calls with following ToolMessage
    let pendingCallByName = {};
    items.forEach(it => {
      if (it.type === "ai_message" && it.tool_calls && it.tool_calls.length) {
        it.tool_calls.forEach(tc => {
          const argStr = abbrev(JSON.stringify(tc.args), 50);
          lines.push(`    AG->>+T_${tc.name}: ${escMer(argStr)}`);
          pendingCallByName[tc.name] = true;
        });
      } else if (it.type === "tool_message" && it.tool_name) {
        const preview = abbrev((it.content || "").replace(/\n/g, " "), 60);
        lines.push(`    T_${it.tool_name}-->>-AG: ${escMer(preview)} (${(it.content || "").length} chars)`);
      } else if (it.type === "ai_message" && (!it.tool_calls || !it.tool_calls.length) && it.content) {
        // Final answer (no tool calls)
        const txt = abbrev(it.content, 80);
        lines.push(`    AG-->>-U: ${escMer(txt)}`);
      }
    });
  } else if (trace.kind === "planner") {
    lines.push("    participant U as 👤 User");
    lines.push("    participant P as 🧭 Planner LLM");
    lines.push("    participant SQL as 🔵 sql_agent");
    lines.push("    participant ANA as 🟣 analysis_agent");
    lines.push("    participant AGG as 🟢 Aggregator LLM");

    trace.phases.forEach(ph => {
      if (ph.phase === "plan") {
        lines.push("    Note over P: System prompt + few-shot");
        const human = ph.items.find(x => x.type === "human_message");
        if (human) {
          lines.push(`    U->>+P: ${escMer(abbrev(human.content, 60))}`);
        }
        const ai = ph.items.find(x => x.type === "ai_message");
        if (ai) {
          const planLen = (ai.content || "").length;
          lines.push(`    P-->>-U: plan JSON (${planLen} chars)`);
        }
      } else if (ph.phase === "step") {
        const target = ph.agent_type === "sql" ? "SQL" : "ANA";
        const sid = ph.step_id;
        const human = ph.items.find(x => x.type === "human_message");
        const injected = human ? human.content.length : 0;
        lines.push(`    P->>+${target}: Step ${sid} input (${injected} chars, có prior_context)`);
        // Inside the specialist: list tool calls
        ph.items.forEach(it => {
          if (it.type === "ai_message" && it.tool_calls && it.tool_calls.length) {
            it.tool_calls.forEach(tc => {
              lines.push(`    ${target}->>${target}: 🔧 ${tc.name}`);
            });
          }
        });
        // Final answer from specialist
        const finalAns = [...ph.items].reverse().find(x => x.type === "ai_message" && (!x.tool_calls || !x.tool_calls.length));
        if (finalAns) {
          lines.push(`    ${target}-->>-P: Step ${sid} result (${(finalAns.content || "").length} chars)`);
        }
      } else if (ph.phase === "aggregate") {
        const human = ph.items.find(x => x.type === "human_message");
        const injected = human ? human.content.length : 0;
        lines.push(`    P->>+AGG: combine ${injected} chars (all step results)`);
        const ai = ph.items.find(x => x.type === "ai_message");
        if (ai) {
          lines.push(`    AGG-->>-U: ${escMer(abbrev(ai.content, 60))}`);
        }
      } else if (ph.phase === "react_loop") {
        // Baseline single agent variant
        lines.push("    participant SOL as 🤖 single agent");
        const human = ph.items.find(x => x.type === "human_message");
        if (human) lines.push(`    U->>+SOL: ${escMer(abbrev(human.content, 60))}`);
        ph.items.forEach(it => {
          if (it.type === "ai_message" && it.tool_calls && it.tool_calls.length) {
            it.tool_calls.forEach(tc => lines.push(`    SOL->>SOL: 🔧 ${tc.name}`));
          }
        });
        const finalAns = [...ph.items].reverse().find(x => x.type === "ai_message" && (!x.tool_calls || !x.tool_calls.length));
        if (finalAns) lines.push(`    SOL-->>-U: ${escMer(abbrev(finalAns.content, 60))}`);
      }
    });
  }
  return lines.join("\n");
}

function abbrev(s, n) {
  s = String(s || "").replace(/\s+/g, " ").trim();
  return s.length > n ? s.substring(0, n) + "…" : s;
}
function escMer(s) {
  // Mermaid messages need : escaped and double-quotes removed
  return String(s).replace(/"/g, "'").replace(/:/g, " -").replace(/[\n\r]+/g, " ");
}

async function renderMermaid(src, wrapId, idPrefix) {
  const wrap = document.getElementById(wrapId);
  if (!wrap) return;
  if (!window.mermaid) { wrap.textContent = src; return; }
  try {
    const id = `${idPrefix}-${Date.now()}`;
    const {svg} = await mermaid.render(id, src);
    wrap.innerHTML = svg;
  } catch (e) {
    wrap.innerHTML = `<pre style="text-align:left;color:var(--red);font-size:10px">${escapeHtml(e.message)}\n\n--- source ---\n${escapeHtml(src)}</pre>`;
  }
}

// Activity flow graph: a flowchart of THIS RUN's actual decision path.
// Different from the static spec flowchart — built from trace events.
function buildFlowGraph(trace) {
  const lines = ["flowchart TD"];
  let nid = 0;
  const newId = () => `N${++nid}`;

  if (trace.kind === "compound") {
    const items = trace.phases[0].items;
    const userId = newId();
    lines.push(`    ${userId}["👤 User<br/>Question (${(items.find(x=>x.type==='human_message')?.content || '').length} chars)"]`);
    const sysItem = items.find(x => x.type === "system_message");
    const sysId = newId();
    lines.push(`    ${sysId}(["📜 System prompt<br/>${sysItem ? sysItem.content.length : 0} chars injected"])`);
    const agentId = newId();
    lines.push(`    ${agentId}["🤖 Analysis Agent<br/>ReAct loop"]`);
    lines.push(`    ${userId} --> ${agentId}`);
    lines.push(`    ${sysId} -.->|inject| ${agentId}`);

    let prevAi = agentId;
    let stepN = 0;
    items.forEach((it, i) => {
      if (it.type === "ai_message" && it.tool_calls && it.tool_calls.length) {
        it.tool_calls.forEach(tc => {
          stepN++;
          const tid = newId();
          const argPreview = JSON.stringify(tc.args).substring(0, 40);
          lines.push(`    ${tid}["🔧 ${tc.name}<br/><code>${escMer(argPreview)}…</code>"]:::tool`);
          lines.push(`    ${prevAi} -->|call ${stepN}| ${tid}`);
          // The next tool_message is the result
          const resMsg = items.slice(i+1).find(x => x.type === "tool_message" && x.tool_name === tc.name);
          const rid = newId();
          const charLen = resMsg ? (resMsg.content || "").length : 0;
          lines.push(`    ${rid}[/"📤 result: ${charLen} chars"/]:::result`);
          lines.push(`    ${tid} --> ${rid}`);
          // Bridge back to a new "AI thinks" node
          const newAi = newId();
          lines.push(`    ${newAi}{{"🤖 AI thinks"}}`);
          lines.push(`    ${rid} --> ${newAi}`);
          prevAi = newAi;
        });
      }
    });
    // Final answer
    const finalAi = [...items].reverse().find(x => x.type === "ai_message" && (!x.tool_calls || !x.tool_calls.length));
    const finalId = newId();
    const finalLen = finalAi ? (finalAi.content || "").length : 0;
    lines.push(`    ${finalId}["✅ Final Answer<br/>${finalLen} chars"]:::ok`);
    lines.push(`    ${prevAi} --> ${finalId}`);
  } else if (trace.kind === "planner") {
    const userId = newId();
    const qLen = trace.question_text.length;
    lines.push(`    ${userId}["👤 User<br/>Question (${qLen} chars)"]`);
    let lastNode = userId;

    trace.phases.forEach(ph => {
      if (ph.phase === "plan") {
        const pid = newId();
        const aiPlan = ph.items.find(x => x.type === "ai_message");
        const planLen = aiPlan ? (aiPlan.content || "").length : 0;
        lines.push(`    ${pid}["🧭 Planner LLM<br/>decompose → JSON ${planLen} chars"]:::planner`);
        lines.push(`    ${lastNode} --> ${pid}`);
        lastNode = pid;
      } else if (ph.phase === "step") {
        const target = ph.agent_type === "sql" ? "🔵 sql_agent" : "🟣 analysis_agent_few_shot";
        const cls = ph.agent_type === "sql" ? "sql" : "ana";
        const stepId = newId();
        const human = ph.items.find(x => x.type === "human_message");
        const injectLen = human ? human.content.length : 0;
        lines.push(`    ${stepId}["📦 Step ${ph.step_id}<br/>inject ${injectLen} chars to ${target}<br/>(có prior_context)"]:::${cls}`);
        lines.push(`    ${lastNode} -->|dispatch| ${stepId}`);
        // tools in this step
        const tools = [];
        ph.items.forEach(it => {
          if (it.type === "ai_message" && it.tool_calls) {
            it.tool_calls.forEach(tc => tools.push(tc.name));
          }
        });
        if (tools.length) {
          const toolsId = newId();
          const u = Array.from(new Set(tools));
          lines.push(`    ${toolsId}["🔧 tools: ${u.join(', ')}<br/>(${tools.length} call${tools.length===1?'':'s'})"]:::tool`);
          lines.push(`    ${stepId} --> ${toolsId}`);
          const finalAi = [...ph.items].reverse().find(x => x.type === "ai_message" && (!x.tool_calls || !x.tool_calls.length));
          const resLen = finalAi ? (finalAi.content || "").length : 0;
          const resId = newId();
          lines.push(`    ${resId}[/"📤 step result: ${resLen} chars"/]:::result`);
          lines.push(`    ${toolsId} --> ${resId}`);
          lastNode = resId;
        } else {
          const finalAi = [...ph.items].reverse().find(x => x.type === "ai_message" && (!x.tool_calls || !x.tool_calls.length));
          const resLen = finalAi ? (finalAi.content || "").length : 0;
          const resId = newId();
          lines.push(`    ${resId}[/"📤 step result: ${resLen} chars"/]:::result`);
          lines.push(`    ${stepId} --> ${resId}`);
          lastNode = resId;
        }
      } else if (ph.phase === "aggregate") {
        const aggId = newId();
        const human = ph.items.find(x => x.type === "human_message");
        const aggIn = human ? human.content.length : 0;
        const ai = ph.items.find(x => x.type === "ai_message");
        const aggOut = ai ? (ai.content || "").length : 0;
        lines.push(`    ${aggId}["🟢 Aggregator LLM<br/>inject ${aggIn} chars → output ${aggOut} chars"]:::agg`);
        lines.push(`    ${lastNode} -->|combine| ${aggId}`);
        const finalId = newId();
        lines.push(`    ${finalId}["✅ Final Answer<br/>${aggOut} chars"]:::ok`);
        lines.push(`    ${aggId} --> ${finalId}`);
        lastNode = finalId;
      } else if (ph.phase === "react_loop") {
        // Single-agent baseline variant
        const ag = newId();
        lines.push(`    ${ag}["🤖 Single agent<br/>analysis_agent_few_shot<br/>full question in context"]:::ana`);
        lines.push(`    ${lastNode} --> ${ag}`);
        const tools = [];
        ph.items.forEach(it => {
          if (it.type === "ai_message" && it.tool_calls) it.tool_calls.forEach(tc => tools.push(tc.name));
        });
        if (tools.length) {
          const tid = newId();
          lines.push(`    ${tid}["🔧 tools: ${Array.from(new Set(tools)).join(', ')}<br/>(${tools.length} calls)"]:::tool`);
          lines.push(`    ${ag} --> ${tid}`);
          lastNode = tid;
        }
        const fa = [...ph.items].reverse().find(x => x.type === "ai_message" && (!x.tool_calls || !x.tool_calls.length));
        const flen = fa ? (fa.content || "").length : 0;
        const fid = newId();
        lines.push(`    ${fid}["✅ Final Answer<br/>${flen} chars"]:::ok`);
        lines.push(`    ${lastNode} --> ${fid}`);
        lastNode = fid;
      }
    });
  }

  // classDef colors
  lines.push("    classDef tool fill:#dbeafe,stroke:#2563eb,color:#1f2937");
  lines.push("    classDef result fill:#dcfce7,stroke:#16a34a,color:#1f2937");
  lines.push("    classDef planner fill:#ede9fe,stroke:#7c3aed,color:#1f2937");
  lines.push("    classDef sql fill:#dbeafe,stroke:#2563eb,color:#1f2937");
  lines.push("    classDef ana fill:#ede9fe,stroke:#7c3aed,color:#1f2937");
  lines.push("    classDef agg fill:#fef3c7,stroke:#d97706,color:#1f2937");
  lines.push("    classDef ok fill:#bbf7d0,stroke:#15803d,color:#052e16,font-weight:bold");
  return lines.join("\n");
}

function renderTokenChart(trace, canvasId) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !window.Chart) return;
  const labels = trace.phases.map(p => p.title.replace(/Phase \d+ — /, "").substring(0, 30));
  const inToks = trace.phases.map(p => p.items.reduce((s, it) => s + (it.input_tokens || 0), 0));
  const outToks = trace.phases.map(p => p.items.reduce((s, it) => s + (it.output_tokens || 0), 0));
  new Chart(canvas, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {label: "input tokens", data: inToks, backgroundColor: "rgba(96,165,250,0.8)"},
        {label: "output tokens", data: outToks, backgroundColor: "rgba(167,139,250,0.8)"},
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: {labels: {color: "#d6dceb"}},
        tooltip: {callbacks: {footer: items => {
          let sum = 0; items.forEach(it => sum += it.parsed.y);
          return "Total: " + sum;
        }}},
      },
      scales: {
        x: {ticks: {color: "#7c829a"}, grid: {color: "#2a2f42"}, stacked: true},
        y: {ticks: {color: "#7c829a", callback: v => v.toLocaleString()}, grid: {color: "#2a2f42"}, stacked: true,
            title: {display: true, text: "tokens", color: "#7c829a"}},
      },
    },
  });
}

function renderPieChart(trace, canvasId) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !window.Chart) return;
  // Sum content length per item type across all phases
  const sizes = {};
  trace.phases.forEach(ph => ph.items.forEach(it => {
    let key = it.type;
    if (it.type === "ai_message" && it.tool_calls && it.tool_calls.length) key = "ai_with_tools";
    sizes[key] = (sizes[key] || 0) + (it.content || "").length;
  }));
  const colorMap = {
    system_message: "#7c829a",
    human_message: "#60a5fa",
    ai_message: "#a78bfa",
    ai_with_tools: "#c8aa6e",
    tool_message: "#4ade80",
  };
  const labels = Object.keys(sizes);
  const data = Object.values(sizes);
  const colors = labels.map(k => colorMap[k] || "#94a3b8");
  new Chart(canvas, {
    type: "doughnut",
    data: {labels, datasets: [{data, backgroundColor: colors, borderColor: "#131722", borderWidth: 2}]},
    options: {
      responsive: true, maintainAspectRatio: false,
      plugins: {
        legend: {position: "right", labels: {color: "#d6dceb", font: {size: 11}}},
        tooltip: {callbacks: {
          label: ctx => {
            const tot = ctx.dataset.data.reduce((a,b)=>a+b, 0);
            const pct = tot > 0 ? (ctx.parsed / tot * 100).toFixed(1) : 0;
            return `${ctx.label}: ${ctx.parsed.toLocaleString()} chars (${pct}%)`;
          },
        }},
      },
    },
  });
}

function renderItems(items) {
  return items.map(it => renderItem(it)).join("");
}

function renderItem(it) {
  let cls = it.type;
  let label = it.type.replace(/_/g, " ");
  if (it.type === "ai_message" && it.tool_calls && it.tool_calls.length) {
    cls = "trace-item ai_with_tools";
    label = `ai → tool call`;
  } else {
    cls = "trace-item " + it.type;
  }
  const len = (it.content || "").length;
  const collapseClass = len > 500 ? " collapsed" : "";
  let toggle = len > 500 ? `<span class="ti-toggle">show more ▾</span>` : "";
  let head = `<div class="ti-head">
    <span><span class="ti-type">${label}</span>`;
  if (it.tool_name) head += ` • <code style="color:var(--green)">${it.tool_name}</code>`;
  head += `</span>
    <span>${len} chars`;
  if (it.input_tokens || it.output_tokens) head += ` • in:${it.input_tokens} out:${it.output_tokens}`;
  head += `${toggle}</span></div>`;

  let toolCallsBlock = "";
  if (it.tool_calls && it.tool_calls.length) {
    toolCallsBlock = "<div style='margin-bottom:6px'>";
    it.tool_calls.forEach(tc => {
      toolCallsBlock += `<span class="tool-call-pill">${tc.name}</span>`;
    });
    toolCallsBlock += "</div>";
    it.tool_calls.forEach(tc => {
      toolCallsBlock += `<div style="font-size:11px;color:var(--accent2);margin-top:6px">▸ <code>${tc.name}</code> args:</div>`;
      toolCallsBlock += `<div class="trace-args">${escapeHtml(JSON.stringify(tc.args, null, 2))}</div>`;
    });
  }
  const body = `<div class="ti-body${collapseClass}">${escapeHtml(it.content || "(empty)")}</div>`;
  return `<div class="${cls}">${head}${toolCallsBlock}${body}</div>`;
}

function escapeHtml(s) {
  return String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

async function refreshJobs() {
  let data;
  try {
    const r = await fetch("/api/runs");
    data = await r.json();
  } catch (e) { return; }
  const list = document.getElementById("jobs-list");
  if (!list) return;

  // Detect transitions: running/pending → completed/cancelled/failed
  // Trigger toast + auto-reload countdown so data tabs refresh.
  const jobsForCheck = data.jobs || [];
  jobsForCheck.forEach(j => {
    const prev = _jobLastStatus[j.job_id];
    const isDone = j.status === "completed" || j.status === "cancelled" || j.status === "failed";
    const wasActive = prev === "running" || prev === "pending";
    if (prev !== undefined && wasActive && isDone) {
      // Transition detected — only auto-reload for completed (data changed).
      // For cancelled/failed, show toast but don't auto-reload (no data update).
      if (j.status === "completed") {
        showAutoReloadToast(j.job_id, j.kind);
      } else {
        // Lighter notification, no auto-reload
        const toast = document.getElementById("auto-reload-toast");
        if (toast) {
          document.querySelector("#auto-reload-toast .title").textContent = j.status === "cancelled" ? "⚠ Job cancelled" : "❌ Job failed";
          document.querySelector("#auto-reload-toast .title").style.color = j.status === "cancelled" ? "var(--yellow)" : "var(--red)";
          document.getElementById("auto-reload-jobid").textContent = j.job_id;
          document.getElementById("auto-reload-meta").innerHTML = `Job <code>${j.job_id}</code> kết thúc với status <strong>${j.status}</strong>. Data tabs có thể không có update mới.`;
          document.querySelector("#auto-reload-toast .actions .primary").style.display = "none";
          toast.classList.add("visible");
          setTimeout(() => toast.classList.remove("visible"), 6000);
        }
      }
    }
    _jobLastStatus[j.job_id] = j.status;
  });

  list.innerHTML = "";
  const jobs = data.jobs || [];
  if (!jobs.length) {
    list.innerHTML = `<div class="empty-state">Chưa có job nào.</div>`;
  }
  jobs.slice(0, 12).forEach(j => {
    const dur = j.finished_at
      ? `${Math.round(j.finished_at - j.started_at)}s`
      : `${Math.round((Date.now()/1000) - j.started_at)}s (đang chạy)`;
    const row = el("div", "job-row");
    const statusHtml = j.status === "running"
      ? `<span class="job-status running"><span class="pulse"></span>${j.status}</span>`
      : `<span class="job-status ${j.status}">${j.status}</span>`;
    const isRunning = j.status === "running" || j.status === "pending";
    const cancelBtn = isRunning
      ? `<button class="danger" data-job="${j.job_id}" data-action="cancel">🛑 cancel</button>`
      : `<button class="ghost" data-job="${j.job_id}" data-action="rebuild" ${j.status === "completed" ? "" : "disabled"}>🔄 reload</button>`;
    row.innerHTML = `
      ${statusHtml}
      <div>
        <div><code>${j.job_id}</code> • ${j.label}</div>
        <div class="job-meta">run ${j.current_run}/${j.n_runs} • ${dur}${j.error ? ' • <span style="color:var(--red)">' + j.error + '</span>' : ''}</div>
      </div>
      <div class="job-meta">${new Date(j.started_at * 1000).toLocaleTimeString()}</div>
      <button class="ghost" data-job="${j.job_id}" data-action="log">📜 log</button>
      ${cancelBtn}
    `;
    list.appendChild(row);
  });
  // Wire log buttons
  list.querySelectorAll('button[data-action="log"]').forEach(b => {
    b.onclick = () => loadLog(b.getAttribute("data-job"));
  });
  list.querySelectorAll('button[data-action="rebuild"]').forEach(b => {
    b.onclick = () => location.reload();
  });
  list.querySelectorAll('button[data-action="cancel"]').forEach(b => {
    b.onclick = async () => {
      const jid = b.getAttribute("data-job");
      if (!confirm(`Cancel job ${jid}? Subprocess hiện tại sẽ bị terminate. Aggregate/narrative/pareto sẽ vẫn chạy trên các runs đã xong (nếu có).`)) return;
      b.disabled = true;
      b.textContent = "⏳ cancelling…";
      try {
        const r = await fetch(`/api/runs/${jid}/cancel`, {method: "POST"});
        if (!r.ok) {
          const err = await r.json().catch(() => ({detail: r.statusText}));
          throw new Error(err.detail || r.statusText);
        }
        // Status update will appear on next poll tick.
        setTimeout(refreshJobs, 500);
      } catch (e) {
        alert("Cancel failed: " + e.message);
        b.disabled = false;
        b.textContent = "🛑 cancel";
      }
    };
  });

  // If active job still running, auto-load its log
  const active = jobs.find(j => j.job_id === activeJobId && j.status === "running");
  if (active) loadLog(active.job_id, /*silent*/ true);
}

function showAutoReloadToast(jobId, kind) {
  const toast = document.getElementById("auto-reload-toast");
  if (!toast) return;
  // Reset toast styling (in case previous toast was cancel/fail variant)
  const title = toast.querySelector(".title");
  title.textContent = "✅ Benchmark hoàn tất";
  title.style.color = "var(--green)";
  document.getElementById("auto-reload-jobid").textContent = jobId;
  document.getElementById("auto-reload-meta").innerHTML =
    `Job <code>${jobId}</code> (${kind}) đã xong. Page sẽ reload trong <span class="countdown" id="auto-reload-countdown">5</span>s để cập nhật data tabs.`;
  toast.querySelector(".actions .primary").style.display = "";
  toast.classList.add("visible");

  // Cancel any previous auto-reload before starting a new one
  if (_autoReloadTimer) { clearInterval(_autoReloadTimer); _autoReloadTimer = null; }

  _autoReloadDeadline = Date.now() + 5000;
  _autoReloadTimer = setInterval(() => {
    const remaining = Math.max(0, Math.ceil((_autoReloadDeadline - Date.now()) / 1000));
    const el = document.getElementById("auto-reload-countdown");
    if (el) el.textContent = remaining;
    if (remaining <= 0) {
      clearInterval(_autoReloadTimer); _autoReloadTimer = null;
      location.reload();
    }
  }, 250);

  // Wire buttons (idempotent — overwrite onclick each time)
  document.getElementById("auto-reload-now").onclick = () => {
    if (_autoReloadTimer) { clearInterval(_autoReloadTimer); _autoReloadTimer = null; }
    location.reload();
  };
  document.getElementById("auto-reload-cancel").onclick = () => {
    if (_autoReloadTimer) { clearInterval(_autoReloadTimer); _autoReloadTimer = null; }
    toast.classList.remove("visible");
    // Remember user opted out so we don't pester them on next poll tick
  };
}

async function loadLog(jobId, silent=false) {
  if (!silent) activeJobId = jobId;
  let text;
  try {
    const r = await fetch(`/api/runs/${jobId}/log?tail=300`);
    text = await r.text();
  } catch (e) { text = "(error fetching log: " + e.message + ")"; }
  const target = document.getElementById("active-log");
  if (!target) return;
  target.innerHTML = `
    <div class="log-viewer">
      <div class="log-meta">📜 Log for job <code>${jobId}</code> (last 300 lines, auto-scroll)</div>
      <div id="log-body">${text.replace(/</g, "&lt;")}</div>
    </div>
  `;
  const body = document.getElementById("log-body");
  // Scroll log to bottom
  const viewer = target.querySelector(".log-viewer");
  if (viewer) viewer.scrollTop = viewer.scrollHeight;
}

// ============== Shared renderers ==============
function renderAggregateMetrics(main, agg, title, narrative) {
  const panel = el("div", "panel");
  panel.appendChild(el("h2", "", `${title} — n=${agg.n_runs} runs`));
  if (narrative) panel.appendChild(el("div", "narrative", narrative));

  // Build metric table
  const conditions = agg.conditions;
  const metricKeys = [];
  conditions.forEach(c => Object.keys(c.metrics_agg).forEach(k => { if (!metricKeys.includes(k)) metricKeys.push(k); }));

  const tbl = el("table");
  let header = "<tr><th>Metric</th>";
  conditions.forEach(c => header += `<th>${c.condition}</th>`);
  header += "</tr>";
  tbl.innerHTML = "<thead>" + header + "</thead>";
  const tbody = el("tbody");
  metricKeys.forEach(mk => {
    const tr = el("tr");
    let row = `<td>${mk}</td>`;
    conditions.forEach(c => {
      const m = c.metrics_agg[mk];
      if (!m) { row += "<td>—</td>"; return; }
      row += `<td>${formatMetric(mk, m)}</td>`;
    });
    tr.innerHTML = row;
    tbody.appendChild(tr);
  });
  tbl.appendChild(tbody);
  panel.appendChild(tbl);

  // Delta vs first condition
  if (conditions.length >= 2) {
    panel.appendChild(el("h3", "", `Δ vs ${conditions[0].condition} (delta of means)`));
    const dtbl = el("table");
    let dh = "<tr><th>Metric</th>";
    conditions.slice(1).forEach(c => dh += `<th>${c.condition}</th>`);
    dh += "</tr>";
    dtbl.innerHTML = "<thead>" + dh + "</thead>";
    const dtbody = el("tbody");
    metricKeys.forEach(mk => {
      const baseM = conditions[0].metrics_agg[mk];
      if (!baseM) return;
      const tr = el("tr");
      let row = `<td>${mk}</td>`;
      conditions.slice(1).forEach(c => {
        const m = c.metrics_agg[mk];
        if (!m) { row += "<td>—</td>"; return; }
        const delta = m.mean - baseM.mean;
        const cls = delta > 0 ? "pos" : delta < 0 ? "neg" : "";
        row += `<td class="${cls}">${formatDelta(mk, delta)}</td>`;
      });
      tr.innerHTML = row;
      dtbody.appendChild(tr);
    });
    dtbl.appendChild(dtbody);
    panel.appendChild(dtbl);
  }
  main.appendChild(panel);
}

function formatMetric(key, m) {
  const mean = m.mean, std = m.std || 0;
  if (key.includes("rate") || key.includes("accuracy") || key.includes("usage")) {
    return `<strong>${(mean * 100).toFixed(1)}%</strong> <span style="color:var(--muted);font-size:11px">± ${(std * 100).toFixed(1)}pp</span>`;
  }
  if (key.includes("cost") && !key.includes("1k")) {
    return `<strong>$${mean.toFixed(4)}</strong> <span style="color:var(--muted);font-size:11px">± $${std.toFixed(4)}</span>`;
  }
  if (key.includes("1k")) {
    return `<strong>$${mean.toFixed(2)}</strong> <span style="color:var(--muted);font-size:11px">± $${std.toFixed(2)}</span>`;
  }
  if (key.includes("tokens")) {
    return `<strong>${mean.toFixed(0)}</strong> <span style="color:var(--muted);font-size:11px">± ${std.toFixed(0)}</span>`;
  }
  if (key.includes("elapsed") || key.includes("latency")) {
    return `<strong>${mean.toFixed(2)}s</strong> <span style="color:var(--muted);font-size:11px">± ${std.toFixed(2)}s</span>`;
  }
  return `${mean.toFixed(4)} ± ${std.toFixed(4)}`;
}

function formatDelta(key, delta) {
  const sign = delta >= 0 ? "+" : "";
  if (key.includes("rate") || key.includes("accuracy") || key.includes("usage")) return `${sign}${(delta * 100).toFixed(1)}pp`;
  if (key.includes("cost") && !key.includes("1k")) return `${sign}$${delta.toFixed(4)}`;
  if (key.includes("1k")) return `${sign}$${delta.toFixed(2)}`;
  if (key.includes("tokens")) return `${sign}${delta.toFixed(0)}`;
  if (key.includes("elapsed") || key.includes("latency")) return `${sign}${delta.toFixed(2)}s`;
  return `${sign}${delta.toFixed(4)}`;
}

function renderPerQuestionHeatmap(main, agg, runs, kind) {
  const panel = el("div", "panel");
  panel.appendChild(el("h2", "", "Per-question consistency heatmap"));
  panel.appendChild(el("div", "narrative",
    "Mỗi cell = (question, condition × run). 🟢 = correct cả 3 runs, 🟡 = correct 1-2 runs (flaky), 🔴 = miss cả 3. " +
    "Click question để xem text + final_answer của từng run."
  ));

  // Determine the boolean field per kind
  const fieldByKind = {
    compound: "routing_correct",
    planner: "plan_matches_expected_count",
  };
  const boolField = fieldByKind[kind];

  const conditions = agg.conditions;
  const qids = (conditions[0].per_question || []).map(q => q.question_id).sort((a, b) => a - b);

  // Build grid: rows = qids, columns = (condition × run)
  const grid = el("div", "heatmap-grid");
  const ncols = conditions.length * runs.length + 1;
  grid.style.gridTemplateColumns = `200px repeat(${conditions.length * runs.length}, 1fr)`;

  // Header row: condition span
  grid.appendChild(el("div", "heatmap-row-label"));
  conditions.forEach(c => {
    runs.forEach((_, i) => {
      const lbl = el("div", "heatmap-col-label");
      lbl.innerHTML = `${c.condition.substring(0, 12)}<br><span style="color:var(--muted)">run ${i + 1}</span>`;
      lbl.style.fontSize = "10px";
      grid.appendChild(lbl);
    });
  });

  // Data rows
  qids.forEach(qid => {
    const lbl = el("div", "heatmap-row-label");
    const qData = (conditions[0].per_question || []).find(q => q.question_id === qid);
    const qText = qData ? (qData.question || "").substring(0, 80) : "";
    lbl.innerHTML = `<span style="color:var(--accent2)">Q${qid}</span> <span title="${qText.replace(/"/g, '&quot;')}" style="font-size:10px;color:var(--muted)">${qText.substring(0, 25)}…</span>`;
    lbl.style.cursor = "pointer";
    lbl.onclick = () => showQuestionDetail(panel, qid, conditions, runs, kind);
    grid.appendChild(lbl);

    conditions.forEach(c => {
      runs.forEach(run => {
        const cond = (run.conditions || []).find(x => x.condition === c.condition);
        const result = cond && (cond.results || []).find(r => r.question_id === qid);
        const cell = el("div", "heatmap-cell");
        if (!result) {
          cell.classList.add("empty");
          cell.textContent = "—";
        } else {
          const ok = result[boolField];
          cell.classList.add(ok ? "hit" : "miss");
          cell.textContent = ok ? "✓" : "✗";
        }
        cell.title = `Q${qid} • ${c.condition} • ${result ? (result[boolField] ? "correct" : "wrong") : "no data"}`;
        cell.onclick = () => showQuestionDetail(panel, qid, conditions, runs, kind);
        grid.appendChild(cell);
      });
    });
  });

  panel.appendChild(grid);

  const legend = el("div", "legend");
  legend.innerHTML = `
    <div class="item"><div class="swatch" style="background:rgba(74,222,128,0.85)"></div>correct</div>
    <div class="item"><div class="swatch" style="background:rgba(248,113,113,0.6)"></div>wrong</div>
    <div class="item">Click row label hoặc cell để xem question detail</div>
  `;
  panel.appendChild(legend);

  // Detail panel placeholder
  const detail = el("div", "qid-detail");
  detail.id = `qid-detail-${kind}`;
  panel.appendChild(detail);
  main.appendChild(panel);
}

function showQuestionDetail(panel, qid, conditions, runs, kind) {
  const detail = panel.querySelector(`#qid-detail-${kind}`);
  if (!detail) return;
  // Find question text from any run
  let questionText = "";
  for (const run of runs) {
    for (const cond of (run.conditions || [])) {
      const r = (cond.results || []).find(x => x.question_id === qid);
      if (r) { questionText = r.question || ""; break; }
    }
    if (questionText) break;
  }
  let html = `<div class="question"><strong>Q${qid}</strong> — ${questionText}</div>`;
  conditions.forEach(c => {
    html += `<div class="answer-header">${c.condition}</div>`;
    runs.forEach((run, i) => {
      const cond = (run.conditions || []).find(x => x.condition === c.condition);
      const r = cond && (cond.results || []).find(x => x.question_id === qid);
      if (!r) {
        html += `<div class="answer-block">Run ${i + 1}: no data</div>`;
        return;
      }
      const ans = (r.final_answer || "").substring(0, 600);
      const tools = (r.tools_called || []).join(", ") || "(no tools)";
      const expectedTool = r.expected_tool || "";
      const correct = (kind === "compound") ? r.routing_correct : r.plan_matches_expected_count;
      html += `
        <div class="answer-block">
          <strong>Run ${i + 1}</strong> — ${correct ? '<span class="pill green">correct</span>' : '<span class="pill red">wrong</span>'}
          • tokens: ${r.input_tokens}/${r.output_tokens} • cost: $${(r.cost_usd || 0).toFixed(4)} • ${(r.elapsed_seconds || 0).toFixed(2)}s
          ${kind === 'compound' ? `<br><span style="color:var(--muted)">expected_tool=<code>${expectedTool}</code> • tools_called=<code>${tools}</code></span>` : ''}
          ${kind === 'planner' ? `<br><span style="color:var(--muted)">plan_steps=${r.plan_step_count} • plan_agents=<code>${(r.plan_agent_types || []).join(',')}</code></span>` : ''}
          <br><br>${ans.replace(/</g, "&lt;")}
          ${ans.length >= 600 ? '<br><em style="color:var(--muted)">…(truncated)</em>' : ''}
        </div>
      `;
    });
  });
  detail.innerHTML = html;
  detail.classList.add("visible");
  detail.scrollIntoView({behavior: "smooth", block: "nearest"});
}

// Init
renderTabs();
renderMain();
</script>
</body>
</html>"""


if __name__ == "__main__":
    main()
