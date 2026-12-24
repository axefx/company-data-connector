"""Run the scorer start to finish with a stand-in for Claude, so no plan usage is spent."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent

# Starts the real connector from the settings it was given, makes one real call,
# and answers q01 correctly and everything else wrongly.
STAND_IN = """import asyncio, json, os, sys
from mcp import Client, StdioServerParameters
args = sys.argv
if os.environ.get("BROKEN"):
    print(json.dumps({{"is_error": True, "result": "Not signed in"}})); sys.exit(1)
server = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]["company-data"]
async def go():
    async with Client(StdioServerParameters(**server)) as c:
        r = await c.call_tool("run_query", {{"sql": "SELECT COUNT(*) FROM customers"}})
        return r.structured_content["rows"][0][0]
print(json.dumps({{"is_error": False, "num_turns": 2, "modelUsage": {{"stand-in": {{}}}},
    "structured_output": {{"can_answer": True, "answer": f"{{asyncio.run(go()):,}}"}}}}))
"""


def run(tmp_path, *extra, stand_in=STAND_IN, **env):
    fake = tmp_path / "claude"
    (tmp_path / "stand_in.py").write_text(stand_in.format())
    fake.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{tmp_path}/stand_in.py" "$@"\n')
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", **env}
    env.setdefault("ANTHROPIC_API_KEY", "")
    name = str(tmp_path / "run")      # an absolute path, so nothing lands in results/
    return subprocess.run([sys.executable, "score.py", "--name", name, *extra], cwd=ROOT, env=env, capture_output=True, text=True)


def test_scores_saves_and_picks_up_again(tmp_path):
    first = run(tmp_path, "--limit", "3")
    assert first.returncode == 0, first.stderr
    assert "1 of 3" in first.stdout and "Wrong, to check by hand" in first.stdout
    saved = tmp_path / "run" / "answers.jsonl"
    rows = [json.loads(line) for line in saved.read_text().splitlines()]
    assert len(rows) == 3 and rows[0]["queries"][0]["tool"] == "run_query"
    run(tmp_path, "--limit", "4")
    assert len(saved.read_text().splitlines()) == 4


def test_stops_and_says_why_when_claude_fails(tmp_path):
    r = run(tmp_path, "--limit", "9", "--at-once", "1", BROKEN="1")
    assert r.returncode != 0 and r.stdout.count("Not signed in") == 3


def test_refuses_to_spend_api_money_by_accident(tmp_path):
    r = run(tmp_path, "--limit", "1", ANTHROPIC_API_KEY="not-a-real-key")
    assert r.returncode != 0 and "billed" in r.stderr


def test_settings_reach_claude_and_cannot_change_midway(tmp_path):
    args = tmp_path / "args.json"
    fake = STAND_IN.replace("args = sys.argv\n", f"args = sys.argv\nopen({str(args)!r}, 'w').write(json.dumps("
                            "{{'args': args, 'search': os.environ['ENABLE_TOOL_SEARCH']}}))\n")
    assert run(tmp_path, "--limit", "1", "--tools", "100", "--tool-search", stand_in=fake).returncode == 0
    seen = json.loads(args.read_text())
    assert seen["search"] == "true" and seen["args"][seen["args"].index("--tools") + 1] == "ToolSearch"
    assert '"CONNECTOR_TOOLS": "100"' in seen["args"][seen["args"].index("--mcp-config") + 1]
    changed = run(tmp_path, "--limit", "2", "--tools", "5")
    assert changed.returncode != 0 and "different settings" in changed.stderr


def test_compare_lines_up_the_runs(tmp_path):
    kit = tmp_path / "kit"
    kit.mkdir()
    for file in ("compare.py", "marking.py"):
        (kit / file).write_text((ROOT / file).read_text())
    (kit / "questions.json").write_text(json.dumps([{"id": f"q0{i}", "kind": "count", "answer": 2} for i in range(3)]))
    for name, tools, answers in (("a", 5, ["2", "2", "7"]), ("b", 100, ["2 (of 9)", "7", "2"])):
        folder = kit / "results" / name
        folder.mkdir(parents=True)
        (folder / "setup.json").write_text(json.dumps({"tools": tools, "tool_search": False, "model": None}))
        (folder / "answers.jsonl").write_text("".join(json.dumps({
            "id": f"q0{i}", "question": "?", "can_answer": True, "answer": a, "expected": 2, "correct": False, "seconds": 3.0,
            "models": ["m"], "tokens_read": 1000 * tools, "queries": [{"tool": "run_query"}],
        }) + "\n" for i, a in enumerate(answers)))
    r = subprocess.run([sys.executable, "compare.py"], cwd=kit, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "got 1 wrong that were right, and 1 right that were wrong" in r.stdout and "2 of 3" in r.stdout
    assert "b  q00  said '2 (of 9)'" in r.stdout      # right with extra words, whatever the old mark said
    assert (kit / "results" / "comparison.csv").read_text().count("\n") == 3
