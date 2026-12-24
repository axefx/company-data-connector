"""Check the 95 extra tools: each one works, and agrees with sales_report and the known answers."""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

ROOT = Path(__file__).parent.parent
ANSWERS = {q["id"]: q["answer"] for q in json.loads((ROOT / "questions.json").read_text())}
LARGEST_FIRST = ("country", "customer", "product")
EXAMPLE = {"customer_id": 17850, "stock_code": "85123a", "invoice_no": "536365", "country": "germany"}


def talk(how_many, calls=None):
    """Start the server with this many tools. Returns the tools and the result of each call."""
    async def go():
        server = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")],
                                       env={"CONNECTOR_TOOLS": str(how_many), "CONNECTOR_LOG": "/dev/null"})
        async with Client(server) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            todo = calls(tools) if calls else {}
            return tools, {k: await client.call_tool(name, args) for k, (name, args) in todo.items()}
    return asyncio.run(go())


@pytest.fixture(scope="module")
def everything():
    """Every extra tool called once, plus sales_report split every way."""
    def calls(tools):
        todo = {}
        for name, tool in tools.items():
            wanted = tool.input_schema["properties"]
            if name not in ("describe_database", "find_products", "get_invoice", "run_query", "sales_report"):
                args = {k: EXAMPLE[k] for k in tool.input_schema.get("required", [])}
                todo[name] = (name, args | ({"limit": 200} if "limit" in wanted else {}))
        for group in ("total", "month", "day", "weekday", "hour", "country", "customer", "product"):
            todo[group] = ("sales_report", {"group_by": group, "limit": 200})
            for m in ("net_sales", "gross_sales", "cancelled", "units_sold", "orders"):
                if group not in LARGEST_FIRST:
                    continue
                todo[f"{group}/{m}"] = ("sales_report", {"group_by": group, "sort_by": m, "limit": 200})
        return todo
    return talk(100, calls)


def rows(everything, name):
    result = everything[1][name]
    assert not result.is_error, result.content
    return result.structured_content["rows"]


def test_there_are_exactly_as_many_tools_as_asked_for():
    names = {n: set(talk(n)[0]) for n in (5, 25, 50, 100)}
    assert {n: len(v) for n, v in names.items()} == {5: 5, 25: 25, 50: 50, 100: 100}
    assert names[5] < names[25] < names[50] < names[100]


def test_every_extra_tool_returns_something(everything):
    tools = everything[0]
    assert all(t.annotations.read_only_hint and t.description for t in tools.values())
    empty = [n for n in tools if n in everything[1] and n != "sales_report" and not rows(everything, n)]
    assert empty == []


@pytest.mark.parametrize("tool, column, position", [
    ("net_sales", "net_sales", -3), ("gross_sales", "gross_sales", -5), ("cancelled_value", "cancelled", -4),
    ("order_count", "orders", -2), ("units_sold", "units_sold", -1),
])
def test_separate_tools_agree_with_sales_report(everything, tool, column, position):
    for group in ("total", "month", "day", "weekday", "hour", "country", "customer", "product"):
        name = f"get_{tool}_{'total' if group == 'total' else 'by_' + group}"
        mine = {r[0]: r[1] for r in rows(everything, name)}
        report = {r[0]: r[position] for r in rows(everything, f"{group}/{column}" if group in LARGEST_FIRST else group)}
        both = mine.keys() & report.keys()
        assert len(both) >= 0.9 * len(mine), name       # long lists are cut at 200, so ends can differ
        assert {k: mine[k] for k in both} == pytest.approx({k: report[k] for k in both}, abs=0.011), name
        if len(mine) < 200 and len(report) < 200:       # nothing was cut: whatever is missing must be zero
            assert all(report[k] == 0 for k in report.keys() - both) and mine.keys() <= report.keys(), name


def test_lookups_agree_with_the_known_answers(everything):
    def first(name):
        return rows(everything, name)[0]
    assert first("count_customers")[0] == ANSWERS["q01"]
    assert first("get_earliest_invoice")[1][:10] == ANSWERS["q02"]
    assert first("get_latest_invoice")[1][:10] == ANSWERS["q31"]
    assert first("get_invoice_total")[0] == ANSWERS["q04"]
    assert first("get_product")[1] == ANSWERS["q05"]
    assert first("count_products_on_invoice")[0] == ANSWERS["q06"]
    assert len(rows(everything, "list_countries")) == ANSWERS["q09"]
    assert first("list_largest_sales_lines")[3] == ANSWERS["q10"]
    assert first("count_units_written_off")[0] == ANSWERS["q33"]
    new = dict(rows(everything, "count_new_customers_by_month"))
    assert sum(new.values()) == ANSWERS["q36"]
    del new["2010-12"]
    assert max(new, key=new.get) == ANSWERS["q41"]
    billed = {r[0]: r[1] for r in rows(everything, "get_charges_by_type")}
    assert billed["POST"] + billed["DOT"] == pytest.approx(ANSWERS["q27"], abs=0.02)


def test_a_cut_off_list_says_so():
    _, results = talk(100, lambda _: {1: ("list_countries", {}), 2: ("get_net_sales_by_day", {"limit": 10}),
                                      3: ("sales_report", {"group_by": "day", "limit": 10})})
    assert [results[k].structured_content["truncated"] for k in (1, 2, 3)] == [False, True, True]
