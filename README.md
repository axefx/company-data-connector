# Company data connector

**With 100 MCP tools loaded, Claude read 3.7 times as much per question as it did with five, and the answers were no better.** This repo has the connector, the 100 tools, the 50 questions and the scoring, so you can run the test yourself.

![Tokens Claude Opus 5.6 read for a typical question: 11,226 with 5 tools, 41,448 with 100 tools, 21,678 with 100 tools and tool search](docs/tokens-read.png)

The 3:45 video: [100 MCP Tools Made Claude Read 3.7x as Much. Here's the Fix.](https://www.youtube.com/watch?v=8LT8CUHe_go)

## What it does

The connector lets Claude answer questions from a company's database without being able to change it. The practice company is a real UK online gift shop, with 541,909 invoice lines from December 2010 to December 2011.

It has five tools. The main one, `sales_report`, takes a `group_by` argument, so one tool covers sales by month, day, country, product and so on. For the test, 95 more tools split the same records into small, single-purpose pieces, the way a server can end up when every endpoint becomes its own tool.

## Run it

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python and the libraries. Get the code, then one command downloads the data (45 MB) and builds the database:

```
git clone https://github.com/axefx/company-data-connector
cd company-data-connector
uv run build_db.py
```

Then connect it to [Claude Code](https://code.claude.com/docs) and ask something, such as "What were our net sales in November 2011?" The answer should be £1,432,734.99.

```
claude mcp add --scope user company-data -- "$(which uv)" run --directory "$PWD" server.py
```

To remove it later: `claude mcp remove --scope user company-data`.

## Results

Fifty questions, one run of each setup, December 2026. Tokens are the median per question, and they count text Claude read again on each step.

| Model | Setup | Tokens read | Against 5 tools | Right answers |
| --- | --- | ---: | ---: | ---: |
| Claude Opus 5.6 | 5 tools | 11,226 | | 50 of 50 |
| Claude Opus 5.6 | 100 tools | 41,448 | 3.7x | 50 of 50 |
| Claude Opus 5.6 | 100 tools with search | 21,678 | 1.9x | 50 of 50 |
| Claude Haiku 5.5 | 5 tools | 18,434 | | 50 of 50 |
| Claude Haiku 5.5 | 100 tools | 42,945 | 2.3x | 50 of 50 |
| Claude Haiku 5.5 | 100 tools with search | 23,640 | 1.3x | 50 of 50 |

[Tool search](https://code.claude.com/docs/en/mcp#scale-with-mcp-tool-search) is how Claude Code normally handles a big connector: it hides the tool descriptions and looks them up when it needs them. The full numbers are in [`published-results.csv`](published-results.csv).

## Two snippets to take with you

| File | What it does |
| --- | --- |
| [`snippets/read_only_sqlite.py`](snippets/read_only_sqlite.py) | Lets an AI query SQLite without changing anything, reading private columns or running forever |
| [`snippets/one_flexible_tool.py`](snippets/one_flexible_tool.py) | One MCP tool with a `group_by` argument, in place of one tool per grouping |

Each runs by itself with `uv run`.

## Repeat the test

The scoring runs Claude Code on your own machine and counts toward your Claude plan's usage limits. If you hit a limit, run the same command later and it picks up where it stopped. It refuses to run on a paid API key unless you tell it to.

```
uv run score.py --name first-try --limit 5
uv run score.py --name five-tools
uv run score.py --name hundred-tools --tools 100
uv run score.py --name hundred-search --tools 100 --tool-search
uv run compare.py
```

Use the same model for every run you compare. Add `--model haiku` and a new name to try a smaller one, or `--tools 25` and `--tools 50` for the steps in between.

## How the test works

There are 10 lookups, 14 totals and trends, 12 traps, 8 questions that take several steps, and 6 that the records can't answer, where the right reply is to say so.

The traps come from the real mess in the data. On December 9, 2011 someone ordered 80,995 paper birds for £168,469.60, and it was cancelled minutes later. Count orders without checking cancellations and it looks like the shop's bestseller by units.

Every answer was worked out twice, once from the database and once from the original file with different code. `marking.py` marks replies with no AI involved, and counts "right" and "exact" separately: "Thursday (4,209 orders)" is right, but not exact, because Claude was asked for only the answer.

All 95 extra tools work, follow the shop's rules and say exactly what they return. None is a decoy.

Run every check with `uv run pytest`. It takes about a minute, and needs the database built first.

## Limits

- **One run of each setup.** The gap in reading is large, but small differences could be luck.
- **The questions were too easy to show an accuracy gap.** Every answer was right in every setup, so this doesn't show that 100 tools are harmless.
- **Reading isn't cost.** Repeated text is usually billed at a lower rate, and the bill wasn't measured.
- **The test isn't independent.** Claude Opus 5.6 built the connector, the tools and the questions, and it's one of the two models tested.
- **The marking changed after the Haiku runs.** Sixteen of its answers were first marked wrong for adding extra words, though each held the right answer.
- **The extra tools are all about one shop.** A server covering 100 unrelated things might behave differently.
- **It only reads SQLite,** and `sales_report` is written for this shop. Another company needs its own version.
- **Private columns are blocked by name.** Free-text fields can still hold personal details, and query results go to Claude to be read, so check both before connecting real company data.

## What's in here

| File | What it does |
| --- | --- |
| `server.py` | The five main tools. Start here |
| `connector.toml` | What changes for each company: what "sales" and "order" mean, and which columns stay private |
| `database.py` | Read-only access, time limits, private columns and a log of every query |
| `shop_rules.py` | What counts as a sale or a cancellation, shared by every tool |
| `extra_tools.py` | The 95 extra tools for the test |
| `questions.py` | The 50 questions and the query behind each answer |
| `score.py`, `marking.py`, `compare.py` | Ask the questions, mark the answers, compare the runs |
| `build_db.py` | Downloads the records and builds the database |

## Credits

Data: Chen, D. (2015). Online Retail [Dataset]. UCI Machine Learning Repository. https://doi.org/10.24432/C5BW33. Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The build script downloads a copy kept in Databricks' book repository on GitHub and loads it into SQLite. The company isn't named in the dataset.

Code: written with Claude Opus 5.6, under the license in [`LICENSE`](LICENSE). The license covers the code, not the data.
