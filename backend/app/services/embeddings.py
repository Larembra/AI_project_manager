import asyncio
import json
import os
import urllib.request
from app.config import settings


def _embed_batch_sync(texts: list[str], task_type: str) -> list[list[float]]:
    key = settings.GEMINI_API_KEY or os.getenv("GEMINI_API_KEY", "")
    if not key:
        raise RuntimeError("GEMINI_API_KEY не настроен")
    model = settings.RAG_EMBEDDING_MODEL
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents?key={key}"
    requests = [{"model": f"models/{model}", "content": {"parts": [{"text": value}]}, "taskType": task_type, "outputDimensionality": settings.RAG_EMBEDDING_DIM} for value in texts]
    payload = json.dumps({"requests": requests}).encode()
    request = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read())
    return [item["values"] for item in data["embeddings"]]


async def embed_texts(texts: list[str], task_type: str) -> list[list[float]]:
    return await asyncio.to_thread(_embed_batch_sync, texts, task_type)
