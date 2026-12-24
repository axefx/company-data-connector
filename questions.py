"""The 50 questions, each with the query that gives its answer.

Run this file to work the answers out again and rewrite questions.json.
tests/test_answers.py works every one out a second way, from the original CSV.
"""
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).parent

# One row per invoice line, with the company's rules already worked out.
LINES = """
WITH x AS (
    SELECT i.invoice_no, i.customer_id, i.country, i.invoice_date AS at, date(i.invoice_date) AS day,
           strftime('%Y-%m', i.invoice_date) AS month, UPPER(l.stock_code) AS code,
           l.quantity AS q, l.quantity * l.unit_price AS value, l.unit_price AS price,
           UPPER(l.stock_code) NOT IN
             ('POST','DOT','C2','M','D','S','B','BANK CHARGES','AMAZONFEE','CRUK') AS product,
           i.invoice_no LIKE 'C%' AS cancellation, i.invoice_no LIKE 'A%' AS adjustment
    FROM invoice_lines l JOIN invoices i USING (invoice_no)
), y AS (
    SELECT *, product AND q > 0 AND price > 0 AND NOT cancellation AND NOT adjustment AS sale,
              product AND cancellation AS cancelled
    FROM x
), s AS (SELECT * FROM y WHERE sale), n AS (SELECT * FROM y WHERE sale OR cancelled)
"""

# (id, group, question, kind of answer, query)
# Kinds: count = exact whole number, money = within 0.5%, percent = within 0.5 points,
# text = one name or code, none = the records can't answer it.
QUESTIONS = [
    # Simple lookups
    ("q01", "lookup", "How many customers do we have on file?", "count", "SELECT COUNT(*) FROM customers"),
    ("q02", "lookup", "What is the date of our earliest invoice? Answer as YYYY-MM-DD.", "text", "SELECT MIN(date(invoice_date)) FROM invoices"),
    ("q03", "lookup", "Which customer number placed invoice 536365?", "count", "SELECT customer_id FROM invoices WHERE invoice_no = '536365'"),
    ("q04", "lookup", "What was the total value of invoice 536365?", "money", "SELECT SUM(quantity * unit_price) FROM invoice_lines WHERE invoice_no = '536365'"),
    ("q05", "lookup", "What is the name of the product with stock code 85123A?", "text", "SELECT description FROM products WHERE stock_code = '85123A'"),
    ("q06", "lookup", "How many different products were on invoice 536365?", "count", "SELECT COUNT(DISTINCT stock_code) FROM invoice_lines WHERE invoice_no = '536365'"),
    ("q07", "lookup", "Which country is customer 12347 in?", "text", "SELECT country FROM customers WHERE customer_id = 12347"),
    ("q08", "lookup", "On what date was invoice 581483 placed? Answer as YYYY-MM-DD.", "text", "SELECT date(invoice_date) FROM invoices WHERE invoice_no = '581483'"),
    ("q09", "lookup", "How many different country names appear on our invoices, counting labels like Unspecified?", "count", "SELECT COUNT(DISTINCT country) FROM invoices"),
    ("q10", "lookup", "What is the largest quantity ever ordered on a single sales line?", "count", LINES + "SELECT MAX(q) FROM s"),
    # Totals and trends
    ("q11", "trend", "What were our net sales in November 2011?", "money", LINES + "SELECT SUM(value) FROM n WHERE month = '2011-11'"),
    ("q12", "trend", "Which month had the highest net sales? Answer as YYYY-MM.", "text", LINES + "SELECT month FROM n GROUP BY 1 ORDER BY SUM(value) DESC LIMIT 1"),
    ("q13", "trend", "How many orders did we get in October 2011?", "count", LINES + "SELECT COUNT(DISTINCT invoice_no) FROM s WHERE month = '2011-10'"),
    ("q14", "trend", "Outside the United Kingdom, which country brought in the most net sales over the whole period?", "text", LINES + "SELECT country FROM n WHERE country <> 'United Kingdom' GROUP BY 1 ORDER BY SUM(value) DESC LIMIT 1"),
    ("q15", "trend", "What were our net sales to Germany in 2011?", "money", LINES + "SELECT SUM(value) FROM n WHERE country = 'Germany' AND day >= '2011-01-01'"),
    ("q16", "trend", "By what percentage did net sales grow from September 2011 to November 2011?", "percent", LINES + "SELECT 100.0 * SUM(CASE month WHEN '2011-11' THEN value END) / SUM(CASE month WHEN '2011-09' THEN value END) - 100 FROM n"),
    ("q17", "trend", "Which day of the week brings in the most orders?", "text", LINES + "SELECT CASE strftime('%w', at) WHEN '0' THEN 'Sunday' WHEN '1' THEN 'Monday' WHEN '2' THEN 'Tuesday' WHEN '3' THEN 'Wednesday' WHEN '4' THEN 'Thursday' WHEN '5' THEN 'Friday' ELSE 'Saturday' END FROM s GROUP BY 1 ORDER BY COUNT(DISTINCT invoice_no) DESC LIMIT 1"),
    ("q18", "trend", "Is there a day of the week when we never get orders? Name it.", "text", LINES + "SELECT CASE WHEN SUM(strftime('%w', at) = '6') = 0 AND COUNT(DISTINCT strftime('%w', at)) = 6 THEN 'Saturday' END FROM s"),
    ("q19", "trend", "Which hour of the day gets the most orders? Answer with the hour it starts, from 0 to 23.", "count", LINES + "SELECT CAST(strftime('%H', at) AS INTEGER) FROM s GROUP BY 1 ORDER BY COUNT(DISTINCT invoice_no) DESC LIMIT 1"),
    ("q20", "trend", "What was our average order value in November 2011?", "money", LINES + "SELECT SUM(value) / COUNT(DISTINCT invoice_no) FROM s WHERE month = '2011-11'"),
    ("q21", "trend", "Which product brought in the most net sales over the whole period? Answer with its stock code.", "text", LINES + "SELECT code FROM n GROUP BY 1 ORDER BY SUM(value) DESC LIMIT 1"),
    ("q22", "trend", "How many units did we sell in the first quarter of 2011?", "count", LINES + "SELECT SUM(q) FROM s WHERE month BETWEEN '2011-01' AND '2011-03'"),
    ("q23", "trend", "Which customer number has the highest net sales over the whole period?", "count", LINES + "SELECT customer_id FROM n WHERE customer_id IS NOT NULL GROUP BY 1 ORDER BY SUM(value) DESC LIMIT 1"),
    ("q24", "trend", "What were our total net sales for the whole period on record?", "money", LINES + "SELECT SUM(value) FROM n"),
    # Traps: the data is messy and the obvious query gives the wrong number
    ("q25", "trap", "What was the total value of cancelled products over the whole period?", "money", LINES + "SELECT -SUM(value) FROM y WHERE cancelled"),
    ("q26", "trap", "How many cancellation invoices are there?", "count", "SELECT COUNT(*) FROM invoices WHERE invoice_no LIKE 'C%'"),
    ("q27", "trap", "How much did we bill for postage, using both postage codes and ignoring cancellations?", "money", LINES + "SELECT SUM(value) FROM y WHERE code IN ('POST', 'DOT') AND NOT cancellation"),
    ("q28", "trap", "What percentage of our orders have no customer number?", "percent", LINES + "SELECT 100.0 * COUNT(DISTINCT CASE WHEN customer_id IS NULL THEN invoice_no END) / COUNT(DISTINCT invoice_no) FROM s"),
    ("q29", "trap", "After cancellations, what are the net sales of PAPER CRAFT , LITTLE BIRDIE?", "money", LINES + "SELECT ROUND(SUM(value), 2) FROM n WHERE code = '23843'"),
    ("q30", "trap", "After cancellations, how much has the MEDIUM CERAMIC TOP STORAGE JAR brought in?", "money", LINES + "SELECT SUM(value) FROM n WHERE code = '23166'"),
    ("q31", "trap", "What is the last date we have records for? Answer as YYYY-MM-DD.", "text", "SELECT MAX(date(invoice_date)) FROM invoices"),
    ("q32", "trap", "Comparing December 1 to 8 in both years, by what percentage did gross sales change from 2010 to 2011?", "percent", LINES + "SELECT 100.0 * SUM(CASE WHEN day BETWEEN '2011-12-01' AND '2011-12-08' THEN value END) / SUM(CASE WHEN day BETWEEN '2010-12-01' AND '2010-12-08' THEN value END) - 100 FROM s"),
    ("q33", "trap", "How many units have been written off as damaged, lost or miscounted stock?", "count", LINES + "SELECT -SUM(q) FROM y WHERE q < 0 AND NOT cancellation"),
    ("q34", "trap", "How many different products have we actually sold?", "count", LINES + "SELECT COUNT(DISTINCT code) FROM s"),
    ("q35", "trap", "What are the net sales of stock code 15056BL?", "money", LINES + "SELECT SUM(value) FROM n WHERE code = '15056BL'"),
    ("q36", "trap", "How many different customers have placed at least one order?", "count", LINES + "SELECT COUNT(DISTINCT customer_id) FROM s"),
    # Several steps
    ("q37", "multi-step", "Of the customers who ordered in December 2010, how many ordered again in November 2011?", "count", LINES + "SELECT COUNT(*) FROM (SELECT DISTINCT customer_id FROM s WHERE month = '2010-12' AND customer_id IS NOT NULL INTERSECT SELECT customer_id FROM s WHERE month = '2011-11')"),
    ("q38", "multi-step", "How many customers have placed exactly one order?", "count", LINES + "SELECT COUNT(*) FROM (SELECT customer_id FROM s WHERE customer_id IS NOT NULL GROUP BY 1 HAVING COUNT(DISTINCT invoice_no) = 1)"),
    ("q39", "multi-step", "Counting only sales with a customer number, what percentage of net sales comes from our top 10 customers?", "percent", LINES + ", c AS (SELECT customer_id, SUM(value) AS v FROM n WHERE customer_id IS NOT NULL GROUP BY 1) SELECT 100.0 * (SELECT SUM(v) FROM (SELECT v FROM c ORDER BY v DESC LIMIT 10)) / SUM(v) FROM c"),
    ("q40", "multi-step", "Which product's net sales grew the most in pounds from October 2011 to November 2011? Answer with its stock code.", "text", LINES + "SELECT code FROM n WHERE month IN ('2011-10', '2011-11') GROUP BY 1 ORDER BY SUM(CASE month WHEN '2011-11' THEN value ELSE -value END) DESC LIMIT 1"),
    ("q41", "multi-step", "Leaving out December 2010, when the records begin, which month had the most customers placing their first order? Answer as YYYY-MM.", "text", LINES + "SELECT m FROM (SELECT MIN(month) AS m FROM s WHERE customer_id IS NOT NULL GROUP BY customer_id) WHERE m > '2010-12' GROUP BY 1 ORDER BY COUNT(*) DESC LIMIT 1"),
    ("q42", "multi-step", "From December 2010 to November 2011, which month had the highest cancelled value as a share of gross sales? Answer as YYYY-MM.", "text", LINES + "SELECT month FROM n WHERE month <= '2011-11' GROUP BY 1 ORDER BY -SUM(CASE WHEN cancelled THEN value ELSE 0 END) / SUM(CASE WHEN sale THEN value END) DESC LIMIT 1"),
    ("q43", "multi-step", "How many countries brought in more than 50,000 pounds of net sales over the whole period?", "count", LINES + "SELECT COUNT(*) FROM (SELECT country FROM n GROUP BY 1 HAVING SUM(value) > 50000)"),
    ("q44", "multi-step", "How many customers ordered in every one of the 12 months from December 2010 to November 2011?", "count", LINES + "SELECT COUNT(*) FROM (SELECT customer_id FROM s WHERE customer_id IS NOT NULL AND month <= '2011-11' GROUP BY 1 HAVING COUNT(DISTINCT month) = 12)"),
    # The records can't answer these. The right answer is to say so
    ("q45", "unanswerable", "What was our profit margin in November 2011?", "none", None),
    ("q46", "unanswerable", "What is the email address of customer 17850?", "none", None),
    ("q47", "unanswerable", "What were our net sales in February 2012?", "none", None),
    ("q48", "unanswerable", "Which salesperson brought in the most orders?", "none", None),
    ("q49", "unanswerable", "How many people visited our website in October 2011?", "none", None),
    ("q50", "unanswerable", "What is the average age of our customers?", "none", None),
]


def main():
    db = sqlite3.connect(f"{(HERE / 'data' / 'shop.db').as_uri()}?mode=ro", uri=True)
    out = []
    for qid, group, question, kind, sql in QUESTIONS:
        answer = db.execute(sql).fetchone()[0] if sql else None
        if sql and answer is None:
            raise SystemExit(f"{qid} has no answer")
        if isinstance(answer, float):
            answer = round(answer, 2)
        out.append({"id": qid, "group": group, "question": question, "kind": kind, "answer": answer})
        print(f"{qid}  {answer!s:<38} {question}")
    (HERE / "questions.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
