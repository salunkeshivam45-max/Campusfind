"""WSGI entrypoint for production hosting (Render, Railway, PythonAnywhere, Gunicorn)."""

from __future__ import annotations

from campusfind.app import create_app

app = create_app()
