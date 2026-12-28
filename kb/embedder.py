"""Моделі ембедингів: Gemini для роботи, HashEmbedder для тестів без мережі."""

import hashlib
import math
import re
from typing import Protocol

from google import genai
from google.genai import types


class Embedder(Protocol):
    name: str  # потрапляє в метадані колекції
    calls: int  # лічильник запитів до моделі

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


class GeminiEmbedder:
    """gemini-embedding-001: різні task_type для документів і запитів."""

    BATCH = 50

    def __init__(self, model: str, dim: int):
        self.model, self.dim = model, dim
        self.name = f"{model}:{dim}"
        self.calls = 0
        # Повтори після 429 і 5xx виконує SDK.
        self._client = genai.Client(
            http_options=types.HttpOptions(
                timeout=60_000,
                retry_options=types.HttpRetryOptions(attempts=5, initial_delay=5),
            )
        )

    def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.BATCH):
            self.calls += 1
            response = self._client.models.embed_content(
                model=self.model,
                contents=texts[i : i + self.BATCH],
                config=types.EmbedContentConfig(
                    task_type=task, output_dimensionality=self.dim
                ),
            )
            # Зменшені до 768 вектори API повертає ненормованими.
            vectors += [_normalize(e.values) for e in response.embeddings]
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "RETRIEVAL_QUERY")[0]


class HashEmbedder:
    """Детерміновані «ембединги» з триграм символів. Лише для тестів:
    відображають лексичну, а не смислову схожість."""

    def __init__(self, dim: int = 512):
        self.dim = dim
        self.name = f"hash-trigram:{dim}"
        self.calls = 0

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for word in re.findall(r"\w+", text.lower()):
            padded = f"#{word}#"
            for i in range(len(padded) - 2):
                digest = hashlib.md5(padded[i : i + 3].encode()).digest()
                vector[int.from_bytes(digest[:4], "little") % self.dim] += 1.0
        return _normalize(vector)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        self.calls += 1
        return self._vector(text)
