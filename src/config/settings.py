"""
Configuration settings for the Generative AI Chat Interface.

All values can be overridden via environment variables (typically loaded
from a `.env` file at the project root).
"""
import os
from dotenv import load_dotenv

# Load environment variables from .env (idempotent)
load_dotenv()


class Config:
    """Centralised application configuration."""

    # ---- Secrets ----------------------------------------------------------
    OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')
    PINECONE_API_KEY = os.getenv('PINECONE_API_KEY')

    # ---- Flask ------------------------------------------------------------
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-only-insecure-change-me')
    DEBUG = os.getenv('DEBUG', 'False').lower() == 'true'

    # ---- Pinecone ---------------------------------------------------------
    # text-embedding-3-small produces 1536-dim vectors (same as ada-002)
    PINECONE_INDEX_NAME = os.getenv('PINECONE_INDEX_NAME', 'chatbot-index')
    PINECONE_CLOUD = os.getenv('PINECONE_CLOUD', 'aws')
    PINECONE_REGION = os.getenv('PINECONE_REGION', 'us-east-1')
    PINECONE_DIMENSION = 1536

    # ---- OpenAI -----------------------------------------------------------
    OPENAI_CHAT_MODEL = os.getenv('OPENAI_CHAT_MODEL', 'gpt-4o-mini')
    OPENAI_EMBEDDING_MODEL = os.getenv('OPENAI_EMBEDDING_MODEL', 'text-embedding-3-small')
    OPENAI_MAX_TOKENS = 1000
    OPENAI_TEMPERATURE = 0.7

    # ---- Document processing ---------------------------------------------
    # Default 10 MB. Lower via env var when deploying to platforms with
    # request-body caps (e.g. Vercel Hobby ≈ 4.5 MB).
    MAX_FILE_SIZE = int(os.getenv('MAX_FILE_SIZE', str(10 * 1024 * 1024)))
    ALLOWED_EXTENSIONS = {'pdf'}
    CHUNK_SIZE = 1000        # characters per chunk (approx)
    CHUNK_OVERLAP = 200      # character overlap between adjacent chunks

    # ---- Retrieval --------------------------------------------------------
    TOP_K_RESULTS = 5

    # ---- Free-tier guardrails --------------------------------------------
    # Hard caps that protect against runaway Pinecone storage and OpenAI
    # token spend. All overridable via env vars.
    MAX_VECTORS = int(os.getenv('MAX_VECTORS', '5000'))
    MAX_DOCUMENTS_PER_SESSION = int(os.getenv('MAX_DOCUMENTS_PER_SESSION', '10'))
    MAX_CHAT_REQUESTS_PER_SESSION = int(os.getenv('MAX_CHAT_REQUESTS_PER_SESSION', '50'))
    MAX_CHUNKS_PER_DOCUMENT = int(os.getenv('MAX_CHUNKS_PER_DOCUMENT', '500'))

    @classmethod
    def validate(cls) -> None:
        """Raise if any required secret is missing."""
        missing = [
            name for name in ('OPENAI_API_KEY', 'PINECONE_API_KEY')
            if not getattr(cls, name)
        ]
        if missing:
            raise RuntimeError(
                f"Missing required environment variables: {', '.join(missing)}. "
                f"See .env.example."
            )
