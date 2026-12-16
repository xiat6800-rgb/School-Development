"""通知一覧・既読処理。"""

from __future__ import annotations

from flask import abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.notifications import bp
from app.services import notification_service
from app.services.errors import NotFoundError


@bp.get("/")
@login_required
def index():
    """本人の通知一覧を表示する。"""
    notifications = notification_service.list_notifications(current_user.id)
    return render_template(
        "notifications/index.html",
        notifications=notifications,
        unread_count=sum(1 for item in notifications if not item.is_read),
    )


@bp.post("/<int:notification_id>/read")
@login_required
def mark_read(notification_id: int):
    """通知を既読にし、関連画面へ移動する。"""
    try:
        notification = notification_service.mark_read(
            current_user.id, notification_id
        )
    except NotFoundError:
        db.session.rollback()
        abort(404)
    db.session.commit()

    link_path = notification.link_path
    if link_path and link_path.startswith("/"):
        return redirect(link_path)
    return redirect(url_for("notifications.index"))


@bp.post("/read-all")
@login_required
def mark_all_read():
    """未読通知をすべて既読にする。"""
    count = notification_service.mark_all_read(current_user.id)
    db.session.commit()
    if count:
        flash(f"{count} 件の通知を既読にしました。", "success")
    return redirect(url_for("notifications.index"))
