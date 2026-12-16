"""アプリ内通知の作成・取得・既読処理。"""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.notification import Notification
from app.services.errors import NotFoundError


def create_notification(
    *,
    user_id: int,
    notification_type: str,
    title: str,
    message: str,
    dedupe_key: str,
    related_auction_id: int | None = None,
    related_bid_id: int | None = None,
    link_path: str | None = None,
) -> tuple[Notification, bool]:
    """通知を 1 件作成する。同じ ``dedupe_key`` があれば既存を返す。"""
    existing = Notification.query.filter_by(dedupe_key=dedupe_key).first()
    if existing is not None:
        return existing, False

    notification = Notification(
        user_id=user_id,
        notification_type=notification_type,
        title=title,
        message=message,
        dedupe_key=dedupe_key,
        related_auction_id=related_auction_id,
        related_bid_id=related_bid_id,
        link_path=link_path,
    )
    try:
        with db.session.begin_nested():
            db.session.add(notification)
            db.session.flush()
    except IntegrityError:
        existing = Notification.query.filter_by(dedupe_key=dedupe_key).first()
        if existing is None:
            raise
        return existing, False
    return notification, True


def list_notifications(user_id: int, limit: int = 100) -> list[Notification]:
    """本人の通知を新しい順に返す。"""
    return (
        Notification.query.filter_by(user_id=user_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .all()
    )


def unread_count(user_id: int) -> int:
    """本人の未読通知数を返す。"""
    return Notification.query.filter_by(
        user_id=user_id, is_read=False
    ).count()


def mark_read(user_id: int, notification_id: int) -> Notification:
    """本人の通知を既読にする。他人の通知は 404 として扱う。"""
    notification = Notification.query.filter_by(
        id=notification_id, user_id=user_id
    ).first()
    if notification is None:
        raise NotFoundError("通知が見つかりません。")
    notification.is_read = True
    return notification


def mark_all_read(user_id: int) -> int:
    """本人の未読通知をすべて既読にし、件数を返す。"""
    return Notification.query.filter_by(
        user_id=user_id, is_read=False
    ).update({"is_read": True}, synchronize_session="fetch")
