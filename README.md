# github-repo-analyser

Analyse a GitHub repository: popularity, freshness and language mix.

## Prerequisites

- [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs the
  Python version the project needs (Python 3.11 or newer) and the dependencies.
- Linux only: the tkinter bindings for the desktop window, for example
  `sudo apt install python3-tk` on Debian or Ubuntu. Windows and macOS builds of Python
  include tkinter.

## Usage

```bash
uv run github-repo-analyser octocat/Hello-World
uv run github-repo-analyser https://github.com/octocat/Hello-World --token <your-token>
```

Set `GITHUB_TOKEN` to avoid the unauthenticated rate limit (60 requests/hour).

### Commit history and activity

Add `--history` to also analyse the most recent commits (default 300, change with
`--max-commits`). You get commit counts by month, weekday and hour, the contributors
ranked by commits, and the commits themselves. Weekday and hour counts are in UTC, the
time zone GitHub reports commit dates in.

```bash
uv run github-repo-analyser psf/requests --history --max-commits 500
uv run github-repo-analyser psf/requests --history --grep "fix|bug"     # regex on commit messages
uv run github-repo-analyser psf/requests --history --report requests.md  # or .json
```

`--grep` is case-insensitive and matches anywhere in the full commit message. The
contributor and activity numbers only count the matching commits when it is used.
Each commit page costs one API request, so unauthenticated use is limited by the
60-requests-per-hour rate limit; set `GITHUB_TOKEN` for larger histories.

The command is an entry point defined in `pyproject.toml` that calls
`github_repo_analyser.presentation.cli:main` directly. The GUI entry point calls
`github_repo_analyser.presentation.gui:main`. Both commands use the same `uv run` form.

### Desktop window

```bash
uv run github-repo-analyser-gui
```

A tkinter window: type a repository, optionally a token, and press Enter or **Analyse**.
Tabs show the overview, the commit list with a regex filter, contributors, and bar charts
(commits per month, weekday, hour, and top contributors). **Export report...** saves the
current view as Markdown or JSON. The snapshot uses the same cache as the command line
(the "Use cache" checkbox turns it off).

### Caching

Repository snapshots are cached as JSON in `~/.cache/github-repo-analyser/` for one hour,
so repeat runs don't spend API requests. Options:

```bash
uv run github-repo-analyser octocat/Hello-World --cache-ttl 600     # keep for 10 minutes
uv run github-repo-analyser octocat/Hello-World --no-cache         # always fetch fresh
uv run github-repo-analyser octocat/Hello-World --cache-dir ./cache
```

Failed lookups (e.g. repository not found) are never cached.

### Benchmark: cache vs no cache

```bash
uv run github-repo-analyser-bench psf/requests                # 5 runs per scenario
uv run github-repo-analyser-bench psf/requests --runs 10 --json bench.json
```

It times three ways of fetching the repository snapshot: no cache, a cache miss (empty
cache, so the result is written), and a cache hit (read from disk). It uses a temporary
cache directory, so your real cache is untouched. Each run makes real API requests, so
`--runs` multiplies the rate-limit cost. Commit history is not cached, so it is not measured.

## Development

```bash
uv run pytest
```

## Layout

```
src/github_repo_analyser/
├── domain/          # models and analysers (pure Python, no I/O)
├── application/     # use cases and the ports they need
├── infrastructure/  # GitHub REST API adapter and snapshot cache (wraps the adapter)
└── presentation/    # CLI and composition root
tests/
```

To add an analyser, implement the `RepoAnalyser` protocol in `domain/analysers.py`
and add it to `DEFAULT_ANALYSERS`.
