# Generative AI Chat Interface

A web app that lets users chat with content extracted from **PDF documents** or
**Wikipedia articles**, grounded by Retrieval-Augmented Generation (RAG) over
Pinecone + OpenAI. Each answer is followed by an **agentic external link**
suggestion so the user can keep exploring.

## Features
- Upload PDFs or paste Wikipedia URLs from the UI
- Text extraction → cleaning → sentence-aware chunking
- OpenAI embeddings stored in Pinecone serverless
- Context-grounded chat answers with source attribution
- Agentic link recommendations after every answer
- Suggested follow-up questions
- Clean, mobile-friendly UI (Tailwind via CDN)

## Project Layout
```
.
├── run.py                          # Convenience launcher
├── requirements.txt
├── .env.example                    # Copy to .env and fill in
├── .gitignore
├── src/
│   ├── config/settings.py          # Centralised, env-driven config
│   ├── backend/
│   │   ├── api/app.py              # Flask factory + routes
│   │   ├── processors/
│   │   │   ├── pdf_processor.py    # PDF text extraction & chunking
│   │   │   └── wikipedia_processor.py
│   │   ├── ai/chat_engine.py       # Embeddings + RAG + chat
│   │   ├── agents/link_agent.py    # Agentic external-link recommender
│   │   └── vector_db/pinecone_client.py
│   └── utils/                      # (reserved for future helpers)
├── templates/index.html            # Server-rendered shell
├── static/
│   ├── css/app.css
│   └── js/app.js                   # SPA-style chat controller
└── tests/
    └── test_processors.py
```

## Setup

### 1. Python environment
Requires **Python 3.11**.
```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Environment variables
Copy `.env.example` → `.env` and fill in:
- `OPENAI_API_KEY` — from <https://platform.openai.com/api-keys>
- `PINECONE_API_KEY` — from <https://app.pinecone.io/>
- `SECRET_KEY` — generate with `python -c "import secrets; print(secrets.token_hex(32))"`

### 3. Pinecone index
Create a serverless index in the Pinecone console with these settings:
- **Name:** `chatbot-index` (or override via `PINECONE_INDEX_NAME`)
- **Dimensions:** `1536`
- **Metric:** `cosine`
- **Capacity:** Serverless · AWS · `us-east-1`

The app will detect an existing index automatically.

### 4. Run
```bash
python run.py            # → http://localhost:5001
```
Or with the Flask CLI:
```bash
FLASK_APP=src.backend.api.app:app flask run
```

### 5. Tests
```bash
pytest tests/ -v
```

## Configuration knobs
All values in `src/config/settings.py` are environment-driven. Notable ones:

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_CHAT_MODEL` | `gpt-4o-mini` | Chat completions model |
| `OPENAI_EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model (1536 dims) |
| `PINECONE_INDEX_NAME` | `chatbot-index` | Pinecone index name |
| `PINECONE_CLOUD` / `PINECONE_REGION` | `aws` / `us-east-1` | Index location |
| `DEBUG` | `False` | Flask debug mode |

## Mapping to evaluation criteria

| Criterion | Marks | Implementation |
|---|---|---|
| Core functionality & UI | 10 | `templates/index.html` + `static/js/app.js` |
| Data extraction & preprocessing | 15 | `pdf_processor.py`, `wikipedia_processor.py` |
| Generative AI chat integration | 15 | `chat_engine.py` + `pinecone_client.py` |
| Agentic AI external links | 10 | `link_agent.py` |
