from typing import List, Dict, Any, Optional
from .embedder import Embedder
from .vector_store import VectorStore
from .retriever import Retriever
from .context_builder import ContextBuilder
from .cache import SemanticCache

class RAGPipeline:
    """
    The main RAG pipeline orchestrator uniting embed, store, retrieve, build context.
    """
    def __init__(self, 
                 embedder: Optional[Embedder] = None, 
                 vector_store: Optional[VectorStore] = None,
                 cache: Optional[SemanticCache] = None):
        self.embedder = embedder or Embedder()
        self.vector_store = vector_store or VectorStore()
        self.retriever = Retriever(self.embedder, self.vector_store)
        self.context_builder = ContextBuilder()
        self.cache = cache or SemanticCache()

    async def index_documents(self, documents: List[str], metadatas: Optional[List[Dict[str, Any]]] = None) -> List[str]:
        """
        Embed and index documents into the vector store.
        """
        embeddings = await self.embedder.get_embeddings(documents)
        return await self.vector_store.add_documents(documents, embeddings, metadatas)

    async def get_context(self, query: str, top_k: int = 5, use_cache: bool = True) -> str:
        """
        Retrieve context for a given query, optionally using semantic cache.
        """
        if use_cache:
            cached_context = await self.cache.get(query)
            if cached_context:
                return cached_context

        chunks = await self.retriever.retrieve(query, top_k)
        context = self.context_builder.build_context(chunks)
        
        if use_cache:
            await self.cache.set(query, context)
            
        return context
