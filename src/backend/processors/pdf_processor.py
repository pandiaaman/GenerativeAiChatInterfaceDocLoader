"""
PDF processing pipeline: extract → preprocess → chunk.

Uses PyPDF2 for text extraction and a sentence-aware chunker that targets
~CHUNK_SIZE-character chunks with CHUNK_OVERLAP overlap between them.
"""
from __future__ import annotations

import logging
import re
from io import BytesIO
from typing import Any, BinaryIO, Dict, List, Union

import PyPDF2

from src.config.settings import Config

logger = logging.getLogger(__name__)


class PDFProcessor:
    """Extracts and chunks text from PDF documents."""

    def __init__(self) -> None:
        self.chunk_size = Config.CHUNK_SIZE
        self.chunk_overlap = Config.CHUNK_OVERLAP

    # ------------------------------------------------------------ extraction
    def extract_text(self, pdf_file: Union[BinaryIO, bytes]) -> str:
        """Return raw text concatenated from every page in the PDF."""
        if hasattr(pdf_file, 'read'):
            pdf_bytes = pdf_file.read()
        else:
            pdf_bytes = pdf_file

        reader = PyPDF2.PdfReader(BytesIO(pdf_bytes))
        pages: List[str] = []

        for page_num, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ''
                if text.strip():
                    pages.append(f"\n--- Page {page_num} ---\n{text}")
                else:
                    logger.warning("No text extracted from page %d", page_num)
            except Exception as exc:
                logger.warning("Page %d extraction failed: %s", page_num, exc)

        full_text = "\n".join(pages)
        logger.info("Extracted text from %d pages (%d chars)", len(reader.pages), len(full_text))
        return full_text

    # ----------------------------------------------------------- preprocess
    def preprocess(self, text: str) -> str:
        """Strip headers/footers, normalise whitespace, drop noisy lines."""
        # Remove form-feeds and other control bytes
        text = re.sub(r'[\f\v\x0c]', '\n', text)

        cleaned: List[str] = []
        for line in text.split('\n'):
            stripped = line.strip()
            if not stripped:
                continue

            # Skip likely page-number / header / footer noise
            if stripped.isdigit():
                continue
            if re.fullmatch(r'Page\s+\d+(\s+of\s+\d+)?', stripped, flags=re.IGNORECASE):
                continue
            if len(stripped) <= 3:
                continue
            if stripped.count('.') > len(stripped) // 2:
                continue

            cleaned.append(stripped)

        # Single space between tokens, preserve paragraph breaks loosely
        joined = ' '.join(cleaned)
        return re.sub(r'\s+', ' ', joined).strip()

    # ---------------------------------------------------------------- chunk
    def chunk_text(self, text: str, source: str) -> List[Dict[str, Any]]:
        """Split text into overlapping, sentence-aware chunks."""
        if not text:
            return []

        # Sentence-ish split — keeps the punctuation
        sentences = re.split(r'(?<=[.!?])\s+', text)

        chunks: List[Dict[str, Any]] = []
        buffer: List[str] = []
        buffer_len = 0
        chunk_index = 0

        def flush() -> None:
            nonlocal buffer, buffer_len, chunk_index
            if not buffer:
                return
            chunk_text = ' '.join(buffer).strip()
            if chunk_text:
                chunks.append(self._make_chunk(chunk_text, source, chunk_index))
                chunk_index += 1
            # Build overlap tail for the next chunk
            if self.chunk_overlap > 0 and chunk_text:
                tail = chunk_text[-self.chunk_overlap:]
                buffer = [tail]
                buffer_len = len(tail)
            else:
                buffer = []
                buffer_len = 0

        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue

            # Sentence longer than chunk_size: hard-split by words
            if len(sentence) > self.chunk_size:
                flush()
                for piece in self._hard_split(sentence, self.chunk_size):
                    chunks.append(self._make_chunk(piece, source, chunk_index))
                    chunk_index += 1
                continue

            if buffer_len + len(sentence) + 1 > self.chunk_size:
                flush()

            buffer.append(sentence)
            buffer_len += len(sentence) + 1

        flush()
        logger.info("Chunked %r into %d pieces", source, len(chunks))
        return chunks

    @staticmethod
    def _hard_split(text: str, size: int) -> List[str]:
        words = text.split()
        out: List[str] = []
        current: List[str] = []
        current_len = 0
        for word in words:
            if current_len + len(word) + 1 > size and current:
                out.append(' '.join(current))
                current, current_len = [], 0
            current.append(word)
            current_len += len(word) + 1
        if current:
            out.append(' '.join(current))
        return out

    @staticmethod
    def _make_chunk(text: str, source: str, idx: int) -> Dict[str, Any]:
        return {
            'id': f"{source}::chunk_{idx}",
            'text': text,
            'source': source,
            'source_type': 'pdf',
            'chunk_index': idx,
        }

    # ------------------------------------------------------------- pipeline
    def process(self, pdf_file: Union[BinaryIO, bytes],
                filename: str = 'document.pdf') -> List[Dict[str, Any]]:
        """End-to-end: extract → preprocess → chunk."""
        raw = self.extract_text(pdf_file)
        if not raw.strip():
            raise ValueError("No extractable text found in PDF (it may be scanned/image-only).")

        cleaned = self.preprocess(raw)
        return self.chunk_text(cleaned, source=filename)
