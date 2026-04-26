"""
Chat engine: embeds queries, retrieves relevant context from Pinecone, and
generates answers via the OpenAI Chat Completions API.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from openai import OpenAI

from src.backend.vector_db.pinecone_client import PineconeClient
from src.config.settings import Config

logger = logging.getLogger(__name__)


SYSTEM_PROMPT_TEMPLATE = """You are a helpful AI assistant that answers questions \
based on the provided context from PDF documents and Wikipedia articles.

# Context
{context}

# Instructions
1. Answer using the context above whenever it is relevant.
2. If the context does not contain the answer, say so honestly and answer from \
general knowledge — but make it clear when you are doing so.
3. Be concise, accurate, and quote short snippets from the context when useful.
4. Do not invent citations or sources."""


SYSTEM_PROMPT_NO_CONTEXT = """You are a helpful AI assistant. The user has not yet \
loaded any documents, so answer based on general knowledge and gently invite \
them to upload a PDF or paste a Wikipedia URL for grounded answers."""


class ChatEngine:
    """Embeds, retrieves, and generates — the RAG core of the app."""

    def __init__(self, vector_db: Optional[PineconeClient] = None) -> None:
        self._client = OpenAI(api_key=Config.OPENAI_API_KEY)
        self.vector_db = vector_db or PineconeClient()
        self.chat_model = Config.OPENAI_CHAT_MODEL
        self.embedding_model = Config.OPENAI_EMBEDDING_MODEL
        self.max_tokens = Config.OPENAI_MAX_TOKENS
        self.temperature = Config.OPENAI_TEMPERATURE
        self.top_k = Config.TOP_K_RESULTS

    # ----------------------------------------------------------- embeddings
    def embed(self, text: str) -> List[float]:
        """Generate an embedding for a single piece of text."""
        if not text or not text.strip():
            raise ValueError("Cannot embed empty text")
        response = self._client.embeddings.create(
            model=self.embedding_model,
            input=text,
        )
        return response.data[0].embedding

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Embed a batch of texts in one API call."""
        clean = [t for t in texts if t and t.strip()]
        if not clean:
            return []
        response = self._client.embeddings.create(
            model=self.embedding_model,
            input=clean,
        )
        return [item.embedding for item in response.data]

    # ------------------------------------------------------------ ingestion
    def store_documents(self, documents: List[Dict[str, Any]],
                        batch_size: int = 64) -> bool:
        """Embed every chunk (in batches) and upsert to Pinecone."""
        if not documents:
            return True

        try:
            enriched: List[Dict[str, Any]] = []
            for start in range(0, len(documents), batch_size):
                batch = documents[start:start + batch_size]
                vectors = self.embed_batch([d['text'] for d in batch])
                for doc, vec in zip(batch, vectors):
                    enriched.append({**doc, 'embedding': vec})
            return self.vector_db.upsert_documents(enriched)
        except Exception:
            logger.exception("store_documents failed")
            return False

    # ------------------------------------------------------------- retrieve
    def retrieve(self, query: str, top_k: Optional[int] = None) -> List[Dict[str, Any]]:
        try:
            embedding = self.embed(query)
            return self.vector_db.similarity_search(
                query_embedding=embedding,
                top_k=top_k or self.top_k,
            )
        except Exception:
            logger.exception("retrieve failed")
            return []

    # --------------------------------------------------------------- answer
    def answer(self, query: str,
               history: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
        """Generate a context-grounded answer for the user query."""
        try:
            docs = self.retrieve(query)
            context = "\n\n---\n\n".join(d['text'] for d in docs if d.get('text'))
            sources = sorted({d['source'] for d in docs if d.get('source')})

            if context:
                system_prompt = SYSTEM_PROMPT_TEMPLATE.format(context=context)
            else:
                system_prompt = SYSTEM_PROMPT_NO_CONTEXT

            messages: List[Dict[str, str]] = [{'role': 'system', 'content': system_prompt}]
            if history:
                # Keep last 6 exchanges (user+assistant pairs)
                messages.extend(history[-6:])
            messages.append({'role': 'user', 'content': query})

            response = self._client.chat.completions.create(
                model=self.chat_model,
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
            )
            answer = response.choices[0].message.content or ''

            return {
                'response': answer,
                'sources': sources,
                'relevant_docs_count': len(docs),
                'context_used': bool(context),
                'model_used': self.chat_model,
            }
        except Exception as exc:
            logger.exception("answer failed")
            return {
                'response': "I hit an error while generating a response. Please try again.",
                'sources': [],
                'relevant_docs_count': 0,
                'context_used': False,
                'model_used': self.chat_model,
                'error': str(exc),
            }

    # ---------------------------------------------------------- follow-ups
    def suggest_followups(self, query: str, response: str) -> List[str]:
        """Ask the model for three short follow-up questions."""
        try:
            prompt = (
                "Suggest exactly three concise follow-up questions a curious user "
                "might ask next. Return one question per line, no numbering, no extra text.\n\n"
                f"User: {query}\nAssistant: {response}"
            )
            res = self._client.chat.completions.create(
                model=self.chat_model,
                messages=[{'role': 'user', 'content': prompt}],
                max_tokens=160,
                temperature=0.7,
            )
            content = res.choices[0].message.content or ''
            questions = [
                line.strip().lstrip('-•0123456789. )').strip()
                for line in content.split('\n')
                if line.strip()
            ]
            return [q for q in questions if q][:3]
        except Exception:
            logger.exception("suggest_followups failed")
            return []
