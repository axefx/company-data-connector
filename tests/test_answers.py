"""Work out every answer again with pandas, straight from the original CSV, and compare."""
import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).parent.parent
EXPECTED = {q["id"]: q for q in json.loads((ROOT / "questions.json").read_text())}
CHARGES = {"POST", "DOT", "C2", "M", "D", "S", "B", "BANK CHARGES", "AMAZONFEE", "CRUK"}

raw = pd.read_csv(ROOT / "data" / "online-retail.csv", dtype={"InvoiceNo": str, "StockCode": str})
raw["at"] = pd.to_datetime(raw.InvoiceDate, format="%m/%d/%Y %H:%M")
raw["at"] = raw.groupby("InvoiceNo")["at"].transform("min")
raw["month"] = raw["at"].dt.strftime("%Y-%m")
raw["code"] = raw.StockCode.str.upper()
raw["value"] = raw.Quantity * raw.UnitPrice
letter = raw.InvoiceNo.str[0]
product = ~raw.code.isin(CHARGES)
sales = raw[product & letter.str.isdigit() & (raw.Quantity > 0) & (raw.UnitPrice > 0)]
cancelled = raw[product & (letter == "C")]
net = pd.concat([sales, cancelled])
known, known_net = sales.dropna(subset="CustomerID"), net.dropna(subset="CustomerID")
one = raw[raw.InvoiceNo == "536365"]


def by(frame, key):
    return frame.groupby(key).value.sum()


def orders(frame, key):
    return frame.groupby(key).InvoiceNo.nunique()


def days(first, last):
    return sales[(sales["at"] >= first) & (sales["at"] < last)].value.sum()


def november_growth():
    table = net.pivot_table(index="code", columns="month", values="value", aggfunc="sum", fill_value=0)
    return (table["2011-11"] - table["2011-10"]).idxmax()


def top_ten():
    totals = by(known_net, "CustomerID").sort_values(ascending=False)
    return totals.head(10).sum() / totals.sum() * 100


def first_orders():
    first = known.groupby("CustomerID").month.min()
    return first[first != "2010-12"].value_counts().idxmax()


def cancel_share():
    share = -by(cancelled, "month") / by(sales, "month")
    return share.drop("2011-12").idxmax()


AGAIN = {
    "q01": lambda: raw.CustomerID.nunique(),
    "q02": lambda: str(raw["at"].min().date()),
    "q03": lambda: one.CustomerID.iloc[0],
    "q04": lambda: one.value.sum(),
    "q05": lambda: raw[(raw.StockCode == "85123A") & (raw.UnitPrice > 0)].Description.str.strip().mode()[0],
    "q06": lambda: one.StockCode.nunique(),
    "q07": lambda: raw[raw.CustomerID == 12347].Country.unique().item(),
    "q08": lambda: str(raw[raw.InvoiceNo == "581483"]["at"].iloc[0].date()),
    "q09": lambda: raw.Country.nunique(),
    "q10": lambda: sales.Quantity.max(),
    "q11": lambda: by(net, "month")["2011-11"],
    "q12": lambda: by(net, "month").idxmax(),
    "q13": lambda: orders(sales, "month")["2011-10"],
    "q14": lambda: by(net, "Country").drop("United Kingdom").idxmax(),
    "q15": lambda: net[(net.Country == "Germany") & (net["at"].dt.year == 2011)].value.sum(),
    "q16": lambda: (by(net, "month")["2011-11"] / by(net, "month")["2011-09"] - 1) * 100,
    "q17": lambda: orders(sales, sales["at"].dt.day_name()).idxmax(),
    "q18": lambda: (set(pd.date_range("2011-01-01", periods=7).day_name()) - set(sales["at"].dt.day_name())).pop(),
    "q19": lambda: orders(sales, sales["at"].dt.hour).idxmax(),
    "q20": lambda: by(sales, "month")["2011-11"] / orders(sales, "month")["2011-11"],
    "q21": lambda: by(net, "code").idxmax(),
    "q22": lambda: sales[sales.month.isin(["2011-01", "2011-02", "2011-03"])].Quantity.sum(),
    "q23": lambda: by(known_net, "CustomerID").idxmax(),
    "q24": lambda: net.value.sum(),
    "q25": lambda: -cancelled.value.sum(),
    "q26": lambda: raw[letter == "C"].InvoiceNo.nunique(),
    "q27": lambda: raw[raw.code.isin(["POST", "DOT"]) & (letter != "C")].value.sum(),
    "q28": lambda: sales[sales.CustomerID.isna()].InvoiceNo.nunique() / sales.InvoiceNo.nunique() * 100,
    "q29": lambda: round(net[net.code == "23843"].value.sum(), 2),
    "q30": lambda: net[net.code == "23166"].value.sum(),
    "q31": lambda: str(raw["at"].max().date()),
    "q32": lambda: (days("2011-12-01", "2011-12-09") / days("2010-12-01", "2010-12-09") - 1) * 100,
    "q33": lambda: -raw[(raw.Quantity < 0) & (letter != "C")].Quantity.sum(),
    "q34": lambda: sales.code.nunique(),
    "q35": lambda: net[net.code == "15056BL"].value.sum(),
    "q36": lambda: known.CustomerID.nunique(),
    "q37": lambda: len(set(known[known.month == "2010-12"].CustomerID) & set(known[known.month == "2011-11"].CustomerID)),
    "q38": lambda: (orders(known, "CustomerID") == 1).sum(),
    "q39": top_ten,
    "q40": november_growth,
    "q41": first_orders,
    "q42": cancel_share,
    "q43": lambda: (by(net, "Country") > 50000).sum(),
    "q44": lambda: (known[known.month != "2011-12"].groupby("CustomerID").month.nunique() == 12).sum(),
}


@pytest.mark.parametrize("qid", AGAIN)
def test_same_answer(qid):
    expected, again = EXPECTED[qid]["answer"], AGAIN[qid]()
    if isinstance(expected, str):
        assert again == expected
    else:
        assert float(again) == pytest.approx(expected, abs=0.006)


def test_every_question_is_covered():
    unanswerable = {q for q, v in EXPECTED.items() if v["kind"] == "none"}
    assert set(AGAIN) | unanswerable == set(EXPECTED) and len(EXPECTED) == 50
