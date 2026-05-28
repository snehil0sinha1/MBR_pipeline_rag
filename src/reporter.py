"""
src/reporter.py — Generate a Word (.docx) summary report.
Sections: cover, executive summary, anomaly table, slide commentary, full metrics table.
"""
from pathlib import Path
from datetime import datetime
from docx import Document
from docx.shared import Pt, RGBColor, Inches, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

SEV_BG   = {"HIGH":"FADBD8","MEDIUM":"FEF9E7","LOW":"D5F5E3"}
SEV_TEXT = {"HIGH":"C0392B","MEDIUM":"D4AC0D","LOW":"1E8449"}


def _cell_bg(cell, hex_color):
    tc   = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd  = OxmlElement("w:shd")
    shd.set(qn("w:val"),  "clear")
    shd.set(qn("w:color"),"auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def _cell_txt(cell, text, bold=False, sz=10, color=None,
              align=WD_ALIGN_PARAGRAPH.LEFT):
    cell.text = ""
    p = cell.paragraphs[0]; p.alignment = align
    run = p.add_run(text)
    run.bold = bold; run.font.size = Pt(sz)
    if color:
        run.font.color.rgb = RGBColor(*bytes.fromhex(color))


class ReportWriter:
    def __init__(self, analysis, commentary, reporting_month=""):
        self.analysis   = analysis
        self.commentary = commentary
        self.month      = reporting_month or analysis.get("reporting_month","")
        self.doc        = Document()
        for section in self.doc.sections:
            section.top_margin = section.bottom_margin = Cm(2.0)
            section.left_margin = section.right_margin  = Cm(2.5)

    def write(self, output_path):
        self._cover()
        self._exec_summary()
        self._anomaly_table()
        self._slide_sections()
        self._metrics_table()
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(out))
        print(f"[Reporter] Word report → {out}")

    # ── cover ──────────────────────────────────────────────────────────────
    def _cover(self):
        d = self.doc
        d.add_paragraph(); d.add_paragraph()
        p = d.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run("CARDS BUSINESS — MONTHLY BUSINESS REVIEW")
        r.bold = True; r.font.size = Pt(20)
        r.font.color.rgb = RGBColor(0x0D,0x1B,0x4B)

        p2 = d.add_paragraph(); p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r2 = p2.add_run(f"Period: {self.month}  |  AI Commentary via Llama 3.1 + ChromaDB")
        r2.font.size = Pt(12); r2.font.color.rgb = RGBColor(0x00,0xC2,0xCB)

        d.add_paragraph()
        p3 = d.add_paragraph(); p3.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r3 = p3.add_run(
            f"Generated: {datetime.now().strftime('%d %b %Y %H:%M')}  |  "
            f"{self.analysis['summary']['total']} metrics  |  Fully local — no data sent externally"
        )
        r3.italic = True; r3.font.size = Pt(9)
        r3.font.color.rgb = RGBColor(0x64,0x74,0x8B)
        d.add_page_break()

    # ── exec summary ───────────────────────────────────────────────────────
    def _exec_summary(self):
        d = self.doc
        h = d.add_heading("Executive Summary", level=1)
        h.runs[0].font.color.rgb = RGBColor(0x0D,0x1B,0x4B)

        s = self.analysis["summary"]
        tbl = d.add_table(rows=2, cols=4); tbl.style = "Table Grid"
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        headers = ["Metrics Analysed","HIGH Anomalies","MEDIUM Alerts","LOW Flags"]
        values  = [s["total"], s["high"], s["medium"], s["low"]]
        for i,(hdr,val) in enumerate(zip(headers,values)):
            _cell_bg(tbl.rows[0].cells[i],"0D1B4B")
            _cell_txt(tbl.rows[0].cells[i], hdr, bold=True, sz=9,
                      color="FFFFFF", align=WD_ALIGN_PARAGRAPH.CENTER)
            _cell_txt(tbl.rows[1].cells[i], str(val), bold=True, sz=14,
                      align=WD_ALIGN_PARAGRAPH.CENTER)
        d.add_paragraph()

        exec_text = self.commentary.get("executive_summary","")
        if exec_text:
            p = d.add_paragraph()
            p.add_run(exec_text).font.size = Pt(10.5)
        d.add_paragraph()

    # ── anomaly table ──────────────────────────────────────────────────────
    def _anomaly_table(self):
        d = self.doc
        h = d.add_heading("Anomaly Flags", level=1)
        h.runs[0].font.color.rgb = RGBColor(0x0D,0x1B,0x4B)
        anomalies = self.analysis.get("anomalies",[])
        if not anomalies:
            d.add_paragraph("No anomalies detected."); return

        cols = ["Severity","Metric","Slide","Current","MoM %","Observation"]
        tbl  = d.add_table(rows=1, cols=len(cols)); tbl.style = "Table Grid"
        for i,col in enumerate(cols):
            _cell_bg(tbl.rows[0].cells[i],"0D1B4B")
            _cell_txt(tbl.rows[0].cells[i], col, bold=True, sz=9,
                      color="FFFFFF", align=WD_ALIGN_PARAGRAPH.CENTER)

        for a in anomalies:
            row  = tbl.add_row()
            sev  = a.get("severity","")
            bg   = SEV_BG.get(sev,"FFFFFF")
            tc   = SEV_TEXT.get(sev,"000000")
            mom  = a.get("mom_pct")
            sign = "+" if (mom or 0)>0 else ""
            mom_s= f"{sign}{(mom or 0)*100:.1f}%" if mom is not None else "N/A"
            data = [sev, a.get("metric","")[:30], a.get("slide","")[:25],
                    f"{a.get('current',0):,.2f}", mom_s,
                    a.get("observation","")[:80]]
            for i,(text,bold,color) in enumerate(zip(
                data,
                [True,False,False,False,True,False],
                [tc,"000000","000000","000000",tc,"333333"]
            )):
                _cell_bg(row.cells[i], bg)
                _cell_txt(row.cells[i], text, bold=bold, sz=9, color=color)
        d.add_paragraph()

    # ── slide sections ─────────────────────────────────────────────────────
    def _slide_sections(self):
        d = self.doc
        h = d.add_heading("Slide-by-Slide Commentary", level=1)
        h.runs[0].font.color.rgb = RGBColor(0x0D,0x1B,0x4B)
        for com in self.commentary.get("slide_commentaries",[]):
            sh = d.add_heading(com.get("title",""), level=2)
            sh.runs[0].font.color.rgb = RGBColor(0x00,0xC2,0xCB)
            if com.get("commentary"):
                d.add_paragraph(com["commentary"])
            if com.get("key_metrics"):
                p = d.add_paragraph("Key Metrics:")
                p.runs[0].bold = True
                for line in com["key_metrics"]:
                    d.add_paragraph(line, style="List Bullet")
            if com.get("anomalies"):
                p = d.add_paragraph("Anomalies:")
                p.runs[0].bold = True
                p.runs[0].font.color.rgb = RGBColor(0xC0,0x39,0x2B)
                for a in com["anomalies"]:
                    d.add_paragraph(f"⚠  {a}", style="List Bullet")
            d.add_paragraph()

    # ── full metrics table ─────────────────────────────────────────────────
    def _metrics_table(self):
        d = self.doc
        d.add_page_break()
        h = d.add_heading("Full Metrics Summary", level=1)
        h.runs[0].font.color.rgb = RGBColor(0x0D,0x1B,0x4B)
        metrics = self.analysis.get("metrics",[])
        if not metrics:
            d.add_paragraph("No metrics."); return

        cols = ["Metric","Slide","Current","Prior Mth","MoM Δ","MoM %","YoY %","Trend","Flag"]
        tbl  = d.add_table(rows=1, cols=len(cols)); tbl.style = "Table Grid"
        for i,col in enumerate(cols):
            _cell_bg(tbl.rows[0].cells[i],"0D1B4B")
            _cell_txt(tbl.rows[0].cells[i], col, bold=True, sz=8,
                      color="FFFFFF", align=WD_ALIGN_PARAGRAPH.CENTER)

        def fmt(v, pct=False):
            if v is None: return "—"
            if pct: return f"{'+'if v>0 else ''}{v*100:.1f}%"
            return f"{v:,.2f}"

        for m in metrics:
            row = tbl.add_row()
            sev = m.get("anomaly") or ""
            bg  = SEV_BG.get(sev,"FFFFFF") if sev else "FFFFFF"
            data = [
                m.get("name","")[:30], m.get("slide","")[:20],
                fmt(m.get("current")), fmt(m.get("prior_month")),
                fmt(m.get("mom_delta")), fmt(m.get("mom_pct"),True),
                fmt(m.get("yoy_pct"),True), m.get("trend",""), sev
            ]
            for i,text in enumerate(data):
                _cell_bg(row.cells[i], bg)
                color = SEV_TEXT.get(sev,"000000") if (i==8 and sev) else "000000"
                _cell_txt(row.cells[i], text, bold=(i==8 and bool(sev)),
                          sz=8, color=color)
