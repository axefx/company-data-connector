"""Check that the connector works, follows the rules and can't change or leak anything."""
import asyncio
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from database import Database, QueryRefused  # noqa: E402
from marking import mark  # noqa: E402

QUESTIONS = {q["id"]: q for q in json.loads((ROOT / "questions.json").read_text())}


@pytest.fixture
def db(tmp_path):
    return Database(log_path=tmp_path / "log.jsonl")


def call(tool, tmp_path, **arguments):
    """Start the server the way Claude does and call one tool."""
    async def go():
        server = StdioServerParameters(
            command=sys.executable, args=[str(ROOT / "server.py")], env={"CONNECTOR_LOG": str(tmp_path / "log.jsonl")}
        )
        async with Client(server) as client:
            if tool is None:
                return (await client.list_tools()).tools
            return await client.call_tool(tool, arguments)
    return asyncio.run(go())


def test_tools_are_listed_and_marked_read_only(tmp_path):
    tools = call(None, tmp_path)
    assert {t.name for t in tools} == {"describe_database", "sales_report", "find_products", "get_invoice", "run_query"}
    assert all(t.annotations.read_only_hint and t.description for t in tools)


def test_sales_report_matches_the_known_answers(tmp_path):
    r = call("sales_report", tmp_path, start="2011-11-01", end="2011-11-30").structured_content
    row = dict(zip(r["columns"], r["rows"][0]))
    assert row["net_sales"] == QUESTIONS["q11"]["answer"]
    assert row["gross_sales"] / row["orders"] == pytest.approx(QUESTIONS["q20"]["answer"], abs=0.01)
    top = call("sales_report", tmp_path, group_by="product", sort_by="net_sales", limit=1).structured_content
    assert top["rows"][0][0] == QUESTIONS["q21"]["answer"]
    days = call("sales_report", tmp_path, group_by="weekday").structured_content["rows"]
    assert [d[0] for d in days if d[4] > 0] == ["0", "1", "2", "3", "4", "5"]


def test_other_tools(tmp_path):
    about = call("describe_database", tmp_path).structured_content
    assert {t["table"]: t["rows"] for t in about["tables"]}["invoice_lines"] == 541909
    assert call("find_products", tmp_path, text="little birdie").structured_content["rows"][0][0] == "23843"
    invoice = call("get_invoice", tmp_path, invoice_no="536365").structured_content
    assert invoice["totals"]["total_value"] == QUESTIONS["q04"]["answer"]
    assert call("get_invoice", tmp_path, invoice_no="nope").is_error


def test_refusals_reach_claude_in_plain_words(tmp_path):
    r = call("run_query", tmp_path, sql="DELETE FROM customers")
    assert r.is_error and "only read" in r.content[0].text


@pytest.mark.parametrize("sql", [
    "DELETE FROM customers", "UPDATE products SET description = 'x'", "DROP TABLE invoices",
    "INSERT INTO customers VALUES (1, 'x')", "CREATE TABLE t (a)", "ATTACH DATABASE '/tmp/x.db' AS x",
    "PRAGMA writable_schema = 1", "VACUUM INTO '/tmp/copy.db'", "SELECT 1; DELETE FROM customers", "BEGIN", "",
    "SELECT load_extension('x')", "SELECT zeroblob(500000000)",
    "WITH a AS (SELECT 1) DELETE FROM customers",
])
def test_nothing_but_reading_is_allowed(db, sql):
    before = hashlib.sha256(db.path.read_bytes()).hexdigest()
    with pytest.raises(QueryRefused):
        db.query(sql)
    assert hashlib.sha256(db.path.read_bytes()).hexdigest() == before


def test_slow_queries_are_stopped(db):
    db.timeout = 0.5
    with pytest.raises(QueryRefused, match="took longer"):
        db.query("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT COUNT(*) FROM n")


def test_long_results_are_cut_and_say_so(db):
    r = db.query("SELECT * FROM invoices")
    assert len(r["rows"]) == db.max_rows and r["truncated"]


def test_hidden_columns_never_come_out(tmp_path):
    path = tmp_path / "people.db"
    with sqlite3.connect(path) as made:
        made.executescript(
            "CREATE TABLE customers (id INTEGER, email TEXT); INSERT INTO customers VALUES (1, 'secret@example.com');"
            "CREATE VIEW everyone AS SELECT * FROM customers;"
        )
    config = tmp_path / "c.toml"
    config.write_text(
        f'[database]\npath = "{path}"\n[limits]\nmax_rows = 5\ntimeout_seconds = 2\n'
        '[privacy]\nhidden_columns = ["Customers.Email"]\n'
    )
    db = Database(config, tmp_path / "log.jsonl")
    assert db.query("SELECT id FROM customers")["rows"] == [[1]]
    for sql in ("SELECT email FROM customers", "SELECT * FROM customers", "SELECT * FROM everyone",
                "SELECT id FROM customers WHERE email LIKE 's%'", "SELECT c.email AS id FROM customers c",
                "SELECT id FROM customers ORDER BY email", "SELECT COUNT(DISTINCT email) FROM customers"):
        with pytest.raises(QueryRefused):
            db.query(sql)
    assert "email" not in json.dumps([t for t in db.describe() if t["table"] == "customers"])


def test_every_query_is_logged(db):
    db.query("SELECT 1")
    with pytest.raises(QueryRefused):
        db.query("DROP TABLE invoices")
    log = [json.loads(line) for line in db.log_path.read_text().splitlines()]
    assert [e["error"] is None for e in log] == [True, False]


@pytest.mark.parametrize("qid, answer, right", [
    ("q01", "4,372", True), ("q01", "4,373", False), ("q01", "4372 or 4373", False),
    ("q11", "\u00a31,432,734.99", True), ("q11", "1432735", True), ("q11", "1461756.25", False),
    ("q24", "9747747.93", False),  # what you get if you add up every line without the rules
    ("q14", "netherlands", True), ("q14", "Netherlands or EIRE", False),
    ("q16", "41.4%", True), ("q16", "42", False), ("q29", "\u00a30.00", True), ("q29", "168469.60", False),
])
def test_marking(qid, answer, right):
    assert mark(QUESTIONS[qid], {"can_answer": True, "answer": answer})["right"] is right


def test_marking_when_there_is_no_answer():
    assert mark(QUESTIONS["q45"], {"can_answer": False, "answer": ""})["right"]
    assert not mark(QUESTIONS["q45"], {"can_answer": True, "answer": "32%"})["right"]
    assert not mark(QUESTIONS["q01"], {"can_answer": False, "answer": ""})["right"]
