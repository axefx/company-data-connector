"""The shop's own rules for reading its records, as pieces of SQL."""

# The company's rules, written once so every report uses the same ones.
CHARGE_CODES = "('POST','DOT','C2','M','D','S','B','BANK CHARGES','AMAZONFEE','CRUK')"
IS_PRODUCT = f"UPPER(l.stock_code) NOT IN {CHARGE_CODES}"
IS_SALE = (
    f"({IS_PRODUCT} AND l.quantity > 0 AND l.unit_price > 0"
    " AND i.invoice_no NOT LIKE 'C%' AND i.invoice_no NOT LIKE 'A%')"
)
IS_CANCELLED = f"({IS_PRODUCT} AND i.invoice_no LIKE 'C%')"
GROUPS = {
    "total": "'all'",
    "month": "strftime('%Y-%m', i.invoice_date)",
    "day": "date(i.invoice_date)",
    "weekday": "strftime('%w', i.invoice_date)",
    "hour": "strftime('%H', i.invoice_date)",
    "country": "i.country",
    "customer": "i.customer_id",
    "product": "UPPER(l.stock_code)",
}
