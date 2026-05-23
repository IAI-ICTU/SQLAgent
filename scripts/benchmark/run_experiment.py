"""
Manifest-driven benchmark runner.

Usage::

    python -m scripts.benchmark.run_experiment --manifest scripts/benchmark/experiments/spider_smoke.toml
    python -m scripts.benchmark.run_experiment --list-manifests
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime
from pathlib import Path

from scripts.benchmark.comparison_report import (
    DEFAULT_COMPARISON_PATH,
    update_comparison_report_from_paths,
)
from scripts.benchmark.datasets import resolve_dataset_targets
from scripts.benchmark.evaluate import aggregate, render_summary_text, summary_to_dict
from scripts.benchmark.experiment_manifest import (
    DEFAULT_EXPERIMENTS_DIR,
    ExperimentManifest,
    list_experiment_manifests,
    load_experiment_manifest,
)
from scripts.benchmark.run import run_benchmark
from src.core.observability import flush_observability, merge_metadata, merge_tags


def build_run_directory(manifest: ExperimentManifest) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return manifest.results_dir / f"{manifest.name}_{timestamp}"


def print_available_manifests() -> None:
    manifests = list_experiment_manifests()
    if not manifests:
        print(f"No experiment manifests found in {DEFAULT_EXPERIMENTS_DIR}")
        return
    print("Available experiment manifests:\n")
    for path in manifests:
        print(f"- {path}")


def run_experiment(manifest: ExperimentManifest, *, manifest_path: Path | None = None) -> Path:
    dataset_targets = resolve_dataset_targets(manifest.datasets)
    run_dir = build_run_directory(manifest)
    runs_dir = run_dir / "runs"
    run_dir.mkdir(parents=True, exist_ok=True)

    if manifest_path is not None:
        (run_dir / manifest_path.name).write_text(manifest_path.read_text(encoding="utf-8"), encoding="utf-8")
    (run_dir / "manifest.normalized.json").write_text(
        json.dumps(manifest.to_dict(), indent=2),
        encoding="utf-8",
    )

    result_paths: list[Path] = []
    systems_arg = ",".join(manifest.systems)

    print(f"Experiment: {manifest.name}")
    if manifest.description:
        print(manifest.description)
    print(f"Systems: {systems_arg}")
    print(f"Datasets: {', '.join(target.display_name for target in dataset_targets)}")
    print(f"Output dir: {run_dir}\n")

    for target in dataset_targets:
        print(f"=== Dataset {target.display_name} ===")
        result_path = run_benchmark(
            dataset=target.dataset,
            db_id=target.db_id,
            results_dir=runs_dir,
            limit=target.limit,
            model=manifest.model,
            systems=systems_arg,
            update_comparison=False,
            trace_tags=merge_tags(["experiment", manifest.name]),
            trace_metadata=merge_metadata(
                {
                    "entrypoint": "scripts.benchmark.run_experiment",
                    "experiment_name": manifest.name,
                }
            ),
        )
        result_paths.append(result_path)
        print()

    summary = aggregate(result_paths)
    summary_text = render_summary_text(summary, baseline=manifest.baseline)
    summary_json = summary_to_dict(summary)

    summary_md_path = run_dir / "summary.md"
    summary_json_path = run_dir / "summary.json"
    summary_md_path.write_text(summary_text + "\n", encoding="utf-8")
    summary_json_path.write_text(json.dumps(summary_json, indent=2), encoding="utf-8")

    if manifest.update_comparison:
        update_comparison_report_from_paths(result_paths, source_name=manifest.name)
        print(f"Updated comparison report: {DEFAULT_COMPARISON_PATH}")

    print("=== Experiment summary ===\n")
    print(summary_text)
    print(f"\nSaved summary: {summary_md_path}")
    print(f"Saved machine-readable summary: {summary_json_path}")
    flush_observability()
    return run_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a manifest-driven benchmark experiment.")
    parser.add_argument("--manifest", type=Path, help="Path to the experiment manifest (.toml or .json).")
    parser.add_argument(
        "--list-manifests",
        action="store_true",
        help="List sample manifests under scripts/benchmark/experiments and exit.",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    if args.list_manifests:
        print_available_manifests()
        return

    if args.manifest is None:
        parser.error("--manifest is required unless --list-manifests is used.")

    manifest = load_experiment_manifest(args.manifest)
    run_experiment(manifest, manifest_path=args.manifest)


if __name__ == "__main__":
    main()
