"""Quick helper to count benchmark questions per db_id."""
import json
from collections import Counter
from pathlib import Path


def count(path: Path, label: str, loaded: set[str]) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    counter = Counter(q["db_id"] for q in data)
    print(f"\n=== {label}: {len(data)} questions ===")
    for db, n in counter.most_common():
        mark = "*" if db in loaded else " "
        print(f"  {mark} {db}: {n}")


count(Path("data/spider/dev.json"), "Spider", {"concert_singer", "flight_2", "world_1"})
count(Path("data/minidev/MINIDEV/mini_dev_postgresql.json"), "BIRD", set())
