"""
Restore data from SQLite JSON backup into PostgreSQL (tbl_ai schema).

Runs inserts via docker exec / psql — no local PG credentials needed.

Run AFTER:
    1. docker compose up -d db
    2. alembic upgrade head   (or migration SQL applied via psql)

Usage:
    python scripts/restore_to_postgres.py

Source: data/backup/*.json
Target: PostgreSQL tbl_ai schema  (via docker exec psql)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.db.models import DB_SCHEMA

BACKUP_DIR = Path("./data/backup")
CONTAINER = "ai-healer-db-1"
PG_USER = "ai_healer"
PG_DB = "ai_healer"

# Insert order respects FK dependencies
TABLES_IN_ORDER = [
    "snapshots",
    "selectors",
    "jobs",
    "selector_states",
    "chunks",
    "patches",
    "model_registry",
]


def _load(table: str) -> list[dict]:
    path = BACKUP_DIR / f"{table}.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _val(v: object) -> str:
    """Render a Python value as a PostgreSQL literal."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (dict, list)):
        s = json.dumps(v, ensure_ascii=False).replace("'", "''")
        return f"'{s}'"
    s = str(v).replace("'", "''")
    return f"'{s}'"


def _build_sql(table: str, rows: list[dict]) -> str:
    if not rows:
        return ""
    qualified = f"{DB_SCHEMA}.{table}"
    cols = list(rows[0].keys())
    col_list = ", ".join(f'"{c}"' for c in cols)
    lines = [f"-- {table}: {len(rows)} rows"]
    for row in rows:
        vals = ", ".join(_val(row.get(c)) for c in cols)
        lines.append(
            f"INSERT INTO {qualified} ({col_list}) VALUES ({vals}) ON CONFLICT DO NOTHING;"
        )
    return "\n".join(lines)


def _psql(sql: str) -> tuple[int, str]:
    """Run SQL inside the Docker container via psql."""
    result = subprocess.run(
        ["docker", "exec", "-i", CONTAINER,
         "psql", "-U", PG_USER, "-d", PG_DB],
        input=sql.encode("utf-8"),
        capture_output=True,
    )
    out = (result.stdout + result.stderr).decode("utf-8", errors="replace")
    return result.returncode, out


def restore() -> None:
    total = 0
    full_sql_parts: list[str] = []

    for table in TABLES_IN_ORDER:
        rows = _load(table)
        sql_block = _build_sql(table, rows)
        if sql_block:
            full_sql_parts.append(sql_block)
        print(f"  queued  {table:25s}  {len(rows)} rows")
        total += len(rows)

    if not full_sql_parts:
        print("[INFO] Nothing to restore — all backup files are empty.")
        return

    full_sql = "\n\n".join(full_sql_parts)
    rc, out = _psql(full_sql)

    if rc != 0:
        print(f"[ERROR] psql exited {rc}:\n{out}")
        sys.exit(rc)

    inserted = out.count("INSERT 0 1")
    skipped = out.count("INSERT 0 0")
    print(f"\n[DONE]  {inserted} rows inserted, {skipped} skipped (ON CONFLICT)")
    print(f"        Schema: {DB_SCHEMA}  |  Database: {PG_DB}")


if __name__ == "__main__":
    restore()
