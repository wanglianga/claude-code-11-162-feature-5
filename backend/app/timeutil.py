"""时间工具：统一 UTC+8 展示用 ISO 字符串；种子可显式传入历史时间。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))


def now_cst() -> datetime:
    return datetime.now(CST)


def iso(dt: datetime | None = None) -> str:
    return (dt or now_cst()).strftime("%Y-%m-%dT%H:%M:%S+08:00")


def iso_date(d: str) -> str:
    """把 '2026-11-16' 变成当天 09:00 的 ISO（种子用）。"""
    dt = datetime.strptime(d, "%Y-%m-%d").replace(hour=9, minute=0, tzinfo=CST)
    return dt.strftime("%Y-%m-%dT%H:%M:%S+08:00")


def at(d: str, hm: str = "09:00") -> str:
    dt = datetime.strptime(f"{d} {hm}", "%Y-%m-%d %H:%M").replace(tzinfo=CST)
    return dt.strftime("%Y-%m-%dT%H:%M:%S+08:00")


def today_str() -> str:
    return now_cst().strftime("%Y-%m-%d")
