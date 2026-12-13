"""Chart layout tests: tick steps, point positions and indexing, checked without a browser."""
import pytest

from tracker import charts


def test_nice_step():
    assert charts.nice_step(0.7) == 1
    assert charts.nice_step(13) == 20
    assert charts.nice_step(230) == 250
    assert charts.nice_step(4100) == 5000


def test_line_chart_geometry():
    c = charts.line_chart({"P": [("2026-12-01", 100), ("2026-12-02", 110), ("2026-12-03", 120)]})
    pts = c.lines[0].points
    assert pts[0].x == c.left and pts[-1].x == c.right      # spans the full width
    assert pts[0].y > pts[-1].y                              # rising values go up the screen
    ys = [y for y, _ in c.y_ticks]
    assert min(ys) <= pts[-1].y and max(ys) >= pts[0].y      # ticks cover the data


def test_line_chart_flat_series_and_empty():
    assert charts.line_chart({"P": [("2026-12-01", 5)]}) is None
    c = charts.line_chart({"P": [("2026-12-01", 50), ("2026-12-02", 50)]})
    assert c.lines[0].points[0].y == c.lines[0].points[1].y


def test_indexed_starts_at_100():
    assert charts.indexed([("a", 50), ("b", 55)]) == [("a", 100.0), ("b", pytest.approx(110.0))]
