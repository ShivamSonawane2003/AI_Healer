"""ChromaDB vector store wrapper."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

import chromadb
from chromadb.config import Settings as ChromaSettings

from src.config import get_settings


class VectorStore:
    """
    Wrapper around ChromaDB PersistentClient.
    Reads persist directory from application config.
    """

    def __init__(self, collection_name: str = "dom_chunks") -> None:
        app_settings = get_settings()
        persist_path = str(app_settings.data_dir / "chromadb")

        self.collection_name = collection_name
        self.client = chromadb.PersistentClient(
            path=persist_path,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    async def add_documents(
        self,
        documents: List[str],
        embeddings: List[List[float]],
        metadatas: Optional[List[Dict[str, Any]]] = None,
        ids: Optional[List[str]] = None,
    ) -> List[str]:
        """Add documents with pre-computed embeddings."""
        if not ids:
            ids = [str(uuid.uuid4()) for _ in documents]

        # ChromaDB PersistentClient is synchronous
        self.collection.add(
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas or [{}] * len(documents),
            ids=ids,
        )
        return ids

    async def query(
        self,
        query_embeddings: List[List[float]],
        n_results: int = 5,
    ) -> Dict[str, Any]:
        """Query the collection using pre-computed embeddings."""
        return self.collection.query(
            query_embeddings=query_embeddings,
            n_results=n_results,
        )

    async def delete_by_ids(self, ids: List[str]) -> None:
        """Delete documents by their IDs."""
        self.collection.delete(ids=ids)

    def count(self) -> int:
        """Return total number of stored documents."""
        return self.collection.count()
