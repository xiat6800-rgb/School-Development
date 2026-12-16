"""競売（商品詳細）の Blueprint。"""

from __future__ import annotations

from flask import Blueprint

bp = Blueprint("auctions", __name__, url_prefix="/auctions")

from app.auctions import routes  # noqa: E402,F401
