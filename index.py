"""Vercel entry point: exposes the NewsCred FastAPI app as `app`.

Vercel looks for a FastAPI instance named `app` in a root-level index.py. Locally, keep using `python -m newscred serve`.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from newscred.app import app  # noqa: E402,F401
