"""95 more tools over the same records, for the 100-tool test.

They copy what happens when every endpoint of a company's software becomes its own tool. To keep
the test fair, each one works, says exactly what it returns, and follows the shop's rules whenever
it mentions sales, orders or units sold. None is a decoy.
"""
import inspect
import random
from datetime import date
from typing import Any, NamedTuple

from mcp.types import ToolAnnotations

from shop_rules import CHARGE_CODES, GROUPS, IS_CANCELLED, IS_PRODUCT, IS_SALE

JOINED = "invoice_lines l JOIN invoices i ON i.invoice_no = l.invoice_no"
DATES = "date(i.invoice_date) BETWEEN :start AND :end"
VALUE = "ROUND(SUM(l.quantity * l.unit_price), 2)"
CODE = "UPPER(l.stock_code) = UPPER(:stock_code)"
NAME = "(SELECT MAX(p.description) FROM products p WHERE UPPER(p.stock_code) = UPPER(l.stock_code))"

# Every argument an extra tool can take, with its type and default.
REQUIRED = inspect.Parameter.empty
ARGUMENTS = {
    "customer_id": (int, REQUIRED),
    "stock_code": (str, REQUIRED),
    "invoice_no": (str, REQUIRED),
    "country": (str, REQUIRED),
    "start": (date | None, None),
    "end": (date | None, None),
    "limit": (int, 50),
}
BLANK_DATES = {"start": "0001-01-01", "end": "9999-12-31"}


class Extra(NamedTuple):
    name: str
    description: str
    sql: str
    arguments: tuple = ()


def one_per_grouping():
    """55 tools: a separate one for each measure and each way of splitting it."""
    measures = [
        ("net_sales", "Net sales in pounds (gross sales minus cancellations)", VALUE, f"({IS_SALE} OR {IS_CANCELLED})"),
        ("gross_sales", "Gross sales in pounds, before cancellations", VALUE, IS_SALE),
        ("cancelled_value", "Value of cancelled products in pounds, as a positive number", f"-{VALUE}", IS_CANCELLED),
        ("order_count", "Number of orders", "COUNT(DISTINCT i.invoice_no)", IS_SALE),
        ("units_sold", "Units sold, before cancellations", "SUM(l.quantity)", IS_SALE),
        ("billed_value", "Total of every invoice line in pounds, including postage, fees, cancellations and "
                         "adjustments. This is not the same as sales", VALUE, "1"),
        ("invoice_count", "Number of invoices of every kind, including cancellations and adjustments",
         "COUNT(DISTINCT i.invoice_no)", "1"),
    ]
    for measure, meaning, formula, which in measures:
        for group, key in GROUPS.items():
            if (measure, group) == ("invoice_count", "product"):
                continue
            by_size = group in ("country", "customer", "product")
            known = "AND i.customer_id IS NOT NULL" if group == "customer" else ""
            note = " Weekday 0 is Sunday." if group == "weekday" else ""
            split = "for the whole period" if group == "total" else f"by {group}"
            order = f", {'largest first' if by_size else 'in order'}" if group != "total" else ""
            yield Extra(
                f"get_{measure}_{'total' if group == 'total' else 'by_' + group}",
                f"{meaning}, {split}{order}.{note} Dates are inclusive and optional.",
                f'SELECT {key} AS "{group}", {formula} AS {measure} FROM {JOINED}'
                f" WHERE {which} AND {DATES} {known} GROUP BY 1 ORDER BY {'2 DESC' if by_size else '1'}",
                ("start", "end") if group == "total" else ("start", "end", "limit"),
            )


FIRST_ORDERS = f"""SELECT i.customer_id, MIN(i.invoice_date) AS first_order FROM {JOINED}
                   WHERE {IS_SALE} AND i.customer_id IS NOT NULL GROUP BY 1"""

# 40 tools for looking up customers, products and invoices.
LOOKUPS = [
    # Customers
    Extra("list_customers", "Customer numbers with their country.",
          "SELECT customer_id, country FROM customers ORDER BY 1", ("limit",)),
    Extra("get_customer", "One customer's number and country.",
          "SELECT customer_id, country FROM customers WHERE customer_id = :customer_id", ("customer_id",)),
    Extra("count_customers", "Number of customers on file, whether or not they have an order.",
          "SELECT COUNT(*) AS customers FROM customers"),
    Extra("list_customers_in_country", "Customer numbers in one country.",
          "SELECT customer_id FROM customers WHERE country = :country COLLATE NOCASE ORDER BY 1", ("country", "limit")),
    Extra("count_customers_by_country", "Number of customers on file in each country, largest first.",
          "SELECT country, COUNT(*) AS customers FROM customers GROUP BY 1 ORDER BY 2 DESC", ("limit",)),
    Extra("list_customer_invoices", "Every invoice for one customer, including cancellations, with its total value.",
          f"SELECT i.invoice_no, i.invoice_date, {VALUE} AS value FROM {JOINED} WHERE i.customer_id = :customer_id"
          " GROUP BY 1 ORDER BY 2", ("customer_id", "limit")),
    Extra("list_customer_products", "Products one customer has ordered, with units before cancellations.",
          f"SELECT UPPER(l.stock_code) AS stock_code, {NAME} AS name, SUM(l.quantity) AS units FROM {JOINED}"
          f" WHERE {IS_SALE} AND i.customer_id = :customer_id GROUP BY 1 ORDER BY 3 DESC", ("customer_id", "limit")),
    Extra("get_customer_first_order", "Date of one customer's first order.",
          f"SELECT MIN(i.invoice_date) AS first_order FROM {JOINED} WHERE {IS_SALE} AND i.customer_id = :customer_id", ("customer_id",)),
    Extra("get_customer_last_order", "Date of one customer's most recent order.",
          f"SELECT MAX(i.invoice_date) AS last_order FROM {JOINED} WHERE {IS_SALE} AND i.customer_id = :customer_id", ("customer_id",)),
    Extra("list_new_customers", "Customers whose first order falls between two dates.",
          f"SELECT * FROM ({FIRST_ORDERS}) WHERE date(first_order) BETWEEN :start AND :end ORDER BY 2",
          ("start", "end", "limit")),
    Extra("count_new_customers_by_month", "Number of customers placing their first order in each month.",
          f"SELECT strftime('%Y-%m', first_order) AS month, COUNT(*) AS new_customers FROM ({FIRST_ORDERS}) GROUP BY 1 ORDER BY 1"),
    Extra("list_customers_in_several_countries", "Customers whose invoices show more than one country.",
          "SELECT customer_id, GROUP_CONCAT(DISTINCT country) AS countries FROM invoices WHERE customer_id IS NOT NULL"
          " GROUP BY 1 HAVING COUNT(DISTINCT country) > 1 ORDER BY 1"),
    # Products
    Extra("list_products", "Stock codes and names, including codes used for charges.",
          "SELECT stock_code, description AS name FROM products ORDER BY 1", ("limit",)),
    Extra("get_product", "The name of one product.",
          "SELECT UPPER(stock_code) AS stock_code, MAX(description) AS name FROM products"
          " WHERE UPPER(stock_code) = UPPER(:stock_code) GROUP BY 1", ("stock_code",)),
    Extra("count_stock_codes", "Number of stock codes on file. Counts charges, unsold products, and upper and lower case separately.",
          "SELECT COUNT(*) AS stock_codes FROM products"),
    Extra("get_product_price_range", "Lowest, average and highest price charged for one product.",
          f"SELECT MIN(l.unit_price) AS lowest, ROUND(AVG(l.unit_price), 2) AS average, MAX(l.unit_price) AS highest"
          f" FROM {JOINED} WHERE {IS_SALE} AND {CODE}", ("stock_code",)),
    Extra("get_product_price_by_month", "Average price charged for one product in each month.",
          f"SELECT {GROUPS['month']} AS month, ROUND(AVG(l.unit_price), 2) AS average_price FROM {JOINED}"
          f" WHERE {IS_SALE} AND {CODE} GROUP BY 1 ORDER BY 1", ("stock_code",)),
    Extra("list_product_orders", "Orders that included one product, newest first.",
          f"SELECT i.invoice_no, i.invoice_date, i.customer_id, l.quantity, l.unit_price FROM {JOINED}"
          f" WHERE {IS_SALE} AND {CODE} ORDER BY 2 DESC", ("stock_code", "limit")),
    Extra("list_product_customers", "Customers who ordered one product, with units before cancellations.",
          f"SELECT i.customer_id, SUM(l.quantity) AS units FROM {JOINED} WHERE {IS_SALE} AND {CODE}"
          " AND i.customer_id IS NOT NULL GROUP BY 1 ORDER BY 2 DESC", ("stock_code", "limit")),
    Extra("list_names_used_for_product", "Every description typed for one stock code, with how often.",
          f"SELECT l.description, COUNT(*) AS times FROM invoice_lines l WHERE {CODE} GROUP BY 1 ORDER BY 2 DESC",
          ("stock_code", "limit")),
    Extra("list_products_never_sold", "Products on file that have never been on an order.",
          "SELECT DISTINCT UPPER(stock_code) AS stock_code FROM products l"
          f" WHERE {IS_PRODUCT} AND UPPER(stock_code) NOT IN (SELECT UPPER(l.stock_code) FROM {JOINED} WHERE {IS_SALE})"
          " ORDER BY 1", ("limit",)),
    Extra("list_new_products", "Products first ordered between two dates.",
          f"SELECT * FROM (SELECT UPPER(l.stock_code) AS stock_code, MIN(date(i.invoice_date)) AS first_sold FROM {JOINED}"
          f" WHERE {IS_SALE} GROUP BY 1) WHERE first_sold BETWEEN :start AND :end ORDER BY 2", ("start", "end", "limit")),
    # Invoices
    Extra("list_invoices", "Invoices between two dates, including cancellations and adjustments.",
          f"SELECT invoice_no, invoice_date, customer_id, country FROM invoices i WHERE {DATES} ORDER BY 2",
          ("start", "end", "limit")),
    Extra("get_earliest_invoice", "The first invoice on record.",
          "SELECT invoice_no, invoice_date, customer_id, country FROM invoices ORDER BY invoice_date, invoice_no LIMIT 1"),
    Extra("get_latest_invoice", "The last invoice on record.",
          "SELECT invoice_no, invoice_date, customer_id, country FROM invoices ORDER BY invoice_date DESC, invoice_no DESC LIMIT 1"),
    Extra("count_products_on_invoice", "Number of different stock codes on one invoice.",
          "SELECT COUNT(DISTINCT stock_code) AS stock_codes FROM invoice_lines WHERE invoice_no = UPPER(:invoice_no)", ("invoice_no",)),
    Extra("get_invoice_total", "Total value of one invoice in pounds.",
          "SELECT ROUND(SUM(quantity * unit_price), 2) AS total FROM invoice_lines WHERE invoice_no = UPPER(:invoice_no)", ("invoice_no",)),
    Extra("list_largest_orders", "Orders with the highest gross value between two dates, before cancellations.",
          f"SELECT i.invoice_no, i.invoice_date, i.customer_id, {VALUE} AS gross_value FROM {JOINED}"
          f" WHERE {IS_SALE} AND {DATES} GROUP BY 1 ORDER BY 4 DESC", ("start", "end", "limit")),
    Extra("list_invoices_without_customer", "Invoices of any kind with no customer number, between two dates.",
          f"SELECT invoice_no, invoice_date, country FROM invoices i WHERE customer_id IS NULL AND {DATES} ORDER BY 2",
          ("start", "end", "limit")),
    Extra("list_invoices_in_country", "Invoices of any kind for one country, newest first.",
          "SELECT invoice_no, invoice_date, customer_id FROM invoices WHERE country = :country COLLATE NOCASE"
          " ORDER BY 2 DESC", ("country", "limit")),
    # Cancellations, charges and stock
    Extra("list_cancellations", "Cancellation invoices between two dates, with their value.",
          f"SELECT i.invoice_no, i.invoice_date, i.customer_id, {VALUE} AS value FROM {JOINED}"
          f" WHERE i.invoice_no LIKE 'C%' AND {DATES} GROUP BY 1 ORDER BY 2", ("start", "end", "limit")),
    Extra("list_customer_cancellations", "Cancellation invoices for one customer, with their value.",
          f"SELECT i.invoice_no, i.invoice_date, {VALUE} AS value FROM {JOINED}"
          " WHERE i.invoice_no LIKE 'C%' AND i.customer_id = :customer_id GROUP BY 1 ORDER BY 2", ("customer_id", "limit")),
    Extra("list_product_cancellations", "Cancelled lines for one product.",
          f"SELECT i.invoice_no, i.invoice_date, i.customer_id, l.quantity, l.unit_price FROM {JOINED}"
          f" WHERE i.invoice_no LIKE 'C%' AND {CODE} ORDER BY 2", ("stock_code", "limit")),
    Extra("list_adjustments", "Accounting adjustments, such as bad debt.",
          f"SELECT i.invoice_no, i.invoice_date, l.description, l.quantity * l.unit_price AS value FROM {JOINED}"
          " WHERE i.invoice_no LIKE 'A%' ORDER BY 2"),
    Extra("get_charges_by_type", "Postage, fees, discounts and other charges that aren't products: billed, credited back and net, in pounds.",
          "SELECT UPPER(l.stock_code) AS charge,"
          " ROUND(COALESCE(SUM(CASE WHEN i.invoice_no NOT LIKE 'C%' THEN l.quantity * l.unit_price END), 0), 2) AS billed,"
          " ROUND(COALESCE(SUM(CASE WHEN i.invoice_no LIKE 'C%' THEN l.quantity * l.unit_price END), 0), 2) AS credited,"
          f" {VALUE} AS net FROM {JOINED} WHERE UPPER(l.stock_code) IN {CHARGE_CODES} AND {DATES} GROUP BY 1 ORDER BY 1", ("start", "end")),
    Extra("get_net_postage", "Postage billed under both postage codes, minus postage credited back on cancellations.",
          f"SELECT {VALUE} AS net_postage FROM {JOINED} WHERE UPPER(l.stock_code) IN ('POST', 'DOT') AND {DATES}", ("start", "end")),
    Extra("list_stock_write_offs", "Stock written off as damaged, lost or miscounted between two dates.",
          f"SELECT i.invoice_date, UPPER(l.stock_code) AS stock_code, l.description AS note, -l.quantity AS units FROM {JOINED}"
          f" WHERE l.quantity < 0 AND i.invoice_no NOT LIKE 'C%' AND {DATES} ORDER BY 1", ("start", "end", "limit")),
    Extra("count_units_written_off", "Units of stock written off as damaged, lost or miscounted between two dates.",
          f"SELECT -SUM(l.quantity) AS units FROM {JOINED} WHERE l.quantity < 0 AND i.invoice_no NOT LIKE 'C%' AND {DATES}",
          ("start", "end")),
    Extra("list_countries", "Every country name used on invoices.", "SELECT DISTINCT country FROM invoices ORDER BY 1"),
    Extra("list_largest_sales_lines", "Single sales lines with the most units between two dates, before cancellations.",
          f"SELECT i.invoice_no, i.invoice_date, UPPER(l.stock_code) AS stock_code, l.quantity, l.unit_price FROM {JOINED}"
          f" WHERE {IS_SALE} AND {DATES} ORDER BY 4 DESC", ("start", "end", "limit")),
]

EXTRAS = [*one_per_grouping(), *LOOKUPS]
random.Random(100).shuffle(EXTRAS)  # a fixed mix, so the 25-tool set is always the same and sits inside the 50


def add_extra_tools(mcp, ask, how_many):
    if not 0 <= how_many <= len(EXTRAS):
        raise SystemExit(f"CONNECTOR_TOOLS must be between 5 and {len(EXTRAS) + 5}.")
    for extra in EXTRAS[:how_many]:
        mcp.tool(
            name=extra.name,
            description=extra.description,
            annotations=ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False),
        )(as_function(extra, ask))


def as_function(extra, ask):
    """Turn one entry above into a function with the right arguments, which is what MCP expects."""
    def tool(**given):
        values = {}
        for name in extra.arguments:
            value = given[name]
            if name in BLANK_DATES:
                value = str(value or BLANK_DATES[name])
            values[name] = value
        limit = values.pop("limit", None)
        return ask(extra.sql, values, extra.name, limit)

    tool.__name__ = extra.name
    tool.__signature__ = inspect.Signature(
        [
            inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, annotation=ARGUMENTS[name][0], default=ARGUMENTS[name][1])
            for name in extra.arguments
        ],
        return_annotation=dict[str, Any],
    )
    return tool
