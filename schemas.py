from datetime import datetime
from typing import Literal, Generic, TypeVar
from pydantic import BaseModel, Field, ConfigDict, PositiveInt

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    offset: int
    limit: int


class PolicyRule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    threshold_paise: int = Field(ge=0, le=9007199254740991)
    approvers: list[PositiveInt] = Field(min_length=2, max_length=8)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rules: list[PolicyRule] = Field(max_length=20)


class Vendor(BaseModel):
    id: int
    name: str
    invoices: int
    flagged: int
    billed_paise: int


class Notification(BaseModel):
    id: int
    message: str
    batch_id: int
    first_line: int | None
    seen: bool
    created: datetime


class Audit(BaseModel):
    id: int
    actor: int | None
    action: str
    target: str
    details: dict
    created: datetime


class Account(BaseModel):
    email: str
    role: Literal["admin", "reviewer"]


class User(Account):
    id: int


class Setup(BaseModel):
    setup_required: bool


class BatchID(BaseModel):
    id: int


class Batch(BatchID):
    created: datetime


class Rules(BaseModel):
    price_tolerance_percent: float
    quantity_tolerance_percent: float


class Line(BaseModel):
    vendor: str
    invoice: str
    po: str
    sku: str
    ordered: int
    received: int
    billed: int
    price: int
    rate: int
    expected: int
    total: int
    variance: int
    issues: list[str]
    original_received: int | None = None
    combined_billed: int | None = None
    tolerance_notes: list[str] = Field(default_factory=list)


class Decision(BaseModel):
    status: Literal["Pending", "Approved", "Rejected"]
    revision: int


class History(BaseModel):
    first_line: int
    email: str
    created: datetime
    comment: str
    status: str


class Review(BaseModel):
    id: int
    invoice: str
    vendor: str
    total: int
    lines: list[int]
    status: Literal["Pending", "Approved", "Rejected", "Superseded"]
    replaces: str | None = None
    replaced_by: str | None = None
    correction_reason: str | None = None
    history: list[History]
    duplicates: list[int]
    chain: list[int]
    completed_steps: int
    next_user: int | None


class Invoice(Review):
    batch: int
    date: datetime
    items: list[Line]


class Extraction(BaseModel):
    text: str
    review_required: bool
    message: str


class Month(BaseModel):
    month: str
    batches: int
    lines: int
    exceptions: int
    variance: int


class Analytics(BaseModel):
    batches: int
    lines: int
    exceptions: int
    excess_billed_paise: int
    by_month: list[Month]


class CorrectedLine(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    billed: int = Field(ge=1, le=99999)
    rate_paise: int = Field(ge=0, le=99999999)


class Correction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    invoice: str = Field(min_length=1, max_length=64)
    revision: int = Field(ge=0, strict=True)
    reason: str = Field(min_length=1, max_length=500)
    lines: list[CorrectedLine] = Field(min_length=1, max_length=500)


class ReceiptUpdate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    line: int = Field(ge=0, lt=500)
    reference: str = Field(min_length=1, max_length=64)
    received: int = Field(ge=1, le=99999)
