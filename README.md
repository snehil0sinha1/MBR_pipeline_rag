# MBR RAG Automation Pipeline

**LlamaParse → ChromaDB → Llama 3 (Ollama) → Annotated PPT + Word Report**

Fully local. No data leaves your machine. No per-query API costs after setup.

---

## Architecture

```
Input PPT
    │
    ▼
┌─────────────┐
│ LlamaParse  │  PPT → structured Markdown per slide
│ (cloud API) │  Understands tables, charts, layout
└──────┬──────┘
       │ Markdown docs
       ▼
┌─────────────────┐
│ nomic-embed-text│  Local embeddings via Ollama
│ (Ollama)        │  768-dim, fast on CPU
└──────┬──────────┘
       │ Embeddings
       ▼
┌─────────────┐
│  ChromaDB   │  Persistent local vector store
│  (local)    │  Cosine similarity, metadata filters
└──────┬──────┘
       │
       ├──────────────────────────────────┐
       │                                  │
       ▼                                  ▼
┌─────────────┐                  ┌─────────────────┐
│  Analyser   │                  │   RAG Engine    │
│  (Python)   │  MoM/YoY/Anomaly │   (Llama 3)     │
│  No LLM     │ ──────────────►  │   Commentary    │
└─────────────┘                  └──────┬──────────┘
                                        │
                              ┌─────────┴──────────┐
                              │                    │
                              ▼                    ▼
                      ┌─────────────┐    ┌──────────────┐
                      │ PPTWriter   │    │ ReportWriter │
                      │ Annotated   │    │ Word Summary │
                      │ PPT output  │    │ .docx output │
                      └─────────────┘    └──────────────┘
```

---

## Setup

### 1. Prerequisites

```bash
# Python 3.11+
python --version

# Ollama — install from https://ollama.ai
ollama --version
```

### 2. Pull Ollama Models

```bash
# LLM — choose based on your hardware:
ollama pull llama3.1          # 8B model, ~5GB, runs on 8GB RAM
ollama pull llama3.1:70b      # 70B model, ~40GB, needs GPU

# Embeddings (always use this one)
ollama pull nomic-embed-text  # 137MB, fast on CPU
```

### 3. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment

```bash
cp .env.example .env
# Edit .env — add your LlamaParse API key
# Get a free key at: https://cloud.llamaindex.ai
```

### 5. Verify Setup

```bash
# Check Ollama is running
curl http://localhost:11434/api/tags

# Run tests (no API key needed for these)
pytest tests/ -v
```

---

## Usage

### Run Full Pipeline

```bash
python main.py --input data/Cards_MBR_Final.pptx --month "Mar-25"
```

### Force Re-index (after updating PPT)

```bash
python main.py --input data/Cards_MBR_Final.pptx --reindex
```

### Interactive Q&A After Pipeline

```bash
python main.py --input data/Cards_MBR_Final.pptx --qa
```

### Q&A Only (index already exists)

```bash
python main.py --input data/Cards_MBR_Final.pptx --qa-only
```

**Example Q&A questions:**
```
> What is driving the increase in credit losses?
> How does the East region compare to South in NPA?
> What is the break-even month for new card acquisition?
> Summarise the key risks for Mar-25
```

---

## Output Files

| File | Description |
|------|-------------|
| `output/MBR_Annotated_YYYYMMDD.pptx` | Original PPT + commentary boxes injected on each slide |
| `output/MBR_Report_YYYYMMDD.docx`    | Word report: exec summary, anomaly table, slide commentary, metrics table |

---

## Project Structure

```
mbr_rag/
├── main.py                  # Pipeline orchestrator
├── requirements.txt
├── .env.example
├── src/
│   ├── config.py            # All settings from .env
│   ├── parser.py            # LlamaParse PPT → Markdown + metric extraction
│   ├── vectorstore.py       # ChromaDB init, indexing, retrieval
│   ├── analyser.py          # MoM/YoY/anomaly detection (no LLM)
│   ├── rag_engine.py        # RAG query + Llama 3 commentary
│   ├── prompts.py           # All LLM prompts (tune here)
│   ├── writer.py            # Inject commentary into PPT
│   └── reporter.py          # Generate Word report
├── tests/
│   ├── test_analyser.py     # Unit tests — MoM/YoY/anomaly logic
│   └── test_parser.py       # Unit tests — Markdown parsing
└── data/
    ├── cache/               # LlamaParse cache (avoids re-parsing)
    └── chroma_db/           # ChromaDB persistent storage
```

---

## Tuning Guide

### Improving Commentary Quality

Edit `src/prompts.py`. Key levers:

```python
# In build_slide_prompt():
temperature = 0.1    # Lower = more factual, less creative
                     # Higher = more varied tone

commentary_length = "3-4 sentences"  # Adjust per slide type
```

### Improving Retrieval

Edit `src/config.py`:

```python
RAG_TOP_K     = 5    # Increase for more context (slower)
CHUNK_SIZE    = 512  # Smaller = more precise retrieval
CHUNK_OVERLAP = 64   # Increase to reduce boundary artifacts
```

### Switching to a Better Model

```bash
# Pull a bigger model
ollama pull llama3.1:70b

# Update .env
OLLAMA_LLM_MODEL=llama3.1:70b
```

### Adding Historical MBRs (future scope)

```bash
# Index last 12 months of MBRs for YoY RAG
python main.py --input data/MBR_Apr24.pptx --reindex
python main.py --input data/MBR_May24.pptx
# ...each file is indexed into the same ChromaDB collection
# RAG automatically retrieves across all indexed MBRs
```

---

## Anomaly Detection Thresholds

Defined in `src/analyser.py`. Current settings:

| Severity | MoM % Change | Z-Score | Hard Threshold Examples |
|----------|-------------|---------|------------------------|
| HIGH     | > 10%       | > 2.5σ  | NPA > 2.5%, Losses > ₹130Cr |
| MEDIUM   | > 5%        | > 1.8σ  | — |
| LOW      | > 2%        | —       | — |

---

## Hardware Requirements

| Setup | RAM | Speed |
|-------|-----|-------|
| llama3.1 (8B) + nomic-embed-text | 8GB | ~2 min/slide on CPU |
| llama3.1 (8B) + GPU (RTX 3080)   | 10GB VRAM | ~15 sec/slide |
| llama3.1:70b + GPU (A100)        | 40GB VRAM | ~5 sec/slide |

---

## Limitations & Known Issues

- **LlamaParse accuracy on charts**: Chart data is extracted only if the underlying data table is visible in the PPT. Charts with no data table will show as images in the Markdown.
- **Llama 3.1 8B context**: Limited to ~8k tokens. Very dense slides may get truncated — increase `CHUNK_SIZE` or use the 70B model.
- **ChromaDB cold start**: First run embeds all slides — takes 1-2 min. Subsequent runs load from disk instantly.
