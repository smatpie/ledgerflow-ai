from pathlib import Path
import numpy as np
import pymupdf
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

_ocr_engine: RapidOCR | None = None


def _get_ocr() -> RapidOCR:
    global _ocr_engine
    if _ocr_engine is None:
        _ocr_engine = RapidOCR()
    return _ocr_engine


def _ocr_image(img: Image.Image) -> str:
    ocr = _get_ocr()
    result, _ = ocr(np.array(img.convert("RGB")))
    if not result:
        return ""
    return "\n".join(line[1] for line in result if len(line) > 1)


def extract_text_from_file(file_path: Path) -> str:
    """Extract text from PDF (with OCR fallback for scanned pages) or image files."""
    suffix = file_path.suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg"}:
        with Image.open(file_path) as img:
            return _ocr_image(img)

    if suffix == ".pdf":
        chunks: list[str] = []
        with pymupdf.open(file_path) as doc:
            for page in doc:
                text = page.get_text("text").strip()
                if len(text) < 40:
                    pix = page.get_pixmap(dpi=200)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    text = _ocr_image(img)
                if text:
                    chunks.append(text)
        return "\n\n".join(chunks)

    raise ValueError(f"Unsupported file type: {suffix}")
