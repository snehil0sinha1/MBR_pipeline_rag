import pytest
from src.analyser import MetricAnalyser, safe_pct, trend_label, anomaly_severity

def make_slide(title, metrics):
    months = ["Apr-24","May-24","Jun-24","Jul-24","Aug-24","Sep-24",
              "Oct-24","Nov-24","Dec-24","Jan-25","Feb-25","Mar-25"]
    return {
        "title": title,
        "metrics": {name: dict(zip(months, vals)) for name, vals in metrics.items()}
    }

# ── safe_pct ──────────────────────────────────────────────────────────────────
def test_safe_pct_basic():      assert safe_pct(110, 100) == pytest.approx(0.10)
def test_safe_pct_negative():   assert safe_pct(90, 100)  == pytest.approx(-0.10)
def test_safe_pct_zero_prior(): assert safe_pct(100, 0)   is None
def test_safe_pct_none():       assert safe_pct(None, 100) is None

# ── trend_label ───────────────────────────────────────────────────────────────
def test_trend_positive_normal():  assert trend_label(0.05, "Total Revenue") == "Improving ↑"
def test_trend_negative_normal():  assert trend_label(-0.05, "Total Revenue") == "Declining ↓"
def test_trend_positive_inverse(): assert trend_label(0.05, "Gross NPA (%)") == "Worsening ↑"
def test_trend_negative_inverse(): assert trend_label(-0.05, "Credit Losses") == "Improving ↓"
def test_trend_stable():           assert trend_label(0.001, "Revenue") == "Stable"

# ── anomaly_severity ─────────────────────────────────────────────────────────
def test_high_anomaly():
    assert anomaly_severity("Fee Income",   -0.15, 185,  None, None) == "HIGH"

def test_medium_anomaly():
    assert anomaly_severity("New Cards",    -0.07, 380,  None, None) == "MEDIUM"

def test_low_anomaly():
    # LOW severity intentionally removed to reduce noise — 3% MoM returns None
    assert anomaly_severity("Active Cards",  0.03, 4200, None, None) is None

def test_no_anomaly():
    assert anomaly_severity("Revenue",       0.01, 1000, None, None) is None

def test_hard_threshold_npa():
    # NPA is stored as 2.18 (not 0.0218) — threshold is >= 2.50
    assert anomaly_severity("Gross NPA (%)", 0.02, 2.60, None, None) == "HIGH"  # above
    assert anomaly_severity("Gross NPA (%)", 0.02, 2.10, None, None) is None    # below

def test_hard_threshold_losses():
    assert anomaly_severity("Credit Losses (INR Cr)", 0.05, 135, None, None) == "HIGH"

def test_z_score_fires():
    # current=150, avg=100, std=10 → z=5.0 → HIGH
    assert anomaly_severity("Spend", 0.04, 150, 100, 10) == "HIGH"

def test_py_series_skipped():
    # PY / Plan / Forecast series should never trigger anomalies
    assert anomaly_severity("PY Spends",         0.20, 8000, None, None) is None
    assert anomaly_severity("Plan / Target",      0.20, 8000, None, None) is None
    assert anomaly_severity("Prior Year Revenue", 0.20, 8000, None, None) is None
    assert anomaly_severity("Forecast",           0.20, 8000, None, None) is None

# ── MetricAnalyser ────────────────────────────────────────────────────────────
def test_analyser_basic():
    slides = [make_slide("Revenue", {
        "Total Revenue (INR Cr)": [950,960,970,980,990,1000,1010,1020,1030,1005,1005,1028]
    })]
    result = MetricAnalyser(slides, "Mar-25").run()
    assert result["reporting_month"] == "Mar-25"
    m = result["metrics"][0]
    assert m["current"]     == 1028
    assert m["prior_month"] == 1005
    assert m["mom_delta"]   == pytest.approx(23)

def test_analyser_detects_anomaly():
    slides = [make_slide("Revenue", {
        "Fee Income": [185,188,190,192,195,197,199,201,203,205,242,198]
    })]
    result = MetricAnalyser(slides, "Mar-25").run()
    assert len(result["anomalies"]) >= 1
    assert result["anomalies"][0]["severity"] == "HIGH"

def test_analyser_skips_single_value():
    slides = [make_slide("Volume", {"Active Cards": {"Mar-25": 4800}})]
    result = MetricAnalyser(slides, "Mar-25").run()
    assert len(result["metrics"]) == 0

def test_analyser_multiple_slides():
    slides = [
        make_slide("Volume",  {"Active Cards": list(range(4200, 4212))}),
        make_slide("Revenue", {"Total Revenue": list(range(950, 962))}),
    ]
    result = MetricAnalyser(slides, "Mar-25").run()
    assert len(result["metrics"]) == 2

def test_anomaly_sort_high_first():
    slides = [make_slide("Test", {
        "Metric A": [100]*11 + [115],   # +15% = HIGH
        "Metric B": [100]*11 + [107],   # +7%  = MEDIUM
    })]
    result = MetricAnalyser(slides, "Mar-25").run()
    sevs   = [a["severity"] for a in result["anomalies"]]
    order  = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    for i in range(len(sevs) - 1):
        assert order[sevs[i]] <= order[sevs[i+1]]

def test_analyser_skips_py_plan_series():
    # PY / Plan series should not appear in anomalies even with big swings
    slides = [make_slide("Spends", {
        "CY Spends":   [8000]*11 + [8200],   # +2.5% — fine
        "PY Spends":   [7000]*11 + [8500],   # +21%  — should be SKIPPED
        "Plan":        [7500]*11 + [9000],   # +20%  — should be SKIPPED
    })]
    result   = MetricAnalyser(slides, "Mar-25").run()
    anom_names = [a["metric"] for a in result["anomalies"]]
    assert "PY Spends" not in anom_names
    assert "Plan"      not in anom_names
