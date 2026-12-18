"""Presentation layer: a tkinter window. Composition root for the GUI.

The GitHub requests run on a background thread so the window stays responsive. Once
the data has arrived, the regex filter, tables, and charts all work from memory.
"""

from __future__ import annotations

import os
import queue
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from tkinter.scrolledtext import ScrolledText

from github_repo_analyser.application.analyse_history import (
    DEFAULT_MAX_COMMITS,
    CommitHistory,
    FetchCommitHistory,
)
from github_repo_analyser.application.analyse_repository import AnalyseRepository
from github_repo_analyser.domain.errors import RemoteServiceError, RepositoryNotFound
from github_repo_analyser.domain.history import Activity, compile_filter, filter_commits, summarise
from github_repo_analyser.domain.models import AnalysisReport, Commit, RepoRef
from github_repo_analyser.infrastructure.github_gateway import GitHubGateway
from github_repo_analyser.infrastructure.snapshot_cache import CachingGateway, default_cache_dir
from github_repo_analyser.presentation.charts import draw_bar_chart
from github_repo_analyser.presentation.report import (
    json_report,
    markdown_report,
    render_history,
    render_repository,
)

POLL_MS = 100
MIN_COMMITS, MAX_COMMITS = 1, 1000

# chart name -> (Activity attribute to plot, chart title)
CHARTS: dict[str, tuple[str, str]] = {
    "Commits per month": ("by_month", "Commits per month"),
    "Commits by weekday (UTC)": ("by_weekday", "Commits by weekday (UTC)"),
    "Commits by hour (UTC)": ("by_hour", "Commits by hour of day (UTC)"),
    "Top contributors": ("by_author", "Commits per contributor"),
}


class AnalyserApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("GitHub Repo Analyser")
        self.minsize(760, 560)

        self._results: queue.Queue[tuple[str, object]] = queue.Queue()
        self._busy = False
        self._report: AnalysisReport | None = None
        self._history: CommitHistory | None = None
        self._pattern: re.Pattern[str] | None = None
        self._matched: list[Commit] = []
        self._activity: Activity = summarise([])

        self._build_widgets()

    # ----- layout -------------------------------------------------------------

    def _build_widgets(self) -> None:
        form = ttk.Frame(self, padding=10)
        form.pack(fill="x")
        form.columnconfigure(1, weight=1)

        ttk.Label(form, text="Repository:").grid(row=0, column=0, sticky="w")
        self._repo_var = tk.StringVar()
        repo_entry = ttk.Entry(form, textvariable=self._repo_var)
        repo_entry.grid(row=0, column=1, sticky="ew", padx=6)
        repo_entry.bind("<Return>", lambda _event: self._start())
        repo_entry.focus_set()
        self._analyse_button = ttk.Button(form, text="Analyse", command=self._start)
        self._analyse_button.grid(row=0, column=2)

        ttk.Label(form, text="Token (optional):").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self._token_var = tk.StringVar(value=os.environ.get("GITHUB_TOKEN", ""))
        token_entry = ttk.Entry(form, textvariable=self._token_var, show="*")
        token_entry.grid(row=1, column=1, sticky="ew", padx=6, pady=(6, 0))
        token_entry.bind("<Return>", lambda _event: self._start())
        self._use_cache = tk.BooleanVar(value=True)
        ttk.Checkbutton(form, text="Use cache", variable=self._use_cache).grid(
            row=1, column=2, pady=(6, 0)
        )

        ttk.Label(form, text="Commits to fetch:").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self._max_commits_var = tk.StringVar(value=str(DEFAULT_MAX_COMMITS))
        ttk.Spinbox(
            form, from_=MIN_COMMITS, to=MAX_COMMITS, increment=50, width=8,
            textvariable=self._max_commits_var,
        ).grid(row=2, column=1, sticky="w", padx=6, pady=(6, 0))

        self._notebook = ttk.Notebook(self)
        self._notebook.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        self._overview = ScrolledText(
            self._notebook, wrap="none", font=("Consolas", 10), state="disabled"
        )
        self._notebook.add(self._overview, text="Overview")
        self._notebook.add(self._build_commits_tab(), text="Commits")
        self._notebook.add(self._build_contributors_tab(), text="Contributors")
        self._notebook.add(self._build_charts_tab(), text="Charts")

        footer = ttk.Frame(self, padding=(10, 0, 10, 8))
        footer.pack(fill="x")
        self._status_var = tk.StringVar(value="Enter owner/name or a GitHub URL.")
        ttk.Label(footer, textvariable=self._status_var, anchor="w").pack(side="left", fill="x", expand=True)
        self._export_button = ttk.Button(
            footer, text="Export report...", command=self._export, state="disabled"
        )
        self._export_button.pack(side="right")

    def _build_commits_tab(self) -> ttk.Frame:
        frame = ttk.Frame(self._notebook, padding=6)
        bar = ttk.Frame(frame)
        bar.pack(fill="x")
        ttk.Label(bar, text="Regex filter:").pack(side="left")
        self._filter_var = tk.StringVar()
        self._filter_var.trace_add("write", lambda *_args: self._apply_filter())
        ttk.Entry(bar, textvariable=self._filter_var).pack(side="left", fill="x", expand=True, padx=6)
        self._filter_status_var = tk.StringVar()
        ttk.Label(bar, textvariable=self._filter_status_var, foreground="#b91c1c").pack(side="left")

        self._count_var = tk.StringVar()
        ttk.Label(frame, textvariable=self._count_var).pack(anchor="w", pady=4)
        self._commit_tree = _make_tree(
            frame,
            {"date": ("Date", 90), "author": ("Author", 160), "sha": ("SHA", 80), "message": ("Message", 400)},
        )
        return frame

    def _build_contributors_tab(self) -> ttk.Frame:
        frame = ttk.Frame(self._notebook, padding=6)
        self._contributor_tree = _make_tree(
            frame, {"author": ("Author", 260), "commits": ("Commits", 100), "share": ("Share", 100)}
        )
        return frame

    def _build_charts_tab(self) -> ttk.Frame:
        frame = ttk.Frame(self._notebook, padding=6)
        bar = ttk.Frame(frame)
        bar.pack(fill="x")
        ttk.Label(bar, text="Chart:").pack(side="left")
        self._chart_var = tk.StringVar(value=next(iter(CHARTS)))
        chart_box = ttk.Combobox(
            bar, textvariable=self._chart_var, values=list(CHARTS), state="readonly", width=32
        )
        chart_box.pack(side="left", padx=6)
        chart_box.bind("<<ComboboxSelected>>", lambda _event: self._draw_chart())

        container = ttk.Frame(frame)
        container.pack(fill="both", expand=True, pady=(6, 0))
        self._chart = tk.Canvas(container, background="white", highlightthickness=0)
        scroll = ttk.Scrollbar(container, orient="vertical", command=self._chart.yview)
        self._chart.configure(yscrollcommand=scroll.set)
        self._chart.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self._chart.bind("<Configure>", lambda _event: self._draw_chart())
        return frame

    # ----- fetching -----------------------------------------------------------

    def _start(self) -> None:
        if self._busy:
            return
        try:
            ref = RepoRef.parse(self._repo_var.get())
        except ValueError as exc:
            self._status_var.set(f"error: {exc}")
            return
        try:
            max_commits = int(self._max_commits_var.get())
        except ValueError:
            max_commits = 0
        if not MIN_COMMITS <= max_commits <= MAX_COMMITS:
            self._status_var.set(f"error: commits to fetch must be {MIN_COMMITS}-{MAX_COMMITS}")
            return

        self._set_busy(True, f"Analysing {ref.full_name}...")
        token = self._token_var.get().strip() or None
        threading.Thread(
            target=self._fetch,
            args=(ref, token, self._use_cache.get(), max_commits),
            daemon=True,
        ).start()
        self.after(POLL_MS, self._poll)

    def _fetch(self, ref: RepoRef, token: str | None, use_cache: bool, max_commits: int) -> None:
        # Worker thread: report back through the queue and never touch widgets.
        try:
            github = GitHubGateway(token=token)
            snapshots = CachingGateway(github, cache_dir=default_cache_dir()) if use_cache else github
            report = AnalyseRepository(snapshots).run(ref)
            history = FetchCommitHistory(github).run(ref, max_commits)
        except (RepositoryNotFound, RemoteServiceError) as exc:
            self._results.put(("error", str(exc)))
        except Exception as exc:  # keep the window usable whatever goes wrong
            self._results.put(("error", f"unexpected error: {exc}"))
        else:
            self._results.put(("ok", (report, history)))

    def _poll(self) -> None:
        try:
            kind, payload = self._results.get_nowait()
        except queue.Empty:
            self.after(POLL_MS, self._poll)
            return

        self._set_busy(False)
        if kind == "ok":
            self._report, self._history = payload  # type: ignore[misc]
            self._apply_filter()
            self._status_var.set(f"Loaded {self._report.ref.full_name}.")
            self._export_button.configure(state="normal")
        else:
            self._report, self._history, self._matched = None, None, []
            self._overview_text("")
            self._status_var.set(f"error: {payload}")
            self._export_button.configure(state="disabled")

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        self._analyse_button.configure(state="disabled" if busy else "normal")
        if message:
            self._status_var.set(message)

    # ----- filtering and views ------------------------------------------------

    def _apply_filter(self) -> None:
        if self._history is None:
            return
        try:
            self._pattern = compile_filter(self._filter_var.get())
        except re.error as exc:
            # Keep showing the last valid filter while the user is still typing.
            self._filter_status_var.set(f"invalid regex: {exc}")
            return
        self._filter_status_var.set("")
        self._matched = filter_commits(self._history.commits, self._pattern)
        self._refresh_views()

    def _refresh_views(self) -> None:
        if self._report is None or self._history is None:
            return
        self._activity = summarise(self._matched)
        total = len(self._history.commits)
        note = " (limit reached; older commits not fetched)" if self._history.reached_limit else ""
        self._count_var.set(f"Showing {len(self._matched)} of {total} commits{note}")

        self._overview_text(
            render_repository(self._report) + "\n" + render_history(self._history, self._pattern)
        )
        _fill_tree(self._commit_tree, [
            (commit.authored_at.strftime("%Y-%m-%d"), commit.author, commit.sha[:7],
             commit.message.splitlines()[0] if commit.message else "")
            for commit in self._matched
        ])
        share = lambda count: f"{count / self._activity.total * 100:.1f}%" if self._activity.total else "0.0%"
        _fill_tree(self._contributor_tree, [
            (author, count, share(count)) for author, count in self._activity.by_author
        ])
        self._draw_chart()

    def _draw_chart(self) -> None:
        attribute, title = CHARTS[self._chart_var.get()]
        bars = list(getattr(self._activity, attribute))
        draw_bar_chart(self._chart, title, bars)

    def _overview_text(self, text: str) -> None:
        self._overview.configure(state="normal")
        self._overview.delete("1.0", "end")
        self._overview.insert("1.0", text)
        self._overview.configure(state="disabled")

    # ----- export -------------------------------------------------------------

    def _export(self) -> None:
        if self._report is None or self._history is None:
            return
        path_text = filedialog.asksaveasfilename(
            title="Export report",
            defaultextension=".md",
            initialfile=f"{self._report.ref.name}-report.md",
            filetypes=[("Markdown", "*.md"), ("JSON", "*.json"), ("All files", "*.*")],
        )
        if not path_text:
            return
        path = Path(path_text)
        if path.suffix.lower() == ".json":
            text = json_report(self._report, self._history, self._pattern)
        else:
            text = markdown_report(self._report, self._history, self._pattern)
        try:
            path.write_text(text + "\n", encoding="utf-8")
        except OSError as exc:  # Tk would otherwise swallow the exception silently
            self._status_var.set(f"error: could not save report: {exc}")
            return
        self._status_var.set(f"Report saved to {path}")


def _make_tree(parent: tk.Misc, columns: dict[str, tuple[str, int]]) -> ttk.Treeview:
    container = ttk.Frame(parent)
    container.pack(fill="both", expand=True)
    tree = ttk.Treeview(container, columns=list(columns), show="headings")
    for column, (heading, width) in columns.items():
        tree.heading(column, text=heading)
        tree.column(column, width=width, stretch=column == "message")
    scroll = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    return tree


def _fill_tree(tree: ttk.Treeview, rows: list[tuple[object, ...]]) -> None:
    tree.delete(*tree.get_children())
    for row in rows:
        tree.insert("", "end", values=row)


def main() -> int:
    AnalyserApp().mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
