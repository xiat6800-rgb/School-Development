"""公開ページのルート。"""

from __future__ import annotations

from flask import jsonify, render_template

from app.main import bp
from app.services import browse_service, tag_service
from app.timeutil import utcnow


@bp.get("/")
def index():
    """トップページを表示する。"""
    return render_template(
        "main/index.html",
        tags=tag_service.list_tags(),
        active_auctions=browse_service.list_active_auctions(limit=8),
        public_artworks=browse_service.list_public_artworks(limit=12),
        now=utcnow(),
    )


@bp.get("/healthz")
def healthz():
    """稼働確認用のエンドポイント。"""
    return jsonify(status="ok", app="HEW2026 Ver0.5")
