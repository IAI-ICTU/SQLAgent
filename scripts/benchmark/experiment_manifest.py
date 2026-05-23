from __future__ import annotations

import json
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_EXPERIMENTS_DIR = Path("scripts/benchmark/experiments")
DEFAULT_EXPERIMENT_RESULTS_DIR = Path("benchmark_results/experiments")


@dataclass(frozen=True)
class ExperimentDatasetSpec:
    kind: str
    db_id: str
    limit: int | None = None
    spider_root: Path = Path("data/spider")
    bird_root: Path = Path("data/minidev")


@dataclass(frozen=True)
class ExperimentManifest:
    name: str
    systems: list[str]
    datasets: list[ExperimentDatasetSpec]
    description: str = ""
    results_dir: Path = DEFAULT_EXPERIMENT_RESULTS_DIR
    baseline: str | None = None
    model: str | None = None
    update_comparison: bool = True

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["results_dir"] = str(self.results_dir)
        data["datasets"] = [
            {
                "kind": dataset.kind,
                "db_id": dataset.db_id,
                "limit": dataset.limit,
                "spider_root": str(dataset.spider_root),
                "bird_root": str(dataset.bird_root),
            }
            for dataset in self.datasets
        ]
        return data


def load_experiment_manifest(path: Path) -> ExperimentManifest:
    raw = _load_manifest_data(path)
    if "name" not in raw:
        raise ValueError(f"Experiment manifest '{path}' is missing required field 'name'")
    if "systems" not in raw:
        raise ValueError(f"Experiment manifest '{path}' is missing required field 'systems'")
    if "datasets" not in raw:
        raise ValueError(f"Experiment manifest '{path}' is missing required field 'datasets'")

    systems = [str(system) for system in raw["systems"]]
    if not systems:
        raise ValueError(f"Experiment manifest '{path}' must declare at least one system")

    datasets = [_parse_dataset_spec(item, path=path) for item in raw["datasets"]]
    if not datasets:
        raise ValueError(f"Experiment manifest '{path}' must declare at least one dataset")

    return ExperimentManifest(
        name=str(raw["name"]),
        description=str(raw.get("description", "")),
        systems=systems,
        datasets=datasets,
        results_dir=Path(str(raw.get("results_dir", DEFAULT_EXPERIMENT_RESULTS_DIR))),
        baseline=str(raw["baseline"]) if raw.get("baseline") is not None else None,
        model=str(raw["model"]) if raw.get("model") is not None else None,
        update_comparison=bool(raw.get("update_comparison", True)),
    )


def list_experiment_manifests(root: Path = DEFAULT_EXPERIMENTS_DIR) -> list[Path]:
    if not root.exists():
        return []
    manifests = list(root.glob("*.toml")) + list(root.glob("*.json"))
    return sorted(manifests)


def _load_manifest_data(path: Path) -> dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if suffix == ".toml":
        return tomllib.loads(path.read_text(encoding="utf-8"))
    raise ValueError(f"Unsupported manifest format '{path.suffix}'. Use .json or .toml.")


def _parse_dataset_spec(data: Any, *, path: Path) -> ExperimentDatasetSpec:
    if not isinstance(data, dict):
        raise ValueError(f"Every dataset entry in '{path}' must be an object")
    if "kind" not in data or "db_id" not in data:
        raise ValueError(f"Every dataset entry in '{path}' must include 'kind' and 'db_id'")
    return ExperimentDatasetSpec(
        kind=str(data["kind"]),
        db_id=str(data["db_id"]),
        limit=int(data["limit"]) if data.get("limit") is not None else None,
        spider_root=Path(str(data.get("spider_root", "data/spider"))),
        bird_root=Path(str(data.get("bird_root", "data/minidev"))),
    )

