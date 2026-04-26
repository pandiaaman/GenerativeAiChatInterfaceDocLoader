"""
Flask application factory and HTTP routes for the Generative AI Chat Interface.
"""
from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, render_template, request, session
from flask_cors import CORS
from werkzeug.utils import secure_filename

from src.backend.agents.link_agent import LinkAgent
from src.backend.ai.chat_engine import ChatEngine
from src.backend.processors.pdf_processor import PDFProcessor
from src.backend.processors.wikipedia_processor import WikipediaProcessor
from src.config.settings import Config

logger = logging.getLogger(__name__)

# Project-root-relative paths so the app works no matter where it's launched
ROOT_DIR = Path(__file__).resolve().parents[3]
TEMPLATE_DIR = ROOT_DIR / 'templates'
STATIC_DIR = ROOT_DIR / 'static'


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _index_vector_count(chat_engine) -> int:
    """Best-effort lookup of total vectors currently in the Pinecone index."""
    try:
        stats = chat_engine.vector_db.get_index_stats() or {}
        # Pinecone returns either a dict or a model with these keys
        return int(stats.get('total_vector_count', 0) or 0)
    except Exception:
        logger.exception("Failed to read Pinecone index stats")
        return 0


def _quota_snapshot(chat_engine) -> dict:
    used_vectors = _index_vector_count(chat_engine)
    documents = session.get('documents', [])
    chat_used = int(session.get('chat_request_count', 0))
    return {
        'vectors': {
            'used': used_vectors,
            'limit': Config.MAX_VECTORS,
            'remaining': max(Config.MAX_VECTORS - used_vectors, 0),
        },
        'documents': {
            'used': len(documents),
            'limit': Config.MAX_DOCUMENTS_PER_SESSION,
            'remaining': max(Config.MAX_DOCUMENTS_PER_SESSION - len(documents), 0),
        },
        'chat_requests': {
            'used': chat_used,
            'limit': Config.MAX_CHAT_REQUESTS_PER_SESSION,
            'remaining': max(Config.MAX_CHAT_REQUESTS_PER_SESSION - chat_used, 0),
        },
    }


def _check_upload_quota(chat_engine, planned_chunks: int) -> tuple[bool, str]:
    """Return (ok, reason). Reason is empty string on success."""
    documents = session.get('documents', [])
    if len(documents) >= Config.MAX_DOCUMENTS_PER_SESSION:
        return False, (
            f"You have reached the per-session document limit "
            f"({Config.MAX_DOCUMENTS_PER_SESSION}). Remove a document to add another."
        )
    if planned_chunks > Config.MAX_CHUNKS_PER_DOCUMENT:
        return False, (
            f"This source produces {planned_chunks} chunks, exceeding the "
            f"per-document cap of {Config.MAX_CHUNKS_PER_DOCUMENT}. "
            f"Try a shorter document."
        )
    used = _index_vector_count(chat_engine)
    if used + planned_chunks > Config.MAX_VECTORS:
        return False, (
            f"Storage cap reached: {used}/{Config.MAX_VECTORS} vectors used. "
            f"Remove documents before adding new ones."
        )
    return True, ""


def create_app() -> Flask:
    """Application factory."""
    Config.validate()

    app = Flask(
        __name__,
        template_folder=str(TEMPLATE_DIR),
        static_folder=str(STATIC_DIR),
    )
    app.config.from_object(Config)
    app.config['MAX_CONTENT_LENGTH'] = Config.MAX_FILE_SIZE
    CORS(app)

    # Long-running collaborators are created once at app start so the first
    # request doesn't pay the Pinecone connect / OpenAI client cost.
    pdf_processor = PDFProcessor()
    wiki_processor = WikipediaProcessor()
    chat_engine = ChatEngine()
    link_agent = LinkAgent()

    # ------------------------------------------------------------- routes
    @app.route('/')
    def index():
        return render_template('index.html')

    @app.route('/api/health', methods=['GET'])
    def health():
        try:
            stats = chat_engine.vector_db.get_index_stats()
            return jsonify({
                'status': 'healthy',
                'timestamp': _utcnow_iso(),
                'vector_db_stats': stats,
            })
        except Exception as exc:
            logger.exception("health check failed")
            return jsonify({
                'status': 'unhealthy',
                'error': str(exc),
                'timestamp': _utcnow_iso(),
            }), 500

    @app.route('/api/upload-pdf', methods=['POST'])
    def upload_pdf():
        if 'file' not in request.files:
            return jsonify({'error': 'No file uploaded'}), 400
        file = request.files['file']
        if not file.filename:
            return jsonify({'error': 'No file selected'}), 400
        if not file.filename.lower().endswith('.pdf'):
            return jsonify({'error': 'Only PDF files are allowed'}), 400

        # Size check (the Flask MAX_CONTENT_LENGTH already protects, but double-check)
        file.seek(0, os.SEEK_END)
        size = file.tell()
        file.seek(0)
        if size > Config.MAX_FILE_SIZE:
            return jsonify({'error': f'File exceeds {Config.MAX_FILE_SIZE // (1024*1024)} MB limit'}), 400

        filename = secure_filename(file.filename)
        document_id = f"pdf_{uuid.uuid4().hex}_{filename}"

        try:
            chunks = pdf_processor.process(file, filename=document_id)
        except Exception as exc:
            logger.exception("PDF processing failed")
            return jsonify({'error': f'Could not process PDF: {exc}'}), 400

        ok, reason = _check_upload_quota(chat_engine, len(chunks))
        if not ok:
            return jsonify({'error': reason, 'quota': _quota_snapshot(chat_engine)}), 429

        if not chat_engine.store_documents(chunks):
            return jsonify({'error': 'Failed to index document'}), 500

        info = {
            'id': document_id,
            'original_name': filename,
            'type': 'pdf',
            'chunks_count': len(chunks),
            'upload_time': _utcnow_iso(),
        }
        _append_document(info)

        return jsonify({
            'message': 'PDF processed successfully',
            'document_info': info,
        })

    @app.route('/api/process-url', methods=['POST'])
    def process_url():
        data = request.get_json(silent=True) or {}
        url = (data.get('url') or '').strip()
        if not url:
            return jsonify({'error': 'URL is required'}), 400
        if not wiki_processor.validate_url(url):
            return jsonify({'error': 'Please provide a valid Wikipedia article URL'}), 400

        try:
            chunks = wiki_processor.process(url)
        except Exception as exc:
            logger.exception("Wikipedia processing failed")
            return jsonify({'error': f'Could not process Wikipedia page: {exc}'}), 400

        ok, reason = _check_upload_quota(chat_engine, len(chunks))
        if not ok:
            return jsonify({'error': reason, 'quota': _quota_snapshot(chat_engine)}), 429

        if not chat_engine.store_documents(chunks):
            return jsonify({'error': 'Failed to index article'}), 500

        title = chunks[0].get('title') if chunks else 'Wikipedia article'
        info = {
            'id': url,                 # the URL is a stable id
            'original_name': title,
            'type': 'wikipedia',
            'url': url,
            'chunks_count': len(chunks),
            'upload_time': _utcnow_iso(),
        }
        _append_document(info)

        return jsonify({
            'message': 'Wikipedia page processed successfully',
            'document_info': info,
        })

    @app.route('/api/chat', methods=['POST'])
    def chat():
        data = request.get_json(silent=True) or {}
        message = (data.get('message') or '').strip()
        if not message:
            return jsonify({'error': 'Message is required'}), 400

        chat_used = int(session.get('chat_request_count', 0))
        if chat_used >= Config.MAX_CHAT_REQUESTS_PER_SESSION:
            return jsonify({
                'error': (
                    f"Chat limit reached for this session "
                    f"({Config.MAX_CHAT_REQUESTS_PER_SESSION} messages). "
                    f"Clear the conversation to start a new session."
                ),
                'quota': _quota_snapshot(chat_engine),
            }), 429

        history = session.get('conversation_history', [])
        result = chat_engine.answer(message, history=history)

        # Agentic: relevant external link
        contextual_links = link_agent.recommend(message, result['response'])
        followups = chat_engine.suggest_followups(message, result['response'])

        history.append({'role': 'user', 'content': message})
        history.append({'role': 'assistant', 'content': result['response']})
        session['conversation_history'] = history[-10:]
        session['chat_request_count'] = chat_used + 1
        session.modified = True

        return jsonify({
            'response': result['response'],
            'sources': result['sources'],
            'relevant_docs_count': result['relevant_docs_count'],
            'context_used': result['context_used'],
            'contextual_links': contextual_links,
            'followup_questions': followups,
            'quota': _quota_snapshot(chat_engine),
            'timestamp': _utcnow_iso(),
        })

    @app.route('/api/documents', methods=['GET'])
    def list_documents():
        documents = session.get('documents', [])
        return jsonify({'documents': documents, 'count': len(documents)})

    @app.route('/api/remove-document', methods=['POST'])
    def remove_document():
        data = request.get_json(silent=True) or {}
        document_id = (data.get('document_id') or '').strip()
        if not document_id:
            return jsonify({'error': 'document_id is required'}), 400

        documents = session.get('documents', [])
        documents = [d for d in documents if d.get('id') != document_id]
        session['documents'] = documents
        session.modified = True

        # Best-effort cleanup of the vectors in Pinecone.
        chat_engine.vector_db.delete_by_source(document_id)

        return jsonify({'message': 'Document removed', 'remaining_count': len(documents)})

    @app.route('/api/quota', methods=['GET'])
    def quota():
        return jsonify(_quota_snapshot(chat_engine))

    @app.route('/api/clear-conversation', methods=['POST'])
    def clear_conversation():
        session.pop('conversation_history', None)
        session['chat_request_count'] = 0
        session.modified = True
        return jsonify({'message': 'Conversation history cleared'})

    @app.errorhandler(404)
    def not_found(_):
        return jsonify({'error': 'Endpoint not found'}), 404

    @app.errorhandler(413)
    def too_large(_):
        return jsonify({'error': f'File too large (max {Config.MAX_FILE_SIZE // (1024*1024)} MB)'}), 413

    @app.errorhandler(500)
    def internal_error(err):
        logger.error("Internal server error: %s", err)
        return jsonify({'error': 'Internal server error'}), 500

    return app


def _append_document(info: dict) -> None:
    documents = session.get('documents', [])
    documents.append(info)
    session['documents'] = documents
    session.modified = True


# Module-level WSGI app for `flask run` / gunicorn / `python -m src.backend.api.app`
app = create_app()


if __name__ == '__main__':
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s %(levelname)s %(name)s: %(message)s',
    )
    app.run(host='0.0.0.0', port=5001, debug=Config.DEBUG, use_reloader=False)
