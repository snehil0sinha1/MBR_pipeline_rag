"""
src/rag_engine.py — RAG queries + Llama 3 commentary generation.
"""
import requests
import json, re
from tenacity import retry, stop_after_attempt, wait_exponential
from src.config  import settings
from src.prompts import build_slide_prompt, build_summary_prompt

SKIP_TITLES = {"agenda","cover","cards business","confidential","contents","divider"}


class RAGEngine:
    def __init__(self, vector_store):
        self.vs = vector_store
        # Coforge API configuration
        self.api_url = settings.LLM_API_URL
        self.api_key = settings.COFORGE_API_KEY
        self.model   = settings.LLM_MODEL

    def generate_all(self, slides, analysis,
                     progress_callback=None, task_id=None) -> dict:
        slide_commentaries = []
        metrics_by_slide   = {}
        for m in analysis["metrics"]:
            metrics_by_slide.setdefault(m["slide"], []).append(m)

        for slide in slides:
            title = slide["title"]
            if any(k in title.lower() for k in SKIP_TITLES):
                if progress_callback and task_id is not None:
                    progress_callback(task_id)
                continue

            # Retrieve context from ChromaDB
            context_chunks = self.vs.query(
                f"{title} metrics performance analysis",
                top_k=settings.RAG_TOP_K, slide_title=title,
            )
            context_text = "\n\n".join(r["text"] for r in context_chunks)
            if not context_text:  # fallback — broader search
                context_chunks = self.vs.query(title, top_k=3)
                context_text   = "\n\n".join(r["text"] for r in context_chunks)

            slide_metrics   = metrics_by_slide.get(title, [])
            slide_anomalies = [a for a in analysis["anomalies"] if a["slide"] == title]

            prompt   = build_slide_prompt(
                title, slide.get("subtitle",""),
                context_text, slide_metrics, slide_anomalies,
                analysis["reporting_month"],
            )
            response = self._call_llm(prompt)
            parsed   = self._parse_response(response, title, slide_metrics, slide_anomalies)
            slide_commentaries.append(parsed)

            if progress_callback and task_id is not None:
                progress_callback(task_id)

        exec_summary = self._exec_summary(analysis, slide_commentaries)
        return {
            "slide_commentaries": slide_commentaries,
            "executive_summary":  exec_summary,
            "top_anomalies": [
                a["observation"] for a in analysis["anomalies"]
                if a["severity"] == "HIGH"
            ][:5],
        }

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=10), reraise=True)
    def _call_llm(self, prompt: str) -> str:
        """Call Coforge LLM with X-API-KEY header."""
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 1024,
            "temperature": 0.1,
        }
        headers = {
            "Content-Type": "application/json",
            "X-API-KEY": self.api_key,
        }
        response = requests.post(self.api_url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()
        
        if data.get("choices"):
            return data["choices"][0]["message"]["content"]
        raise ValueError(f"Unexpected LLM response format: {data}")

    def _parse_response(self, response, title, metrics, anomalies) -> dict:
        # Try to extract JSON from response
        json_match = re.search(r"\{[\s\S]*\}", response)
        if json_match:
            try:
                data = json.loads(json_match.group())
                return {
                    "title":       title,
                    "commentary":  data.get("commentary", "").strip(),
                    "key_metrics": data.get("key_metrics", []),
                    "anomalies":   data.get("anomalies", []),
                }
            except json.JSONDecodeError:
                pass
        # Fallback — use raw text + build key_metrics from analyser output
        key_metrics = []
        for m in metrics[:5]:
            mom = f"{m['mom_pct']*100:+.1f}% MoM" if m.get("mom_pct") is not None else ""
            yoy = f"{m['yoy_pct']*100:+.1f}% YoY" if m.get("yoy_pct") is not None else ""
            changes = ", ".join(filter(None,[mom,yoy]))
            key_metrics.append(
                f"{m['name']}: {m.get('current',0):,.0f}"
                + (f" ({changes})" if changes else "")
            )
        return {
            "title":       title,
            "commentary":  response.strip(),
            "key_metrics": key_metrics,
            "anomalies":   [a["observation"] for a in anomalies],
        }

    def _exec_summary(self, analysis, slide_commentaries) -> str:
        try:
            return self._call_llm(build_summary_prompt(analysis, slide_commentaries)).strip()
        except Exception:
            s = analysis["summary"]
            return (f"MBR {analysis['reporting_month']}: {s['total']} metrics analysed. "
                    f"{s['high']} high-severity anomalies detected.")

    def query_interactive(self, question: str) -> str:
        """Ad-hoc Q&A about the MBR."""
        context = self.vs.query(question, top_k=6)
        ctx_text = "\n\n".join(r["text"] for r in context)
        prompt = (
            "You are a senior cards business analyst.\n"
            "Answer the question using only the context below. Be concise and factual.\n\n"
            f"CONTEXT:\n{ctx_text}\n\n"
            f"QUESTION: {question}\n\nANSWER:"
        )
        return self._call_llm(prompt).strip()
