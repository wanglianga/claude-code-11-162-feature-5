"""元数据：健康检查、虚构政策、账号指南、结构化票据样例、演示剧本目录。"""
from __future__ import annotations

from fastapi import APIRouter

from ..policy import ACCOUNTS_GUIDE, COMPANY, POLICY_ARTICLES, SAMPLE_RECEIPTS
from ..demo_actions import SCENARIO_CATALOG

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("/health")
def health():
    return {"ok": True, "service": "hj-travel-expense", "company": COMPANY["name"],
            "protocol": COMPANY["settlement_protocol"]}


@router.get("/policy")
def policy():
    return {"company": COMPANY, "articles": POLICY_ARTICLES}


@router.get("/accounts")
def accounts():
    return {"accounts": ACCOUNTS_GUIDE, "default_password": "demo1234"}


@router.get("/sample-receipts")
def sample_receipts():
    return {"samples": SAMPLE_RECEIPTS}


@router.get("/scenarios")
def scenarios():
    return {"scenarios": SCENARIO_CATALOG}
