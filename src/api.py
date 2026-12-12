import csv
import io
import os
import re
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any

import pymupdf
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import db
from .exporter import export_to_csv, export_to_xlsx
from .extractor import extract_invoice_data
from .models import InvoiceRecord
from .ocr import extract_text_from_file

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOADS_DIR = BASE_DIR / "data" / "uploads"
PROCESSED_DIR = BASE_DIR / "processed"
STATIC_DIR = BASE_DIR / "static"
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}

app = FastAPI(title="LedgerFlow AI", version="1.0.0")


@app.on_event("startup")
def on_startup() -> None:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    db.init_db()


class InvoiceUpdateRequest(BaseModel):
    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    category: str | None = None
    subtotal: float | None = Field(default=None, ge=0)
    tax_amount: float | None = Field(default=None, ge=0)
    total_amount: float | None = Field(default=None, ge=0)


class ApiKeyRequest(BaseModel):
    api_key: str = Field(min_length=10, max_length=256)


def _safe_filename(name: str) -> str:
    base = Path(name or "invoice.pdf").name
    return re.sub(r"[^A-Za-z0-9._-]", "_", base) or "invoice.pdf"


@app.get("/", response_class=HTMLResponse)
def serve_ui() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/api/invoices")
def list_invoices() -> dict[str, Any]:
    return {"invoices": db.list_invoices(), "kpis": db.get_kpis()}


@app.patch("/api/invoices/{invoice_id}")
def update_invoice(invoice_id: int, payload: InvoiceUpdateRequest) -> dict[str, Any]:
    updated = db.update_invoice(invoice_id, payload.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return {"invoice": updated, "kpis": db.get_kpis()}


@app.delete("/api/invoices")
def clear_workspace() -> dict[str, Any]:
    deleted = db.clear_invoices()
    return {"deleted": deleted, "kpis": db.get_kpis()}


@app.post("/api/convert")
async def convert_invoices(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for upload in files:
        safe_name = _safe_filename(upload.filename or "invoice.pdf")
        ext = Path(safe_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            errors.append({"file": safe_name, "error": f"Unsupported type: {ext}"})
            continue

        dest = UPLOADS_DIR / f"{uuid.uuid4().hex[:10]}_{safe_name}"
        dest.write_bytes(await upload.read())
        try:
            text = extract_text_from_file(dest)
            if not text.strip():
                raise ValueError("No readable text found")
            rec = extract_invoice_data(text, safe_name)
            saved = db.insert_invoice(rec, str(dest.resolve()))
            records.append(saved)
        except Exception as exc:
            dest.unlink(missing_ok=True)
            errors.append({"file": safe_name, "error": str(exc)})

    return {"records": records, "errors": errors}


@app.post("/api/load-samples")
def load_sample_invoices() -> dict[str, Any]:
    samples = sorted(PROCESSED_DIR.glob("*.pdf"))
    if not samples:
        raise HTTPException(status_code=404, detail="No sample PDFs found in processed/")
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    loaded: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for src in samples:
        dest = UPLOADS_DIR / f"sample_{uuid.uuid4().hex[:8]}_{src.name}"
        shutil.copy2(src, dest)
        try:
            text = extract_text_from_file(dest)
            rec = extract_invoice_data(text, src.name)
            loaded.append(db.insert_invoice(rec, str(dest.resolve())))
        except Exception as exc:
            errors.append({"file": src.name, "error": str(exc)})

    return {"loaded": loaded, "errors": errors}


@app.get("/api/preview/{invoice_id}/pages")
def preview_pages(invoice_id: int) -> dict[str, Any]:
    inv = db.get_invoice(invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    path = Path(inv["file_path"]).resolve()
    if not path.exists():
        raise HTTPException(status_code=404, detail="Source file not found")
    if path.suffix.lower() != ".pdf":
        return {"pages": [f"/api/preview/{invoice_id}/raw"]}
    with pymupdf.open(path) as doc:
        return {"pages": [f"/api/preview/{invoice_id}/page/{i}" for i in range(len(doc))]}


@app.get("/api/preview/{invoice_id}/page/{page_num}")
def preview_page_png(invoice_id: int, page_num: int) -> Response:
    inv = db.get_invoice(invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    path = Path(inv["file_path"]).resolve()
    with pymupdf.open(path) as doc:
        if page_num < 0 or page_num >= len(doc):
            raise HTTPException(status_code=404, detail="Page not found")
        png = doc[page_num].get_pixmap(dpi=150).tobytes("png")
    return Response(content=png, media_type="image/png")


@app.get("/api/preview/{invoice_id}/raw")
def preview_raw(invoice_id: int) -> Response:
    inv = db.get_invoice(invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    path = Path(inv["file_path"]).resolve()
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return Response(content=path.read_bytes(), media_type=mime)


@app.get("/api/settings/api-key")
def get_api_key_status() -> dict[str, Any]:
    return {"configured": bool(os.getenv("GEMINI_API_KEY", "").strip())}


@app.post("/api/settings/api-key")
def save_api_key(payload: ApiKeyRequest) -> dict[str, Any]:
    clean_key = payload.api_key.strip()
    env_path = BASE_DIR / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    updated = False
    new_lines = []
    for line in lines:
        if line.startswith("GEMINI_API_KEY="):
            new_lines.append(f"GEMINI_API_KEY={clean_key}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.append(f"GEMINI_API_KEY={clean_key}")
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    os.chmod(env_path, 0o600)
    os.environ["GEMINI_API_KEY"] = clean_key
    return {"configured": True}


def _to_records(rows: list[dict[str, Any]]) -> list[InvoiceRecord]:
    return [
        InvoiceRecord(
            vendor_name=r["vendor_name"],
            vendor_tax_id=r.get("vendor_tax_id"),
            invoice_number=r["invoice_number"],
            invoice_date=r["invoice_date"],
            currency=r["currency"],
            subtotal=r["subtotal"],
            tax_amount=r["tax_amount"],
            total_amount=r["total_amount"],
            category=r["category"],
            line_items_summary=r["line_items_summary"],
            confidence_score=r["confidence_score"],
            needs_review=r["needs_review"],
        )
        for r in rows
    ]


@app.get("/api/export/{fmt}")
def export_records(fmt: str) -> StreamingResponse:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    rows = db.list_invoices()
    records = _to_records(rows)
    fmt = fmt.lower()

    if fmt == "xlsx":
        out = BASE_DIR / "data" / f"{uuid.uuid4().hex[:8]}.xlsx"
        export_to_xlsx(records, out)
        data = out.read_bytes()
        out.unlink(missing_ok=True)
        return StreamingResponse(
            io.BytesIO(data),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="invoices.xlsx"'},
        )
    if fmt == "csv":
        out = BASE_DIR / "data" / f"{uuid.uuid4().hex[:8]}.csv"
        export_to_csv(records, out)
        data = out.read_bytes()
        out.unlink(missing_ok=True)
        return StreamingResponse(
            io.BytesIO(data),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="invoices.csv"'},
        )
    if fmt == "quickbooks":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Vendor", "BillNo", "BillDate", "Category", "Description", "Amount", "TaxAmount", "TotalAmount"])
        for r in records:
            w.writerow([r.vendor_name, r.invoice_number, r.invoice_date, r.category, r.line_items_summary, r.subtotal, r.tax_amount, r.total_amount])
        return StreamingResponse(
            io.BytesIO(buf.getvalue().encode("utf-8")),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="quickbooks_bills.csv"'},
        )
    if fmt == "xero":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["ContactName", "InvoiceNumber", "InvoiceDate", "Description", "UnitAmount", "TaxAmount", "AccountCode"])
        for r in records:
            w.writerow([r.vendor_name, r.invoice_number, r.invoice_date, r.line_items_summary, r.subtotal, r.tax_amount, r.category])
        return StreamingResponse(
            io.BytesIO(buf.getvalue().encode("utf-8")),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="xero_bills.csv"'},
        )
    if fmt == "zip":
        out = BASE_DIR / "data" / f"{uuid.uuid4().hex[:8]}.xlsx"
        export_to_xlsx(records, out)
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(out, arcname="invoices_ledger.xlsx")
            for r in rows:
                src = Path(r["file_path"])
                if src.exists():
                    zf.write(src, arcname=f"invoices/{r['invoice_date']}_{_safe_filename(r['vendor_name'])}_{_safe_filename(r['invoice_number'])}{src.suffix}")
        out.unlink(missing_ok=True)
        zbuf.seek(0)
        return StreamingResponse(
            zbuf,
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="invoice_pack.zip"'},
        )
    raise HTTPException(status_code=400, detail="Unsupported format")
