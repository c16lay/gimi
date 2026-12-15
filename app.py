"""Entry point for Vercel.

Vercel looks for a variable named `app` in a file such as app.py. The real
application lives in src/gimi/api.py; this file only makes it importable and
re-exports it. Locally, `uv run gimi serve` does not use this file.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from gimi.api import app  # noqa: E402

__all__ = ["app"]
