"""Долговременная память пользователя через Haystack + Pinecone."""

from __future__ import annotations

import logging
import os
import uuid
from typing import Any

from dotenv import load_dotenv
from haystack import Document
from haystack.components.embedders import OpenAIDocumentEmbedder, OpenAITextEmbedder
from haystack.document_stores.types import DuplicatePolicy
from haystack_integrations.components.retrievers.pinecone import PineconeEmbeddingRetriever
from haystack_integrations.document_stores.pinecone import PineconeDocumentStore

logger = logging.getLogger(__name__)

DEFAULT_SIMILARITY_THRESHOLD = 0.74


class HaystackPineconeMemory:
    """Семантическая память на PineconeDocumentStore (косинусное сходство)."""

    def __init__(self) -> None:
        load_dotenv(override=True)

        self.index_name = os.getenv("PINECONE_INDEX_NAME", "")
        if not self.index_name:
            raise ValueError("PINECONE_INDEX_NAME не найден. Укажите в .env.")

        self.embedding_model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
        self.embedding_dimension = int(os.getenv("OPENAI_EMBEDDING_DIMENSION", "512"))
        self.openai_base_url = os.getenv("OPENAI_BASE_URL")
        self.similarity_threshold = float(
            os.getenv("MEMORY_SIMILARITY_THRESHOLD", str(DEFAULT_SIMILARITY_THRESHOLD))
        )

        embedder_kwargs: dict[str, Any] = {
            "model": self.embedding_model,
            "dimensions": self.embedding_dimension,
        }
        if self.openai_base_url:
            embedder_kwargs["api_base_url"] = self.openai_base_url

        self.doc_embedder = OpenAIDocumentEmbedder(**embedder_kwargs)
        self.text_embedder = OpenAITextEmbedder(**embedder_kwargs)

    def _document_store(self, namespace: str) -> PineconeDocumentStore:
        return PineconeDocumentStore(
            index=self.index_name,
            namespace=namespace,
            dimension=self.embedding_dimension,
            metric="cosine",
        )

    def recall(self, namespace: str, query: str, top_k: int = 6) -> list[Document]:
        """Ищет релевантные фрагменты памяти по косинусному сходству."""
        store = self._document_store(namespace)
        retriever = PineconeEmbeddingRetriever(document_store=store, top_k=top_k)
        embedding = self.text_embedder.run(text=query)["embedding"]
        result = retriever.run(query_embedding=embedding)
        return result.get("documents", [])

    def format_context(self, documents: list[Document], *, user_only: bool = True) -> str:
        if not documents:
            return "Пока ничего не сохранено."

        lines: list[str] = []
        for doc in documents:
            role = (doc.meta or {}).get("role", "user")
            if user_only and role != "user":
                continue
            text = doc.content or (doc.meta or {}).get("text", "")
            if text:
                score = f" [{doc.score:.3f}]" if doc.score is not None else ""
                lines.append(f"- {text}{score}")
        return "\n".join(lines) if lines else "Пока ничего не сохранено."

    def _find_similar(self, namespace: str, text: str) -> Document | None:
        docs = self.recall(namespace, text, top_k=1)
        if not docs:
            return None
        best = docs[0]
        if best.score is not None and best.score >= self.similarity_threshold:
            return best
        return None

    def remember(
        self,
        text: str,
        namespace: str,
        metadata: dict[str, Any] | None = None,
        on_duplicate: str = "update",
    ) -> dict[str, Any]:
        """Сохраняет фрагмент; при высоком сходстве — обновляет или пропускает."""
        text = text.strip()
        if not text:
            return {"action": "skipped", "reason": "empty"}

        meta = dict(metadata or {})
        meta.setdefault("text", text)

        similar = self._find_similar(namespace, text)
        store = self._document_store(namespace)

        if similar and on_duplicate == "skip":
            logger.info(
                "memory skip | namespace=%s | similarity=%.4f | text=%r",
                namespace,
                similar.score or 0,
                text,
            )
            return {
                "action": "skipped",
                "vector_id": similar.id,
                "similarity": similar.score,
            }

        doc_id = similar.id if similar and on_duplicate == "update" else str(uuid.uuid4())
        if similar:
            meta.update(similar.meta or {})

        document = Document(id=doc_id, content=text, meta=meta)
        embedded = self.doc_embedder.run(documents=[document])["documents"]
        store.write_documents(embedded, policy=DuplicatePolicy.OVERWRITE)

        action = "updated" if similar else "inserted"
        logger.info("memory %s | namespace=%s | id=%s | text=%r", action, namespace, doc_id, text)
        return {
            "action": action,
            "vector_id": doc_id,
            "similarity": similar.score if similar else None,
        }

    def forget(self, namespace: str) -> None:
        store = self._document_store(namespace)
        store.delete_all_documents()

    def get_similarity_threshold(self) -> float:
        return self.similarity_threshold
