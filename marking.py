"""Mark one answer against the known one. No AI is involved.

Two things are marked separately:
    right   the answer itself matches
    exact   it's right and came with nothing else, as the prompt asks

An answer counts as right when it opens with the known answer, so "Thursday (4,209 orders)" is right
but not exact. If the known answer only turns up later in the reply, that's marked wrong and listed
for you to check, because the reply may have offered several answers. So is a reply that hedges, such
as "4372 or 4373".
"""
import re

HEDGES = {"or", "and", "either", "not", "maybe", "possibly"}


def numbers(text):
    return [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text.replace(",", "").replace("\u2212", "-"))]


def close(number, question):
    answer = question["answer"]
    allowed = {"count": 0, "money": max(abs(answer) * 0.001, 0.005), "percent": 0.1}[question["kind"]]
    return abs(number - answer) <= allowed + 1e-9


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def mark(question, reply):
    if question["kind"] == "none":
        right = reply["can_answer"] is False
        return {"right": right, "exact": right}
    if not reply["can_answer"]:
        return {"right": False, "exact": False}
    hedged = not HEDGES.isdisjoint(words(reply["answer"]))
    if question["kind"] == "text":
        said, known = words(reply["answer"]), words(question["answer"])
        exact = "".join(said) == "".join(known)
        return {"right": exact or (said[: len(known)] == known and not hedged), "exact": exact}
    found = numbers(reply["answer"])
    right = bool(found) and close(found[0], question)
    exact = right and len(found) == 1
    return {"right": exact or (right and not hedged), "exact": exact}
