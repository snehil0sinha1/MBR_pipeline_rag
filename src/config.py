"""
src/config.py — Central config. All settings loaded from .env
"""
import os
from dotenv import load_dotenv
load_dotenv()

class Settings:
    # LlamaParse
    LLAMA_CLOUD_API_KEY: str = os.getenv("LLAMA_CLOUD_API_KEY", "")

    # Coforge Model Garden — one key for all models
    COFORGE_API_KEY:  str = os.getenv("COFORGE_API_KEY", "")
    LLM_API_URL:      str = os.getenv("LLM_API_URL", "")
    LLM_MODEL:        str = os.getenv("LLM_MODEL", "claude-sonnet-4")
    EMBED_API_URL:    str = os.getenv("EMBED_API_URL", "")
    EMBED_MODEL:      str = os.getenv("EMBED_MODEL", "text-embeddings")

    # ChromaDB
    CHROMA_DB_PATH:         str = os.getenv("CHROMA_DB_PATH", "./data/chroma_db")
    CHROMA_COLLECTION_NAME: str = os.getenv("CHROMA_COLLECTION_NAME", "mbr_slides")

    # RAG
    RAG_TOP_K:     int = int(os.getenv("RAG_TOP_K", 5))
    CHUNK_SIZE:    int = int(os.getenv("CHUNK_SIZE", 512))
    CHUNK_OVERLAP: int = int(os.getenv("CHUNK_OVERLAP", 64))

    # Output
    OUTPUT_DIR: str = os.getenv("OUTPUT_DIR", "./output")

    def validate(self):
        errors = []
        if not self.COFORGE_API_KEY:
            errors.append("COFORGE_API_KEY is not set in .env")
        if not self.LLM_API_URL:
            errors.append("LLM_API_URL is not set in .env")
        if not self.EMBED_API_URL:
            errors.append("EMBED_API_URL is not set in .env")
        if errors:
            raise EnvironmentError("\n".join(errors))

settings = Settings()