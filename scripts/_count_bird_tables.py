import json
from pathlib import Path

data = json.loads(Path("data/minidev/MINIDEV/dev_tables.json").read_text(encoding="utf-8"))
for entry in data:
    print(f"{entry['db_id']}: {len(entry['table_names_original'])} tables")
