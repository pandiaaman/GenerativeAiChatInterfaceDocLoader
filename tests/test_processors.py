"""Smoke tests that exercise the pure-Python logic without hitting external APIs."""
from src.backend.processors.pdf_processor import PDFProcessor
from src.backend.processors.wikipedia_processor import WikipediaProcessor


def test_pdf_chunker_splits_long_text():
    processor = PDFProcessor()
    text = ("This is a sentence. " * 200).strip()
    chunks = processor.chunk_text(text, source="unit.pdf")
    assert len(chunks) > 1
    assert all(c['source'] == "unit.pdf" for c in chunks)
    assert all(c['source_type'] == 'pdf' for c in chunks)
    assert all(c['text'] for c in chunks)
    # Chunk size is approximate; allow a small overflow for last sentence
    assert all(len(c['text']) <= processor.chunk_size + 50 for c in chunks)


def test_pdf_preprocess_removes_page_numbers_and_normalises_whitespace():
    processor = PDFProcessor()
    raw = "Heading\n12\nPage 3 of 10\nReal sentence one.   Real sentence two.\n\n\n"
    cleaned = processor.preprocess(raw)
    assert "Real sentence one." in cleaned
    assert "Real sentence two." in cleaned
    assert "Page 3 of 10" not in cleaned
    assert "  " not in cleaned  # collapsed whitespace


def test_wikipedia_url_validation():
    wp = WikipediaProcessor()
    assert wp.validate_url("https://en.wikipedia.org/wiki/Albert_Einstein") is True
    assert wp.validate_url("https://en.wikipedia.org/wiki/File:Image.png") is False
    assert wp.validate_url("https://en.wikipedia.org/wiki/Category:Physics") is False
    assert wp.validate_url("https://example.com/wiki/Topic") is False
    assert wp.validate_url("not a url") is False
    assert wp.validate_url("") is False
