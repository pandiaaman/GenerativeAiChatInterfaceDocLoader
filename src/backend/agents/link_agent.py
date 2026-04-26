"""
Agentic AI link recommender.

After a Q&A turn, asks the LLM to suggest a single high-quality external link
that would help the user explore the topic further. The model returns
structured JSON which we parse, validate, and (optionally) HEAD-check.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus, urlparse

import requests
from openai import OpenAI

from src.config.settings import Config

logger = logging.getLogger(__name__)


PROMPT = """You are a research librarian. Given a user's question and the assistant's \
answer, suggest ONE authoritative external link that lets the user explore \
the topic in more depth.

Prefer reputable, freely accessible sources (Wikipedia, Britannica, MIT \
OpenCourseWare, Khan Academy, Nature, Stanford Encyclopedia of Philosophy, \
official organisation pages, peer-reviewed open-access journals).

Respond with STRICT JSON only, no prose, in this shape:
{{
  "title": "Short descriptive title",
  "url": "https://...",
  "description": "One-sentence reason this resource is useful.",
  "source": "Domain name, e.g. Wikipedia"
}}

User question: {query}
Assistant answer: {answer}"""


class LinkAgent:
    """Suggests a contextually relevant external link via the LLM."""

    URL_PATTERN = re.compile(r'^https?://[^\s<>"]+$', re.IGNORECASE)

    def __init__(self) -> None:
        self._client = OpenAI(api_key=Config.OPENAI_API_KEY)
        self._http = requests.Session()
        self._http.headers.update({
            'User-Agent': 'GenAI-Chat-Capstone/1.0 (educational)'
        })

    # -------------------------------------------------------------- public
    def recommend(self, query: str, answer: str) -> List[Dict[str, str]]:
        """Return a list with a single recommended link (or fallback)."""
        link = self._ask_llm(query, answer)
        if link and self._looks_valid(link['url']):
            return [link]
        return [self._wikipedia_fallback(query)]

    # -------------------------------------------------------------- helpers
    def _ask_llm(self, query: str, answer: str) -> Optional[Dict[str, str]]:
        try:
            response = self._client.chat.completions.create(
                model=Config.OPENAI_CHAT_MODEL,
                messages=[{
                    'role': 'user',
                    'content': PROMPT.format(query=query, answer=answer),
                }],
                response_format={'type': 'json_object'},
                max_tokens=200,
                temperature=0.4,
            )
            raw = response.choices[0].message.content or ''
            data = json.loads(raw)
            required = {'title', 'url', 'description', 'source'}
            if not required.issubset(data.keys()):
                return None
            return {
                'title': str(data['title'])[:140],
                'url': str(data['url']).strip(),
                'description': str(data['description'])[:240],
                'source': str(data['source'])[:60],
            }
        except Exception:
            logger.exception("LLM link suggestion failed")
            return None

    def _looks_valid(self, url: str) -> bool:
        if not self.URL_PATTERN.match(url):
            return False
        try:
            host = urlparse(url).netloc
            return bool(host and '.' in host)
        except Exception:
            return False

    def _wikipedia_fallback(self, query: str) -> Dict[str, str]:
        slug = quote_plus(query.strip().split('?')[0])[:120]
        return {
            'title': f"Wikipedia search: {query[:80]}",
            'url': f"https://en.wikipedia.org/w/index.php?search={slug}",
            'description': "A starting point on Wikipedia for exploring this topic further.",
            'source': "Wikipedia",
        }
