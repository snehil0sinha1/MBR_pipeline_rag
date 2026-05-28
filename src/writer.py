"""
src/writer.py — Inject AI commentary into a copy of the source PPT.

For each slide it adds:
  - A commentary strip at the bottom (dark navy background)
  - An anomaly callout bar above it (amber/red depending on severity)
  - A key metrics panel on the right side
  - An executive summary slide inserted after the title slide
"""
from pathlib import Path
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

NAVY  = RGBColor(0x0D,0x1B,0x4B)
TEAL  = RGBColor(0x00,0xC2,0xCB)
WHITE = RGBColor(0xFF,0xFF,0xFF)
RED   = RGBColor(0xC0,0x39,0x2B)
AMBER = RGBColor(0xF3,0x9C,0x12)
GREEN = RGBColor(0x1E,0x84,0x49)
LGREY = RGBColor(0xF0,0xF4,0xFF)
DGREY = RGBColor(0x64,0x74,0x8B)
SEV_COLOR = {"HIGH": RED, "MEDIUM": AMBER, "LOW": GREEN}


def _rect(slide, x, y, w, h, fill, line=None, lw=Pt(0.75)):
    sh = slide.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid(); sh.fill.fore_color.rgb = fill
    if line: sh.line.color.rgb = line; sh.line.width = lw
    else:    sh.line.fill.background()
    return sh


def _txt(slide, text, x, y, w, h, sz=9, bold=False, col=RGBColor(0,0,0),
         align=PP_ALIGN.LEFT, italic=False, bg=None):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if bg: tb.fill.solid(); tb.fill.fore_color.rgb = bg
    else:  tb.fill.background()
    tb.line.fill.background()
    tf = tb.text_frame; tf.word_wrap = True
    p = tf.paragraphs[0]; p.alignment = align
    run = p.add_run(); run.text = text
    run.font.size = Pt(sz); run.font.bold = bold
    run.font.color.rgb = col; run.font.italic = italic
    run.font.name = "Calibri"
    return tb


class PPTWriter:
    def __init__(self, source_pptx):
        self.source = Path(source_pptx)
        self.prs    = Presentation(str(self.source))
        self.W      = self.prs.slide_width  / 914400   # inches
        self.H      = self.prs.slide_height / 914400

    def inject(self, commentary: dict, analysis: dict):
        """Inject commentary into matching slides + insert exec summary slide."""
        slide_coms = {c["title"].lower(): c
                      for c in commentary.get("slide_commentaries", [])}

        # Insert executive summary slide right after title (position 1)
        self._add_exec_summary_slide(
            commentary.get("executive_summary", ""),
            commentary.get("top_anomalies", []),
            analysis,
        )

        # Annotate each existing slide
        for slide in self.prs.slides:
            title = self._slide_title(slide).lower()
            com   = None
            for key, val in slide_coms.items():
                if key[:30] in title or title[:30] in key:
                    com = val
                    break
            if com:
                self._annotate_slide(slide, com, analysis)

    def _annotate_slide(self, slide, com: dict, analysis: dict):
        commentary  = com.get("commentary", "")
        key_metrics = com.get("key_metrics", [])
        anomalies   = com.get("anomalies", [])

        # ── anomaly callout bar ─────────────────────────────────────────────
        if anomalies:
            sev_col = AMBER
            for a in analysis.get("anomalies", []):
                if a["slide"].lower()[:30] in com["title"].lower():
                    sev_col = SEV_COLOR.get(a["severity"], AMBER)
                    break
            _rect(slide, 0, self.H-1.1, self.W, 0.28, sev_col)
            _txt(slide, "⚠  " + "   |   ".join(anomalies[:2]),
                 0.1, self.H-1.08, self.W-0.2, 0.25,
                 sz=8, bold=True, col=RGBColor(0x1A,0x1A,0x1A))

        # ── commentary strip ────────────────────────────────────────────────
        if commentary:
            _rect(slide, 0, self.H-0.82, self.W, 0.72, NAVY)
            _txt(slide, commentary,
                 0.15, self.H-0.80, self.W-3.2, 0.68,
                 sz=8, col=WHITE)

        # ── key metrics panel (bottom-right) ────────────────────────────────
        if key_metrics:
            panel_h = min(0.26*(len(key_metrics)+1), 0.68)
            _rect(slide, self.W-3.0, self.H-0.82, 2.95, panel_h,
                  LGREY, line=RGBColor(0xDD,0xE5,0xF5), lw=Pt(0.75))
            _txt(slide, "📊 Key Metrics",
                 self.W-2.95, self.H-0.80, 2.85, 0.22,
                 sz=7.5, bold=True, col=NAVY)
            for i, line in enumerate(key_metrics[:5]):
                _txt(slide, f"• {line}",
                     self.W-2.95, self.H-0.80+0.24*(i+1), 2.85, 0.22,
                     sz=7, col=DGREY)

    def _add_exec_summary_slide(self, exec_text, top_anomalies, analysis):
        blank = self.prs.slide_layouts[6]
        sl    = self.prs.slides.add_slide(blank)

        # Move to position 1 (after title slide)
        xml_slides = self.prs.slides._sldIdLst
        elems      = list(xml_slides)
        new_elem   = elems[-1]
        xml_slides.remove(new_elem)
        elems[0].addnext(new_elem)

        sl.background.fill.solid()
        sl.background.fill.fore_color.rgb = LGREY

        # Header
        _rect(sl, 0, 0, self.W, 0.72, NAVY)
        _rect(sl, 0, 7.3, self.W, 0.2, TEAL)
        _txt(sl, "Executive Summary — AI-Generated MBR Commentary",
             0.3, 0.02, 10, 0.68, sz=18, bold=True, col=WHITE)
        _txt(sl,
             f"Reporting Month: {analysis.get('reporting_month','')}  |  "
             f"{analysis['summary']['total']} metrics analysed  |  "
             f"Powered by Llama 3.1 + ChromaDB (fully local)",
             0.3, 0.73, 12.7, 0.26, sz=9, italic=True, col=DGREY)

        # Stats row
        stats = [
            (str(analysis["summary"]["total"]), "Metrics Analysed", TEAL),
            (str(analysis["summary"]["high"]),  "HIGH Anomalies",   RED),
            (str(analysis["summary"]["medium"]),"MEDIUM Alerts",    AMBER),
            (str(analysis["summary"]["low"]),   "LOW Flags",        GREEN),
        ]
        for i,(val,lbl,col) in enumerate(stats):
            x = 0.3 + i*3.2
            _rect(sl, x, 1.08, 3.0, 1.1, WHITE,
                  line=col, lw=Pt(1.5))
            _txt(sl, val, x+0.1, 1.12, 2.8, 0.6,
                 sz=28, bold=True, col=col, align=PP_ALIGN.CENTER)
            _txt(sl, lbl, x+0.1, 1.72, 2.8, 0.36,
                 sz=10, col=NAVY, align=PP_ALIGN.CENTER)

        # Executive narrative box
        if exec_text:
            _rect(sl, 0.3, 2.32, 12.7, 0.32, NAVY)
            _txt(sl, "EXECUTIVE NARRATIVE",
                 0.4, 2.34, 12.5, 0.28, sz=10, bold=True, col=WHITE)
            _rect(sl, 0.3, 2.64, 12.7, 1.32,
                  WHITE, line=RGBColor(0xDD,0xE5,0xF5), lw=Pt(0.75))
            _txt(sl, exec_text,
                 0.45, 2.70, 12.3, 1.22, sz=10,
                 col=RGBColor(0x1A,0x1A,0x1A))

        # Top anomalies
        if top_anomalies:
            _rect(sl, 0.3, 4.1, 12.7, 0.32, RED)
            _txt(sl, "⚠  HIGH SEVERITY ANOMALIES REQUIRING ATTENTION",
                 0.4, 4.12, 12.5, 0.28, sz=10, bold=True, col=WHITE)
            for i, anom in enumerate(top_anomalies[:4]):
                y = 4.48 + i*0.50
                _rect(sl, 0.3, y, 12.7, 0.46,
                      RGBColor(0xFD,0xED,0xEC),
                      line=RED, lw=Pt(0.5))
                _txt(sl, f"• {anom}", 0.4, y+0.04, 12.4, 0.40,
                     sz=9, col=RGBColor(0x7B,0x24,0x1C))

    def _slide_title(self, slide) -> str:
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = shape.text_frame.text.strip()
                if t:
                    return t
        return ""

    def save(self, output_path):
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        self.prs.save(str(out))
        print(f"[Writer] Annotated PPT → {out}")
