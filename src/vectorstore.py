"""
src/vectorstore.py
==================
ChromaDB vector store using Coforge Model Garden for embeddings.
Uses Coforge API with X-API-KEY header authentication.
"""
import chromadb
import requests
import json
from pathlib import Path
from typing import Optional
from openai import OpenAI

from llama_index.core import VectorStoreIndex, StorageContext, Settings as LISettings
from llama_index.core.node_parser import SentenceSplitter
from llama_index.vector_stores.chroma import ChromaVectorStore
from llama_index.core.embeddings import BaseEmbedding
from llama_index.core.bridge.pydantic import Field
from llama_index.core import Document
from llama_index.core.llms import LLM, CompletionResponse, ChatMessage, ChatResponse

from src.config import settings



# ── Custom embedding class pointing to Coforge endpoint ──────────────────────

class CoforgeEmbedding(BaseEmbedding):
    """
    Calls the Coforge text-embeddings endpoint.
    Uses requests library with X-API-KEY header for authentication.
    """
    api_url:   str = Field(default="")
    api_key:   str = Field(default="")
    model:     str = Field(default="text-embeddings")

    def _get_text_embedding(self, text: str) -> list[float]:
        payload = {
            "model": self.model,
            "input": [text],
        }
        headers = {
            "Content-Type": "application/json",
            "X-API-KEY": self.api_key,
        }
        response = requests.post(self.api_url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()
        
        # Coforge returns embeddings as a direct array in the response
        if isinstance(data.get("embeddings"), list):
            return data["embeddings"]
        raise ValueError(f"Unexpected embeddings response format: {data}")

    def _get_query_embedding(self, query: str) -> list[float]:
        return self._get_text_embedding(query)

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return self._get_query_embedding(query)

    def _get_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        payload = {
            "model": self.model,
            "input": texts,
        }
        headers = {
            "Content-Type": "application/json",
            "X-API-KEY": self.api_key,
        }
        response = requests.post(self.api_url, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()
        
        # For multiple texts, Coforge returns a single embedding vector
        # We need to handle both single and batch responses
        if isinstance(data.get("embeddings"), list):
            # If it's a simple list of floats, wrap it for single text
            if texts and len(texts) == 1:
                return [data["embeddings"]]
            # For multiple texts, this would need batch support from Coforge
            # For now, process one at a time
            embeddings = []
            for text in texts:
                emb = self._get_text_embedding(text)
                embeddings.append(emb)
            return embeddings
        raise ValueError(f"Unexpected embeddings response format: {data}")


# ── Custom LLM wrapper pointing to Coforge endpoint ──────────────────────────

class CoformLLM(LLM):
    """
    LLM wrapper for Coforge's OpenAI-compatible chat completions endpoint.
    Inherits from LlamaIndex LLM base class.
    Uses requests library with X-API-KEY header for authentication.
    """
    model: str = Field(default="claude-sonnet-4")
    api_url: str = Field(default="")
    api_key: str = Field(default="")
    temperature: float = Field(default=0.1)
    max_tokens: int = Field(default=1024)

    @classmethod
    def class_name(cls) -> str:
        return "CoformLLM"
    
    @property
    def metadata(self) -> dict:
        """Return metadata about the LLM."""
        return {
            "model_name": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }

    def _call_api(self, messages: list[dict]) -> str:
        """Make API call to Coforge endpoint."""
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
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

    def complete(self, prompt: str, **kwargs) -> CompletionResponse:
        """Generate a completion for the given prompt."""
        messages = [{"role": "user", "content": prompt}]
        content = self._call_api(messages)
        return CompletionResponse(message=content)

    def chat(self, messages: list[ChatMessage], **kwargs) -> ChatResponse:
        """Generate a chat response."""
        api_messages = []
        for msg in messages:
            api_messages.append({
                "role": msg.role,
                "content": msg.content,
            })
        content = self._call_api(api_messages)
        return ChatResponse(message=ChatMessage(role="assistant", content=content))

    def stream_complete(self, prompt: str, **kwargs):
        """Stream completion (not implemented for Coforge)."""
        response = self.complete(prompt, **kwargs)
        yield response

    def stream_chat(self, messages: list[ChatMessage], **kwargs):
        """Stream chat (not implemented for Coforge)."""
        response = self.chat(messages, **kwargs)
        yield response

    async def acomplete(self, prompt: str, **kwargs) -> CompletionResponse:
        """Async version of complete."""
        return self.complete(prompt, **kwargs)

    async def achat(self, messages: list[ChatMessage], **kwargs) -> ChatResponse:
        """Async version of chat."""
        return self.chat(messages, **kwargs)

    async def astream_complete(self, prompt: str, **kwargs):
        """Async stream completion (not implemented for Coforge)."""
        yield await self.acomplete(prompt, **kwargs)

    async def astream_chat(self, messages: list[ChatMessage], **kwargs):
        """Async stream chat (not implemented for Coforge)."""
        yield await self.achat(messages, **kwargs)

def build_coforge_llm() -> CoformLLM:
    """
    Returns a LlamaIndex-compatible LLM backed by Coforge's
    OpenAI-compatible chat completions endpoint.
    """
    return CoformLLM(
        model=settings.LLM_MODEL,
        api_url=settings.LLM_API_URL,
        api_key=settings.COFORGE_API_KEY,
        temperature=0.1,
        max_tokens=1024,
    )


# ── VectorStore ───────────────────────────────────────────────────────────────

class VectorStore:
    def __init__(self):
        self._init_models()
        self._init_chroma()

    def _init_models(self):
        self.embed_model = CoforgeEmbedding(
            api_url = settings.EMBED_API_URL,
            api_key = settings.COFORGE_API_KEY,
            model   = settings.EMBED_MODEL,
        )
        self.llm = build_coforge_llm()

        # Register globally with LlamaIndex
        LISettings.llm          = self.llm
        LISettings.embed_model  = self.embed_model
        LISettings.chunk_size   = settings.CHUNK_SIZE
        LISettings.chunk_overlap = settings.CHUNK_OVERLAP

    def _init_chroma(self):
        db_path = Path(settings.CHROMA_DB_PATH)
        db_path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(db_path))
        self.collection = self.client.get_or_create_collection(
            name     = settings.CHROMA_COLLECTION_NAME,
            metadata = {"hnsw:space": "cosine"},
        )
        self.vector_store    = ChromaVectorStore(chroma_collection=self.collection)
        self.storage_context = StorageContext.from_defaults(vector_store=self.vector_store)

    def index_documents(self, documents: list, force_reindex=False):
        if not documents:
            raise ValueError("No documents provided")
        source = documents[0].metadata.get("source", "unknown")
        if not force_reindex:
            existing = self.collection.get(where={"source": source}, limit=1)
            if existing and existing["ids"]:
                print(f"[VectorStore] '{source}' already indexed. Use --reindex to rebuild.")
                self.load_existing()
                return
        
        # If reindexing, delete and recreate the collection to avoid dimension conflicts
        if force_reindex:
            print(f"[VectorStore] Deleting collection for reindex...")
            self.client.delete_collection(settings.CHROMA_COLLECTION_NAME)
            self._init_chroma()
        
        self.index = VectorStoreIndex.from_documents(
            documents, storage_context=self.storage_context, show_progress=True
        )
        print(f"[VectorStore] Indexed {len(documents)} slides from '{source}'")

    def load_existing(self):
        self.index = VectorStoreIndex.from_vector_store(self.vector_store)

    def query(self, query_text: str, top_k: int = None,
              slide_title: str = None, similarity_cutoff: float = 0.2) -> list[dict]:
        top_k     = top_k or settings.RAG_TOP_K
        retriever = self.index.as_retriever(similarity_top_k=top_k)
        nodes     = retriever.retrieve(query_text)
        results   = []
        for node in nodes:
            score = node.score or 0
            if score < similarity_cutoff:
                continue
            meta = node.metadata or {}
            if slide_title and slide_title.lower() not in meta.get("title","").lower():
                continue
            results.append({
                "text":      node.text,
                "score":     round(score, 4),
                "slide_num": meta.get("slide_num"),
                "title":     meta.get("title",""),
                "source":    meta.get("source",""),
            })
        return results

    def collection_size(self) -> int:
        return self.collection.count()

    def reset(self):
        self.client.delete_collection(settings.CHROMA_COLLECTION_NAME)
        self._init_chroma()
        print("[VectorStore] Collection reset.")