"""金额工具：系统内部一律使用整数分（CNY cents），禁止浮点记账。"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

CENTS_PER_YUAN = 100


def yuan_to_cents(value: str | int | Decimal) -> int:
    """把元（字符串/Decimal）精确转换为分。

    支持 "800"、"200.00"、"1,234.56"、整数分场景由调用方直接传 int 时视为元？
    注意：API 层金额字段统一命名为 *_cents 且直接收整数分；本函数仅用于
    种子脚本/表单中以“元”录入的场景。
    """
    if isinstance(value, int):
        return value * CENTS_PER_YUAN
    if isinstance(value, Decimal):
        d = value
    else:
        s = str(value).strip().replace(",", "").replace("￥", "").replace("¥", "")
        if not re.fullmatch(r"-?\d+(\.\d{1,2})?", s):
            raise ValueError(f"非法金额（元）: {value!r}")
        try:
            d = Decimal(s)
        except InvalidOperation as exc:  # pragma: no cover
            raise ValueError(f"非法金额（元）: {value!r}") from exc
    return int((d * CENTS_PER_YUAN).to_integral_value())


def cents_to_yuan(cents: int) -> str:
    """分 -> 两位小数字符串，如 60000 -> '600.00'。"""
    if cents is None:
        return ""
    sign = "-" if cents < 0 else ""
    c = abs(int(cents))
    return f"{sign}{c // CENTS_PER_YUAN}.{c % CENTS_PER_YUAN:02d}"


def format_yuan(cents: int) -> str:
    """带千分位的展示金额。"""
    s = cents_to_yuan(cents)
    if s.startswith("-"):
        head, tail = s[0], s[1:]
    else:
        head, tail = "", s
    yuan, frac = tail.split(".")
    return f"{head}{int(yuan):,}.{frac}"


def parse_cents_payload(v: int | str) -> int:
    """API 金额入参：整数即分；字符串若含小数点则按元解析，否则按分。"""
    if isinstance(v, int):
        return v
    s = str(v).strip()
    if "." in s:
        return yuan_to_cents(s)
    return int(s)
