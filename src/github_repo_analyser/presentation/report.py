"""Presentation layer: turn analysis results into text. Shared by the CLI and the GUI."""

from __future__ import annotations

import json
import re
from typing import Any

from github_repo_analyser.application.analyse_history import CommitHistory
from github_repo_analyser.domain.history import Activity, filter_commits, summarise
from github_repo_analyser.domain.models import AnalysisReport, Commit, RepoRef, Value

BAR_WIDTH = 30
TERMINAL_COMMIT_LIMIT = 20


def format_value(value: Value) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def render_repository(report: AnalysisReport) -> str:
    lines = [f"Analysis of {report.ref.full_name}"]
    for analyser, findings in report.by_analyser().items():
        lines.append("")
        lines.append(f"[{analyser}]")
        for finding in findings:
            lines.append(f"  {finding.metric:<32} {format_value(finding.value)}")
    return "\n".join(lines)


def render_history(history: CommitHistory, pattern: re.Pattern[str] | None) -> str:
    """Plain-text summary for the terminal: counts, top authors, then matching commits."""
    matched = filter_commits(history.commits, pattern)
    activity = summarise(matched)

    lines = ["", "[commits]", f"  {'fetched':<32} {len(history.commits)}"]
    if pattern is not None:
        lines.append(f"  {'filter (case-insensitive)':<32} {pattern.pattern}")
        lines.append(f"  {'matching':<32} {len(matched)}")
    lines.append(f"  {'reached limit (older not shown)':<32} {format_value(history.reached_limit)}")
    lines.extend(_date_range_lines(activity))

    lines.append("")
    lines.append("[contributors]")
    for author, count in activity.by_author[:10]:
        lines.append(f"  {author:<32} {count} ({_share(count, activity.total)})")

    if matched:
        lines.append("")
        lines.append(f"[matching commits] (showing {min(len(matched), TERMINAL_COMMIT_LIMIT)})")
        for commit in matched[:TERMINAL_COMMIT_LIMIT]:
            lines.append(f"  {_date(commit)}  {commit.sha[:7]}  {commit.author[:20]:<20}  "
                         f"{_first_line(commit)}")
    return "\n".join(lines)


def markdown_report(
    report: AnalysisReport | None,
    history: CommitHistory | None,
    pattern: re.Pattern[str] | None,
) -> str:
    lines = [f"# Analysis of {_ref_of(report, history).full_name}", ""]

    if report is not None:
        lines += ["## Repository", "", "| Analyser | Metric | Value |", "| --- | --- | --- |"]
        for finding in report.findings:
            lines.append(f"| {finding.analyser} | {finding.metric} | {format_value(finding.value)} |")
        lines.append("")

    if history is not None:
        matched = filter_commits(history.commits, pattern)
        activity = summarise(matched)
        lines += ["## Commit history", ""]
        lines.append(f"- Commits fetched: {len(history.commits)}")
        if history.reached_limit:
            lines.append(f"- Limit of {history.limit} reached; older commits were not fetched")
        if pattern is not None:
            lines.append(f"- Filter (case-insensitive regex): `{pattern.pattern}`")
            lines.append(f"- Matching commits: {len(matched)}")
        lines += _date_range_lines(activity, prefix="- ")
        lines.append("")

        lines += ["### Activity by month", "", "```"]
        lines += _ascii_bars(activity.by_month) or ["No commits."]
        lines += ["```", "", "### Activity by weekday", "", "```"]
        lines += _ascii_bars(activity.by_weekday) or ["No commits."]
        lines += ["```", "", "### Contributors", "", "| Author | Commits | Share |",
                  "| --- | --- | --- |"]
        for author, count in activity.by_author:
            lines.append(f"| {_escape(author)} | {count} | {_share(count, activity.total)} |")

        lines += ["", "### Commits", "", "| Date | SHA | Author | Message |",
                  "| --- | --- | --- | --- |"]
        for commit in matched:
            lines.append(f"| {_date(commit)} | `{commit.sha[:7]}` | {_escape(commit.author)} "
                         f"| {_escape(_first_line(commit))} |")
        lines.append("")

    return "\n".join(lines)


def json_report(
    report: AnalysisReport | None,
    history: CommitHistory | None,
    pattern: re.Pattern[str] | None,
) -> str:
    data: dict[str, Any] = {"repository": _ref_of(report, history).full_name}
    if report is not None:
        data["findings"] = [
            {"analyser": f.analyser, "metric": f.metric, "value": f.value}
            for f in report.findings
        ]
    if history is not None:
        matched = filter_commits(history.commits, pattern)
        activity = summarise(matched)
        data["history"] = {
            "commits_fetched": len(history.commits),
            "reached_limit": history.reached_limit,
            "filter": pattern.pattern if pattern is not None else None,
            "commits_matched": len(matched),
            "first": _date(activity.first) if activity.first else None,
            "last": _date(activity.last) if activity.last else None,
            "by_author": [{"author": a, "commits": c} for a, c in activity.by_author],
            "by_month": [{"month": m, "commits": c} for m, c in activity.by_month],
            "by_weekday": [{"day": d, "commits": c} for d, c in activity.by_weekday],
            "commits": [
                {"sha": c.sha, "date": _date(c), "author": c.author, "message": c.message}
                for c in matched
            ],
        }
    return json.dumps(data, indent=2)


def _ref_of(report: AnalysisReport | None, history: CommitHistory | None) -> RepoRef:
    if report is not None:
        return report.ref
    if history is not None:
        return history.ref
    raise ValueError("a report needs a repository analysis or a commit history")


def _date_range_lines(activity: Activity, prefix: str = "  ") -> list[str]:
    if activity.first is None or activity.last is None:
        return []
    return [f"{prefix}Date range: {_date(activity.first)} to {_date(activity.last)}"]


def _ascii_bars(items: tuple[tuple[str, int], ...]) -> list[str]:
    peak = max((count for _, count in items), default=0)
    if peak == 0:
        return []
    label_width = max(len(label) for label, _ in items)
    return [
        f"{label:<{label_width}}  {'#' * round(count / peak * BAR_WIDTH):<{BAR_WIDTH}} {count}"
        for label, count in items
    ]


def _share(count: int, total: int) -> str:
    return f"{count / total * 100:.1f}%" if total else "0.0%"


def _date(commit: Commit | None) -> str:
    return commit.authored_at.strftime("%Y-%m-%d") if commit else ""


def _first_line(commit: Commit) -> str:
    return commit.message.splitlines()[0] if commit.message else ""


def _escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")
