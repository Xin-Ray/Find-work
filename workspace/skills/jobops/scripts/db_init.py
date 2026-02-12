#!/usr/bin/env python3
"""Initialize the JobOps SQLite database from schema.sql."""

import os
import sqlite3
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(SCRIPT_DIR, "..", "db")
SCHEMA_PATH = os.path.join(DB_DIR, "schema.sql")
DB_PATH = os.path.join(DB_DIR, "jobops.sqlite")


def init_db(db_path: str = DB_PATH, schema_path: str = SCHEMA_PATH) -> None:
    """Create the database and apply the schema."""
    if not os.path.exists(schema_path):
        print(f"Error: Schema file not found at {schema_path}", file=sys.stderr)
        sys.exit(1)

    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    with open(schema_path, "r") as f:
        schema_sql = f.read()

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(schema_sql)
        conn.commit()
        print(f"Database initialized at: {db_path}")

        # Verify tables
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = [row[0] for row in cursor.fetchall()]
        print(f"Tables created: {', '.join(tables)}")

        # Verify views
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='view' ORDER BY name"
        )
        views = [row[0] for row in cursor.fetchall()]
        print(f"Views created: {', '.join(views)}")

    finally:
        conn.close()


if __name__ == "__main__":
    db = sys.argv[1] if len(sys.argv) > 1 else DB_PATH
    init_db(db_path=db)
