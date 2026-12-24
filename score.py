"""Ask Claude the questions through the connector and score the answers.

    uv run score.py --name first-try --limit 5     try five questions
    uv run score.py --name five-tools              all 50, picks up where it stopped
    uv run score.py --name hundred-tools --tools 100
    uv run score.py --name hundred-search --tools 100 --tool-search
    uv run compare.py                              put the runs side by side

Uses Claude Code signed in to your Claude plan, so it counts toward the plan's usage limits.
"""
import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mcp import Client, StdioServerParameters

from marking import mark

HERE = Path(__file__).parent.resolve()
SERVER = "company-data"
ANSWER_SHAPE = {
    "type": "object",
    "properties": {
        "can_answer": {"type": "boolean", "description": "false if the records don't hold the answer"},
        "answer": {"type": "string", "description": "Only the answer: a name, code, date or number. Empty if there is none"},
    },
    "required": ["can_answer", "answer"],
    "additionalProperties": False,
}
PROMPT = """{question}

Use the company-data tools. Give only the answer, with numbers in full and not rounded to thousands. \
If the records can't answer it, set can_answer to false."""


def tokens_read(output):
    """Everything Claude read to answer, including text it had already read on an earlier turn."""
    usage = output.get("usage") or {}
    return sum(usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))


def ask_claude(question, setup, folder):
    log = folder / "calls" / f"{question['id']}.jsonl"
    log.unlink(missing_ok=True)
    servers = {"mcpServers": {SERVER: {
        "command": sys.executable,
        "args": [str(HERE / "server.py")],
        "env": {"CONNECTOR_LOG": str(log), "CONNECTOR_TOOLS": str(setup["tools"])},
    }}}
    command = [
        "claude", "-p", PROMPT.format(question=question["question"]),
        "--mcp-config", json.dumps(servers), "--strict-mcp-config",
        "--allowedTools", f"mcp__{SERVER}",
        # No web, files or terminal: only the connector, and its search if that's being tested.
        "--tools", "ToolSearch" if setup["tool_search"] else "",
        "--setting-sources", "",             # ignore personal settings, so runs are comparable
        "--no-session-persistence",
        "--output-format", "json", "--json-schema", json.dumps(ANSWER_SHAPE),
    ]
    if setup["model"]:
        command += ["--model", setup["model"]]
    # Claude Code normally hides connector tools until it searches for them. Unless that's what is
    # being tested, load them all from the start.
    env = {**os.environ, "ENABLE_TOOL_SEARCH": "true" if setup["tool_search"] else "false"}
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run(command, cwd=empty, capture_output=True, text=True, timeout=600,
                              env=env, stdin=subprocess.DEVNULL)
    seconds = round(time.monotonic() - started, 1)
    try:
        output = json.loads(done.stdout)
    except json.JSONDecodeError:
        raise RuntimeError((done.stderr or done.stdout).strip()[:300] or "Claude gave no reply") from None
    reply = output.get("structured_output")
    if output.get("is_error") or not reply:
        raise RuntimeError(str(output.get("result") or output.get("subtype"))[:300])
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return {
        "id": question["id"], "group": question["group"], "question": question["question"],
        "expected": question["answer"], "can_answer": reply["can_answer"], "answer": reply["answer"],
        "seconds": seconds, "turns": output.get("num_turns"),
        "models": sorted(output.get("modelUsage") or {}), "tokens_read": tokens_read(output),
        "queries": [{"tool": c["tool"], "sql": c["sql"], "error": c["error"]} for c in calls],
    }


def check_connector(tools):
    """Start the connector once before spending any usage."""
    async def go():
        server = StdioServerParameters(command=sys.executable, args=[str(HERE / "server.py")],
                                       env={"CONNECTOR_TOOLS": str(tools), "CONNECTOR_LOG": os.devnull})
        async with Client(server) as client:
            return len((await client.list_tools()).tools)
    try:
        print(f"Connector is working, with {asyncio.run(go())} tools.")
    except Exception as e:
        sys.exit(f"The connector didn't start ({e}). Run `uv run build_db.py`, then try again.")


def report(results, questions):
    marks = {r["id"]: mark(questions[r["id"]], r) for r in results}
    groups = defaultdict(list)
    for r in results:
        groups[r["group"]].append(marks[r["id"]]["right"])
    print()
    for group, right in groups.items():
        print(f"{group:<14}{sum(right):>3} of {len(right)}")
    print(f"{'total':<14}{sum(m['right'] for m in marks.values()):>3} of {len(marks)}")
    blind = [r["id"] for r in results if not r["queries"]]
    if blind:
        print(f"\nAnswered without looking at the data: {', '.join(blind)}")
    show("Right, but with extra words", [r for r in results if marks[r["id"]]["right"] and not marks[r["id"]]["exact"]])
    show("Wrong, to check by hand", [r for r in results if not marks[r["id"]]["right"]])


def show(heading, rows):
    if rows:
        print(f"\n{heading}:")
    for r in rows:
        said = r["answer"] if r["can_answer"] else "can't answer"
        print(f"  {r['id']}  {r['question']}\n        said {said!r}, expected {r['expected']!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", required=True, help="a name for this run; results go in results/<name>")
    parser.add_argument("--limit", type=int, help="only the first N questions, spread across the groups")
    parser.add_argument("--model", help="for example opus or sonnet; leave out for your default")
    parser.add_argument("--tools", type=int, choices=[5, 25, 50, 100], default=5, help="how many tools Claude gets")
    parser.add_argument("--tool-search", action="store_true", help="let Claude search for tools instead of loading them all")
    parser.add_argument("--at-once", type=int, default=2, help="questions to run at the same time")
    parser.add_argument("--use-api-key", action="store_true", help="allow paid API billing")
    args = parser.parse_args()

    if not shutil.which("claude"):
        sys.exit("Claude Code isn't installed. See https://code.claude.com/docs")
    if os.environ.get("ANTHROPIC_API_KEY") and not args.use_api_key:
        sys.exit("ANTHROPIC_API_KEY is set, so this would be billed to the API instead of your plan.\n"
                 "Run `unset ANTHROPIC_API_KEY` first, or add --use-api-key if that's what you want.")

    questions = json.loads((HERE / "questions.json").read_text())
    by_id = {q["id"]: q for q in questions}
    if args.limit:
        groups = defaultdict(list)
        for q in questions:
            groups[q["group"]].append(q)
        order = [q for i in range(len(questions)) for g in groups.values() for q in g[i:i + 1]]
        questions = order[: args.limit]

    folder = HERE / "results" / args.name
    (folder / "calls").mkdir(parents=True, exist_ok=True)
    setup = {"tools": args.tools, "tool_search": args.tool_search, "model": args.model}
    saved, settings = folder / "answers.jsonl", folder / "setup.json"
    if settings.exists() and json.loads(settings.read_text()) != setup:
        sys.exit(f"{args.name} was started with different settings: {settings.read_text()}\nUse a new --name.")
    settings.write_text(json.dumps(setup))
    results = [json.loads(line) for line in saved.read_text().splitlines()] if saved.exists() else []
    finished = {r["id"] for r in results}
    waiting = [q for q in questions if q["id"] not in finished]

    if waiting:
        check_connector(args.tools)
    failed = []

    def one(question):
        if len(failed) >= 3:      # most likely a usage limit or sign-in problem, so stop asking
            return
        try:
            result = ask_claude(question, setup, folder)
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            failed.append(question["id"])
            print(f"{question['id']}  no answer: {e}")
            return
        results.append(result)
        with saved.open("a") as f:
            f.write(json.dumps(result) + "\n")
        print(f"{question['id']}  {'right' if mark(question, result)['right'] else 'WRONG':<6}{result['seconds']:>6}s  {result['answer'][:60]}")

    with ThreadPoolExecutor(args.at_once) as pool:
        list(pool.map(one, waiting))
    if results:
        report(sorted(results, key=lambda r: r["id"]), by_id)
    if failed:
        sys.exit(f"\n{len(failed)} questions got no answer. Run the same command again to retry them.")


if __name__ == "__main__":
    main()
