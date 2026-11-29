"""Single-origin entrypoint for the hosted demo (Render).

Serves the FastAPI app under /api and the statically exported Next.js
frontend at /. The API is mounted under a prefix because several API paths
(/jobs, /admin/..., /activity/...) share names with frontend pages.

Local development does not use this file: run backend/app/main.py and
`npm run dev` as described in frontend/README.md.
"""

import os
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

APP_DIR = Path(__file__).resolve().parent / "app"
sys.path.insert(0, str(APP_DIR))

from main import app as api  # noqa: E402  (needs APP_DIR on sys.path)

FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", Path(__file__).resolve().parent / "frontend_dist"))

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/api", api)

# html=True serves <dir>/index.html for /jobs/ etc. and 404.html for
# anything unknown; directory paths without a slash redirect to the slash.
app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
