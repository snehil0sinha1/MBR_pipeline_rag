"""
src/analyser.py — MoM/YoY + anomaly detection. No LLM dependency.

Key design decisions:
  - Exclude PY/comparison series from anomaly detection (they're context, not live metrics)
  - Z-score threshold raised to 3.0 to reduce false positives on short series
  - Hard thresholds use the correct scale (percentages stored as-is from parser)
  - MoM threshold only fires on >= 5% (LOW removed to reduce noise)
"""
import statistics
from typing import Optional

# Series name patterns to SKIP for anomaly detection
# These are reference/comparison series, not live metrics
SKIP_ANOMALY_PATTERNS = {
    "py ", "prior year", "plan", "target", "forecast", "trend",
    "py_", "prior_year", "budget", "benchmark"
}

# Metric name patterns where UP = BAD
INVERSE_METRICS = {
    "npa", "dpd", "delinquency", "loss", "fraud",
    "cac", "acquisition cost", "write-off", "dispute", "decline"
}

# Hard policy thresholds — values here match the scale stored by the parser
# (% values stored as 2.18 not 0.0218 when extracted from "2.18%" table cells)
HARD_THRESHOLDS = [
    ("gross npa",     ">=", 2.50),   # stored as 2.18, threshold 2.50
    ("30+ dpd",       ">=", 5.00),
    ("90+ dpd",       ">=", 2.50),
    ("credit losses", ">=", 130),    # INR Cr
    ("fraud rate",    ">=", 0.025),  # stored as % of spends
]

# MoM % thresholds — only MEDIUM and HIGH to reduce noise
ANOMALY_MOM = {"HIGH": 0.10, "MEDIUM": 0.05}


def safe_pct(current, prior) -> Optional[float]:
    if None in (current, prior) or prior == 0:
        return None
    return (current - prior) / abs(prior)


def trend_label(mom_pct: Optional[float], name: str) -> str:
    if mom_pct is None or abs(mom_pct) < 0.005:
        return "Stable"
    is_inv   = any(k in name.lower() for k in INVERSE_METRICS)
    going_up = mom_pct > 0
    if is_inv:
        return "Worsening ↑" if going_up else "Improving ↓"
    return "Improving ↑" if going_up else "Declining ↓"


def should_skip_anomaly(name: str) -> bool:
    """Return True if this series is a reference/comparison — skip anomaly detection."""
    name_lower = name.lower()
    return any(pat in name_lower for pat in SKIP_ANOMALY_PATTERNS)


def anomaly_severity(
    name:        str,
    mom_pct:     Optional[float],
    current:     Optional[float],
    rolling_avg: Optional[float],
    rolling_std: Optional[float],
) -> Optional[str]:
    if should_skip_anomaly(name):
        return None

    # Hard threshold (always HIGH regardless of MoM)
    for pattern, op, limit in HARD_THRESHOLDS:
        if pattern in name.lower() and current is not None:
            if op == ">=" and current >= limit:
                return "HIGH"
            if op == "<=" and current <= limit:
                return "HIGH"

    # Z-score — raised to 3.0 to reduce false positives
    if None not in (rolling_avg, rolling_std, current) and rolling_std > 0:
        z = abs(current - rolling_avg) / rolling_std
        if z >= 3.0: return "HIGH"
        if z >= 2.3: return "MEDIUM"

    # MoM % — no LOW level, keeps the anomaly list clean
    if mom_pct is not None:
        a = abs(mom_pct)
        if a >= ANOMALY_MOM["HIGH"]:   return "HIGH"
        if a >= ANOMALY_MOM["MEDIUM"]: return "MEDIUM"

    return None


class MetricAnalyser:
    def __init__(self, slides: list[dict], reporting_month: str = "Latest"):
        self.slides          = slides
        self.reporting_month = reporting_month

    def run(self) -> dict:
        all_metrics, anomalies = [], []

        for slide in self.slides:
            title   = slide.get("title", "Unknown")
            metrics = slide.get("metrics", {})

            for name, month_series in metrics.items():
                # Support both {month: val} dict and plain list
                if isinstance(month_series, dict):
                    vals = [v for v in month_series.values() if v is not None]
                else:
                    vals = [v for v in month_series if v is not None]

                if len(vals) < 2:
                    continue

                current      = vals[-1]
                prior_month  = vals[-2]
                prior_year   = vals[-13] if len(vals) >= 13 else (
                               vals[0]   if len(vals) >= 12 else None)

                mom_pct   = safe_pct(current, prior_month)
                yoy_pct   = safe_pct(current, prior_year)
                mom_delta = (current - prior_month) if prior_month is not None else None
                yoy_delta = (current - prior_year)  if prior_year  is not None else None

                window      = vals[-7:-1] if len(vals) >= 7 else vals[:-1]
                rolling_avg = statistics.mean(window)   if window         else None
                rolling_std = statistics.stdev(window)  if len(window)>=2 else None

                sev = anomaly_severity(name, mom_pct, current, rolling_avg, rolling_std)

                m = {
                    "name": name, "slide": title,
                    "current": current, "prior_month": prior_month, "prior_year": prior_year,
                    "mom_delta": mom_delta, "mom_pct": mom_pct,
                    "yoy_delta": yoy_delta, "yoy_pct": yoy_pct,
                    "rolling_avg": rolling_avg, "rolling_std": rolling_std,
                    "trend": trend_label(mom_pct, name),
                    "series": vals, "anomaly": sev,
                }
                all_metrics.append(m)

                if sev:
                    sign = "+" if (mom_pct or 0) > 0 else ""
                    anomalies.append({
                        "metric": name, "slide": title, "severity": sev,
                        "current": current, "prior_month": prior_month, "mom_pct": mom_pct,
                        "observation": (
                            f"{name}: {sign}{(mom_pct or 0)*100:.1f}% MoM "
                            f"| Current: {current:,.2f} | Prior: {prior_month:,.2f}"
                        ),
                    })

        anomalies.sort(key=lambda a: {"HIGH":0,"MEDIUM":1,"LOW":2}.get(a["severity"],9))
        return {
            "reporting_month": self.reporting_month,
            "metrics":         all_metrics,
            "anomalies":       anomalies,
            "summary": {
                "total":  len(all_metrics),
                "high":   sum(1 for a in anomalies if a["severity"]=="HIGH"),
                "medium": sum(1 for a in anomalies if a["severity"]=="MEDIUM"),
                "low":    sum(1 for a in anomalies if a["severity"]=="LOW"),
            }
        }
