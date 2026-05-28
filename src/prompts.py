"""
src/prompts.py — All LLM prompts in one place. Tune here.
"""

def fmt_metric(m: dict) -> str:
    mom = f"{m['mom_pct']*100:+.1f}% MoM" if m.get("mom_pct") is not None else "MoM N/A"
    yoy = f"{m['yoy_pct']*100:+.1f}% YoY" if m.get("yoy_pct") is not None else ""
    cur = f"{m['current']:,.2f}"            if m.get("current") is not None else "N/A"
    pri = f"{m['prior_month']:,.2f}"        if m.get("prior_month") is not None else "N/A"
    anom = f" ⚠ {m['anomaly']}"             if m.get("anomaly") else ""
    line = f"  • {m['name']}: Current={cur} | Prior={pri} | {mom}"
    if yoy:  line += f" | {yoy}"
    if anom: line += anom
    return line


def fmt_anomaly(a: dict) -> str:
    return f"  [{a.get('severity','')}] {a.get('observation','')}"


# One worked example injected into every slide prompt.
# Local Llama 3.1 follows JSON format much more reliably with a concrete example.
FEW_SHOT_EXAMPLE = '''
EXAMPLE — how to respond:
Input metrics:
  • Total Revenue: Current=1028.00 | Prior=1005.00 | +2.3% MoM | +12.7% YoY
  • Fee Income: Current=198.00 | Prior=242.00 | -18.2% MoM ⚠ HIGH

Expected output:
{
  "commentary": "Revenue grew ₹23 Cr MoM to ₹1,028 Cr, supported by strong interest income which absorbed a sharp decline in fee income. The 18.2% MoM fall in fee income warrants immediate review — likely linked to waiver campaigns run in Feb-Mar, and the full-year FY25 impact should be reforecast.",
  "key_metrics": [
    "Total Revenue: ₹1,028 Cr (+2.3% MoM, +12.7% YoY)",
    "Fee Income: ₹198 Cr (-18.2% MoM) ⚠ HIGH"
  ],
  "anomalies": ["Fee Income fell ₹44 Cr MoM — waiver campaign impact, reforecast needed"]
}
'''


def build_slide_prompt(slide_title, slide_subtitle, context_text,
                       metrics, anomalies, reporting_month) -> str:
    metrics_block = "\n".join(fmt_metric(m) for m in metrics) or "  No metrics extracted."
    anomaly_block = "\n".join(fmt_anomaly(a) for a in anomalies) or "  None."
    length        = "3-4 sentences" if anomalies else "2 sentences"

    return f"""You are a senior cards business analyst at an Indian bank.
Write MBR commentary for senior leadership (CFO / CEO level).

REPORTING MONTH: {reporting_month}
SLIDE: {slide_title}{f" — {slide_subtitle}" if slide_subtitle else ""}

--- SLIDE CONTENT ---
{context_text[:1500]}

--- PRE-COMPUTED METRICS (use these exact numbers) ---
{metrics_block}

--- ANOMALIES ---
{anomaly_block}

{FEW_SHOT_EXAMPLE}

--- YOUR TASK ---
Write commentary for the slide above following the same JSON format as the example.
Rules:
1. Use ONLY the numbers provided — never invent figures.
2. Explain the WHY behind movements, not just the numbers.
3. Tone: professional, direct, board-level. No bullet points in commentary.
4. Length: {length} for the commentary field.
5. key_metrics: max 5 bullet strings formatted as "Name: value (MoM%, YoY%)".
6. anomalies: one string per flagged item, empty list if none.

Respond with ONLY the JSON object. No preamble, no text outside the braces.
"""


def build_summary_prompt(analysis: dict, slide_commentaries: list) -> str:
    top = sorted(analysis["metrics"],
                 key=lambda m: abs(m.get("mom_pct") or 0), reverse=True)[:6]
    metrics_block = "\n".join(fmt_metric(m) for m in top)
    anomaly_block = "\n".join(
        fmt_anomaly(a) for a in analysis["anomalies"] if a["severity"] in ("HIGH","MEDIUM")
    ) or "  None."
    briefs = "\n".join(
        f"• {c['title']}: {c['commentary'][:120]}..."
        for c in slide_commentaries if c.get("commentary")
    )
    return f"""You are a senior cards analyst writing the Board-level opening summary for an MBR.

REPORTING MONTH: {analysis['reporting_month']}

--- BIGGEST MOVERS ---
{metrics_block}

--- ACTIVE ANOMALIES ---
{anomaly_block}

--- SLIDE HIGHLIGHTS ---
{briefs}

Write a 3-4 sentence executive paragraph that:
1. Starts with overall business health.
2. Highlights 2-3 most significant developments.
3. Calls out the most critical risk.
4. Closes with a forward-looking statement.

Write ONLY the paragraph. No heading, no JSON, no bullet points.
"""
