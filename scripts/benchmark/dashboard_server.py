"""FastAPI mini-server cho benchmark dashboard.

Serves the dashboard HTML + endpoints để launch benchmark từ UI:

- ``GET  /``                      → trả benchmark_dashboard.html (auto-rebuild nếu cần)
- ``GET  /api/specs``             → list job specs (kèm knobs, info_md, flow_mermaid)
- ``POST /api/runs``              → spawn subprocess, body {kind, n_runs, opts}
- ``GET  /api/runs``              → list jobs với status
- ``GET  /api/runs/{job_id}/log`` → tail log file
- ``POST /api/dashboard/rebuild`` → force re-run build_benchmark_dashboard.py

Job state in-memory, mất khi restart server. Đủ cho dev/thesis.

Chạy:

    uv run python scripts/benchmark/dashboard_server.py [--port 5099]

Mặc định port 5099. Nếu busy → auto-bump qua 20 ports kế tiếp.
"""

from __future__ import annotations

import argparse
import inspect
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Callable

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
import uvicorn


def _patch_starlette_router_compat() -> None:
    """Keep this dev server working with Starlette 1.x + FastAPI 0.115.

    FastAPI 0.115 still passes ``on_startup`` / ``on_shutdown`` into
    ``starlette.routing.Router.__init__``. Starlette 1.0 removed those kwargs,
    so constructing ``FastAPI()`` fails before any route is registered.
    """
    try:
        from starlette.routing import Router
    except Exception:
        return
    if "on_startup" in inspect.signature(Router.__init__).parameters:
        return
    original_init = Router.__init__

    def _compat_init(
        self,
        routes=None,
        redirect_slashes: bool = True,
        default=None,
        on_startup=None,
        on_shutdown=None,
        lifespan=None,
        *,
        middleware=None,
        **kwargs,
    ):
        del on_startup, on_shutdown, kwargs
        return original_init(
            self,
            routes=routes,
            redirect_slashes=redirect_slashes,
            default=default,
            lifespan=lifespan,
            middleware=middleware,
        )

    Router.__init__ = _compat_init


_patch_starlette_router_compat()

ROOT = Path(__file__).resolve().parent.parent.parent
DASHBOARD_HTML = ROOT / "reports" / "benchmark_dashboard.html"
RUNS_DIR = ROOT / "reports" / "runs"
RUNS_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR = ROOT / "reports" / "runs" / "_jobs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Knob model
# ---------------------------------------------------------------------------


@dataclass
class JobKnob:
    id: str
    label: str
    type: str  # "text" | "number" | "checkbox" | "select"
    default: Any
    help: str = ""
    options: list[dict[str, str]] | None = None  # for select: [{value, label}]
    min: int | None = None  # for number
    max: int | None = None


def parse_question_subset(text: str) -> list[int]:
    """Parse "1,3,5-8" → [1, 3, 5, 6, 7, 8]. Empty/all → []."""
    text = (text or "").strip().lower()
    if not text or text == "all":
        return []
    out: list[int] = []
    for part in re.split(r"[,\s]+", text):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return sorted(set(out))


# ---------------------------------------------------------------------------
# Job spec model
# ---------------------------------------------------------------------------


@dataclass
class JobSpec:
    label: str
    description: str
    info_md: str
    flow_mermaid: str
    output_pattern: str  # contains {run_idx}
    aggregator: str | None  # "compound" | "planner" | None
    n_runs_default: int
    knobs: list[JobKnob]
    build_cmd: Callable[[int, dict[str, Any]], list[str]]


# ---- Per-spec cmd builders ----

def _cmd_compound(run_idx: int, opts: dict[str, Any]) -> list[str]:
    cmd = [
        sys.executable, "-m", "scripts.manual_test_analysis",
        "--dataset", "bird_financial",
        "--save", f"reports/runs/compound_run{run_idx}.json",
    ]
    mode = opts.get("mode", "ablation")
    if mode == "ablation":
        cmd.append("--ablation")
    elif mode == "compare":
        cmd.append("--compare")
    elif mode == "tools_off":
        cmd.append("--disable-analysis-tools")
    elif mode == "tools_on":
        pass  # default
    elif mode == "tools_on_few_shot":
        cmd.append("--few-shot")
    qids = parse_question_subset(opts.get("questions", "all"))
    if qids:
        cmd.append("--questions")
        cmd.extend(str(q) for q in qids)
    parallelism = int(opts.get("parallelism", 1) or 1)
    if parallelism > 1:
        cmd.extend(["--parallelism", str(min(parallelism, 8))])
    if opts.get("verbose"):
        cmd.append("--verbose")
    return cmd


def _cmd_retry(run_idx: int, opts: dict[str, Any]) -> list[str]:
    cmd = [
        sys.executable, "-m", "scripts.manual_test_retry",
        "--save", f"reports/runs/retry_run{run_idx}.json",
    ]
    if opts.get("stress_mode", True):
        cmd.append("--stress-mode")
    max_retries = int(opts.get("max_retries", 3) or 3)
    if max_retries != 3:
        cmd.extend(["--max-retries", str(max_retries)])
    qids = parse_question_subset(opts.get("questions", "all"))
    if qids:
        cmd.append("--questions")
        cmd.extend(str(q) for q in qids)
    if opts.get("verbose"):
        cmd.append("--verbose")
    return cmd


def _cmd_spider(run_idx: int, opts: dict[str, Any]) -> list[str]:
    # run_idx unused: run_experiment.py creates its own timestamped output dir
    # per invocation, so per-run indexing comes for free from the experiment runner.
    del run_idx
    manifest = opts.get("manifest") or "scripts/benchmark/experiments/spider_retry_ablation.toml"
    cmd = [
        sys.executable, "-m", "scripts.benchmark.run_experiment",
        "--manifest", manifest,
    ]
    return cmd


def _cmd_bird(run_idx: int, opts: dict[str, Any]) -> list[str]:
    del run_idx  # unused — run_experiment.py timestamps its own output dir
    manifest = opts.get("manifest") or "scripts/benchmark/experiments/bird_smoke.toml"
    cmd = [
        sys.executable, "-m", "scripts.benchmark.run_experiment",
        "--manifest", manifest,
    ]
    return cmd


def _cmd_planner(run_idx: int, opts: dict[str, Any]) -> list[str]:
    cmd = [
        sys.executable, "-m", "scripts.manual_test_planner",
        "--save", f"reports/runs/planner_run{run_idx}.json",
    ]
    if opts.get("planner_only"):
        cmd.append("--planner-only")
    qids = parse_question_subset(opts.get("questions", "all"))
    if qids:
        cmd.append("--questions")
        cmd.extend(str(q) for q in qids)
    parallelism = int(opts.get("parallelism", 1) or 1)
    if parallelism > 1:
        cmd.extend(["--parallelism", str(min(parallelism, 8))])
    if opts.get("verbose"):
        cmd.append("--verbose")
    return cmd


# ---- Job specs registry ----

JOB_SPECS: dict[str, JobSpec] = {
    "compound": JobSpec(
        label="Compound — BIRD financial 14q analytical",
        description=(
            "Đo `analysis_agent` với 14 câu phân tích (anomaly / period / decompose / negative case) "
            "trên BIRD financial. So sánh 3 conditions để đo giá trị specialized tools + few-shot."
        ),
        info_md="""## 🎯 Câu hỏi nghiên cứu (RQ1)

> **Specialized analysis tools (`detect_anomalies` / `compare_periods` / `decompose_change`) có cải thiện chất lượng routing và answer cho compound analytical task không?**

## 📐 Metrics chính

| Metric | Định nghĩa |
|---|---|
| **routing_accuracy** | % câu mà agent gọi đúng tool kỳ vọng (qua `expected_tool` ground truth trong dataset) |
| **specialized_tool_usage_rate** | % câu agent dùng ÍT NHẤT 1 specialized tool (proxy cho "agent có ý thức về phân tích") |
| **final_answer_rate** | % câu có natural-language answer cuối (proxy cho không-crash) |
| **avg_input/output_tokens** | Token cost per câu |
| **cost_per_1k_queries_usd** | Cost ước lượng cho 1000 query (qua `src/services/pricing.py`) |

## 🔬 Conditions

| Condition | Mô tả |
|---|---|
| `tools_off` | Analysis agent KHÔNG có specialized tools — chỉ get_schema + execute_sql + make_chart. Baseline |
| `tools_on` | + 3 specialized tools (detect_anomalies, compare_periods, decompose_change) trong toolbox |
| `tools_on_few_shot` | + tools + 7 ví dụ few-shot routing trong system prompt (trên schema `sql_agents`, KHÔNG leak BIRD financial) |

## ⚠️ Limitations

- Sample n=14 nhỏ. Variance ±4pp với n=3 runs + temp=0.0.
- Few-shot delta +4.8pp ± 4pp → KHÔNG decisively significant. Cần n≥5 runs để confirm.
- Không có ground truth cho final_answer correctness — chỉ đo routing + presence.
""",
        flow_mermaid="""flowchart LR
    Q["Question từ<br/>BIRD financial 14q"] --> AG["Analysis Agent<br/>ReAct loop"]
    AG -->|maybe| GS["get_schema"]
    AG -->|maybe| ES["execute_sql"]
    AG -->|maybe| MC["make_chart"]
    AG -.->|tools_on / few_shot| DA["detect_anomalies"]
    AG -.->|tools_on / few_shot| CP["compare_periods"]
    AG -.->|tools_on / few_shot| DC["decompose_change"]
    GS --> RES["Final Answer"]
    ES --> RES
    MC --> RES
    DA --> RES
    CP --> RES
    DC --> RES
    RES --> M["Metrics<br/>• routing_correct?<br/>• specialized_tools_called?<br/>• final_answer_present?<br/>• tokens / cost / latency"]
    M --> J["reports/runs/<br/>compound_runN.json"]
    J --> AGG["aggregate_runs.py<br/>mean ± std"]

    classDef agent fill:#fef3c7,stroke:#d97706,color:#1f2937
    classDef tool  fill:#dbeafe,stroke:#2563eb,color:#1f2937
    classDef spec  fill:#ede9fe,stroke:#7c3aed,color:#1f2937
    classDef out   fill:#dcfce7,stroke:#16a34a,color:#1f2937
    class Q,RES out
    class AG agent
    class GS,ES,MC tool
    class DA,CP,DC spec
""",
        output_pattern="reports/runs/compound_run{run_idx}.json",
        aggregator="compound",
        n_runs_default=2,
        build_cmd=_cmd_compound,
        knobs=[
            JobKnob(
                id="mode", label="Conditions", type="select",
                default="ablation",
                options=[
                    {"value": "ablation", "label": "Ablation (all 3 conditions)"},
                    {"value": "compare", "label": "Compare (tools_on + tools_off)"},
                    {"value": "tools_off", "label": "Single — tools_off"},
                    {"value": "tools_on", "label": "Single — tools_on"},
                    {"value": "tools_on_few_shot", "label": "Single — tools_on_few_shot"},
                ],
                help="Chọn 1 hay nhiều conditions để chạy.",
            ),
            JobKnob(
                id="questions", label="Question subset", type="text",
                default="all",
                help="vd '1,3,5-8' để chạy Q1, Q3, Q5..Q8. 'all' = full 14 câu.",
            ),
            JobKnob(
                id="parallelism", label="Parallelism (workers)", type="number",
                default=4, min=1, max=8,
                help="Số câu chạy song song trong 1 condition. 1 = sequential (deterministic order, log clean). 4 = ~3-4x faster nhưng có rủi ro OpenAI 429 ở Tier 1.",
            ),
            JobKnob(
                id="verbose", label="Verbose console output", type="checkbox",
                default=False,
                help="In chi tiết message trace per question. Log dài hơn.",
            ),
        ],
    ),
    "planner": JobSpec(
        label="Planner — BIRD multi-step 6q",
        description=(
            "Đo `planner_agent` (supervisor pattern: plan → execute → aggregate) vs strongest single agent "
            "(`analysis_agent_few_shot`) trên 6 câu compound 2-step BIRD financial."
        ),
        info_md="""## 🎯 Câu hỏi nghiên cứu (RQ4)

> **Planner pattern (decompose → dispatch sequentially → aggregate) có hoàn thành các câu hỏi compound multi-step tốt hơn một single agent gắn-tools không?**

## 📐 Metrics chính

| Metric | Định nghĩa |
|---|---|
| **final_answer_rate** | % câu có answer cuối (so sánh apples-to-apples) |
| **plan_count_match_rate** | (planner only) % câu planner produce ĐÚNG số bước expected |
| **plan_agent_mix_match_rate** | (planner only) % câu planner chọn ĐÚNG combo agent_types (sql+analysis, etc.) |
| **crash_rate** | % câu graph crash |
| **avg_input/output_tokens** | Token cost; planner expect cao hơn vì plan + dispatch + aggregate |
| **cost_per_1k_queries_usd** | Đo trade-off vs single agent |

## 🔬 Conditions

| Condition | Mô tả |
|---|---|
| `planner_agent` | Supervisor pattern, reuse cùng `sql_agent` + `analysis_agent_few_shot` instances |
| `analysis_agent_few_shot` | Strongest single agent baseline. Cùng câu hỏi, không decompose |

## ⚠️ Limitations

- Sample n=6 rất nhỏ — Outcome B finding (planner = baseline answer rate, +37% cost) cần follow-up nếu có thời gian.
- Mọi câu hỏi explicit table names (vd "trên bảng `trans`") để bypass schema disambiguation issue trên BIRD MINIDEV (75 tables cùng public schema).
- Không có ground truth cho final answer correctness — qualitative analysis cho per-question quality trong [planner_compound_task_report.md](planner_compound_task_report.md).
""",
        flow_mermaid="""flowchart TD
    Q["Question 2-step<br/>BIRD financial 6q"] --> P{"Condition<br/>chọn"}
    P -->|planner_agent| PL["Planner LLM<br/>decompose into N steps"]
    PL --> EX["execute_steps_node<br/>loop dispatch"]
    EX -->|step type = sql| SQL["sql_agent"]
    EX -->|step type = analysis| AN["analysis_agent_few_shot"]
    SQL --> SR["step_results"]
    AN --> SR
    SR --> AG["aggregate_node<br/>combine into final answer"]
    AG --> OUT1["final_answer<br/>plan + step_results"]
    P -->|analysis_agent_few_shot| ANS["Single ReAct loop<br/>full question in context"]
    ANS --> OUT2["final_answer"]
    OUT1 --> M["Metrics<br/>• final_answer_present<br/>• plan_matches_expected_count<br/>• plan_matches_expected_agent_mix<br/>• tokens / cost / latency"]
    OUT2 --> M
    M --> J["reports/runs/<br/>planner_runN.json"]

    classDef cond fill:#fef3c7,stroke:#d97706,color:#1f2937
    classDef plan fill:#ede9fe,stroke:#7c3aed,color:#1f2937
    classDef spec fill:#dbeafe,stroke:#2563eb,color:#1f2937
    classDef out  fill:#dcfce7,stroke:#16a34a,color:#1f2937
    class Q,P cond
    class PL,EX,SR,AG plan
    class SQL,AN,ANS spec
    class OUT1,OUT2,M,J out
""",
        output_pattern="reports/runs/planner_run{run_idx}.json",
        aggregator="planner",
        n_runs_default=2,
        build_cmd=_cmd_planner,
        knobs=[
            JobKnob(
                id="planner_only", label="Planner only (skip baseline)", type="checkbox",
                default=False,
                help="Chỉ chạy planner_agent, bỏ qua analysis_agent_few_shot baseline. Tiết kiệm 50% thời gian khi chỉ đang debug planner.",
            ),
            JobKnob(
                id="questions", label="Question subset", type="text",
                default="all",
                help="vd '1,3' để chạy Q1, Q3. 'all' = full 6 câu.",
            ),
            JobKnob(
                id="parallelism", label="Parallelism (workers)", type="number",
                default=2, min=1, max=6,
                help="Số câu chạy song song trong 1 condition. 1 = sequential. 2 = ~1.5-2x faster (planner mỗi câu nặng hơn nên giảm parallelism so với compound).",
            ),
            JobKnob(
                id="verbose", label="Verbose console output", type="checkbox",
                default=False,
                help="In chi tiết plan + step results.",
            ),
        ],
    ),
    "retry": JobSpec(
        label="Retry stress test — sql_agents 5 trick questions",
        description=(
            "Stress test cho outer self-correction loop. 5 câu hỏi cố tình trick LLM "
            "(column/table không tồn tại) → đo retry_count + recovery_rate. Mỗi câu ~30s."
        ),
        info_md="""## 🎯 Câu hỏi nghiên cứu (RQ2)

> **Outer retry loop (`sql_agent_with_retry`) có recover được khi inner agent fail không?**

## 📐 Metrics chính

| Metric | Định nghĩa |
|---|---|
| **recovery_rate** | % câu agent recover thành công sau khi outer retry kích hoạt (retry_count > 0 + có final_answer) |
| **retry_triggered_rate** | % câu outer retry kích hoạt (inner fail ít nhất 1 lần) |
| **final_answer_rate** | % câu có natural-language answer cuối |
| **avg_retry_count** | Trung bình số lần retry per câu |
| **avg_errors_caught** | Trung bình số error captured (= số lần inner fail) |
| **cost_per_1k_queries_usd** | Cost ước lượng — retry tốn hơn vì multiple LLM calls |

## 🔬 Modes

| Mode | Mô tả |
|---|---|
| `default` | Production starter prompt. Modern LLMs thường call `get_schema` trước → outer retry hiếm khi kích hoạt |
| `stress` ⭐ | Stripped prompt FORBID `get_schema` first attempt + tells inner NOT to retry. Forces hallucination → execute_sql fail → outer retry MUST fire. Dùng để demo outer mechanism. |

→ **Recommend `stress` mode** cho demo. Default mode chỉ show happy path (recovery_rate có thể = 0 vì retry không bao giờ fire).

## ⚠️ Limitations

- Sample n=5 RẤT nhỏ. Đây là **stress test định tính** (chứng minh mechanism hoạt động), KHÔNG phải benchmark định lượng.
- 5 case study đã document trong [reports/bird_financial_error_analysis.md](bird_financial_error_analysis.md) (BIRD financial Q89/Q95/Q100/Q119/Q120).
- Schema target: `sql_agents` (in-house dev DB), không phải BIRD/Spider.
""",
        flow_mermaid="""flowchart LR
    Q["👤 Question với trap<br/>(column không tồn tại)"] --> AG["🤖 sql_agent_with_retry<br/>outer LangGraph"]
    AG --> INNER["🔵 Inner ReAct sql_agent"]
    INNER -->|maybe| GS["🔧 get_schema"]
    INNER -->|first attempt| ES1["🔧 execute_sql<br/>(SQL với column sai)"]
    ES1 -->|❌ DB error| VAL["✅ validate_sql_execution"]
    VAL -->|retry_count < max| RETRY["🔁 retry<br/>inject error + reminder"]
    RETRY --> INNER
    INNER -->|attempt 2| ES2["🔧 execute_sql<br/>(SQL đã fix)"]
    ES2 -->|✅ ok| OUT["✅ Final Answer"]
    AG --> METRICS["📊 Metrics<br/>• recovered?<br/>• retry_count<br/>• errors_caught"]

    classDef agent fill:#fef3c7,stroke:#d97706,color:#1f2937
    classDef tool  fill:#dbeafe,stroke:#2563eb,color:#1f2937
    classDef err   fill:#fecaca,stroke:#dc2626,color:#1f2937
    classDef ok    fill:#dcfce7,stroke:#16a34a,color:#1f2937
    class AG,INNER agent
    class GS,ES1,ES2 tool
    class VAL,RETRY err
    class Q,OUT,METRICS ok
""",
        output_pattern="reports/runs/retry_run{run_idx}.json",
        aggregator="retry",
        n_runs_default=1,
        build_cmd=_cmd_retry,
        knobs=[
            JobKnob(
                id="stress_mode", label="Stress mode (demo outer retry)", type="checkbox",
                default=True,
                help="Stripped prompt forces inner agent fail → outer retry MUST fire. Default mode hiếm khi trigger retry.",
            ),
            JobKnob(
                id="max_retries", label="Max retries", type="number",
                default=3, min=1, max=5,
                help="Số lần retry tối đa. Mặc định 3 (theo production config).",
            ),
            JobKnob(
                id="questions", label="Question subset", type="text",
                default="all",
                help="vd '1,3' để chạy Q1, Q3. 'all' = full 5 trick questions.",
            ),
            JobKnob(
                id="verbose", label="Verbose console output", type="checkbox",
                default=False,
                help="In chi tiết retry messages + error_history.",
            ),
        ],
    ),
    "spider": JobSpec(
        label="Spider single-SQL benchmark",
        description=(
            "Output-correctness benchmark trên Spider 1.0 (dataset chuẩn của Yale). "
            "3 systems × 3 DBs (concert_singer / flight_2 / world_1). ~5-10 phút per run."
        ),
        info_md="""## 🎯 Câu hỏi nghiên cứu (RQ1, RQ2)

> **Multi-agent có hơn LLM trần trên task sinh SQL thuần không?**

## 📐 Metrics chính

| Metric | Định nghĩa |
|---|---|
| **EX (Execution Accuracy)** | % câu mà predicted_rows == gold_rows (set comparison, không order-sensitive) |
| **avg_latency_ms** | Wall-clock per câu |
| **avg_input/output_tokens** | Token cost per câu |
| **cost_per_1k_queries_usd** | Cost ước lượng cho 1000 queries |

## 🔬 Systems

| System | Mô tả |
|---|---|
| `baseline_v1` | Vanilla LLM + schema in prompt. Floor — "LLM trần có thể làm gì". |
| `sql_agent_starter` | ReAct agent với tools get_schema + execute_sql. L1+L2 self-correction qua prompt. |
| `sql_agent_with_retry` | Starter + outer LangGraph retry loop (L3 — max 3 retries trên execute_sql error). |

## 📦 Manifest

Default: `scripts/benchmark/experiments/spider_retry_ablation.toml` — 3 DBs × ~50 câu × 3 systems.

## ⚠️ Limitations

- Output ghi vào `benchmark_results/experiments/<timestamp>/` (KHÔNG ghi vào `reports/runs/`).
- Cần Postgres + DB đã convert (`scripts/benchmark/convert_spider.py`).
- Sau khi xong: chạy `slice_analysis.py` trên JSONLs để có per-difficulty / per-DB breakdown.
""",
        flow_mermaid="""flowchart LR
    M["📦 Manifest TOML<br/>spider_retry_ablation"] --> RE["🏃 run_experiment.py"]
    RE --> DS["📚 SpiderDataset<br/>(concert_singer, flight_2, world_1)"]
    DS -->|per DB, per question| Q["❓ Question + gold_sql"]
    Q --> SYS{"3 systems"}
    SYS -->|invoke| B["🟦 baseline_v1<br/>(LLM + schema in prompt)"]
    SYS -->|invoke| S["🟨 sql_agent_starter<br/>(ReAct)"]
    SYS -->|invoke| R["🟧 sql_agent_with_retry<br/>(ReAct + outer retry)"]
    B & S & R --> EX["⚖️ execute_sql(predicted) vs gold_sql"]
    EX --> JL["📄 benchmark_results/experiments/<br/>&lt;ts&gt;/runs/*.jsonl"]
    JL --> SA["📊 slice_analysis.py"]
    SA --> R1["reports/slice_spider.md"]
    SA --> R2["reports/pareto_unified.md"]

    classDef src fill:#fef3c7,stroke:#d97706,color:#1f2937
    classDef sys fill:#dbeafe,stroke:#2563eb,color:#1f2937
    classDef out fill:#dcfce7,stroke:#16a34a,color:#1f2937
    class M,DS,Q src
    class B,S,R sys
    class JL,R1,R2 out
""",
        output_pattern="benchmark_results/experiments/spider_run_{run_idx}",
        aggregator="spider",
        n_runs_default=1,
        build_cmd=_cmd_spider,
        knobs=[
            JobKnob(
                id="manifest", label="Experiment manifest (TOML path)", type="select",
                default="scripts/benchmark/experiments/spider_retry_ablation.toml",
                options=[
                    {"value": "scripts/benchmark/experiments/spider_retry_ablation.toml",
                     "label": "spider_retry_ablation (3 DBs × ~50q × 3 systems) ~10min"},
                    {"value": "scripts/benchmark/experiments/spider_smoke.toml",
                     "label": "spider_smoke (1 DB × 5q × 3 systems) ~1min"},
                    {"value": "scripts/benchmark/experiments/spider_multi_db.toml",
                     "label": "spider_multi_db (2 DBs × 20q × 3 systems) ~5min"},
                ],
                help="Chọn TOML manifest có sẵn. Output ghi vào benchmark_results/experiments/&lt;timestamp&gt;/.",
            ),
        ],
    ),
    "bird": JobSpec(
        label="BIRD single-SQL benchmark (DB phức tạp hơn Spider)",
        description=(
            "Output-correctness trên BIRD MINIDEV — real-world DB với data noise (NULL, "
            "case-sensitivity, etc). Khó hơn Spider rõ rệt. ~10-15 phút per run."
        ),
        info_md="""## 🎯 Câu hỏi nghiên cứu (RQ1, RQ2)

> **Tương tự Spider, nhưng trên DB real-world phức tạp hơn — kết quả có generalize không?**

## 📐 Metrics chính

| Metric | Định nghĩa |
|---|---|
| **EX** | Execution Accuracy (same as Spider) |
| **per-difficulty slice** | simple / moderate / challenging (BIRD-specific) |
| **per-DB slice** | financial / formula_1 / california_schools |
| **cost_per_1k_queries_usd** | Cost với evidence + larger schema trong prompt |

## 🔬 Khác Spider

| Aspect | Spider | BIRD |
|---|---|---|
| DB | Clean | Real-world (noise, NULL, case-sensitivity) |
| Schema size | Small (~5 tables) | Medium (50-100 tables per DB) |
| Evidence hint | None | Có (vd "status='A' = đúng hạn") inject vào prompt |
| Baseline accuracy | ~85% | ~33% (khó hơn 2-3x) |

## 📦 Manifest

Default: `scripts/benchmark/experiments/bird_smoke.toml` — 3 schemas × ~50 câu × 3 systems.

## ⚠️ Limitations

- Cần BIRD MINIDEV imported vào `bird_minidev` Postgres DB (qua `convert_bird.py`).
- Câu BIRD có thể vướng case-sensitivity, retry +12.5pp trên `financial` chủ yếu fix `'East Bohemia'` → `'east Bohemia'`.
""",
        flow_mermaid="""flowchart LR
    M["📦 Manifest TOML<br/>bird_smoke"] --> RE["🏃 run_experiment.py"]
    RE --> DS["📚 BirdDataset<br/>(financial, formula_1, california_schools)"]
    DS -->|per DB, per question| Q["❓ Question + gold_sql + evidence"]
    Q --> SYS{"3 systems"}
    SYS -->|invoke| B["🟦 baseline_v1"]
    SYS -->|invoke| S["🟨 sql_agent_starter"]
    SYS -->|invoke| R["🟧 sql_agent_with_retry"]
    B & S & R --> EX["⚖️ execute vs gold"]
    EX --> JL["📄 benchmark_results/experiments/<br/>&lt;ts&gt;/runs/*.jsonl"]
    JL --> SA["📊 slice_analysis.py<br/>+ per-difficulty + per-DB"]
    SA --> R1["reports/slice_bird.md"]
    SA --> EA["🔍 error_analysis.py<br/>(heuristic bucket classifier)"]

    classDef src fill:#fef3c7,stroke:#d97706,color:#1f2937
    classDef sys fill:#dbeafe,stroke:#2563eb,color:#1f2937
    classDef out fill:#dcfce7,stroke:#16a34a,color:#1f2937
    class M,DS,Q src
    class B,S,R sys
    class JL,R1,EA out
""",
        output_pattern="benchmark_results/experiments/bird_run_{run_idx}",
        aggregator="bird",
        n_runs_default=1,
        build_cmd=_cmd_bird,
        knobs=[
            JobKnob(
                id="manifest", label="Experiment manifest (TOML path)", type="select",
                default="scripts/benchmark/experiments/bird_smoke.toml",
                options=[
                    {"value": "scripts/benchmark/experiments/bird_smoke.toml",
                     "label": "bird_smoke (3 schemas × ~50q × 3 systems) ~15min"},
                ],
                help="Chọn TOML manifest có sẵn. Output ghi vào benchmark_results/experiments/&lt;timestamp&gt;/.",
            ),
        ],
    ),
}


# ---------------------------------------------------------------------------
# Job model + registry
# ---------------------------------------------------------------------------


@dataclass
class Job:
    job_id: str
    kind: str
    label: str
    n_runs: int
    started_at: float
    opts: dict[str, Any]
    finished_at: float | None = None
    status: str = "pending"  # pending | running | completed | failed
    current_run: int = 0
    log_path: str = ""
    output_paths: list[str] = field(default_factory=list)
    exit_code: int | None = None
    error: str | None = None


JOBS: dict[str, Job] = {}
JOBS_LOCK = threading.Lock()

# Side-channel for cancel: maps job_id → (cancel_event, current_proc). Kept
# separate from Job dataclass so asdict() serialization stays clean.
JOB_CONTROL: dict[str, dict[str, Any]] = {}


def _register_proc(job_id: str, proc: "subprocess.Popen") -> None:
    with JOBS_LOCK:
        ctrl = JOB_CONTROL.get(job_id)
        if ctrl is not None:
            ctrl["proc"] = proc


def _clear_proc(job_id: str) -> None:
    with JOBS_LOCK:
        ctrl = JOB_CONTROL.get(job_id)
        if ctrl is not None:
            ctrl["proc"] = None


def _is_cancelled(job_id: str) -> bool:
    with JOBS_LOCK:
        ctrl = JOB_CONTROL.get(job_id)
        return bool(ctrl and ctrl.get("cancel"))


# ---------------------------------------------------------------------------
# Worker thread per job
# ---------------------------------------------------------------------------


def _stream_subprocess_to_log(cmd: list[str], log_fh, cwd: Path, job_id: str | None = None) -> int:
    log_fh.write(f"\n$ {' '.join(cmd)}\n")
    log_fh.flush()
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=1,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if job_id:
        _register_proc(job_id, proc)
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            log_fh.write(line)
            log_fh.flush()
            if job_id and _is_cancelled(job_id) and proc.poll() is None:
                log_fh.write("\n[cancel] terminating subprocess…\n")
                log_fh.flush()
                try:
                    proc.terminate()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    log_fh.write("[cancel] SIGTERM timeout → kill\n")
                    proc.kill()
                break
    finally:
        if job_id:
            _clear_proc(job_id)
    proc.wait()
    return proc.returncode


def _latest_experiment_dir(prefix: str) -> Path | None:
    """Find newest benchmark_results/experiments/<prefix>* directory."""
    base = ROOT / "benchmark_results" / "experiments"
    if not base.exists():
        return None
    matches = [p for p in base.iterdir() if p.is_dir() and p.name.startswith(prefix)]
    if not matches:
        return None
    return max(matches, key=lambda p: p.stat().st_mtime)


def _aggregate_after_runs(job: Job, spec: JobSpec, log_fh) -> None:
    if not spec.aggregator:
        return

    # Spider/BIRD use slice_analysis.py on JSONLs from benchmark_results/experiments/<latest>/runs/
    # instead of aggregate_runs.py.
    if spec.aggregator in ("spider", "bird"):
        _aggregate_via_slice(spec, log_fh)
        return

    out_paths = [str(ROOT / p) for p in job.output_paths if (ROOT / p).exists()]
    if not out_paths:
        log_fh.write("\n[aggregate] no output files found, skipping aggregation.\n")
        return
    label_map = {
        "compound": ("compound_bird_financial_aggregated", "reports/compound_aggregated"),
        "planner": ("planner_bird_multistep_aggregated", "reports/planner_aggregated"),
        "retry": ("retry_stress_aggregated", "reports/retry_aggregated"),
    }
    label, out_stem = label_map.get(spec.aggregator, ("custom", f"reports/{spec.aggregator}_aggregated"))
    out_json = ROOT / f"{out_stem}.json"
    prev_json = ROOT / f"{out_stem}_prev.json"

    # Backup current aggregated → prev (for diff section in narrative report)
    if out_json.exists():
        try:
            prev_json.write_bytes(out_json.read_bytes())
            log_fh.write(f"\n[aggregate] backed up previous aggregated → {prev_json.name}\n")
        except Exception as exc:
            log_fh.write(f"\n[aggregate] backup-prev failed: {exc}\n")

    cmd = [
        sys.executable, "-m", "scripts.benchmark.aggregate_runs",
        "--label", f"{label}_{int(time.time())}",
        "--runs", *out_paths,
        "--out", f"{out_stem}.json",
        "--markdown", f"{out_stem}.md",
    ]
    log_fh.write(f"\n[aggregate] running\n")
    log_fh.flush()
    rc = _stream_subprocess_to_log(cmd, log_fh, ROOT)
    log_fh.write(f"[aggregate] exit code {rc}\n")


def _aggregate_via_slice(spec: JobSpec, log_fh) -> None:
    """For Spider/BIRD: run slice_analysis.py on JSONLs of the latest experiment dir."""
    dir_prefix_map = {
        "spider": "spider_",
        "bird":   "bird_",
    }
    out_label_map = {
        "spider": ("spider_v1", "reports/slice_spider"),
        "bird":   ("bird_v1",   "reports/slice_bird"),
    }
    prefix = dir_prefix_map[spec.aggregator]
    label, out_stem = out_label_map[spec.aggregator]
    exp_dir = _latest_experiment_dir(prefix)
    if exp_dir is None:
        log_fh.write(f"\n[slice] no experiment dir matching '{prefix}*' found, skipping.\n")
        return
    runs_dir = exp_dir / "runs"
    jsonls = sorted(runs_dir.glob("*.jsonl"))
    if not jsonls:
        log_fh.write(f"\n[slice] no JSONL files in {runs_dir}, skipping.\n")
        return
    log_fh.write(f"\n[slice] found {len(jsonls)} JSONL file(s) in {exp_dir.name}\n")
    cmd = [
        sys.executable, "-m", "scripts.benchmark.slice_analysis",
        "--runs", *[str(p) for p in jsonls],
        "--label", f"{label}_{int(time.time())}",
        "--baseline", "baseline_v1",
        "--markdown", f"{out_stem}.md",
        "--out-json", f"{out_stem}.json",
    ]
    log_fh.flush()
    rc = _stream_subprocess_to_log(cmd, log_fh, ROOT)
    log_fh.write(f"[slice] exit code {rc}\n")


def _generate_narrative(spec: JobSpec, log_fh) -> None:
    """Auto-generate narrative thesis-style report.

    Currently supports kinds with compound/planner-shape aggregated JSON
    (compound, planner, retry). Spider/BIRD use slice_analysis output —
    narrative for them lives in `reports/slice_{spider,bird}.md` directly.
    """
    if spec.aggregator not in ("compound", "planner", "retry"):
        log_fh.write(f"\n[narrative] skipped for kind={spec.aggregator} (uses slice report instead)\n")
        return
    cmd = [
        sys.executable, "-m", "scripts.benchmark.generate_narrative_report",
        "--kind", spec.aggregator,
    ]
    log_fh.write("\n[narrative] generating thesis-style report\n")
    log_fh.flush()
    rc = _stream_subprocess_to_log(cmd, log_fh, ROOT)
    log_fh.write(f"[narrative] exit code {rc}\n")


def _update_pareto(log_fh) -> None:
    """Auto-update Pareto frontier (accuracy vs cost) from all available sources."""
    sources = []
    for p in [
        "reports/compound_aggregated.json",
        "reports/planner_aggregated.json",
        "reports/retry_aggregated.json",
        "reports/slice_spider.json",
        "reports/slice_bird.json",
    ]:
        if (ROOT / p).exists():
            sources.append(p)
    if not sources:
        log_fh.write("\n[pareto] no source files found, skipping.\n")
        return
    cmd = [
        sys.executable, "-m", "scripts.benchmark.pareto_table",
        "--inputs", *sources,
        "--markdown", "reports/pareto_unified.md",
        "--csv", "reports/pareto_unified.csv",
    ]
    log_fh.write(f"\n[pareto] running with {len(sources)} source(s)\n")
    log_fh.flush()
    rc = _stream_subprocess_to_log(cmd, log_fh, ROOT)
    log_fh.write(f"[pareto] exit code {rc}\n")


def _rebuild_dashboard(log_fh) -> None:
    cmd = [sys.executable, "scripts/build_benchmark_dashboard.py"]
    log_fh.write(f"\n[rebuild] dashboard HTML\n")
    log_fh.flush()
    rc = _stream_subprocess_to_log(cmd, log_fh, ROOT)
    log_fh.write(f"[rebuild] exit code {rc}\n")


def _job_worker(job: Job, spec: JobSpec) -> None:
    log_path = Path(job.log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log_fh:
        log_fh.write(f"=== Job {job.job_id} | kind={job.kind} | n_runs={job.n_runs} ===\n")
        log_fh.write(f"Started at: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(job.started_at))}\n")
        log_fh.write(f"Opts: {job.opts}\n")
        completed_runs = 0
        try:
            with JOBS_LOCK:
                job.status = "running"
            for i in range(1, job.n_runs + 1):
                # Pre-run cancel check
                if _is_cancelled(job.job_id):
                    log_fh.write(f"\n[cancel] requested before run {i}/{job.n_runs} — stopping.\n")
                    break
                with JOBS_LOCK:
                    job.current_run = i
                cmd = spec.build_cmd(i, job.opts)
                # Track output file path
                out_path = spec.output_pattern.format(run_idx=i)
                if out_path not in job.output_paths:
                    job.output_paths.append(out_path)
                log_fh.write(f"\n--- Run {i}/{job.n_runs} starting at {time.strftime('%H:%M:%S')} ---\n")
                log_fh.flush()
                # Pass job_id so subprocess can be terminated on cancel
                rc = _stream_subprocess_to_log(cmd, log_fh, ROOT, job_id=job.job_id)
                log_fh.write(f"--- Run {i}/{job.n_runs} exit code {rc} ---\n")
                if _is_cancelled(job.job_id):
                    log_fh.write(f"[cancel] confirmed cancel after run {i}.\n")
                    break
                if rc != 0:
                    raise RuntimeError(f"Run {i} failed with exit code {rc}")
                completed_runs += 1

            # If cancelled with no completed runs, skip post-processing entirely.
            if _is_cancelled(job.job_id) and completed_runs == 0:
                with JOBS_LOCK:
                    job.status = "cancelled"
                    job.error = "Cancelled before any run completed"
                    job.finished_at = time.time()
                log_fh.write("\n=== Job CANCELLED (no runs completed) ===\n")
                return

            # Post-processing always runs (even on partial cancel) if at least
            # 1 run is complete — we aggregate whatever we have.
            _aggregate_after_runs(job, spec, log_fh)
            _generate_narrative(spec, log_fh)
            _update_pareto(log_fh)
            _rebuild_dashboard(log_fh)

            cancelled = _is_cancelled(job.job_id)
            with JOBS_LOCK:
                job.status = "cancelled" if cancelled else "completed"
                job.exit_code = 0 if not cancelled else None
                job.finished_at = time.time()
            tag = "CANCELLED" if cancelled else "completed"
            log_fh.write(f"\n=== Job {tag} at {time.strftime('%H:%M:%S')} ({completed_runs}/{job.n_runs} runs) ===\n")
        except Exception as exc:
            with JOBS_LOCK:
                job.status = "failed"
                job.error = str(exc)
                job.finished_at = time.time()
            log_fh.write(f"\n!!! Job failed: {exc}\n")
        finally:
            with JOBS_LOCK:
                JOB_CONTROL.pop(job.job_id, None)


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------


app = FastAPI(title="SQL Agents Benchmark Dashboard", version="0.2.0")


@app.get("/", response_class=HTMLResponse)
def serve_dashboard() -> HTMLResponse:
    if not DASHBOARD_HTML.exists():
        subprocess.run(
            [sys.executable, "scripts/build_benchmark_dashboard.py"],
            cwd=str(ROOT), check=False,
        )
    if not DASHBOARD_HTML.exists():
        return HTMLResponse(
            "<h1>Dashboard not built</h1><p>Run <code>python scripts/build_benchmark_dashboard.py</code> first.</p>",
            status_code=500,
        )
    return HTMLResponse(DASHBOARD_HTML.read_text(encoding="utf-8"))


@app.get("/favicon.ico")
def favicon() -> PlainTextResponse:
    return PlainTextResponse("", status_code=204)


@app.get("/api/specs")
def list_specs() -> dict[str, Any]:
    return {
        kind: {
            "label": s.label,
            "description": s.description,
            "info_md": s.info_md,
            "flow_mermaid": s.flow_mermaid,
            "n_runs_default": s.n_runs_default,
            "knobs": [asdict(k) for k in s.knobs],
        }
        for kind, s in JOB_SPECS.items()
    }


@app.post("/api/runs")
def launch_run(body: dict[str, Any]) -> JSONResponse:
    kind = body.get("kind")
    n_runs = int(body.get("n_runs", 0)) or None
    opts = dict(body.get("opts") or {})
    if kind not in JOB_SPECS:
        raise HTTPException(400, f"Unknown kind: {kind}. Available: {list(JOB_SPECS)}")
    spec = JOB_SPECS[kind]
    n_runs = n_runs or spec.n_runs_default
    if n_runs < 1 or n_runs > 10:
        raise HTTPException(400, "n_runs must be 1..10")

    # Validate question subset shape early
    try:
        parse_question_subset(opts.get("questions", "all"))
    except Exception as exc:
        raise HTTPException(400, f"Invalid 'questions' value: {exc}")

    with JOBS_LOCK:
        for j in JOBS.values():
            if j.kind == kind and j.status in ("pending", "running"):
                raise HTTPException(409, f"A {kind} job is already in progress: {j.job_id}")
        job_id = uuid.uuid4().hex[:8]
        log_path = LOGS_DIR / f"{kind}_{job_id}.log"
        job = Job(
            job_id=job_id,
            kind=kind,
            label=spec.label,
            n_runs=n_runs,
            started_at=time.time(),
            opts=opts,
            log_path=str(log_path),
        )
        JOBS[job_id] = job
        JOB_CONTROL[job_id] = {"cancel": False, "proc": None}

    # Preview: build cmd for run 1 so user can see what'll be executed
    preview_cmd = spec.build_cmd(1, opts)

    t = threading.Thread(target=_job_worker, args=(job, spec), daemon=True)
    t.start()
    return JSONResponse({
        "job_id": job_id,
        "log_path": str(log_path),
        "preview_cmd": preview_cmd,
    })


@app.get("/api/runs")
def list_runs() -> JSONResponse:
    with JOBS_LOCK:
        jobs_sorted = sorted(JOBS.values(), key=lambda j: j.started_at, reverse=True)
        return JSONResponse({"jobs": [asdict(j) for j in jobs_sorted]})


@app.get("/api/runs/{job_id}")
def get_run(job_id: str) -> JSONResponse:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return JSONResponse(asdict(job))


@app.get("/api/runs/{job_id}/log", response_class=PlainTextResponse)
def get_log(job_id: str, tail: int = 200) -> PlainTextResponse:
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job or not job.log_path:
        raise HTTPException(404, "Job or log not found")
    p = Path(job.log_path)
    if not p.exists():
        return PlainTextResponse("(log not yet created)", status_code=200)
    text = p.read_text(encoding="utf-8", errors="replace")
    if tail and tail > 0:
        lines = text.splitlines()
        text = "\n".join(lines[-tail:])
    return PlainTextResponse(text)


@app.post("/api/runs/{job_id}/cancel")
def cancel_run(job_id: str) -> JSONResponse:
    """Request graceful cancellation of a running job.

    Sets a flag the worker checks between runs + terminates any active
    subprocess. The worker still runs aggregate/narrative/pareto on whatever
    runs have completed (partial data is useful).
    """
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            raise HTTPException(404, "Job not found")
        if job.status not in ("pending", "running"):
            raise HTTPException(409, f"Job is {job.status}, cannot cancel.")
        ctrl = JOB_CONTROL.get(job_id)
        if ctrl is None:
            raise HTTPException(409, "Job has no active control channel (already finalized).")
        ctrl["cancel"] = True
        proc = ctrl.get("proc")
    # Terminate the active subprocess (outside the lock — proc.terminate may block briefly).
    terminated = False
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            terminated = True
        except Exception:
            pass
    return JSONResponse({
        "job_id": job_id,
        "cancel_requested": True,
        "active_proc_terminated": terminated,
    })


# ---------------------------------------------------------------------------
# Sample trace endpoints (run 1 question, capture full trace for UI)
# ---------------------------------------------------------------------------


SAMPLE_TRACE_KINDS = {
    "compound": ["tools_off", "tools_on", "tools_on_few_shot"],
    "planner": ["planner_agent", "analysis_agent_few_shot"],
}


@app.get("/api/sample/questions")
def sample_questions(kind: str) -> JSONResponse:
    if kind not in SAMPLE_TRACE_KINDS:
        raise HTTPException(400, f"Unknown kind: {kind}")
    # Use --list of sample_trace.py
    out_path = LOGS_DIR / f"_sample_questions_{kind}.json"
    rc = subprocess.run(
        [
            sys.executable, "-m", "scripts.benchmark.sample_trace",
            "--kind", kind, "--list", "--out", str(out_path),
        ],
        cwd=str(ROOT),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if rc.returncode != 0 or not out_path.exists():
        raise HTTPException(500, f"list failed: {rc.stderr[-400:] or rc.stdout[-400:]}")
    payload = __import__("json").loads(out_path.read_text(encoding="utf-8"))
    return JSONResponse({
        "kind": kind,
        "conditions": SAMPLE_TRACE_KINDS[kind],
        "questions": payload.get("questions", []),
    })


# In-memory cache of recent sample traces
SAMPLE_TRACES: dict[str, dict[str, Any]] = {}  # sample_id → trace dict
SAMPLE_JOBS: dict[str, dict[str, Any]] = {}  # sample_id → {status, error, started_at, kind, qid, cond}
SAMPLE_LOCK = threading.Lock()


def _sample_worker(sample_id: str, kind: str, condition: str, question_id: int | None, question_text: str | None) -> None:
    qid_label = question_id if question_id is not None else "custom"
    out_path = LOGS_DIR / f"_sample_{kind}_{condition}_q{qid_label}_{sample_id}.json"
    log_path = LOGS_DIR / f"_sample_{sample_id}.log"
    cmd = [
        sys.executable, "-m", "scripts.benchmark.sample_trace",
        "--kind", kind,
        "--condition", condition,
        "--out", str(out_path),
    ]
    if question_text and question_text.strip():
        cmd.extend(["--question-text", question_text.strip()])
    elif question_id is not None:
        cmd.extend(["--question-id", str(question_id)])
    else:
        with SAMPLE_LOCK:
            SAMPLE_JOBS[sample_id]["status"] = "failed"
            SAMPLE_JOBS[sample_id]["error"] = "either question_id or question_text required"
        return
    with log_path.open("w", encoding="utf-8") as log_fh:
        log_fh.write(f"=== Sample trace {sample_id} ===\nCmd: {' '.join(cmd)}\n\n")
        log_fh.flush()
        rc = _stream_subprocess_to_log(cmd, log_fh, ROOT)
        log_fh.write(f"\nExit code: {rc}\n")
    if rc != 0:
        with SAMPLE_LOCK:
            SAMPLE_JOBS[sample_id]["status"] = "failed"
            SAMPLE_JOBS[sample_id]["error"] = f"sample_trace exit {rc}, see {log_path}"
        return
    if not out_path.exists():
        with SAMPLE_LOCK:
            SAMPLE_JOBS[sample_id]["status"] = "failed"
            SAMPLE_JOBS[sample_id]["error"] = "trace file not produced"
        return
    try:
        trace = __import__("json").loads(out_path.read_text(encoding="utf-8"))
    except Exception as exc:
        with SAMPLE_LOCK:
            SAMPLE_JOBS[sample_id]["status"] = "failed"
            SAMPLE_JOBS[sample_id]["error"] = f"trace parse failed: {exc}"
        return
    with SAMPLE_LOCK:
        SAMPLE_TRACES[sample_id] = trace
        SAMPLE_JOBS[sample_id]["status"] = "completed"
        SAMPLE_JOBS[sample_id]["finished_at"] = time.time()


@app.post("/api/sample")
def launch_sample(body: dict[str, Any]) -> JSONResponse:
    kind = body.get("kind")
    condition = body.get("condition")
    qid = body.get("question_id")
    qtext = body.get("question_text")
    if kind not in SAMPLE_TRACE_KINDS:
        raise HTTPException(400, f"Unknown kind: {kind}")
    if condition not in SAMPLE_TRACE_KINDS[kind]:
        raise HTTPException(400, f"Invalid condition for {kind}. Allowed: {SAMPLE_TRACE_KINDS[kind]}")
    is_custom = bool(qtext and str(qtext).strip())
    if not is_custom and qid is None:
        raise HTTPException(400, "either question_id or question_text required")
    sample_id = uuid.uuid4().hex[:8]
    with SAMPLE_LOCK:
        SAMPLE_JOBS[sample_id] = {
            "sample_id": sample_id,
            "kind": kind,
            "condition": condition,
            "question_id": int(qid) if qid is not None else None,
            "question_text": str(qtext) if is_custom else None,
            "status": "running",
            "started_at": time.time(),
        }
    t = threading.Thread(
        target=_sample_worker,
        args=(sample_id, kind, condition, int(qid) if qid is not None else None, str(qtext) if is_custom else None),
        daemon=True,
    )
    t.start()
    return JSONResponse({"sample_id": sample_id})


@app.get("/api/sample/{sample_id}")
def get_sample(sample_id: str) -> JSONResponse:
    with SAMPLE_LOCK:
        job = SAMPLE_JOBS.get(sample_id)
        if not job:
            raise HTTPException(404, "Sample not found")
        out = dict(job)
        if job["status"] == "completed":
            out["trace"] = SAMPLE_TRACES.get(sample_id)
    return JSONResponse(out)


@app.post("/api/dashboard/rebuild")
def rebuild_dashboard() -> JSONResponse:
    rc = subprocess.run(
        [sys.executable, "scripts/build_benchmark_dashboard.py"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return JSONResponse({
        "exit_code": rc.returncode,
        "stdout": rc.stdout[-2000:],
        "stderr": rc.stderr[-2000:],
    })


# ---------------------------------------------------------------------------
# Port helpers + CLI entry
# ---------------------------------------------------------------------------


def _is_port_free(host: str, port: int) -> bool:
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _find_free_port(host: str, start: int, span: int = 20) -> int | None:
    for p in range(start, start + span):
        if _is_port_free(host, p):
            return p
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.environ.get("BENCHMARK_DASHBOARD_PORT", "5099")))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--no-auto-bump", action="store_true",
                        help="Fail if requested port is in use (default: try next 20 ports).")
    args = parser.parse_args()

    port = args.port
    if not _is_port_free(args.host, port):
        if args.no_auto_bump:
            print(f"Port {port} is in use. Pass a different --port or wait for TIME_WAIT to clear.")
            sys.exit(1)
        free = _find_free_port(args.host, port + 1)
        if free is None:
            print(f"No free port found in {port+1}..{port+20}. Pass a specific --port.")
            sys.exit(1)
        print(f"Port {port} busy → bumping to {free}.")
        port = free

    print(f"Dashboard server: http://{args.host}:{port}/")
    print(f"Reports dir: {ROOT / 'reports'}")
    uvicorn.run(app, host=args.host, port=port, log_level="info")


if __name__ == "__main__":
    main()
