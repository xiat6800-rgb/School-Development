"""時刻ユーティリティ。

DB には UTC の naive datetime を保存し、画面表示は日本時間に変換する。
``datetime.utcnow()`` は非推奨のため、明示的に timezone 付きで取得して
naive UTC に落とす。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
JST = ZoneInfo("Asia/Tokyo")


def utcnow() -> datetime:
    """現在時刻を naive UTC で返す（DB 保存用）。"""
    return datetime.now(UTC).replace(tzinfo=None)


def to_jst(value: datetime | None) -> datetime | None:
    """naive UTC の datetime を日本時間の aware datetime に変換する。"""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(JST)


def format_jst(value: datetime | None, fmt: str = "%Y/%m/%d %H:%M") -> str:
    """naive UTC の datetime を日本時間の文字列にする。"""
    converted = to_jst(value)
    if converted is None:
        return ""
    return converted.strftime(fmt)


def jst_now() -> datetime:
    """日本時間の aware datetime を返す。"""
    return datetime.now(JST)


def jst_today() -> date:
    """日本時間の暦日を返す。ボーナスの付与日判定に使う。"""
    return jst_now().date()


def jst_date(value: datetime) -> date:
    """naive UTC の datetime を日本時間の暦日に変換する。"""
    converted = to_jst(value)
    return converted.date() if converted is not None else jst_today()
