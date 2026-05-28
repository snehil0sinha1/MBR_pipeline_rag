"""
main.py — MBR RAG Pipeline entry point.

Usage:
    python main.py --input data/Cards_MBR_Final.pptx --month "Mar-25"
    python main.py --input data/Cards_MBR_Final.pptx --reindex
    python main.py --input data/Cards_MBR_Final.pptx --qa-only
"""
import argparse, sys
from pathlib import Path
from datetime import datetime

from rich.console import Console
from rich.panel   import Panel
from rich.table   import Table
from rich.progress import Progress, SpinnerColumn, TextColumn

from src.config      import settings
from src.parser      import PPTParser
from src.vectorstore import VectorStore
from src.analyser    import MetricAnalyser
from src.rag_engine  import RAGEngine
from src.writer      import PPTWriter
from src.reporter    import ReportWriter

console = Console()


def print_banner():
    console.print(Panel.fit(
        "[bold cyan]MBR RAG Automation Pipeline[/bold cyan]\n"
        "[dim]LlamaParse → ChromaDB → Llama 3 → Annotated PPT + Word Report[/dim]",
        border_style="cyan", padding=(1,4)
    ))


def print_analysis(analysis):
    t = Table(border_style="dim")
    t.add_column("", style="cyan"); t.add_column("", style="white")
    t.add_row("Reporting Month", analysis["reporting_month"])
    t.add_row("Total Metrics",   str(analysis["summary"]["total"]))
    t.add_row("HIGH Anomalies",  f"[red]{analysis['summary']['high']}[/red]")
    t.add_row("MEDIUM Alerts",   f"[yellow]{analysis['summary']['medium']}[/yellow]")
    t.add_row("LOW Flags",       f"[green]{analysis['summary']['low']}[/green]")
    console.print(t)
    for a in analysis["anomalies"][:5]:
        sty = {"HIGH":"red","MEDIUM":"yellow","LOW":"green"}.get(a["severity"],"white")
        console.print(f"  [{sty}]⚠ {a['severity']:6}[/{sty}]  "
                      f"[cyan]{a['metric'][:35]:35}[/cyan]  {a['observation'][:60]}")


def run_qa(engine):
    console.print(Panel.fit(
        "[bold cyan]Interactive Q&A[/bold cyan]\n"
        "Ask anything about the MBR. Type [bold]exit[/bold] to quit.",
        border_style="cyan"
    ))
    while True:
        try:
            q = console.input("\n[bold cyan]Question:[/bold cyan] ").strip()
        except (KeyboardInterrupt, EOFError):
            break
        if q.lower() in ("exit","quit","q"):
            break
        if not q:
            continue
        with console.status("[cyan]Thinking..."):
            answer = engine.query_interactive(q)
        console.print(Panel(answer, title="[green]Answer[/green]", border_style="green"))


def parse_args():
    p = argparse.ArgumentParser(description="Cards MBR RAG Pipeline")
    p.add_argument("--input",    required=True, help="Path to input .pptx")
    p.add_argument("--month",    default="",    help="Reporting month e.g. Mar-25")
    p.add_argument("--output",   default="",    help="Output directory")
    p.add_argument("--reindex",  action="store_true", help="Force re-embed PPT")
    p.add_argument("--qa",       action="store_true", help="Launch Q&A after pipeline")
    p.add_argument("--qa-only",  action="store_true", help="Q&A only (index must exist)")
    return p.parse_args()


def main():
    args       = parse_args()
    print_banner()
    input_path = Path(args.input)
    output_dir = Path(args.output or settings.OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp  = datetime.now().strftime("%Y%m%d_%H%M%S")

    # ── validate ──────────────────────────────────────────────────────────
    try:
        settings.validate()
    except EnvironmentError as e:
        console.print(f"[red]{e}[/red]"); sys.exit(1)

    if not input_path.exists():
        console.print(f"[red]File not found: {input_path}[/red]"); sys.exit(1)

    # ── init vector store ─────────────────────────────────────────────────
    console.rule("[bold]Initialising Ollama + ChromaDB")
    vs = VectorStore()
    console.print(f"[green]✓[/green] ChromaDB ready — {vs.collection_size()} chunks stored")

    # ── Q&A only ─────────────────────────────────────────────────────────
    if args.qa_only:
        if vs.collection_size() == 0:
            console.print("[red]Nothing indexed yet. Run without --qa-only first.[/red]")
            sys.exit(1)
        vs.load_existing()
        run_qa(RAGEngine(vs))
        return

    # ── STEP 1: Parse ─────────────────────────────────────────────────────
    console.rule("[bold]Step 1 / 6 — LlamaParse: PPT → Markdown")
    with console.status("[cyan]Parsing with LlamaParse (30-60s on first run)..."):
        parser            = PPTParser()
        documents, slides = parser.parse(input_path)
    console.print(f"[green]✓[/green] {len(slides)} slides parsed")
    for s in slides[:4]:
        console.print(f"   Slide {s['slide_num']:2}: [cyan]{s['title'][:55]}[/cyan]  "
                      f"({len(s['metrics'])} metrics)")
    if len(slides) > 4:
        console.print(f"   ... +{len(slides)-4} more")

    # ── STEP 2: Index ─────────────────────────────────────────────────────
    console.rule("[bold]Step 2 / 6 — ChromaDB: Embed + Index")
    with console.status("[cyan]Embedding with nomic-embed-text..."):
        vs.index_documents(documents, force_reindex=args.reindex)
    console.print(f"[green]✓[/green] {vs.collection_size()} chunks in ChromaDB")

    # ── STEP 3: Analyse ───────────────────────────────────────────────────
    console.rule("[bold]Step 3 / 6 — Analyser: MoM / YoY / Anomalies")
    analysis = MetricAnalyser(slides, args.month or input_path.stem).run()
    print_analysis(analysis)

    # ── STEP 4: Commentary ────────────────────────────────────────────────
    console.rule("[bold]Step 4 / 6 — Llama 3: Generate Commentary")
    console.print(f"[dim]Generating commentary for {len(slides)} slides. "
                  f"~1-3 min per slide on CPU.[/dim]")
    vs.load_existing()
    engine = RAGEngine(vs)

    with Progress(SpinnerColumn(), TextColumn("[cyan]{task.description}"),
                  console=console) as prog:
        task = prog.add_task(f"Processing slides...", total=len(slides))
        commentary = engine.generate_all(
            slides, analysis,
            progress_callback=prog.advance,
            task_id=task,
        )
    console.print(f"[green]✓[/green] Commentary for "
                  f"{len(commentary['slide_commentaries'])} slides")

    # ── STEP 5: Write PPT ─────────────────────────────────────────────────
    console.rule("[bold]Step 5 / 6 — Write Annotated PPT")
    ppt_out = output_dir / f"MBR_Annotated_{timestamp}.pptx"
    writer  = PPTWriter(input_path)
    writer.inject(commentary, analysis)
    writer.save(ppt_out)
    console.print(f"[green]✓[/green] [bold]{ppt_out}[/bold]")

    # ── STEP 6: Write Report ──────────────────────────────────────────────
    console.rule("[bold]Step 6 / 6 — Write Word Report")
    report_out = output_dir / f"MBR_Report_{timestamp}.docx"
    ReportWriter(analysis, commentary, args.month or "").write(report_out)
    console.print(f"[green]✓[/green] [bold]{report_out}[/bold]")

    # ── Done ─────────────────────────────────────────────────────────────
    console.print(Panel.fit(
        f"[bold green]✅ Pipeline Complete![/bold green]\n\n"
        f"📊 Annotated PPT  : {ppt_out}\n"
        f"📄 Summary Report : {report_out}\n\n"
        f"[dim]Tip: run with --qa to ask questions about the MBR[/dim]",
        border_style="green", padding=(1,3)
    ))

    if args.qa:
        run_qa(engine)


if __name__ == "__main__":
    main()
