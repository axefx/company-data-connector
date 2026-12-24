# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==2.4.0"]
# ///
"""One MCP tool with a group_by argument, in place of sales_by_month, sales_by_country and so on.

Run it:  uv run one_flexible_tool.py     (Claude reads one description instead of one per grouping)
"""
import asyncio
from collections import Counter
from typing import Literal

from mcp import Client
from mcp.server import MCPServer

SALES = [("2026-10", "UK", 120), ("2026-10", "France", 80), ("2026-11", "UK", 200)]
mcp = MCPServer("shop")


@mcp.tool()
def sales_report(group_by: Literal["month", "country"], country: str | None = None) -> dict[str, int]:
    """Total sales in pounds, grouped by month or country. Give a country to count only that one."""
    totals = Counter()
    for month, place, pounds in SALES:
        if country in (None, place):
            totals[month if group_by == "month" else place] += pounds
    return dict(totals)


async def demo():
    async with Client(mcp) as client:
        for arguments in ({"group_by": "month"}, {"group_by": "country"}, {"group_by": "month", "country": "UK"}):
            reply = await client.call_tool("sales_report", arguments)
            print(arguments, "->", reply.structured_content)


if __name__ == "__main__":
    asyncio.run(demo())  # to serve it to Claude instead, call mcp.run()
