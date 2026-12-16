"""公開ページのルート。"""

from __future__ import annotations

from flask import jsonify, render_template

from app.main import bp


@bp.get("/")
def index():
    """トップページを表示する。"""
    return render_template("main/index.html")


@bp.get("/healthz")
def healthz():
    """稼働確認用のエンドポイント。"""
    return jsonify(status="ok", app="HEW2026 Ver0.5")
