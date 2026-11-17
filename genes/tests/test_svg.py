"""Unit tests for the server-drawn gene map (genes/svg.py)."""
import re

import pytest

from genes import svg


def polygons(html):
    return re.findall(r'<polygon class="([^"]*)" points="([^"]*)">', str(html))


def xs(points):
    return [float(p.split(",")[0]) for p in points.split()]


@pytest.mark.parametrize("length,step", [(100, 20), (1_000, 200), (5_000, 1_000),
                                         (240_872, 50_000), (1, 1)])
def test_nice_step(length, step):
    assert svg.nice_step(length) == step


def test_tick_labels():
    assert svg.tick_label(0, 1000) == "0 kb"
    assert svg.tick_label(5000, 1000) == "5 kb"
    assert svg.tick_label(200, 100) == "200 bp"


def test_genes_are_drawn_to_scale_and_point_by_strand():
    genes = [{"gene_no": 1, "start": 1, "end": 500, "fwd_strand": True, "kegg": ["K00001"]},
             {"gene_no": 2, "start": 501, "end": 1000, "fwd_strand": False}]
    html = svg.gene_map(1000, genes, href=lambda g: f"/c/{g['gene_no']}/")
    (cls1, fwd), (cls2, rev) = polygons(html)
    inner = svg.WIDTH - 2 * svg.MARGIN
    assert min(xs(fwd)) == pytest.approx(svg.MARGIN)
    assert max(xs(fwd)) == pytest.approx(svg.MARGIN + inner / 2, abs=0.1)
    assert max(xs(rev)) == pytest.approx(svg.MARGIN + inner, abs=0.1)
    # forward arrow: tip (the middle point) is the rightmost; reverse: leftmost
    assert xs(fwd)[2] == max(xs(fwd))
    assert xs(rev)[0] == min(xs(rev))
    assert cls1 == "gene annotated" and cls2 == "gene"
    assert 'href="/c/1/"' in html and 'href="/c/2/"' in html


def test_tooltip_is_escaped():
    genes = [{"gene_no": 1, "start": 1, "end": 9, "fwd_strand": True,
              "eggnog_desc": "<script>x</script>"}]
    html = str(svg.gene_map(10, genes))
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_contig_without_genes():
    html = str(svg.gene_map(1234, []))
    assert html.startswith("<svg") and html.endswith("</svg>")
    assert not polygons(html)
