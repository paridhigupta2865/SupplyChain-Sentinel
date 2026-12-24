"""LangChain RecursiveCharacterTextSplitter wrapper for RAG chunking."""

from typing import List

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import get_settings


def chunk_document(text: str, metadata: dict | None = None) -> List[dict]:
    """
    Split cleaned text into overlapping semantic chunks so context is preserved
    across paragraph boundaries.
    """
    settings = get_settings()
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.RAG_CHUNK_SIZE,
        chunk_overlap=settings.RAG_CHUNK_OVERLAP,
        separators=["\n## ", "\n### ", "\n\n", "\n", ". ", " "],
        length_function=len,
    )
    pieces = splitter.split_text(text)
    chunks = []
    for idx, content in enumerate(pieces):
        cleaned = content.strip()
        if len(cleaned) < 25:
            continue
        chunks.append(
            {
                "chunk_index": idx,
                "content": cleaned,
                "token_estimate": max(1, len(cleaned) // 4),
                "metadata_json": metadata or {},
            }
        )
    return chunks
