from typing import List, Dict, Any

from src.config import get_settings

from .embedder import Embedder
from .vector_store import VectorStore

class Retriever:
    """
    Logic to search vector store and return top K chunks.
    """
    def __init__(self, embedder: Embedder, vector_store: VectorStore):
        self.embedder = embedder
        self.vector_store = vector_store
        self.max_context_chars = min(get_settings().MAX_RAG_CONTEXT_TOKENS * 4, 4000)

    async def retrieve(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """
        Retrieves top K matching chunks for the given query.
        """
        # Generate embedding for the query
        query_embedding = await self.embedder.get_embeddings([query])
        
        # Search the vector store
        results = await self.vector_store.query(
            query_embeddings=query_embedding,
            n_results=top_k
        )
        
        # Parse results without returning full-page HTML to the LLM.
        chunks = []
        total_chars = 0
        if results and "documents" in results and results["documents"]:
            docs = results["documents"][0]
            metas = results["metadatas"][0] if "metadatas" in results and results["metadatas"] else [{}] * len(docs)
            distances = results["distances"][0] if "distances" in results and results["distances"] else [0.0] * len(docs)
            
            for doc, meta, dist in zip(docs, metas, distances):
                remaining = self.max_context_chars - total_chars
                if remaining <= 0:
                    break
                content = str(doc)[:remaining]
                total_chars += len(content)
                chunks.append({
                    "content": content,
                    "metadata": meta,
                    "score": dist
                })
        
        return chunks
