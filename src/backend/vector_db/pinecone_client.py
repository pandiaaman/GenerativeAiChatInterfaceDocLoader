"""
Pinecone vector database client.

Wraps index initialisation, batched upserts, similarity search, and metadata
deletion against a serverless Pinecone index.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List

from pinecone import Pinecone, ServerlessSpec

from src.config.settings import Config

logger = logging.getLogger(__name__)


class PineconeClient:
    """Thin wrapper around the Pinecone serverless index used for RAG."""

    def __init__(self) -> None:
        self._pc = Pinecone(api_key=Config.PINECONE_API_KEY)
        self.index_name = Config.PINECONE_INDEX_NAME
        self.dimension = Config.PINECONE_DIMENSION
        self.index = None
        self._initialise_index()

    # ------------------------------------------------------------------ init
    def _initialise_index(self) -> None:
        try:
            if not self._pc.has_index(self.index_name):
                logger.info("Creating Pinecone index %r (dim=%d)",
                            self.index_name, self.dimension)
                self._pc.create_index(
                    name=self.index_name,
                    dimension=self.dimension,
                    metric='cosine',
                    spec=ServerlessSpec(
                        cloud=Config.PINECONE_CLOUD,
                        region=Config.PINECONE_REGION,
                    ),
                )
                self._wait_until_ready()

            self.index = self._pc.Index(self.index_name)
            logger.info("Connected to Pinecone index %r", self.index_name)
        except Exception:
            logger.exception("Failed to initialise Pinecone index")
            raise

    def _wait_until_ready(self, timeout_s: int = 60) -> None:
        """Poll index status until it reports ready or timeout."""
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            description = self._pc.describe_index(self.index_name)
            if description.status.get('ready'):
                return
            time.sleep(1)
        raise TimeoutError(f"Pinecone index {self.index_name!r} not ready in {timeout_s}s")

    # ------------------------------------------------------------------ I/O
    def upsert_documents(self, documents: List[Dict[str, Any]],
                         namespace: str = '') -> bool:
        """Batched upsert of documents (each carrying its own embedding)."""
        if not documents:
            return True

        try:
            vectors = [
                {
                    'id': doc['id'],
                    'values': doc['embedding'],
                    'metadata': {
                        'text': doc['text'],
                        'source': doc.get('source', ''),
                        'source_type': doc.get('source_type', ''),
                        'chunk_index': doc.get('chunk_index', 0),
                        'title': doc.get('title', ''),
                    },
                }
                for doc in documents
            ]

            batch_size = 100
            for start in range(0, len(vectors), batch_size):
                batch = vectors[start:start + batch_size]
                self.index.upsert(vectors=batch, namespace=namespace)

            logger.info("Upserted %d vectors", len(vectors))
            return True
        except Exception:
            logger.exception("Pinecone upsert failed")
            return False

    def similarity_search(self, query_embedding: List[float],
                          top_k: int = 5,
                          namespace: str = '') -> List[Dict[str, Any]]:
        """Return the top_k metadata-rich matches for an embedding."""
        try:
            result = self.index.query(
                vector=query_embedding,
                top_k=top_k,
                include_metadata=True,
                namespace=namespace,
            )
            matches = []
            for match in result.matches:
                md = match.metadata or {}
                matches.append({
                    'id': match.id,
                    'score': float(match.score),
                    'text': md.get('text', ''),
                    'source': md.get('source', ''),
                    'source_type': md.get('source_type', ''),
                    'chunk_index': md.get('chunk_index', 0),
                    'title': md.get('title', ''),
                })
            return matches
        except Exception:
            logger.exception("Pinecone similarity search failed")
            return []

    def delete_by_source(self, source: str, namespace: str = '') -> bool:
        """Delete every vector whose metadata.source matches `source`."""
        try:
            self.index.delete(filter={'source': {'$eq': source}}, namespace=namespace)
            logger.info("Deleted vectors with source=%s", source)
            return True
        except Exception:
            logger.exception("Pinecone delete-by-source failed")
            return False

    def get_index_stats(self) -> Dict[str, Any]:
        try:
            stats = self.index.describe_index_stats()
            return {
                'total_vectors': stats.total_vector_count,
                'dimension': stats.dimension,
                'index_fullness': stats.index_fullness,
            }
        except Exception:
            logger.exception("Pinecone stats lookup failed")
            return {}
