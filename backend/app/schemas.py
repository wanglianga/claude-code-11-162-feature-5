"""API 请求模型。金额字段统一为整数分；也兼容 "600.00" 元字符串。"""
from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from .money import parse_cents_payload

Cents = Annotated[int, BeforeValidator(parse_cents_payload)]
OptCents = Annotated[int | None, BeforeValidator(lambda v: None if v is None else parse_cents_payload(v))]


class BaseIn(BaseModel):
    model_config = ConfigDict(extra="ignore")


class LoginIn(BaseIn):
    username: str
    password: str


class TripIn(BaseIn):
    purpose: str = Field(min_length=2, max_length=200)
    destinations: list[str] = Field(default_factory=list)
    start_date: str
    end_date: str
    submit: bool = True


class TripApproveIn(BaseIn):
    scope_note: str = ""
    approved_scope: dict[str, Any] = Field(default_factory=dict)
    note: str = ""


class TripRejectIn(BaseIn):
    reason: str = Field(min_length=2)


class OrgChangeIn(BaseIn):
    employee_id: int
    new_manager_id: int
    reason: str = ""


class ReceiptIn(BaseIn):
    receipt_no: str = Field(min_length=1, max_length=80)
    issuer: str = ""
    kind: str = "other"
    title: str = ""
    total_cents: Cents = Field(gt=0)
    service_start: str | None = None
    service_end: str | None = None
    period_evidence: str = ""
    file_name: str = ""
    file_content: str | None = None  # 模拟文件文本/内容，用于计算内容哈希
    content_sha256: str | None = None
    sample: dict[str, Any] = Field(default_factory=dict)


class ReportIn(BaseIn):
    trip_id: int
    title: str = ""


class ReportSubmitIn(BaseIn):
    declaration_text: str = ""


class LineIn(BaseIn):
    receipt_id: int
    category: str = "其他"
    description: str = ""
    payer_type: str = "self"  # self | company | third_party
    payer_name: str = ""
    paid_cents: Cents = Field(gt=0)
    business_cents: Cents = Field(ge=0)
    private_cents: Cents = Field(ge=0)
    service_start: str | None = None
    service_end: str | None = None
    period_basis: str = ""
    payment_evidence: str = ""  # 付款依据（支付凭证/流水描述），更换即触发重核


class LineUpdateIn(LineIn):
    pass


class SupplementIn(BaseIn):
    evidence: str = Field(min_length=2)
    file_name: str = ""


class VerifyIn(BaseIn):
    recognized_cents: Cents = Field(ge=0)
    note: str = ""


class ReturnIn(BaseIn):
    reason: str = Field(min_length=2)


class DenyIn(BaseIn):
    reason: str = Field(min_length=2)
    evidence: str = ""


class LoanIn(BaseIn):
    trip_id: int
    requested_cents: Cents = Field(gt=0)
    reason: str = ""


class LoanApproveIn(BaseIn):
    approved_cents: OptCents = None
    note: str = ""


class LoanRejectIn(BaseIn):
    reason: str = Field(min_length=2)


class ExecuteIn(BaseIn):
    sim_script: str | None = None  # normal | unknown_then_ok | unknown_always | fail


class RepaymentIn(BaseIn):
    settlement_id: int | None = None
    adjustment_id: int | None = None
    amount_cents: Cents = Field(gt=0)
    receipt_ref: str = ""
    note: str = ""
    sim_script: str = "normal"


class DemoActionIn(BaseIn):
    key: str


class AssistantDeactivateIn(BaseIn):
    reason: str = "助理离职/停用"


# ---------------------------------------------------------------- 受托申报

class DelegationCreateIn(BaseIn):
    report_id: int
    assistant_id: int
    receipt_ids: list[int] = Field(default_factory=list)
    # 可见字段白名单；仅这些票面/付款字段会被服务端发给助理
    visible_fields: list[str] = Field(default_factory=list)
    expires_at: str  # ISO 或 yyyy-mm-dd
    note: str = ""


class DelegationRevokeIn(BaseIn):
    reason: str = ""


class SuggestionIn(BaseIn):
    receipt_id: int
    line_id: int | None = None
    category: str = "其他"
    description: str = ""
    payer_type: str = "self"
    payer_name: str = ""
    paid_cents: Cents = Field(gt=0)
    business_cents: Cents = Field(ge=0)
    private_cents: Cents = Field(ge=0)
    service_start: str | None = None
    service_end: str | None = None
    period_basis: str = ""
    payment_evidence: str = ""
    note: str = ""


class QuestionIn(BaseIn):
    receipt_id: int
    line_id: int | None = None
    question: str = Field(min_length=2)


class SuggestionDecisionIn(BaseIn):
    action: str  # accept | reject
    note: str = ""


class AnswerQuestionIn(BaseIn):
    answer: str = Field(min_length=1)


class VerifyLineIn(BaseIn):
    note: str = ""


class DeclareIn(BaseIn):
    confirm: bool = True
    declaration_text: str = ""
