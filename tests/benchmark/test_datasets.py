"""Tests for the dataset abstraction in ``scripts.benchmark.datasets``.

Each adapter (Spider, BIRD) normalizes its on-disk format into
:class:`QuestionSpec`. These tests use small in-memory JSON fixtures so they
run without Spider/BIRD data on disk.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.benchmark.datasets import (
    BirdDataset,
    SpiderDataset,
    _spider_preprocess_gold_sql,
    build_dataset,
    resolve_dataset_targets,
)
from scripts.benchmark.experiment_manifest import ExperimentDatasetSpec


class SpiderDatasetTests(unittest.TestCase):
    def _make_root(self, dev_records: list[dict]) -> Path:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "dev.json").write_text(json.dumps(dev_records), encoding="utf-8")
        return root

    def test_load_questions_filters_by_db_id(self) -> None:
        root = self._make_root(
            [
                {"db_id": "concert_singer", "question": "q1", "query": "SELECT 1"},
                {"db_id": "flight_2", "question": "q2", "query": "SELECT 2"},
                {"db_id": "concert_singer", "question": "q3", "query": "SELECT 3"},
            ]
        )
        ds = SpiderDataset(root=root)
        qs = ds.load_questions("concert_singer", limit=None)
        self.assertEqual(len(qs), 2)
        self.assertEqual(qs[0].question_text, "q1")
        self.assertEqual(qs[0].gold_sql, "SELECT 1")
        self.assertEqual(qs[1].question_text, "q3")

    def test_load_questions_respects_limit(self) -> None:
        root = self._make_root(
            [
                {"db_id": "x", "question": f"q{i}", "query": "SELECT 1"}
                for i in range(5)
            ]
        )
        ds = SpiderDataset(root=root)
        qs = ds.load_questions("x", limit=2)
        self.assertEqual(len(qs), 2)

    def test_postgres_dbname_uses_spider_prefix(self) -> None:
        ds = SpiderDataset(root=Path("data/spider"))
        self.assertEqual(ds.postgres_dbname("concert_singer"), "spider_concert_singer")

    def test_schema_name_is_public(self) -> None:
        ds = SpiderDataset(root=Path("data/spider"))
        self.assertEqual(ds.schema_name("any"), "public")

    def test_render_question_is_question_only(self) -> None:
        root = self._make_root(
            [{"db_id": "x", "question": "what?", "query": "SELECT 1"}]
        )
        ds = SpiderDataset(root=root)
        q = ds.load_questions("x", limit=None)[0]
        self.assertEqual(ds.render_question(q), "what?")

    def test_preprocess_gold_sql_rewrites_sqlite_quotes(self) -> None:
        ds = SpiderDataset(root=Path("data/spider"))
        out = ds.preprocess_gold_sql('SELECT * FROM t WHERE c = "x"')
        self.assertIn("'x'", out)
        self.assertNotIn('"x"', out)


class BirdDatasetTests(unittest.TestCase):
    def _make_root(self, records: list[dict]) -> Path:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        minidev = root / "MINIDEV"
        minidev.mkdir()
        (minidev / "mini_dev_postgresql.json").write_text(
            json.dumps(records), encoding="utf-8"
        )
        return root

    def test_load_questions_normalizes_bird_fields(self) -> None:
        root = self._make_root(
            [
                {
                    "question_id": 42,
                    "db_id": "formula_1",
                    "question": "How many drivers?",
                    "evidence": "drivers refers to drivers table",
                    "SQL": "SELECT COUNT(*) FROM drivers",
                    "difficulty": "simple",
                }
            ]
        )
        ds = BirdDataset(bird_root=root)
        qs = ds.load_questions("formula_1", limit=None)
        self.assertEqual(len(qs), 1)
        q = qs[0]
        self.assertEqual(q.question_id, 42)
        self.assertEqual(q.question_text, "How many drivers?")
        self.assertEqual(q.gold_sql, "SELECT COUNT(*) FROM drivers")
        self.assertEqual(q.difficulty, "simple")
        self.assertEqual(q.evidence, "drivers refers to drivers table")

    def test_render_question_includes_evidence_as_hint(self) -> None:
        root = self._make_root(
            [
                {
                    "question_id": 1,
                    "db_id": "x",
                    "question": "Q?",
                    "evidence": "E.",
                    "SQL": "SELECT 1",
                    "difficulty": "simple",
                }
            ]
        )
        ds = BirdDataset(bird_root=root)
        q = ds.load_questions("x", limit=None)[0]
        rendered = ds.render_question(q)
        self.assertIn("Q?", rendered)
        self.assertIn("Hint: E.", rendered)

    def test_render_question_omits_hint_when_no_evidence(self) -> None:
        root = self._make_root(
            [
                {
                    "question_id": 1,
                    "db_id": "x",
                    "question": "Q?",
                    "evidence": "",
                    "SQL": "SELECT 1",
                    "difficulty": "simple",
                }
            ]
        )
        ds = BirdDataset(bird_root=root)
        q = ds.load_questions("x", limit=None)[0]
        self.assertEqual(ds.render_question(q), "Q?")

    def test_postgres_dbname_is_bird_minidev(self) -> None:
        ds = BirdDataset(bird_root=Path("data/minidev"))
        self.assertEqual(ds.postgres_dbname("formula_1"), "bird_minidev")

    def test_schema_name_is_public(self) -> None:
        # The official BIRD MINIDEV PostgreSQL dump puts every BIRD DB into
        # the public schema of bird_minidev, so per-db_id schemas don't exist.
        ds = BirdDataset(bird_root=Path("data/minidev"))
        self.assertEqual(ds.schema_name("formula_1"), "public")

    def test_tables_for_db_returns_table_names(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        minidev = root / "MINIDEV"
        minidev.mkdir()
        (minidev / "mini_dev_postgresql.json").write_text("[]", encoding="utf-8")
        (minidev / "dev_tables.json").write_text(
            json.dumps(
                [
                    {
                        "db_id": "formula_1",
                        "table_names_original": ["drivers", "races", "results"],
                    },
                    {
                        "db_id": "financial",
                        "table_names_original": ["account", "client", "loan"],
                    },
                ]
            ),
            encoding="utf-8",
        )
        ds = BirdDataset(bird_root=root)
        self.assertEqual(ds.tables_for_db("formula_1"), ["drivers", "races", "results"])
        self.assertEqual(ds.tables_for_db("financial"), ["account", "client", "loan"])
        self.assertEqual(ds.tables_for_db("unknown"), [])

    def test_tables_for_db_returns_empty_when_no_tables_file(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "MINIDEV").mkdir()
        (root / "MINIDEV" / "mini_dev_postgresql.json").write_text("[]", encoding="utf-8")
        ds = BirdDataset(bird_root=root)
        self.assertEqual(ds.tables_for_db("anything"), [])

    def test_preprocess_gold_sql_is_identity(self) -> None:
        ds = BirdDataset(bird_root=Path("data/minidev"))
        sql = "SELECT * FROM drivers WHERE forename = 'Lewis'"
        # BIRD gold SQL is already PostgreSQL-flavored, no preprocessing.
        self.assertEqual(ds.preprocess_gold_sql(sql), sql)


class BuildDatasetTests(unittest.TestCase):
    def test_build_dataset_spider(self) -> None:
        spec = ExperimentDatasetSpec(kind="spider", db_id="x")
        ds = build_dataset(spec)
        self.assertIsInstance(ds, SpiderDataset)

    def test_build_dataset_bird(self) -> None:
        spec = ExperimentDatasetSpec(kind="bird", db_id="x")
        ds = build_dataset(spec)
        self.assertIsInstance(ds, BirdDataset)

    def test_build_dataset_unknown_raises(self) -> None:
        spec = ExperimentDatasetSpec(kind="mysql_xyz", db_id="x")
        with self.assertRaises(ValueError):
            build_dataset(spec)

    def test_resolve_dataset_targets_returns_resolved(self) -> None:
        specs = [
            ExperimentDatasetSpec(kind="spider", db_id="concert_singer", limit=5),
            ExperimentDatasetSpec(kind="bird", db_id="formula_1", limit=10),
        ]
        targets = resolve_dataset_targets(specs)
        self.assertEqual(len(targets), 2)
        self.assertEqual(targets[0].display_name, "spider:concert_singer")
        self.assertEqual(targets[1].display_name, "bird:formula_1")


class SpiderPreprocessExportTests(unittest.TestCase):
    """Smoke test that ``_spider_preprocess_gold_sql`` is exported and matches
    behavior of the runner's backward-compat alias."""

    def test_basic_rewrite(self) -> None:
        out = _spider_preprocess_gold_sql('SELECT * FROM t WHERE c = "x"')
        self.assertIn("'x'", out)


if __name__ == "__main__":
    unittest.main()
