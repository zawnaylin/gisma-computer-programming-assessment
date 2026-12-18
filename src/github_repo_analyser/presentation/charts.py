"""Presentation layer: horizontal bar charts drawn on a tkinter Canvas. No extra dependencies."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Sequence

ROW_HEIGHT = 24
TOP_MARGIN = 36
LABEL_WIDTH = 170
VALUE_SPACE = 60
MIN_WIDTH = 400
BAR_COLOUR = "#3b82f6"
MAX_LABEL = 24


def draw_bar_chart(canvas: tk.Canvas, title: str, bars: Sequence[tuple[str, int]]) -> None:
    """Redraw ``canvas`` with one labelled horizontal bar per item, scrollable if tall."""
    canvas.delete("all")
    width = max(canvas.winfo_width(), MIN_WIDTH)
    height = TOP_MARGIN + ROW_HEIGHT * max(len(bars), 1) + 12
    canvas.configure(scrollregion=(0, 0, width, height))
    canvas.create_text(12, 16, text=title, anchor="w", font=("Segoe UI", 11, "bold"))

    if not bars:
        canvas.create_text(12, TOP_MARGIN + 12, text="No commits to chart.", anchor="w")
        return

    peak = max(count for _, count in bars) or 1
    bar_space = width - LABEL_WIDTH - VALUE_SPACE
    for index, (label, count) in enumerate(bars):
        y = TOP_MARGIN + index * ROW_HEIGHT
        canvas.create_text(
            LABEL_WIDTH - 8, y + ROW_HEIGHT / 2, text=_shorten(label), anchor="e"
        )
        length = bar_space * count / peak
        if count:
            canvas.create_rectangle(
                LABEL_WIDTH, y + 4, LABEL_WIDTH + length, y + ROW_HEIGHT - 4,
                fill=BAR_COLOUR, outline="",
            )
        canvas.create_text(LABEL_WIDTH + length + 6, y + ROW_HEIGHT / 2, text=str(count), anchor="w")


def _shorten(label: str) -> str:
    return label if len(label) <= MAX_LABEL else label[: MAX_LABEL - 1] + "…"
