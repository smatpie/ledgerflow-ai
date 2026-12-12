# LedgerFlow AI

A fast, zero-login, local-first web application and CLI tool that converts PDF and scanned image invoices into structured Excel (`.xlsx`), CSV, QuickBooks, Xero, and `.ZIP` accounting packs.

## Key Features
- **Hybrid PDF & OCR Extraction**: Native text extraction via `pymupdf` with automatic `rapidocr-onnxruntime` fallback for scanned PDFs and `.png`/`.jpg` receipts.
- **Structured AI Parsing**: Uses `google-genai` (`gemini-3.5-flash-lite` with `gemini-3.8-flash` fallback) and strict Pydantic schemas.
- **Deterministic Math Guardrails**: Automatically flags `math_mismatch` (`subtotal + tax != total`), `duplicate_invoice`, and low-confidence (`< 0.85`) extractions for review.
- **Split-Screen Verification Drawer**: Inspect rendered PDF/image pages side-by-side with editable fields and live math validation.
- **Multi-Format Exports**: Styled multi-tab Excel (`.xlsx`), standard CSV, QuickBooks CSV, Xero CSV, and `.ZIP` archive.
- **In-App API Key Setup**: Configure `GEMINI_API_KEY` via `.env` or directly in the web UI.

## Tech Stack
- **Backend**: Python 3.13+, FastAPI, Uvicorn, SQLite (`WAL` mode)
- **PDF & OCR**: PyMuPDF (`pymupdf`), RapidOCR (`rapidocr-onnxruntime`), OpenPyXL
- **Frontend**: Single-page HTML + Tailwind CSS CDN + Vanilla JS

## Quickstart

### 1. Local Development (`uv`)
```bash
uv sync
cp .env.example .env   # Add your GEMINI_API_KEY (or set it in the Web UI)
uv run uvicorn src.api:app --reload --port 8000
```
Open `http://127.0.0.1:8000` and drop your PDF or image invoices.

### 2. Docker
```bash
docker compose up --build
```

### 3. CLI Mode
```bash
uv run python -m src.main --once
uv run python -m src.main --watch
```

## API Reference
- `GET /` — Web UI
- `GET /api/invoices` — List persisted invoices and KPIs
- `POST /api/convert` — Upload and extract `.pdf`/`.png`/`.jpg` files
- `POST /api/load-samples` — Load sample invoices from `processed/`
- `PATCH /api/invoices/{id}` — Update fields and mark verified
- `DELETE /api/invoices` — Clear workspace
- `GET /api/export/{xlsx|csv|quickbooks|xero|zip}` — Export ledger
- `GET/POST /api/settings/api-key` — Check or save `GEMINI_API_KEY`

## Running Tests
```bash
uv run python -m pytest -v
```
