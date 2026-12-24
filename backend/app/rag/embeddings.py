"""
Cached Sentence Transformers embedding generator.

Design choice:
- Loads `all-MiniLM-L6-v2` (384 dimensions, ~90 MB, fast on CPU) once lazily.
- Uses `normalize_embeddings=True` so inner product & cosine similarity align.
"""

import logging
import threading
from typing import List

from sentence_transformers import SentenceTransformer

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmbeddingService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model = None

    def _get_model(self) -> SentenceTransformer:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                model_name = get_settings().EMBEDDING_MODEL
                logger.info("Loading SentenceTransformer model: %s", model_name)
                self._model = SentenceTransformer(model_name)
        return self._model

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        return [vec.tolist() for vec in vectors]

    def embed_query(self, query: str) -> List[float]:
        return self.embed_texts([query])[0]


embedding_service = EmbeddingService()
