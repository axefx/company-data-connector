"""The marking, checked against replies Claude Haiku 5.5 really gave on December 23, 2026."""
import json
from pathlib import Path

import pytest

from marking import mark

QUESTIONS = {q["id"]: q for q in json.loads((Path(__file__).parent.parent / "questions.json").read_text())}


def marks(id, answer, can_answer=True):
    m = mark(QUESTIONS[id], {"can_answer": can_answer, "answer": answer})
    return m["right"], m["exact"]


@pytest.mark.parametrize("id, answer", [
    # five tools
    ("q16", "41.37% (net sales rose from £1,013,455.68 in September 2011 to £1,432,734.99 in November 2011)"),
    ("q17", "Thursday (4,209 orders)"),
    ("q20", "£529.90 (gross sales £1,457,745.53 ÷ 2,751 orders, November 2011)"),
    ("q28", "6.933697466241845% (1,371 of 19,773 orders have no customer number)"),
    ("q29", "0 (gross sales 168469.6 minus cancelled value 168469.6)"),
    ("q32", "Gross sales rose about 16.2004% from 2010 (£359,196.05) to 2011 (£417,387.34), an increase of £58,191.29."),
    # a hundred tools
    ("q14", "Netherlands, 283479.54"),
    ("q17", "Thursday, with 4209 orders"),
    ("q20", "£529.90 (gross sales £1,457,745.53 ÷ 2,751 orders, November 2011)"),
    ("q28", "6.933697466241845% (1,371 of 19,773 orders have no customer number)"),
    ("q32", "+16.20% (gross sales rose from £359196.05 in 1–8 December 2010 to £417387.34 in 1–8 December 2011)"),
    # a hundred with search
    ("q17", "Thursday (4,209 orders)"),
    ("q20", "£529.90 (November 2011 gross sales £1,457,745.53 ÷ 2,751 orders ≈ £529.8966)"),
    ("q21", "22423 (net sales £164762.19)"),
    ("q28", "6.9337% (1,371 of 19,773 orders)"),
    ("q32", "+16.20% (gross sales rose from £359,196.05 in 2010 to £417,387.34 in 2011)"),
])
def test_extra_words_are_right_but_not_exact(id, answer):
    assert marks(id, answer) == (True, False)


@pytest.mark.parametrize("id, answer", [
    ("q01", "4,372"), ("q11", "£1,432,734.99"), ("q14", "netherlands"), ("q02", "2010-12-01"),
    ("q05", "White Hanging Heart T-Light Holder"), ("q16", "41.4%"),
])
def test_the_answer_alone_is_exact(id, answer):
    assert marks(id, answer) == (True, True)


@pytest.mark.parametrize("id, answer", [
    ("q01", "4,373"), ("q17", "Friday"), ("q17", "Friday, just ahead of Thursday"), ("q29", "168,469.60 (or 0 after cancellations)"),
    ("q20", "£480.12, not £529.90"), ("q21", "224230"), ("q21", "85123A, then 22423"), ("q14", ""), ("q17", "Thursday and Friday"), ("q01", "no idea"),
])
def test_a_wrong_or_buried_answer_is_not_right(id, answer):
    assert marks(id, answer) == (False, False)


def test_saying_it_cannot_be_answered():
    assert marks("q50", "", can_answer=False) == (True, True)
    assert marks("q50", "41") == (False, False)
    assert marks("q01", "", can_answer=False) == (False, False)
