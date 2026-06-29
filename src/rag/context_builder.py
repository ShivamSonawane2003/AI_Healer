from typing import List, Dict, Any

class ContextBuilder:
    """
    Takes chunks and formats them into a prompt-ready string.
    """
    def build_context(self, chunks: List[Dict[str, Any]], max_tokens: int = 4000) -> str:
        """
        Formats the retrieved chunks into a single context string.
        """
        if not chunks:
            return ""
            
        context_parts = []
        for i, chunk in enumerate(chunks):
            content = chunk.get("content", "")
            meta = chunk.get("metadata", {})
            source = meta.get("source", f"Source {i+1}")
            
            context_parts.append(f"--- Document: {source} ---\n{content}\n")
            
        return "\n".join(context_parts)
