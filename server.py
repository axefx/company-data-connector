"""The MCP server. Claude starts this file and calls the tools below."""
import os
from datetime import date
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from database import HERE, Database, QueryRefused
from extra_tools import add_extra_tools
from shop_rules import GROUPS, IS_CANCELLED, IS_SALE

db = Database(log_path=os.environ.get("CONNECTOR_LOG", HERE / "logs" / "queries.jsonl"))
company = db.config["company"]

mcp = MCPServer(
    "company-data",
    instructions=(
        f"{company['about']} Read-only. Call describe_database before your first answer: it holds "
        "the company's own definitions of words like sales and order. If the data can't answer a "
        "question, say so instead of estimating."
    ),
)
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)

def ask(sql: str, params: tuple | dict = (), tool: str = "run_query", limit: int | None = None) -> dict[str, Any]:
    try:
        return db.query(sql, params, tool, limit)
    except QueryRefused as e:
        raise ToolError(str(e)) from None


@mcp.tool(annotations=READ_ONLY)
def describe_database() -> dict[str, Any]:
    """List the tables and columns, and the company's own definitions of sales, orders and
    cancellations. Call this first."""
    return {"about": company["about"], "tables": db.describe(), "rules": db.config["rules"]["notes"]}


@mcp.tool(annotations=READ_ONLY)
def sales_report(
    start: date | None = None,
    end: date | None = None,
    group_by: Literal["total", "month", "day", "weekday", "hour", "country", "customer", "product"] = "total",
    sort_by: Literal["group", "net_sales", "gross_sales", "cancelled", "orders", "units_sold"] = "group",
    limit: int = 50,
) -> dict[str, Any]:
    """Sales totals that already follow the company's rules, so prefer this to run_query for sales,
    orders, units and cancellations. Dates are inclusive; leave them out for all records.
    Weekday 0 is Sunday. Any sort_by other than "group" puts the largest first."""
    order = "1" if sort_by == "group" else f"{sort_by} DESC"
    name = ", MAX(CASE WHEN p.description IS NOT NULL THEN p.description END) AS name" if group_by == "product" else ""
    join = "LEFT JOIN products p ON p.stock_code = l.stock_code" if group_by == "product" else ""
    known = "AND i.customer_id IS NOT NULL" if group_by == "customer" else ""
    return ask(
        f"""
        SELECT {GROUPS[group_by]} AS "{group_by}"{name},
               ROUND(COALESCE(SUM(CASE WHEN {IS_SALE} THEN l.quantity * l.unit_price END), 0), 2) AS gross_sales,
               ROUND(COALESCE(SUM(CASE WHEN {IS_CANCELLED} THEN -l.quantity * l.unit_price END), 0), 2) AS cancelled,
               ROUND(COALESCE(SUM(CASE WHEN {IS_SALE} OR {IS_CANCELLED}
                                       THEN l.quantity * l.unit_price END), 0), 2) AS net_sales,
               COUNT(DISTINCT CASE WHEN {IS_SALE} THEN i.invoice_no END) AS orders,
               COALESCE(SUM(CASE WHEN {IS_SALE} THEN l.quantity END), 0) AS units_sold
        FROM invoice_lines l JOIN invoices i ON i.invoice_no = l.invoice_no {join}
        WHERE ({IS_SALE} OR {IS_CANCELLED}) {known}
          AND date(i.invoice_date) BETWEEN ? AND ?
        GROUP BY 1 ORDER BY {order}
        """,
        (str(start or "0001-01-01"), str(end or "9999-12-31")),
        "sales_report",
        limit,
    )


@mcp.tool(annotations=READ_ONLY)
def find_products(text: str, limit: int = 20) -> dict[str, Any]:
    """Find products by part of their name or by stock code."""
    return ask(
        """
        SELECT UPPER(stock_code) AS stock_code, MAX(description) AS name FROM products
        WHERE instr(UPPER(description), UPPER(?)) OR UPPER(stock_code) = UPPER(?)
        GROUP BY 1 ORDER BY 1
        """,
        (text, text),
        "find_products",
        limit,
    )


@mcp.tool(annotations=READ_ONLY)
def get_invoice(invoice_no: str) -> dict[str, Any]:
    """Everything on one invoice: date, customer, country and every line."""
    found = ask(
        "SELECT invoice_no, invoice_date, customer_id, country FROM invoices WHERE invoice_no = UPPER(?)",
        (invoice_no.strip(),),
        "get_invoice",
    )
    if not found["rows"]:
        raise ToolError(f"There is no invoice {invoice_no}.")
    lines = ask(
        "SELECT stock_code, description, quantity, unit_price, ROUND(quantity * unit_price, 2) AS value"
        " FROM invoice_lines WHERE invoice_no = UPPER(?) ORDER BY line_id",
        (invoice_no.strip(),),
        "get_invoice",
    )
    total = ask(
        "SELECT COUNT(*) AS line_count, ROUND(SUM(quantity * unit_price), 2) AS total_value"
        " FROM invoice_lines WHERE invoice_no = UPPER(?)",
        (invoice_no.strip(),),
        "get_invoice",
    )
    return {
        "invoice": dict(zip(found["columns"], found["rows"][0])),
        "totals": dict(zip(total["columns"], total["rows"][0])),
        "lines": lines,
    }


@mcp.tool(annotations=READ_ONLY)
def run_query(sql: str) -> dict[str, Any]:
    """Run one read-only SQLite SELECT, for questions the other tools can't answer. Follow the rules
    from describe_database. Long results are cut off, so total things up in the query."""
    return ask(sql)


# Version 1 has the five tools above. For the experiment, CONNECTOR_TOOLS adds more of them.
add_extra_tools(mcp, ask, int(os.environ.get("CONNECTOR_TOOLS", "5")) - 5)

if __name__ == "__main__":
    mcp.run()
