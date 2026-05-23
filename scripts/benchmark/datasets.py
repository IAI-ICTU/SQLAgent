"""Benchmark dataset abstraction.

Each supported dataset (Spider, BIRD) implements :class:`BenchmarkDataset` so
the runner in ``scripts.benchmark.run`` can stay generic. Adding a new dataset
means subclassing here and registering it in :func:`build_dataset` — no
changes to the runner.

Why an explicit abstraction:
- Spider and BIRD have different question-record shapes (``query`` vs ``SQL``,
  presence of ``evidence`` and ``difficulty``).
- Spider gold SQL needs SQLite-quote rewriting; BIRD gold is already
  PostgreSQL-flavored.
- Spider stores each DB as a separate Postgres database; BIRD packs all DBs
  as schemas inside a single ``bird_minidev`` database, so the connection
  needs a non-default ``search_path``.
- BIRD provides external evidence per question that the agent should see,
  matching how the official BIRD evaluator scores models.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from scripts.benchmark.experiment_manifest import ExperimentDatasetSpec
from src.adapters.database import PostgresClient


# ---------------------------------------------------------------------------
# Common record shape
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class QuestionSpec:
    """Normalized benchmark question across datasets."""

    db_id: str
    question_text: str
    gold_sql: str
    question_id: int | str | None = None
    difficulty: str | None = None
    evidence: str | None = None
    raw: dict | None = None


# ---------------------------------------------------------------------------
# Dataset interface
# ---------------------------------------------------------------------------


class BenchmarkDataset(ABC):
    """Common interface for Spider/BIRD benchmark datasets."""

    name: str

    @abstractmethod
    def load_questions(self, db_id: str, limit: int | None) -> list[QuestionSpec]:
        """Return questions belonging to ``db_id``, capped at ``limit``."""

    @abstractmethod
    def make_client(self, db_id: str) -> PostgresClient:
        """Build a PostgresClient bound to the database that holds ``db_id``."""

    @abstractmethod
    def schema_name(self, db_id: str) -> str:
        """Postgres schema to introspect for ``db_id``."""

    @abstractmethod
    def postgres_dbname(self, db_id: str) -> str:
        """Postgres database name where ``db_id`` lives. Used in metadata logs."""

    def preprocess_gold_sql(self, sql: str) -> str:
        """Rewrite gold SQL into Postgres-executable form. Default: identity."""
        return sql

    def render_question(self, q: QuestionSpec) -> str:
        """Format the question for the agent. Default: question text only."""
        return q.question_text

    def allowed_tables(self, db_id: str) -> list[str] | None:
        """Optional allowlist of tables that belong to ``db_id``.

        Used by the runner to filter the schema markdown handed to the
        baseline so it doesn't see unrelated tables (relevant for BIRD,
        whose 11 databases all share the ``public`` schema). Default
        ``None`` means no filter — all tables in the schema are exposed,
        which is what Spider needs (one schema per Spider DB).
        """
        del db_id  # interface contract; subclasses may override
        return None


# ---------------------------------------------------------------------------
# Spider
# ---------------------------------------------------------------------------


def _spider_preprocess_gold_sql(sql: str) -> str:
    """Spider-specific: rewrite SQLite-style ``"..."`` literals to ``'...'``.

    Mirrors the scanner in ``scripts.benchmark.run.preprocess_gold_sql`` —
    kept here so the dataset abstraction owns its own preprocessing rather
    than reaching into the runner module.
    """
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            out.append(sql[i:j])
            i = j
            continue
        if ch == '"':
            j = sql.find('"', i + 1)
            if j == -1:
                out.append(sql[i:])
                break
            content = sql[i + 1 : j]
            preceded_by_dot = i > 0 and sql[i - 1] == "."
            tail = sql[j + 1 :]
            followed_by_dot = bool(re.match(r"\s*\.", tail))
            if preceded_by_dot or followed_by_dot:
                out.append(sql[i : j + 1])
            else:
                escaped = content.replace("'", "''")
                out.append("'" + escaped + "'")
            i = j + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


class SpiderDataset(BenchmarkDataset):
    name = "spider"

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def load_questions(self, db_id: str, limit: int | None) -> list[QuestionSpec]:
        dev_path = self.root / "dev.json"
        if not dev_path.exists():
            raise FileNotFoundError(f"Spider dev.json not found at {dev_path}")
        records = json.loads(dev_path.read_text(encoding="utf-8"))
        filtered = [q for q in records if q["db_id"] == db_id]
        if limit:
            filtered = filtered[:limit]
        return [
            QuestionSpec(
                db_id=q["db_id"],
                question_text=q["question"],
                gold_sql=q["query"],
                question_id=idx,
                raw=q,
            )
            for idx, q in enumerate(filtered)
        ]

    def make_client(self, db_id: str) -> PostgresClient:
        return PostgresClient(dbname=self.postgres_dbname(db_id))

    def schema_name(self, db_id: str) -> str:
        return "public"

    def postgres_dbname(self, db_id: str) -> str:
        return f"spider_{db_id}"

    def preprocess_gold_sql(self, sql: str) -> str:
        return _spider_preprocess_gold_sql(sql)


# ---------------------------------------------------------------------------
# BIRD
# ---------------------------------------------------------------------------


class BirdDataset(BenchmarkDataset):
    """BIRD MINIDEV adapter.

    Important quirk of the official PostgreSQL dump: all 11 BIRD databases'
    tables are loaded into a single ``public`` schema in the
    ``bird_minidev`` database (not separate schemas as one might expect).
    The dump has no ``CREATE SCHEMA`` or ``SET search_path`` statements;
    every table is created as ``public.<table>``. We therefore use
    ``schema_name = "public"`` for every db_id.

    To prevent the agent from accidentally querying tables that belong to a
    different BIRD DB, we restrict the schema markdown handed to the
    baseline (and the optional table_filter for agents) to only the
    ``table_names_original`` listed in ``dev_tables.json`` for the
    requested db_id.
    """

    name = "bird"

    def __init__(
        self,
        bird_root: Path,
        *,
        questions_filename: str = "MINIDEV/mini_dev_postgresql.json",
        tables_filename: str = "MINIDEV/dev_tables.json",
        dbname: str = "bird_minidev",
    ) -> None:
        self.bird_root = Path(bird_root)
        self.questions_path = self.bird_root / questions_filename
        self.tables_path = self.bird_root / tables_filename
        self.dbname = dbname
        self._tables_by_db: dict[str, list[str]] | None = None

    def _load_tables_index(self) -> dict[str, list[str]]:
        if self._tables_by_db is not None:
            return self._tables_by_db
        if not self.tables_path.exists():
            self._tables_by_db = {}
            return self._tables_by_db
        entries = json.loads(self.tables_path.read_text(encoding="utf-8"))
        self._tables_by_db = {
            entry["db_id"]: list(entry["table_names_original"])
            for entry in entries
        }
        return self._tables_by_db

    def tables_for_db(self, db_id: str) -> list[str]:
        """Return the canonical table names belonging to ``db_id``.

        Used by the runner to filter which tables are surfaced to the LLM
        for this question, so the agent doesn't see all 75 tables across
        every BIRD database at once.
        """
        return self._load_tables_index().get(db_id, [])

    def load_questions(self, db_id: str, limit: int | None) -> list[QuestionSpec]:
        if not self.questions_path.exists():
            raise FileNotFoundError(
                f"BIRD questions JSON not found at {self.questions_path}"
            )
        records = json.loads(self.questions_path.read_text(encoding="utf-8"))
        filtered = [q for q in records if q.get("db_id") == db_id]
        if limit:
            filtered = filtered[:limit]
        return [
            QuestionSpec(
                db_id=q["db_id"],
                question_text=q["question"],
                gold_sql=q["SQL"],
                question_id=q.get("question_id"),
                difficulty=q.get("difficulty"),
                evidence=q.get("evidence"),
                raw=q,
            )
            for q in filtered
        ]

    def make_client(self, db_id: str) -> PostgresClient:
        # All BIRD DBs share the same Postgres database and the same public
        # schema, so there is nothing per-db_id to set on the client.
        return PostgresClient(dbname=self.dbname)

    def schema_name(self, db_id: str) -> str:
        return "public"

    def postgres_dbname(self, db_id: str) -> str:
        return self.dbname

    def render_question(self, q: QuestionSpec) -> str:
        # BIRD's evidence is treated as additional grounding by the official
        # benchmark — agents that ignore it consistently underperform. Inject
        # it inline so the agent sees the same context as the leaderboard.
        if q.evidence:
            return f"{q.question_text}\n\nHint: {q.evidence}"
        return q.question_text

    def allowed_tables(self, db_id: str) -> list[str] | None:
        tables = self.tables_for_db(db_id)
        return tables if tables else None


# ---------------------------------------------------------------------------
# Resolver — shared by run.py and run_experiment.py
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResolvedDatasetTarget:
    """A concrete dataset + db_id slice ready to run."""

    dataset: BenchmarkDataset
    db_id: str
    limit: int | None

    @property
    def display_name(self) -> str:
        return f"{self.dataset.name}:{self.db_id}"


def build_dataset(spec: ExperimentDatasetSpec) -> BenchmarkDataset:
    kind = spec.kind.lower()
    if kind == "spider":
        return SpiderDataset(root=spec.spider_root)
    if kind == "bird":
        return BirdDataset(bird_root=spec.bird_root)
    raise ValueError(
        f"Unsupported dataset kind '{spec.kind}'. "
        "Add an adapter in scripts/benchmark/datasets.py"
    )


def resolve_dataset_targets(
    dataset_specs: list[ExperimentDatasetSpec],
) -> list[ResolvedDatasetTarget]:
    return [
        ResolvedDatasetTarget(
            dataset=build_dataset(spec),
            db_id=spec.db_id,
            limit=spec.limit,
        )
        for spec in dataset_specs
    ]


__all__ = [
    "BenchmarkDataset",
    "BirdDataset",
    "QuestionSpec",
    "ResolvedDatasetTarget",
    "SpiderDataset",
    "build_dataset",
    "resolve_dataset_targets",
]
