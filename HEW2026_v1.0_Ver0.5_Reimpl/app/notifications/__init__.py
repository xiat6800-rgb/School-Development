"""アプリ内通知の Blueprint。"""

from __future__ import annotations

from flask import Blueprint
from flask_login import current_user

bp = Blueprint("notifications", __name__, url_prefix="/notifications")

from app.notifications import routes  # noqa: E402,F401


@bp.app_context_processor
def inject_unread_notification_count():
    """ナビゲーション用の未読通知数をテンプレートへ渡す。"""
    if current_user.is_authenticated:
        from app.services import notification_service

        return {
            "unread_notification_count": notification_service.unread_count(
                current_user.id
            )
        }
    return {"unread_notification_count": 0}
