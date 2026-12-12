import csv
import os
from pathlib import Path
import gspread
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Border, Font, PatternFill, Side
from .models import InvoiceRecord

HEADERS = [k for k in InvoiceRecord.model_fields.keys() if k != "line_items"]


def _record_to_row(record: InvoiceRecord) -> list:
    return [getattr(record, field) for field in HEADERS]


def load_existing_keys(csv_path: Path) -> set[tuple[str, str]]:
    """Load (vendor_name, invoice_number) pairs from existing CSV to skip duplicates."""
    keys: set[tuple[str, str]] = set()
    if not csv_path.exists():
        return keys
    with csv_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            vendor = (row.get("vendor_name") or "").strip().lower()
            inv_no = (row.get("invoice_number") or "").strip().lower()
            if vendor and inv_no:
                keys.add((vendor, inv_no))
    return keys


def export_to_csv(records: list[InvoiceRecord], csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow(HEADERS)
        for rec in records:
            writer.writerow(_record_to_row(rec))


def _style_and_autofit(ws) -> None:
    header_fill = PatternFill(start_color="1F3864", end_color="1F3864", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    review_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    review_font = Font(bold=True, color="9C0006")
    thin = Side(border_style="thin", color="D9D9D9")
    cell_border = Border(left=thin, right=thin, top=thin, bottom=thin)

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.border = cell_border

    amount_cols = {
        HEADERS.index(col) + 1 for col in ("subtotal", "tax_amount", "total_amount")
    }
    review_col = HEADERS.index("needs_review") + 1

    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.border = cell_border
        for col_idx in amount_cols:
            row[col_idx - 1].number_format = "#,##0.00"
        if row[review_col - 1].value is True:
            for cell in row:
                cell.fill = review_fill
                cell.font = review_font

    for col in ws.columns:
        max_len = max((len(str(cell.value or "")) for cell in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 48)

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def export_to_xlsx(records: list[InvoiceRecord], xlsx_path: Path) -> None:
    xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    if xlsx_path.exists():
        wb = load_workbook(xlsx_path)
        ws_main = wb["Ledger"] if "Ledger" in wb.sheetnames else wb.active
        ws_review = (
            wb["Needs_Review"]
            if "Needs_Review" in wb.sheetnames
            else wb.create_sheet("Needs_Review")
        )
        if ws_review.max_row == 1 and ws_review.cell(1, 1).value is None:
            ws_review.append(HEADERS)
    else:
        wb = Workbook()
        ws_main = wb.active
        ws_main.title = "Ledger"
        ws_main.append(HEADERS)
        ws_review = wb.create_sheet("Needs_Review")
        ws_review.append(HEADERS)

    for rec in records:
        row = _record_to_row(rec)
        ws_main.append(row)
        if rec.needs_review:
            ws_review.append(row)

    _style_and_autofit(ws_main)
    _style_and_autofit(ws_review)
    wb.save(xlsx_path)


def append_to_google_sheets(records: list[InvoiceRecord]) -> bool:
    sheet_id = os.getenv("GOOGLE_SHEET_ID", "").strip()
    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if not sheet_id or not creds_path:
        return False
    gc = gspread.service_account(filename=creds_path)
    sh = gc.open_by_key(sheet_id)
    ws = sh.sheet1
    if not ws.get_all_values():
        ws.append_row(HEADERS)
    ws.append_rows([_record_to_row(rec) for rec in records])
    return True
