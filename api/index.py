"""Vercel entry point: serves the FastAPI backend under /api."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import FastAPI  # noqa: E402

from backend.main import app as backend_app, init_db  # noqa: E402

# Startup events do not run for mounted apps, so create the tables here.
init_db()

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/api", backend_app)
app.mount("/", backend_app)
