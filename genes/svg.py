"""Small server-drawn SVG figures (no JavaScript library).

``gene_map`` draws a contig to scale with its genes as arrows: forward-strand
genes on the upper track pointing right, reverse-strand genes on the lower
track pointing left. Each arrow links to its gene cluster and has a tooltip.
Colours come from CSS classes (genes/static/genes/style.css).
"""
from __future__ import annotations

import math
from typing import Callable, Sequence

from django.utils.html import format_html
from django.utils.safestring import SafeString, mark_safe

WIDTH = 1000          # viewBox width; the SVG scales to its container
MARGIN = 20
TRACK_HEIGHT = 16     # arrow body height
HEAD = 8              # arrow head length (shrinks for short genes)
TOP = 8               # y of the forward track
AXIS_GAP = 10


def nice_step(length: int, target_ticks: int = 8) -> int:
    """A 1/2/5 x 10^k tick step giving about ``target_ticks`` ticks."""
    if length <= 0:
        return 1
    raw = length / target_ticks
    magnitude = 10 ** math.floor(math.log10(raw)) if raw >= 1 else 1
    for factor in (1, 2, 5, 10):
        step = factor * magnitude
        if step >= raw:
            return max(int(step), 1)
    return int(10 * magnitude)


def tick_label(pos: int, step: int) -> str:
    if step >= 1000:
        return f"{pos / 1000:g} kb"
    return f"{pos:,} bp" if pos else "0"


def arrow_points(x1: float, x2: float, y: float, forward: bool) -> str:
    """Polygon points for an arrow from x1 to x2 (x1 < x2) with its tip at the 3' end."""
    head = min(HEAD, x2 - x1)
    top, mid, bottom = y, y + TRACK_HEIGHT / 2, y + TRACK_HEIGHT
    if forward:
        neck = x2 - head
        pts = [(x1, top), (neck, top), (x2, mid), (neck, bottom), (x1, bottom)]
    else:
        neck = x1 + head
        pts = [(x1, mid), (neck, top), (x2, top), (x2, bottom), (neck, bottom)]
    return " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)


def gene_map(length: int, genes: Sequence[dict],
             href: Callable[[dict], str] | None = None) -> SafeString:
    """SVG map of a contig of ``length`` bp.

    ``genes``: dicts with ``gene_no``, ``start``, ``end`` (1-based, inclusive),
    ``fwd_strand`` and optionally ``eggnog_desc``, ``kegg`` and ``is_rep``.
    ``href(gene)`` gives each arrow's link (e.g. its cluster page).
    """
    length = max(int(length or 0), 1)
    inner = WIDTH - 2 * MARGIN
    scale = inner / length

    def x(pos):
        return MARGIN + (pos - 1) * scale

    rev_y = TOP + TRACK_HEIGHT + 4
    axis_y = rev_y + TRACK_HEIGHT + AXIS_GAP
    height = axis_y + 22
    parts = [format_html(
        '<svg class="gene-map" viewBox="0 0 {} {}" width="100%" role="img" '
        'aria-label="Gene map: {} genes on {} bp">', WIDTH, height, len(genes), f"{length:,}")]
    # the contig, and the scale
    parts.append(format_html('<line class="contig" x1="{}" y1="{}" x2="{}" y2="{}"/>',
                             MARGIN, rev_y - 2, f"{x(length + 1):.1f}", rev_y - 2))
    parts.append(format_html('<line class="axis" x1="{}" y1="{}" x2="{}" y2="{}"/>',
                             MARGIN, axis_y, f"{x(length + 1):.1f}", axis_y))
    step = nice_step(length)
    for pos in range(0, length + 1, step):
        tx = f"{MARGIN + pos * scale:.1f}"
        parts.append(format_html(
            '<line class="tick" x1="{}" y1="{}" x2="{}" y2="{}"/>'
            '<text class="tick-label" x="{}" y="{}">{}</text>',
            tx, axis_y, tx, axis_y + 4, tx, axis_y + 16, tick_label(pos, step)))
    # the genes
    for gene in genes:
        start, end = sorted((int(gene["start"]), int(gene["end"])))
        forward = bool(gene["fwd_strand"])
        x1, x2 = x(start), max(x(end + 1), x(start) + 1)
        y = TOP if forward else rev_y
        classes = ["gene"]
        if gene.get("eggnog_desc") or gene.get("kegg"):
            classes.append("annotated")
        tooltip = (f"Gene {gene['gene_no']}: {start:,}-{end:,} "
                   f"({'+' if forward else '-'})")
        if gene.get("is_rep"):
            tooltip += ", its cluster's rep"
        if gene.get("eggnog_desc"):
            tooltip += f"\n{gene['eggnog_desc']}"
        arrow = format_html('<polygon class="{}" points="{}"><title>{}</title></polygon>',
                            " ".join(classes), arrow_points(x1, x2, y, forward), tooltip)
        link = href(gene) if href else ""
        parts.append(format_html('<a href="{}">{}</a>', link, arrow) if link else arrow)
    parts.append(mark_safe("</svg>"))
    return mark_safe("".join(str(p) for p in parts))


__all__ = ["gene_map", "nice_step", "arrow_points", "tick_label"]
