"""Векторний індекс на Chroma. Ембединги обчислюємо самі й передаємо явно."""

from dataclasses import dataclass

import chromadb

from .chunker import Chunk
from .config import KBConfig
from .embedder import Embedder, GeminiEmbedder


class EmbedderMismatch(RuntimeError):
    """Колекцію побудовано іншою моделлю ембедингів: потрібна переіндексація."""


@dataclass
class Hit:
    path: str
    title: str
    heading: str
    text: str
    distance: float  # косинусна відстань: 0 означає однаковий напрям векторів


class KnowledgeStore:
    def __init__(self, embedder: Embedder, collection: str, client):
        self.embedder = embedder
        self.col = client.get_or_create_collection(
            name=collection,
            embedding_function=None,
            configuration={"hnsw": {"space": "cosine"}},
            metadata={"embedder": embedder.name},
        )
        built_with = (self.col.metadata or {}).get("embedder")
        if built_with != embedder.name:
            raise EmbedderMismatch(
                f"collection '{collection}' was built with {built_with}, "
                f"current embedder is {embedder.name}; "
                "run: python -m kb.indexer --rebuild"
            )

    def count(self) -> int:
        return self.col.count()

    def indexed_hashes(self) -> dict[str, str]:
        """{шлях нотатки: хеш вмісту} для інкрементної індексації."""
        data = self.col.get(include=["metadatas"])
        return {m["path"]: m["note_hash"] for m in data["metadatas"]}

    def replace_note(self, chunks: list[Chunk], note_hash: str, tags: list[str]):
        # Ембединги до видалення: після збою API старі фрагменти лишаються.
        embeddings = self.embedder.embed_documents([c.embed_text for c in chunks])
        self.delete_note(chunks[0].path)
        metadatas = [
            {
                "path": c.path,
                "title": c.title,
                "heading": c.heading,
                "ordinal": c.ordinal,
                "note_hash": note_hash,
                **({"tags": tags} if tags else {}),  # порожній список заборонено
            }
            for c in chunks
        ]
        self.col.upsert(
            ids=[c.id for c in chunks],
            embeddings=embeddings,
            documents=[c.text for c in chunks],
            metadatas=metadatas,
        )

    def delete_note(self, path: str) -> None:
        self.col.delete(where={"path": path})

    def search(self, query: str, k: int = 4, tag: str | None = None) -> list[Hit]:
        count = self.count()
        if count == 0:
            return []
        result = self.col.query(
            query_embeddings=[self.embedder.embed_query(query)],
            n_results=min(k, count),
            where={"tags": {"$contains": tag}} if tag else None,
            include=["documents", "metadatas", "distances"],
        )
        return [
            Hit(m["path"], m["title"], m["heading"], doc, float(distance))
            for doc, m, distance in zip(
                result["documents"][0],
                result["metadatas"][0],
                result["distances"][0],
                strict=True,
            )
        ]


def open_store(cfg: KBConfig, rebuild: bool = False) -> KnowledgeStore:
    """Робоча колекція: сервер, якщо задано CHROMA_HOST, інакше каталог на диску."""
    if cfg.chroma_host:
        host, _, port = cfg.chroma_host.partition(":")
        client = chromadb.HttpClient(host=host, port=int(port or 8000))
    else:
        client = chromadb.PersistentClient(path=str(cfg.chroma_path))
    if rebuild and cfg.collection in [c.name for c in client.list_collections()]:
        client.delete_collection(cfg.collection)
    embedder = GeminiEmbedder(cfg.embed_model, cfg.embed_dim)
    return KnowledgeStore(embedder, cfg.collection, client)
