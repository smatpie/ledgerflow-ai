import os
import time
from google import genai
from google.genai import types
from .models import InvoiceRecord

PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODEL = "gemini-3.8-flash"

SYSTEM_PROMPT = (
    "You are an expert accounting data extractor. Extract structured invoice/receipt "
    "fields accurately from the provided text. Return dates in YYYY-MM-DD format and "
    "3-letter ISO currency codes. Do not invent missing values; use null for absent tax IDs."
)


def apply_guardrails(record: InvoiceRecord) -> InvoiceRecord:
    """Apply deterministic math and confidence guardrails."""
    math_diff = abs((record.subtotal + record.tax_amount) - record.total_amount)
    if math_diff > 0.05 or record.confidence_score < 0.85:
        record.needs_review = True
    return record


def extract_invoice_with_usage(text: str, filename: str) -> tuple[InvoiceRecord, int]:
    """Call Gemini with structured Pydantic output and return (record, tokens_used)."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    client = genai.Client(api_key=api_key)
    prompt = f"Filename: {filename}\n\nExtracted Text:\n{text}"
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        response_schema=InvoiceRecord,
        temperature=0.0,
    )

    last_err: Exception | None = None
    for model_name in (PRIMARY_MODEL, FALLBACK_MODEL):
        for attempt, delay in enumerate((2, 4, 8), start=1):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config,
                )
                record = InvoiceRecord.model_validate_json(response.text)
                usage = getattr(response, "usage_metadata", None)
                tokens = int(getattr(usage, "total_token_count", 0) or 0)
                return apply_guardrails(record), tokens
            except Exception as exc:
                last_err = exc
                err_str = str(exc)
                is_transient = any(
                    code in err_str
                    for code in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED")
                )
                if is_transient and attempt < 3:
                    time.sleep(delay)
                    continue
                break

    raise RuntimeError(f"Extraction failed on all models: {last_err}")


def extract_invoice_data(text: str, filename: str) -> InvoiceRecord:
    """Call Gemini with structured Pydantic output and fallback model."""
    record, _ = extract_invoice_with_usage(text, filename)
    return record
