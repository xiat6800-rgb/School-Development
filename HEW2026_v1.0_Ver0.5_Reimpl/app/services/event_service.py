"""イベント開催期間の判定。

Ver0.5 は 1 日開催を想定し、``EVENT_END_AT`` を過ぎたら新規登録と
描画開始を停止する。ログイン・閲覧・ダウンロードは継続する。
"""

from __future__ import annotations

from datetime import datetime

from flask import current_app

from app.timeutil import utcnow


def is_event_closed(now: datetime | None = None) -> bool:
    """イベント終了時刻を過ぎているかを返す。

    ``EVENT_END_AT`` 未設定の環境では開催中として扱う。
    """
    event_end = current_app.config.get("EVENT_END_AT")
    if event_end is None:
        return False
    return (now or utcnow()) >= event_end
