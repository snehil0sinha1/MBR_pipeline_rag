"""
src/parser.py
=============
PPT → structured Markdown.

PRIMARY:  LlamaParse (cloud, best quality — needs API key)
FALLBACK: python-pptx direct extraction (fully local, no API needed)

The fallback activates automatically when:
  - LLAMA_CLOUD_API_KEY is not set
  - LlamaParse returns 0 slides
  - Any network/API error occurs
"""

import re, hashlib, traceback
from pathlib import Path

# ── optional LlamaParse ───────────────────────────────────────────────────────
try:
    from llama_parse import LlamaParse
    from llama_index.core import Document
    LLAMA_AVAILABLE = True
except ImportError:
    LLAMA_AVAILABLE = False
    Document = None

# ── python-pptx (always available — in requirements.txt) ─────────────────────
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from src.config import settings


# ═════════════════════════════════════════════════════════════════════════════
# SHARED: slide splitting + metric extraction (used by both paths)
# ═════════════════════════════════════════════════════════════════════════════

def split_into_slides(markdown: str) -> list[dict]:
    """Split LlamaParse output (separated by ---) into per-slide dicts."""
    raw_slides = re.split(r"\n---+\n", markdown)
    slides = []
    for i, raw in enumerate(raw_slides):
        raw = raw.strip()
        if not raw:
            continue
        title_match = re.search(r"^#{1,3}\s+(.+)$", raw, re.MULTILINE)
        title = title_match.group(1).strip() if title_match else f"Slide {i+1}"
        subtitle = ""
        for line in [l for l in raw.split("\n") if l.strip()][1:]:
            if line.startswith("#"):
                subtitle = re.sub(r"^#+\s*", "", line).strip(); break
            elif line.strip() and not line.startswith("|"):
                subtitle = line.strip(); break
        slides.append({
            "slide_num": i + 1, "title": title, "subtitle": subtitle,
            "content": raw, "markdown": raw,
        })
    return slides


def extract_metrics_from_markdown(markdown: str) -> dict:
    """
    Parse Markdown tables with month-labelled columns into:
      { "Total Spends": {"Apr-24": 8200.0, "Mar-25": 9820.0, ...} }
    """
    metrics = {}
    table_re = re.compile(r"(\|.+\|)\n(\|[-| :]+\|)\n((?:\|.+\|\n?)+)", re.MULTILINE)
    month_re = re.compile(
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[-\s]?\d{2}", re.IGNORECASE
    )
    for match in table_re.finditer(markdown):
        header_row = match.group(1)
        body       = match.group(3)
        headers    = [h.strip() for h in header_row.split("|") if h.strip()]
        if len(headers) < 3:
            continue
        month_cols = [(i, h) for i, h in enumerate(headers[1:], 1) if month_re.match(h)]
        if len(month_cols) < 3:
            continue
        for row_line in body.strip().split("\n"):
            cells = [c.strip() for c in row_line.split("|") if c.strip()]
            if not cells or cells[0].startswith("-"):
                continue
            name = cells[0]
            if not name:
                continue
            series = {}
            for col_idx, col_name in month_cols:
                if col_idx < len(cells):
                    raw = cells[col_idx]
                    cleaned = re.sub(r"[₹,\s%]", "", raw)
                    is_pct  = "%" in raw
                    if cleaned in ("—", "-", "", "N/A"):
                        series[col_name] = None; continue
                    try:
                        v = float(cleaned)
                        series[col_name] = v / 100 if is_pct else v
                    except (ValueError, TypeError):
                        series[col_name] = None
            if series:
                metrics[name] = series
    return metrics


def _make_document(slide: dict):
    """Wrap a slide dict in a LlamaIndex Document (if available)."""
    if Document is None:
        return None
    return Document(
        text=slide["markdown"],
        metadata={
            "slide_num": slide["slide_num"],
            "title":     slide["title"],
            "subtitle":  slide.get("subtitle", ""),
            "source":    slide.get("source", "unknown"),
        }
    )


# ═════════════════════════════════════════════════════════════════════════════
# PATH A: LlamaParse (cloud)
# ═════════════════════════════════════════════════════════════════════════════

def _parse_with_llamaparse(pptx_path: Path) -> str:
    """Call LlamaParse and return the full markdown string."""
    parser = LlamaParse(
        api_key=settings.LLAMA_CLOUD_API_KEY,
        result_type="markdown",
        verbose=True,
        language="en",
        parsing_instruction=(
            "This is a Cards business Monthly Business Review PowerPoint. "
            "Each slide contains financial metrics, charts, and tables. "
            "Extract all table data faithfully with exact numbers. "
            "Preserve slide titles as headings. Separate each slide with ---."
        ),
    )
    raw_docs = parser.load_data(str(pptx_path))
    if not raw_docs:
        raise ValueError("LlamaParse returned no documents")
    return "\n\n---\n\n".join(d.text for d in raw_docs)


# ═════════════════════════════════════════════════════════════════════════════
# PATH B: python-pptx fallback (fully local)
# ═════════════════════════════════════════════════════════════════════════════

def _extract_table_as_markdown(shape) -> str:
    """Convert a pptx table shape into a Markdown table string."""
    table = shape.table
    rows  = []
    for i, row in enumerate(table.rows):
        cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
        rows.append("| " + " | ".join(cells) + " |")
        if i == 0:
            rows.append("| " + " | ".join(["---"] * len(cells)) + " |")
    return "\n".join(rows)


def _parse_with_pptx(pptx_path: Path) -> str:
    """
    Fallback: extract text and tables directly from the PPTX using python-pptx.
    Produces Markdown similar to LlamaParse output.
    """
    prs    = Presentation(str(pptx_path))
    parts  = []

    for idx, slide in enumerate(prs.slides):
        slide_parts = []
        title_text  = ""
        tables_md   = []
        text_blocks = []

        for shape in slide.shapes:
            # ── title detection ──────────────────────────────────────────
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    t = para.text.strip()
                    if not t:
                        continue
                    try:
                        sz   = para.runs[0].font.size
                        bold = para.runs[0].font.bold
                        is_title = (sz and sz >= 1200000) or bold  # 16pt+
                    except (IndexError, AttributeError):
                        is_title = False
                    if not title_text and is_title:
                        title_text = t
                    elif t != title_text:
                        text_blocks.append(t)

            # ── tables ───────────────────────────────────────────────────
            if shape.has_table:
                tables_md.append(_extract_table_as_markdown(shape))

        # Build slide markdown
        heading = f"# {title_text}" if title_text else f"# Slide {idx+1}"
        slide_parts.append(heading)

        # Subtitle / description text (non-title, non-table text)
        for t in text_blocks[:3]:
            if len(t) > 5:
                slide_parts.append(f"*{t}*")

        for tbl_md in tables_md:
            slide_parts.append("\n" + tbl_md + "\n")

        parts.append("\n\n".join(slide_parts))

    return "\n\n---\n\n".join(parts)


# ═════════════════════════════════════════════════════════════════════════════
# MAIN PARSER CLASS
# ═════════════════════════════════════════════════════════════════════════════

class PPTParser:
    """
    Parses a .pptx file into structured slide dicts + LlamaIndex Documents.

    Tries LlamaParse first. Falls back to python-pptx if:
      - No API key set
      - LlamaParse returns nothing
      - Any error occurs

    Usage:
        parser = PPTParser()
        documents, slides = parser.parse("MBR.pptx")
    """

    def parse(self, pptx_path) -> tuple[list, list]:
        pptx_path = Path(pptx_path)
        if not pptx_path.exists():
            raise FileNotFoundError(f"File not found: {pptx_path}")

        # ── check cache ──────────────────────────────────────────────────
        cache_path = self._cache_path(pptx_path)
        if cache_path.exists():
            print(f"[Parser] Loading cached Markdown from {cache_path}")
            markdown = cache_path.read_text(encoding="utf-8")
            method   = "cache"
        else:
            markdown, method = self._get_markdown(pptx_path)
            # Save to cache
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(markdown, encoding="utf-8")
            print(f"[Parser] Markdown cached → {cache_path}")

        # ── split into slides ────────────────────────────────────────────
        slides = split_into_slides(markdown)
        if not slides:
            raise ValueError(
                f"No slides extracted from {pptx_path.name}. "
                f"Parsed via {method}. Check the file is a valid .pptx."
            )

        print(f"[Parser] {len(slides)} slides extracted via {method}")

        # ── extract metrics + attach source ─────────────────────────────
        for slide in slides:
            slide["metrics"] = extract_metrics_from_markdown(slide["markdown"])
            slide["source"]  = pptx_path.name

        # ── enrich chart-only slides with native chart data ──────────────
        slides = enrich_slides_with_chart_data(slides, pptx_path)

        # ── build LlamaIndex Documents ───────────────────────────────────
        documents = []
        for slide in slides:
            doc = _make_document(slide)
            if doc:
                documents.append(doc)

        return documents, slides

    def _get_markdown(self, pptx_path: Path) -> tuple[str, str]:
        """
        Try LlamaParse first, fall back to python-pptx.
        Returns (markdown_string, method_used).
        """
        # ── Try LlamaParse ───────────────────────────────────────────────
        if LLAMA_AVAILABLE and settings.LLAMA_CLOUD_API_KEY:
            try:
                print("[Parser] Trying LlamaParse...")
                md = _parse_with_llamaparse(pptx_path)
                # Sanity check — did we actually get content?
                slides = split_into_slides(md)
                if len(slides) > 0:
                    print(f"[Parser] LlamaParse succeeded — {len(slides)} slides found")
                    return md, "LlamaParse"
                else:
                    print("[Parser] LlamaParse returned 0 slides — falling back to python-pptx")
            except Exception as e:
                print(f"[Parser] LlamaParse failed: {e} — falling back to python-pptx")
        else:
            if not settings.LLAMA_CLOUD_API_KEY:
                print("[Parser] No LLAMA_CLOUD_API_KEY set — using python-pptx fallback")
            elif not LLAMA_AVAILABLE:
                print("[Parser] llama-parse not installed — using python-pptx fallback")

        # ── Fall back to python-pptx ─────────────────────────────────────
        print("[Parser] Extracting with python-pptx (local, no API needed)...")
        md = _parse_with_pptx(pptx_path)
        return md, "python-pptx"

    def _cache_path(self, pptx_path: Path) -> Path:
        file_hash = hashlib.md5(pptx_path.read_bytes()).hexdigest()[:8]
        return Path("./data/cache") / f"{pptx_path.stem}_{file_hash}.md"

    def clear_cache(self, pptx_path=None):
        """Delete cached markdown to force re-parse."""
        if pptx_path:
            p = self._cache_path(Path(pptx_path))
            if p.exists():
                p.unlink()
                print(f"[Parser] Cache cleared: {p}")
        else:
            import shutil
            shutil.rmtree("./data/cache", ignore_errors=True)
            print("[Parser] All cache cleared")


# ═════════════════════════════════════════════════════════════════════════════
# CHART DATA EXTRACTION (appended to parser.py)
# Reads embedded chart data from native PPT chart shapes
# ═════════════════════════════════════════════════════════════════════════════

def extract_chart_data_from_pptx(pptx_path) -> dict:
    """
    Reads native chart data directly from PPT chart shapes.
    Returns { slide_title: { series_name: [val, val, ...] } }

    How it works:
      Each PPT chart embeds a mini Excel workbook in the .pptx zip.
      python-pptx exposes chart.series with .name and .values.
      We pair each series with the category labels (months) to build
      the same dict structure as extract_metrics_from_markdown().
    """
    from pptx import Presentation
    from pptx.enum.chart import XL_CHART_TYPE

    prs     = Presentation(str(pptx_path))
    results = {}

    month_re = re.compile(
        r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[-\s]?\d{2}", re.IGNORECASE
    )

    for idx, slide in enumerate(prs.slides):
        # Get slide title
        title = ""
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = shape.text_frame.text.strip()
                if t: title = t; break
        if not title:
            title = f"Slide {idx+1}"

        slide_metrics = {}

        for shape in slide.shapes:
            if not shape.has_chart:
                continue
            try:
                chart = shape.chart
                # Get category labels (usually months)
                cats = []
                try:
                    cats = [str(c) for c in chart.plots[0].series[0].data_labels
                            if c] if False else []  # placeholder
                    # Proper way:
                    plot = chart.plots[0]
                    if hasattr(plot, 'series') and plot.series:
                        ser0 = plot.series[0]
                        if hasattr(ser0, 'data_labels'):
                            pass
                    # Get categories from chart XML
                    from pptx.oxml.ns import qn
                    from lxml import etree
                    chart_xml = chart._element
                    # Try to get category strings
                    str_refs = chart_xml.findall(
                        f'.//{{{chart._element.nsmap.get("c","http://schemas.openxmlformats.org/drawingml/2006/chart")}}}cat'
                        f'//{{{chart._element.nsmap.get("c","http://schemas.openxmlformats.org/drawingml/2006/chart")}}}v'
                    )
                    cats = [e.text for e in str_refs if e.text] if str_refs else []
                except Exception:
                    cats = []

                # Check if categories look like months
                month_cats = [c for c in cats if month_re.match(str(c))]
                use_month_cats = len(month_cats) >= 3

                for series in chart.series:
                    try:
                        sname  = series.name or f"Series {len(slide_metrics)+1}"
                        values = list(series.values)
                        if not values or all(v is None for v in values):
                            continue
                        if use_month_cats and len(month_cats) == len(values):
                            # Map month labels to values
                            slide_metrics[sname] = dict(zip(month_cats, values))
                        elif len(values) >= 3:
                            # No month labels — use generic month list
                            generic_months = [
                                "Apr-24","May-24","Jun-24","Jul-24","Aug-24","Sep-24",
                                "Oct-24","Nov-24","Dec-24","Jan-25","Feb-25","Mar-25"
                            ]
                            slide_metrics[sname] = dict(
                                zip(generic_months[:len(values)], values)
                            )
                    except Exception:
                        continue
            except Exception:
                continue

        if slide_metrics:
            results[title] = slide_metrics

    return results


def enrich_slides_with_chart_data(slides: list[dict], pptx_path) -> list[dict]:
    """
    For slides that have 0 metrics (chart-only slides), try to extract
    chart data directly from the PPT and merge it in.
    """
    try:
        chart_data = extract_chart_data_from_pptx(pptx_path)
    except Exception as e:
        print(f"[Parser] Chart extraction failed: {e}")
        return slides

    enriched = 0
    for slide in slides:
        title = slide.get("title", "")
        if len(slide.get("metrics", {})) == 0:
            # Try to find matching chart data
            for chart_title, metrics in chart_data.items():
                if title[:30].lower() in chart_title[:30].lower() or \
                   chart_title[:30].lower() in title[:30].lower():
                    slide["metrics"] = metrics
                    enriched += 1
                    break

    if enriched:
        print(f"[Parser] Enriched {enriched} chart-only slides with native chart data")
    return slides
