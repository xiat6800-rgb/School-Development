"""共通のエラーハンドリング。

画面には日本語の固定メッセージだけを返し、例外内容・スタックトレースは
レスポンスに含めない。詳細はサーバーログに残す。
"""

from __future__ import annotations

from flask import Flask, render_template, request
from flask_wtf.csrf import CSRFError


def register_error_handlers(app: Flask) -> None:
    """400 / 403 / 404 / 500 のハンドラを登録する。"""

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error: CSRFError):
        app.logger.warning(
            "CSRF 検証に失敗しました: path=%s reason=%s",
            request.path,
            error.description,
        )
        return (
            render_template(
                "errors/400.html",
                message="画面の有効期限が切れたか、送信元を確認できませんでした。"
                "お手数ですが前の画面からやり直してください。",
            ),
            400,
        )

    @app.errorhandler(400)
    def handle_bad_request(error):
        return (
            render_template(
                "errors/400.html",
                message="リクエストの内容を確認できませんでした。",
            ),
            400,
        )

    @app.errorhandler(403)
    def handle_forbidden(error):
        return (
            render_template(
                "errors/403.html",
                message="このページを表示する権限がありません。",
            ),
            403,
        )

    @app.errorhandler(404)
    def handle_not_found(error):
        return (
            render_template(
                "errors/404.html",
                message="ページが見つかりません。URL をご確認ください。",
            ),
            404,
        )

    @app.errorhandler(500)
    def handle_internal_error(error):
        app.logger.exception("未処理の例外が発生しました")
        return (
            render_template(
                "errors/500.html",
                message="サーバーエラーが発生しました。時間をおいてやり直してください。",
            ),
            500,
        )
