"""
Wikipedia processing pipeline: validate URL → fetch → extract → preprocess → chunk.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List
from urllib.parse import unquote, urlparse

import requests
from bs4 import BeautifulSoup

from src.config.settings import Config

logger = logging.getLogger(__name__)


class WikipediaProcessor:
    """Scrapes the readable body of a Wikipedia article and chunks it."""

    NAMESPACE_PREFIXES = (
        'File:', 'Category:', 'Template:', 'Help:', 'Portal:', 'Special:',
        'Talk:', 'User:', 'Wikipedia:',
    )

    UNWANTED_SELECTORS = (
        '.infobox', '.navbox', '.sidebar', '.ambox', '.hatnote',
        '.reference', '.reflist', 'sup.reference', '.citation', '.mbox',
        '.metadata', 'table.wikitable', '.gallery', '.thumb',
        'span.mw-editsection', '#References', '#External_links', '#See_also',
    )

    def __init__(self) -> None:
        self.chunk_size = Config.CHUNK_SIZE
        self.chunk_overlap = Config.CHUNK_OVERLAP
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GenAI-Chat-Capstone/1.0 (educational; contact: student@example.org)'
        })

    # ----------------------------------------------------------- validation
    def validate_url(self, url: str) -> bool:
        try:
            parsed = urlparse(url.strip())
            if parsed.scheme not in ('http', 'https'):
                return False
            if not parsed.netloc.lower().endswith('wikipedia.org'):
                return False
            if not parsed.path.startswith('/wiki/'):
                return False
            slug = unquote(parsed.path[len('/wiki/'):])
            if any(slug.startswith(prefix) for prefix in self.NAMESPACE_PREFIXES):
                return False
            return bool(slug)
        except Exception:
            return False

    # ----------------------------------------------------------- extraction
    def extract(self, url: str) -> Dict[str, Any]:
        if not self.validate_url(url):
            raise ValueError("URL must point to a Wikipedia article (e.g. https://en.wikipedia.org/wiki/Topic).")

        response = self.session.get(url, timeout=30)
        response.raise_for_status()

        soup = BeautifulSoup(response.content, 'html.parser')
        title_el = soup.find('h1', id='firstHeading') or soup.find('h1', class_='firstHeading')
        title = title_el.get_text(strip=True) if title_el else 'Wikipedia article'

        body = soup.select_one('#mw-content-text div.mw-parser-output')
        if body is None or not body.find(['p', 'h2', 'h3', 'h4']):
            # Fall back: pick the mw-parser-output that actually has paragraphs
            body = next(
                (b for b in soup.select('div.mw-parser-output') if b.find('p')),
                None,
            )
        if body is None:
            raise RuntimeError("Could not locate article body on the page.")

        # Strip noise nodes
        for selector in self.UNWANTED_SELECTORS:
            for el in body.select(selector):
                el.decompose()

        sections: List[str] = []
        for el in body.find_all(['p', 'h2', 'h3', 'h4']):
            text = el.get_text(' ', strip=True)
            if not text or len(text) < 20:
                continue
            text = re.sub(r'\[\d+\]', '', text)   # drop "[1]" reference markers
            text = re.sub(r'\s+', ' ', text).strip()
            if not text:
                continue
            if el.name.startswith('h'):
                sections.append(f"\n## {text}\n")
            else:
                sections.append(text)

        content = "\n\n".join(sections).strip()
        if not content:
            raise RuntimeError("No readable content found on the page.")

        return {
            'title': title,
            'url': url,
            'content': content,
            'word_count': len(content.split()),
        }

    # ---------------------------------------------------------------- chunk
    def chunk(self, content: str, source: str, title: str) -> List[Dict[str, Any]]:
        chunks: List[Dict[str, Any]] = []
        chunk_index = 0

        # Split by H2/H3 boundaries first, then size-cap each section
        parts = re.split(r'\n## ', content)
        for part in parts:
            section = part.strip()
            if not section:
                continue
            for piece in self._split_overlap(section, self.chunk_size, self.chunk_overlap):
                chunks.append({
                    'id': f"{source}::chunk_{chunk_index}",
                    'text': piece,
                    'source': source,
                    'source_type': 'wikipedia',
                    'title': title,
                    'chunk_index': chunk_index,
                })
                chunk_index += 1

        logger.info("Chunked %r into %d pieces", title, len(chunks))
        return chunks

    @staticmethod
    def _split_overlap(text: str, size: int, overlap: int) -> List[str]:
        if len(text) <= size:
            return [text]

        out: List[str] = []
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            if end < len(text):
                window = text[start:end]
                # Prefer to break at sentence boundary if reasonable
                last = max(window.rfind('. '), window.rfind('! '), window.rfind('? '))
                if last > size * 0.6:
                    end = start + last + 1
            out.append(text[start:end].strip())
            if end >= len(text):
                break
            start = max(end - overlap, start + 1)
        return [chunk for chunk in out if chunk]

    # ------------------------------------------------------------- pipeline
    def process(self, url: str) -> List[Dict[str, Any]]:
        data = self.extract(url)
        return self.chunk(data['content'], source=url, title=data['title'])
