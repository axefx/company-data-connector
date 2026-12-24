"""Download the public sales records and build data/shop.db.

Source: Chen, D. (2015). Online Retail [Dataset]. UCI Machine Learning Repository.
https://doi.org/10.24432/C5BW33, licensed CC BY 4.0.
"""
import csv
import hashlib
import sqlite3
import sys
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
CSV_PATH = HERE / "data" / "online-retail.csv"
DB_PATH = HERE / "data" / "shop.db"
# A copy of the UCI file kept in Databricks' book repository.
URL = (
    "https://raw.githubusercontent.com/databricks/Spark-The-Definitive-Guide/"
    "master/data/retail-data/all/online-retail-dataset.csv"
)
SHA256 = "a2f79bbdd4463df6db8a3f5a50b9c980ae8f645a370bf5e2c0d6097f9e817b05"

SCHEMA = """
CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    country     TEXT NOT NULL            -- country on their latest invoice
);
CREATE TABLE products (
    stock_code  TEXT PRIMARY KEY,
    description TEXT                     -- the name used most often
);
CREATE TABLE invoices (
    invoice_no   TEXT PRIMARY KEY,
    invoice_date TEXT NOT NULL,          -- YYYY-MM-DD HH:MM:SS
    customer_id  INTEGER REFERENCES customers,
    country      TEXT NOT NULL
);
CREATE TABLE invoice_lines (
    line_id     INTEGER PRIMARY KEY,
    invoice_no  TEXT NOT NULL REFERENCES invoices,
    stock_code  TEXT NOT NULL REFERENCES products,
    description TEXT,                    -- as typed on the invoice
    quantity    INTEGER NOT NULL,
    unit_price  REAL NOT NULL
);
CREATE INDEX lines_by_invoice ON invoice_lines (invoice_no);
CREATE INDEX lines_by_product ON invoice_lines (stock_code);
CREATE INDEX invoices_by_date ON invoices (invoice_date);
CREATE INDEX invoices_by_customer ON invoices (customer_id);
"""


def download():
    CSV_PATH.parent.mkdir(exist_ok=True)
    if not CSV_PATH.exists():
        print("Downloading the sales records (45 MB)...")
        partial = CSV_PATH.with_suffix(".part")
        urllib.request.urlretrieve(URL, partial)
        partial.rename(CSV_PATH)
    if hashlib.sha256(CSV_PATH.read_bytes()).hexdigest() != SHA256:
        sys.exit(f"{CSV_PATH} is not the file this kit was tested with. Delete it and try again.")


def build():
    invoices, lines, names = {}, [], defaultdict(Counter)
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            when = datetime.strptime(row["InvoiceDate"], "%m/%d/%Y %H:%M")
            customer = int(row["CustomerID"]) if row["CustomerID"] else None
            number, code = row["InvoiceNo"], row["StockCode"]
            name = row["Description"].strip() or None
            quantity, price = int(row["Quantity"]), float(row["UnitPrice"])

            # 43 invoices were entered across two minutes. Keep the first.
            seen = invoices.get(number)
            if seen is None or when < seen[0]:
                invoices[number] = (when, customer, row["Country"])
            # Free lines often hold notes such as "damaged" instead of a name.
            names[code][name] += 1 if name and price > 0 else 0
            lines.append((number, code, name, quantity, price))

    customers = {}
    for when, customer, country in sorted(invoices.values(), key=lambda v: v[0]):
        if customer is not None:
            customers[customer] = country

    partial = DB_PATH.with_suffix(".part")
    partial.unlink(missing_ok=True)
    db = sqlite3.connect(partial)
    db.executescript(SCHEMA)
    db.executemany("INSERT INTO customers VALUES (?, ?)", sorted(customers.items()))
    db.executemany(
        "INSERT INTO products VALUES (?, ?)",
        [(code, seen.most_common(1)[0][0]) for code, seen in sorted(names.items())],
    )
    db.executemany(
        "INSERT INTO invoices VALUES (?, ?, ?, ?)",
        [(n, str(when), customer, country) for n, (when, customer, country) in invoices.items()],
    )
    db.executemany(
        "INSERT INTO invoice_lines (invoice_no, stock_code, description, quantity, unit_price)"
        " VALUES (?, ?, ?, ?, ?)",
        lines,
    )
    db.execute("ANALYZE")
    db.commit()
    db.close()
    partial.replace(DB_PATH)
    print(f"Built {DB_PATH.relative_to(HERE)}: {len(invoices):,} invoices, {len(lines):,} lines.")


if __name__ == "__main__":
    download()
    build()
