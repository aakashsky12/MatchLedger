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
    status: Literal["Pending", "Approved", "Rejected"]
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
