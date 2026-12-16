"""作品・競売のお気に入り操作。

作品と競売は別々に登録・解除する。POST 後は元の画面へ戻る。
"""

from __future__ import annotations

from flask import abort, flash, redirect, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.favorites import bp
from app.services import favorite_service
from app.services.errors import BusinessError


def _next_url(default: str) -> str:
    """POST 元へ戻るための安全なリダイレクト先を返す。"""
    target = request.form.get("next") or request.referrer
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return default


def _run(operation, *, success: str, already: str | None = None):
    try:
        _result, created = operation()
        db.session.commit()
    except BusinessError as error:
        db.session.rollback()
        abort(error.status_code)
    if created or already is None:
        flash(success, "success")
    else:
        flash(already, "warning")


@bp.post("/artworks/<int:artwork_id>")
@login_required
def add_artwork_favorite(artwork_id: int):
    """作品をお気に入りに登録する。"""
    target = _next_url(url_for("main.index"))
    _run(
        lambda: favorite_service.add_artwork_favorite(
            current_user, artwork_id
        ),
        success="作品をお気に入りに登録しました。",
        already="この作品は既にお気に入りです。",
    )
    return redirect(target)


@bp.post("/artworks/<int:artwork_id>/remove")
@login_required
def remove_artwork_favorite(artwork_id: int):
    """作品のお気に入りを解除する。"""
    target = _next_url(url_for("account.show_account"))
    favorite_service.remove_artwork_favorite(current_user, artwork_id)
    db.session.commit()
    flash("作品のお気に入りを解除しました。", "success")
    return redirect(target)


@bp.post("/auctions/<int:auction_id>")
@login_required
def add_auction_favorite(auction_id: int):
    """競売をお気に入りに登録する。"""
    target = _next_url(url_for("main.index"))
    _run(
        lambda: favorite_service.add_auction_favorite(
            current_user, auction_id
        ),
        success="オークションをお気に入りに登録しました。",
        already="このオークションは既にお気に入りです。",
    )
    return redirect(target)


@bp.post("/auctions/<int:auction_id>/remove")
@login_required
def remove_auction_favorite(auction_id: int):
    """競売のお気に入りを解除する。"""
    target = _next_url(url_for("account.show_account"))
    favorite_service.remove_auction_favorite(current_user, auction_id)
    db.session.commit()
    flash("オークションのお気に入りを解除しました。", "success")
    return redirect(target)
