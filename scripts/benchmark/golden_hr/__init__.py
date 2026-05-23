"""Golden questions benchmark for the in-house HR/projects schema.

This module provides a fixed benchmark of 30 questions with gold SQL answers,
designed to evaluate the multi-agent SQL system end-to-end:

- Routing accuracy (orchestrator picks the right agent)
- Schema usage (agent calls get_schema before generating SQL)
- SQL execution success (SQL runs without error)
- Execution accuracy (predicted result set matches gold result set)
- Final-answer faithfulness (numbers in NL answer match tool output)
- Hallucination (SQL references real tables/columns from the schema)
- Latency and cost

Entry points:
    uv run python -m scripts.benchmark.golden_hr.run        # run the benchmark
    uv run python -m scripts.benchmark.golden_hr.report     # render markdown report

For thesis-grade numbers, follow the multi-run methodology established in the
earlier multi-run evidence work: set ``SQL_AGENT_TEMPERATURE=0.0`` and run
the benchmark at least 3 times, then report mean ± std. Single-run deltas
below ±4pp are not statistically distinguishable from sampling variance.
"""
