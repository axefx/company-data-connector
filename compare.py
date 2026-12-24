"""Put finished runs side by side.

    uv run compare.py                              every run in results/
    uv run compare.py five-tools hundred-tools     just these

Every saved answer is marked again here, so a change to marking.py never needs a new run.
"""
import csv
import json
import statistics
import sys
from pathlib import Path

from marking import mark

HERE = Path(__file__).parent
QUESTIONS = {q["id"]: q for q in json.loads((HERE / "questions.json").read_text())}


def load(folder):
    rows = [json.loads(line) for line in (folder / "answers.jsonl").read_text().splitlines()]
    for r in rows:
        r.update(mark(QUESTIONS[r["id"]], r))
    setup = json.loads((folder / "setup.json").read_text())
    return {"name": folder.name, "setup": setup, "rows": {r["id"]: r for r in rows}}


def summary(run, ids):
    rows = [run["rows"][i] for i in ids]
    return {
        "run": run["name"],
        "tools": run["setup"]["tools"],
        "search": "yes" if run["setup"]["tool_search"] else "no",
        "model": " + ".join(sorted({m for r in rows for m in r["models"]})),
        "right": sum(r["right"] for r in rows),
        "exact": sum(r["exact"] for r in rows),
        "asked": len(rows),
        "median_seconds": round(statistics.median(r["seconds"] for r in rows), 1),
        "median_tool_calls": statistics.median(len(r["queries"]) for r in rows),
        "median_tokens_read": round(statistics.median(r["tokens_read"] for r in rows)),
    }


def main():
    base = HERE / "results"
    folders = [base / n for n in sys.argv[1:]] or sorted(p.parent for p in base.glob("*/setup.json"))
    folders = [f for f in folders if (f / "answers.jsonl").exists()]
    if not folders:
        sys.exit("No finished runs yet.")
    runs = sorted((load(f) for f in folders), key=lambda r: (r["setup"]["tools"], r["setup"]["tool_search"]))
    ids = sorted(set.intersection(*(set(r["rows"]) for r in runs)))
    if not ids:
        sys.exit("These runs have no questions in common.")

    table = [summary(r, ids) for r in runs]
    print(f"{len(ids)} questions that every run answered\n")
    print(f"{'run':<20}{'tools':>6}{'search':>8}{'right':>10}{'exact':>7}{'seconds':>9}{'calls':>7}{'tokens read':>13}")
    for t in table:
        print(f"{t['run']:<20}{t['tools']:>6}{t['search']:>8}{t['right']:>5} of {t['asked']:<2}"
              f"{t['exact']:>6}{t['median_seconds']:>9}{t['median_tool_calls']:>7g}{t['median_tokens_read']:>13,}")
    print("Exact answers were right and came with nothing extra.")
    print("Seconds, calls and tokens are for a typical (median) question.")
    if all(t["right"] == t["asked"] for t in table):
        print("Every run got everything right, so these questions can't show a difference in accuracy.")

    first = runs[0]
    for run in runs[1:]:
        lost = [i for i in ids if first["rows"][i]["right"] and not run["rows"][i]["right"]]
        won = [i for i in ids if run["rows"][i]["right"] and not first["rows"][i]["right"]]
        print(f"\n{run['name']} compared with {first['name']}: got {len(lost)} wrong that were right, "
              f"and {len(won)} right that were wrong.")
        for i in lost:
            r = run["rows"][i]
            print(f"  {i}  {r['question']}\n        said {r['answer'] or 'nothing'!r}, expected {r['expected']!r},"
                  f" used {', '.join(q['tool'] for q in r['queries']) or 'no tools'}")

    wordy = [(run["name"], run["rows"][i]) for run in runs for i in ids if run["rows"][i]["right"] and not run["rows"][i]["exact"]]
    if wordy:
        print("\nRight, but with extra words:")
    for name, r in wordy:
        print(f"  {name}  {r['id']}  said {r['answer']!r}, expected {r['expected']!r}")

    models = {tuple(r["models"]) for run in runs for r in run["rows"].values()}
    if len(models) > 1:
        print(f"\nCareful: these runs didn't all use the same model: {sorted(models)}")
    if len(ids) < 50:
        print(f"\nCareful: only {len(ids)} of the 50 questions are in every run.")
    print("\nOne run is a single try. A gap of two or three questions could be luck, so repeat before calling it.")

    with (base / "comparison.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, table[0].keys())
        writer.writeheader()
        writer.writerows(table)
    print("Saved results/comparison.csv for the chart.")


if __name__ == "__main__":
    main()
