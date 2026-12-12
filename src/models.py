from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str = Field(description="Line item description")
    quantity: float = Field(default=1.0, description="Quantity billed")
    unit_price: float = Field(default=0.0, description="Unit price before tax")
    tax_rate: float = Field(default=0.0, description="Tax rate percentage, e.g. 18.0")
    line_total: float = Field(default=0.0, description="Total amount for this line item")


class InvoiceRecord(BaseModel):
    vendor_name: str = Field(description="Legal or trading name of the vendor")
    vendor_tax_id: str | None = Field(
        default=None, description="GSTIN, VAT, EIN, or Tax ID if present"
    )
    invoice_number: str = Field(description="Unique invoice or receipt number")
    invoice_date: str = Field(description="Invoice date formatted as YYYY-MM-DD")
    currency: str = Field(description="3-letter ISO currency code, e.g. USD, INR, EUR")
    subtotal: float = Field(description="Pre-tax subtotal amount")
    tax_amount: float = Field(description="Total tax amount (GST, VAT, sales tax, etc.)")
    total_amount: float = Field(description="Final total amount payable")
    category: str = Field(
        description="Expense category, e.g. Software, Logistics, Inventory, Utilities"
    )
    line_items_summary: str = Field(
        description="Concise summary of billed line items"
    )
    line_items: list[LineItem] = Field(
        default_factory=list,
        description="Structured line items extracted from the invoice",
    )
    confidence_score: float = Field(
        ge=0.0, le=1.0, description="Extraction confidence score between 0.0 and 1.0"
    )
    needs_review: bool = Field(
        default=False,
        description="True if math discrepancy, low confidence, or ambiguity exists",
    )
