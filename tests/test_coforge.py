# test_coforge.py — run this first
from pathlib import Path
import requests
import json
import os
from dotenv import load_dotenv

root = Path(__file__).resolve().parents[1]
load_dotenv(root / ".env")

api_key = os.getenv("API_KEY") or os.getenv("COFORGE_API_KEY")
if not api_key:
    raise RuntimeError("API_KEY or COFORGE_API_KEY is required")

# Test LLM Chat
llm_url = os.getenv("API_URL") or os.getenv("LLM_API_URL")
llm_model = os.getenv("MODEL_NAME") or os.getenv("LLM_MODEL")
if not llm_url or not llm_model:
    raise RuntimeError("API_URL/LLM_API_URL and MODEL_NAME/LLM_MODEL are required for chat tests")

headers = {
    "Content-Type": "application/json",
    "X-API-KEY": api_key,
}

chat_payload = {
    "model": llm_model,
    "messages": [
        {"role": "user", "content": "In one sentence: what is MoM variance?"}
    ],
    "temperature": 0.8,
    "top_p": 0.9,
    "max_tokens": 1000,
}

resp = requests.post(llm_url, json=chat_payload, headers=headers)
if resp.status_code != 200:
    print(f"LLM FAILED with status {resp.status_code}")
    print(resp.text)
else:
    data = resp.json()
    print("LLM OK:", data["choices"][0]["message"]["content"])

# Test Embeddings
embed_url = os.getenv("API_URL") or os.getenv("EMBED_API_URL")
embed_model = os.getenv("MODEL_NAME") or os.getenv("EMBED_MODEL")
if not embed_url or not embed_model:
    raise RuntimeError("API_URL/EMBED_API_URL and MODEL_NAME/EMBED_MODEL are required for embeddings tests")

embed_payload = {
    "model": embed_model,
    "input": ["test embedding for MBR pipeline"],
}

resp = requests.post(embed_url, json=embed_payload, headers=headers)
if resp.status_code != 200:
    print(f"Embeddings FAILED with status {resp.status_code}")
    print(resp.text)
else:
    data = resp.json()
    if "embeddings" in data:
        print("Embeddings OK: vector length =", len(data["embeddings"]))
    else:
        print("Embeddings OK: response =", data)
