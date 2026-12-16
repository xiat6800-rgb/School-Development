"""お気に入り登録・解除の Blueprint。"""

from __future__ import annotations

from flask import Blueprint

bp = Blueprint("favorites", __name__, url_prefix="/favorites")

from app.favorites import routes  # noqa: E402,F401
