"""Read-only access to the company database. Nothing here is specific to one company."""
import json
import sqlite3
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
ALLOWED_ACTIONS = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
}


class QueryRefused(Exception):
    """The query broke a rule. The message is safe to show to the AI."""


class Database:
    def __init__(self, config_path=HERE / "connector.toml", log_path=HERE / "logs" / "queries.jsonl"):
        self.config = tomllib.loads(Path(config_path).read_text())
        self.path = (Path(config_path).parent / self.config["database"]["path"]).resolve()
        self.max_rows = self.config["limits"]["max_rows"]
        self.timeout = self.config["limits"]["timeout_seconds"]
        self.hidden = {c.lower() for c in self.config["privacy"]["hidden_columns"]}
        self.log_path = Path(log_path)
        if not self.path.exists():
            raise SystemExit(f"No database at {self.path}. Run build_db.py first.")

    def _connect(self):
        db = sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True)  # the file is opened read-only
        db.row_factory = sqlite3.Row
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)  # stops queries that build huge values
        return db

    def _guard(self, action, arg1, arg2, _database, _source):
        """SQLite asks this before every step. Anything other than reading is refused."""
        if action not in ALLOWED_ACTIONS:
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_READ and f"{arg1}.{arg2}".lower() in self.hidden:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def query(self, sql, params=(), tool="run_query", limit=None):
        """Run one read-only query. Returns the column names, the rows and whether rows were cut off."""
        most = self.max_rows if limit is None else max(1, min(limit, self.max_rows))
        started = time.monotonic()
        db = self._connect()
        db.set_authorizer(self._guard)
        db.set_progress_handler(lambda: time.monotonic() - started > self.timeout, 10_000)
        error, rows, columns = None, [], []
        try:
            cursor = db.execute(sql, params)
            if cursor.description is None:
                raise QueryRefused("Only SELECT queries are allowed.")
            columns = [c[0] for c in cursor.description]
            rows = [list(r) for r in cursor.fetchmany(most + 1)]
        except QueryRefused as e:
            error = str(e)
        except (sqlite3.Error, sqlite3.Warning, OverflowError) as e:
            error = self._explain(str(e))
        finally:
            db.close()
        truncated = len(rows) > most
        rows = rows[:most]
        self._log(tool, sql, params, len(rows), started, error)
        if error:
            raise QueryRefused(error)
        return {"columns": columns, "rows": rows, "truncated": truncated}

    def _explain(self, message):
        if message == "interrupted":
            return f"The query took longer than {self.timeout} seconds and was stopped. Narrow it down."
        if message == "not authorized":
            return "Refused. This connection can only read data, with a single SELECT query."
        if "prohibited" in message:
            return f"Refused. That column is private: {message}."
        return f"The query failed: {message}."

    def _log(self, tool, sql, params, rows, started, error):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tool": tool,
            "sql": " ".join(sql.split()),
            "params": params if isinstance(params, dict) else list(params),
            "rows": rows,
            "ms": round((time.monotonic() - started) * 1000),
            "error": error,
        }
        with self.log_path.open("a") as f:
            f.write(json.dumps(entry) + "\n")

    def describe(self):
        """Tables, columns and row counts, without the private columns."""
        self._log("describe_database", "", (), 0, time.monotonic(), None)
        db = self._connect()
        try:
            tables = [
                r[0]
                for r in db.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
                    " AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            return [
                {
                    "table": t,
                    "rows": db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0],
                    "columns": [
                        f"{c['name']} {c['type']}"
                        for c in db.execute(f'PRAGMA table_info("{t}")')
                        if f"{t}.{c['name']}".lower() not in self.hidden
                    ],
                }
                for t in tables
            ]
        finally:
            db.close()
