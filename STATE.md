# STATE.md — invoice-extractor

## Current Status
- Polished into a GitHub-ready, zero-login **AI Invoice-to-Excel & CSV Extractor** (`src/ocr.py`, `src/extractor.py`, `src/models.py`, `src/exporter.py`, `src/db.py` lightweight SQLite persistence, `src/api.py`, `static/index.html`, `README.md`).
- Verified `2/2` tests passing via `uv run python -m pytest -v` (`tests/test_converter.py`).

## Blockers
- None

## Next Steps
- Run web UI: `uv run uvicorn src.api:app --reload --port 8000`
- Run CLI: `uv run python -m src.main --once`
