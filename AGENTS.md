# AGENTS.md — invoice-extractor

## Architecture & Stack
- **Language / Package Manager**: Python 3.13+ managed with `uv` (`uv add`, `uv run`).
- **PDF & OCR**: `pymupdf` (`import pymupdf`) for native text extraction; `rapidocr-onnxruntime` for automatic OCR fallback on scanned PDFs/images.
- **LLM Extraction**: `google-genai` SDK using `gemini-3.5-flash-lite` (fallback `gemini-3.8-flash`) with strict Pydantic structured output.
- **Export**: CSV (`output/invoices_ledger.csv`), formatted Excel (`output/invoices_ledger.xlsx` with `Ledger` and `Needs_Review` tabs via `openpyxl`), and optional Google Sheets append via `gspread`.
- **Web App & API**: FastAPI (`src/api.py`) + single-page Tailwind/Vanilla JS UI (`static/index.html`) for drag-and-drop Invoice-to-Excel/CSV conversion.
- **Watcher**: `watchdog` monitoring `input_invoices/`, moving processed files to `processed/`.

## Commands
- Generate 5 sample invoices: `uv run python demo/generate_samples.py`
- Run single-pass extraction: `uv run python -m src.main --once`
- Run continuous folder watcher: `uv run python -m src.main --watch`
- Reset demo state: `uv run python -m src.main --reset-demo`
- Custom directories: `uv run python -m src.main --once --input-dir <dir> --output-dir <dir>`
- Run web app: `uv run uvicorn src.api:app --reload --port 8000`
- Run test suite: `uv run python -m pytest -v`
- Backup SQLite DB: `./scripts/backup_db.sh`
- Build visual demo video: `uv run python demo/build_visual_demo.py`

## Project Rules
- Never commit `.env`, credentials JSON, or `input_invoices/` / `output/` / `processed/` artifacts.
- Enforce deterministic math (`abs((subtotal + tax_amount) - total_amount) > 0.05`) and confidence (`< 0.85`) guardrails for `needs_review`.
- Deduplicate on `(vendor_name, invoice_number)` case-insensitively.
