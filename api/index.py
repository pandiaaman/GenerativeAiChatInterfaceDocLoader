"""Vercel serverless entrypoint. Re-exports the Flask WSGI app."""
from src.backend.api.app import app

# Vercel's @vercel/python runtime auto-detects a module-level `app` callable.
