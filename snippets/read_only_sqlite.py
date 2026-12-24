"""Let an AI query your SQLite database without letting it change anything or run forever.

Run it:  python read_only_sqlite.py     (standard library only)
"""
import sqlite3
import time
from pathlib import Path

ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


def safe_query(path, sql, hidden=(), seconds=5, max_rows=200):
    """Run one SELECT. `hidden` holds private columns in lower case, such as "customers.email"."""
    def guard(action, table, column, *_):
        private = action == sqlite3.SQLITE_READ and f"{table}.{column}".lower() in hidden
        return sqlite3.SQLITE_OK if action in ALLOWED and not private else sqlite3.SQLITE_DENY

    db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)  # opened read-only
    try:
        db.set_authorizer(guard)  # SQLite asks this about everything the query touches
        stop = time.monotonic() + seconds
        db.set_progress_handler(lambda: time.monotonic() > stop, 10_000)
        return db.execute(sql).fetchmany(max_rows)
    finally:
        db.close()


if __name__ == "__main__":
    Path("demo.db").unlink(missing_ok=True)
    with sqlite3.connect("demo.db") as db:
        db.executescript("CREATE TABLE customers (name, email); INSERT INTO customers VALUES ('Ada', 'ada@example.com')")
    for sql in ("SELECT name FROM customers", "SELECT email FROM customers", "DROP TABLE customers"):
        try:
            print(sql, "->", safe_query("demo.db", sql, hidden={"customers.email"}))
        except sqlite3.Error as e:
            print(sql, "-> refused:", e)
