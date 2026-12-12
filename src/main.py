import argparse
import os
import shutil
import time
from pathlib import Path
from dotenv import load_dotenv
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from .exporter import (
    append_to_google_sheets,
    export_to_csv,
    export_to_xlsx,
    load_existing_keys,
)
from .extractor import extract_invoice_data
from .models import InvoiceRecord
from .ocr import extract_text_from_file

SUPPORTED_EXTS = {".pdf", ".png", ".jpg", ".jpeg"}
BASE_DIR = Path(__file__).resolve().parent.parent
INPUT_DIR = BASE_DIR / "input_invoices"
PROCESSED_DIR = BASE_DIR / "processed"
OUTPUT_CSV = BASE_DIR / "output" / "invoices_ledger.csv"
OUTPUT_XLSX = BASE_DIR / "output" / "invoices_ledger.xlsx"


def _check_env() -> bool:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        print(
            "ERROR: GEMINI_API_KEY is not set.\n"
            "Setup instructions:\n"
            "  1. Copy .env.example to .env (chmod 600 .env)\n"
            "  2. Set GEMINI_API_KEY=<your-key> in .env or export GEMINI_API_KEY=<your-key>"
        )
        return False
    return True


def process_pending_files(
    input_dir: Path = INPUT_DIR,
    output_dir: Path = BASE_DIR / "output",
    processed_dir: Path | None = None,
) -> list[InvoiceRecord]:
    input_dir.mkdir(parents=True, exist_ok=True)
    proc_dir = processed_dir if processed_dir is not None else (
        PROCESSED_DIR if input_dir == INPUT_DIR else output_dir / "processed"
    )
    proc_dir.mkdir(parents=True, exist_ok=True)
    output_csv = output_dir / "invoices_ledger.csv"
    output_xlsx = output_dir / "invoices_ledger.xlsx"

    existing_keys = load_existing_keys(output_csv)
    new_records: list[InvoiceRecord] = []

    files = sorted(
        p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    )
    for file_path in files:
        try:
            text = extract_text_from_file(file_path)
            record = extract_invoice_data(text, file_path.name)
            dedup_key = (
                record.vendor_name.strip().lower(),
                record.invoice_number.strip().lower(),
            )
            if dedup_key in existing_keys:
                print(f"[SKIP DUPLICATE] {file_path.name} -> {dedup_key}")
            else:
                existing_keys.add(dedup_key)
                new_records.append(record)
                print(
                    f"[OK] {file_path.name} -> {record.vendor_name} | "
                    f"{record.invoice_number} | {record.currency} {record.total_amount:.2f} | "
                    f"needs_review={record.needs_review}"
                )
            shutil.move(str(file_path), str(proc_dir / file_path.name))
        except Exception as exc:
            print(f"[ERROR] {file_path.name}: {exc}")

    if new_records:
        export_to_csv(new_records, output_csv)
        export_to_xlsx(new_records, output_xlsx)
        if append_to_google_sheets(new_records):
            print("[SHEETS] Appended rows to Google Sheets.")

    return new_records


def _print_table(records: list[InvoiceRecord]) -> None:
    if not records:
        print("No new invoices processed.")
        return
    print("\n" + "=" * 100)
    print(
        f"{'Vendor':<24} {'Invoice #':<16} {'Date':<12} {'Curr':<5} "
        f"{'Subtotal':>9} {'Tax':>8} {'Total':>9} {'Conf':>5} {'Review':<6}"
    )
    print("-" * 100)
    for r in records:
        print(
            f"{r.vendor_name[:23]:<24} {r.invoice_number[:15]:<16} {r.invoice_date:<12} "
            f"{r.currency:<5} {r.subtotal:>9.2f} {r.tax_amount:>8.2f} {r.total_amount:>9.2f} "
            f"{r.confidence_score:>5.2f} {str(r.needs_review):<6}"
        )
    print("=" * 100)


class _InvoiceHandler(FileSystemEventHandler):
    def on_created(self, event) -> None:
        if not event.is_directory:
            time.sleep(0.5)
            records = process_pending_files()
            if records:
                _print_table(records)


def reset_demo() -> None:
    """Move processed/*.pdf back to input_invoices/ and clear output/."""
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)

    moved = 0
    for pdf in PROCESSED_DIR.glob("*.pdf"):
        shutil.move(str(pdf), str(INPUT_DIR / pdf.name))
        moved += 1

    cleared = 0
    for out_file in OUTPUT_CSV.parent.iterdir():
        if out_file.is_file():
            out_file.unlink()
            cleared += 1

    print(f"[RESET DEMO] Moved {moved} PDF(s) to {INPUT_DIR} and cleared {cleared} output file(s).")


def main() -> None:
    load_dotenv(BASE_DIR / ".env")
    parser = argparse.ArgumentParser(description="PDF Invoice & Receipt Extractor")
    parser.add_argument("--once", action="store_true", help="Process pending files and exit")
    parser.add_argument("--watch", action="store_true", help="Watch input_invoices/ continuously")
    parser.add_argument(
        "--reset-demo",
        action="store_true",
        help="Move processed/*.pdf back to input_invoices/ and clear output/",
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=INPUT_DIR,
        help="Directory containing input invoices",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=BASE_DIR / "output",
        help="Directory for output CSV/XLSX files",
    )
    args = parser.parse_args()

    if args.reset_demo:
        reset_demo()
        if not args.once and not args.watch:
            return

    if not _check_env():
        raise SystemExit(1)

    records = process_pending_files(input_dir=args.input_dir, output_dir=args.output_dir)
    _print_table(records)

    if args.watch and not args.once:
        observer = Observer()
        observer.schedule(_InvoiceHandler(), str(INPUT_DIR), recursive=False)
        observer.start()
        print(f"Watching {INPUT_DIR} for new invoices... (Ctrl+C to stop)")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            observer.stop()
        observer.join()


if __name__ == "__main__":
    main()
