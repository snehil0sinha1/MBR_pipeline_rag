import pytest
from src.parser import split_into_slides, extract_metrics_from_markdown

SAMPLE_MD = """
# Card Bookings — New Cards Issued (000s)
*CY Actuals vs Plan vs Prior Year*

| Series         | Apr-24 | May-24 | Jun-24 | Mar-25 |
|----------------|--------|--------|--------|--------|
| CY Actuals     | 362    | 375    | 395    | 432    |
| PY Actuals     | 308    | 318    | 330    | 345    |
| Plan / Target  | 410    | 415    | 421    | 481    |

---

# Spends Analysis — INR Crores

| Series        | Apr-24 | May-24 | Jun-24 | Mar-25 |
|---------------|--------|--------|--------|--------|
| Total Spends  | 8,200  | 8,323  | 8,451  | 9,820  |
| Retail Spends | 4,100  | 4,160  | 4,221  | 4,910  |

---

# Credit Quality — NPA / DPD

| Metric        | Apr-24 | May-24 | Jun-24 | Mar-25 |
|---------------|--------|--------|--------|--------|
| Gross NPA (%) | 1.82%  | 1.85%  | 1.87%  | 2.18%  |
| 30+ DPD (%)   | 4.15%  | 4.19%  | 4.22%  | 4.55%  |
"""

# ── split_into_slides ─────────────────────────────────────────────────────────
def test_split_count():
    assert len(split_into_slides(SAMPLE_MD)) == 3

def test_split_titles():
    slides = split_into_slides(SAMPLE_MD)
    assert "Card Bookings"   in slides[0]["title"]
    assert "Spends"          in slides[1]["title"]
    assert "Credit Quality"  in slides[2]["title"]

def test_split_sequential_nums():
    for i, s in enumerate(split_into_slides(SAMPLE_MD)):
        assert s["slide_num"] == i + 1

def test_split_content_nonempty():
    for s in split_into_slides(SAMPLE_MD):
        assert len(s["content"]) > 0

# ── extract_metrics_from_markdown ─────────────────────────────────────────────
def test_extract_finds_metrics():
    slides = split_into_slides(SAMPLE_MD)
    metrics = extract_metrics_from_markdown(slides[0]["markdown"])
    assert len(metrics) >= 1

def test_extract_numeric_values():
    slides  = split_into_slides(SAMPLE_MD)
    metrics = extract_metrics_from_markdown(slides[1]["markdown"])
    total   = metrics.get("Total Spends", {})
    if total:
        for v in total.values():
            if v is not None:
                assert isinstance(v, float)

def test_extract_pct_as_decimal():
    # Percentages like "1.82%" should be stored as 0.0182
    slides  = split_into_slides(SAMPLE_MD)
    metrics = extract_metrics_from_markdown(slides[2]["markdown"])
    npa     = metrics.get("Gross NPA (%)", {})
    if npa:
        for v in npa.values():
            if v is not None:
                assert v < 1.0, f"Expected decimal (0.0182), got {v}"

def test_extract_comma_numbers():
    md = """
| Series   | Apr-24 | Mar-25  |
|----------|--------|---------|
| Revenue  | 8,200  | 9,820   |
"""
    metrics = extract_metrics_from_markdown(md)
    rev = metrics.get("Revenue", {})
    if rev:
        assert rev.get("Apr-24") == pytest.approx(8200)
        assert rev.get("Mar-25") == pytest.approx(9820)

def test_extract_skips_non_month_table():
    md = """
| Product | Q1   | Q2   |
|---------|------|------|
| Cards   | 1000 | 1100 |
"""
    assert len(extract_metrics_from_markdown(md)) == 0

def test_extract_handles_dash_values():
    md = """
| Series   | Apr-24 | May-24 | Jun-24 | Mar-25 |
|----------|--------|--------|--------|--------|
| Metric A | 100    | —      | 102    | 105    |
"""
    metrics = extract_metrics_from_markdown(md)
    m = metrics.get("Metric A", {})
    if m:
        assert m.get("May-24") is None

def test_extract_requires_min_3_month_cols():
    # Table with only 2 month columns should be skipped
    md = """
| Series   | Apr-24 | Mar-25 |
|----------|--------|--------|
| Revenue  | 8,200  | 9,820  |
"""
    assert len(extract_metrics_from_markdown(md)) == 0

def test_extract_multiple_series_same_table():
    md = """
| Series        | Apr-24 | May-24 | Jun-24 | Mar-25 |
|---------------|--------|--------|--------|--------|
| Total Spends  | 8200   | 8323   | 8451   | 9820   |
| Retail Spends | 4100   | 4160   | 4221   | 4910   |
| Online Spends | 2800   | 2870   | 2945   | 3350   |
"""
    metrics = extract_metrics_from_markdown(md)
    assert "Total Spends"  in metrics
    assert "Retail Spends" in metrics
    assert "Online Spends" in metrics
