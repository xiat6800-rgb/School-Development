"""認証ルート。

登録・ログイン・ログアウト・復旧コードによるパスワード再設定を扱う。
副作用のある POST はすべて Flask-WTF の CSRF 検証を通る。
"""

from __future__ import annotations

from urllib.parse import urlparse

from flask import (
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user

from app.auth import bp
from app.auth.forms import LoginForm, RecoverForm, RegisterForm
from app.services import auth_service
from app.services.auth_service import format_recovery_code
from app.services.errors import BusinessError


def _safe_next_target(raw: str | None) -> str | None:
    """ログイン後の遷移先が同一サイト内かを検証する。"""
    if not raw:
        return None
    parsed = urlparse(raw)
    if parsed.scheme or parsed.netloc:
        return None
    if not raw.startswith("/") or raw.startswith("//"):
        return None
    return raw


@bp.route("/register", methods=["GET", "POST"])
def register():
    """利用者を登録し、復旧コードを一度だけ表示する。"""
    if current_user.is_authenticated:
        return redirect(url_for("account.show_account"))

    form = RegisterForm()
    if form.validate_on_submit():
        try:
            user, recovery_code = auth_service.register_user(
                form.username.data, form.password.data
            )
        except BusinessError as error:
            form.username.errors.append(str(error))
        else:
            session.clear()
            login_user(user)
            session["pending_recovery_code"] = recovery_code
            flash("登録が完了しました。復旧コードを確認してください。", "success")
            return redirect(url_for("auth.show_recovery_code"))

    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    """ユーザー名とパスワードでログインする。"""
    if current_user.is_authenticated:
        return redirect(url_for("account.show_account"))

    form = LoginForm()
    if form.validate_on_submit():
        user = auth_service.authenticate(
            form.username.data, form.password.data
        )
        if user is None:
            form.password.errors.append(
                "ユーザー名またはパスワードが正しくありません。"
            )
        else:
            session.clear()
            login_user(user)
            flash("ログインしました。", "success")
            target = _safe_next_target(request.args.get("next"))
            return redirect(target or url_for("account.show_account"))

    return render_template("auth/login.html", form=form)


@bp.post("/logout")
@login_required
def logout():
    """ログアウトする。"""
    logout_user()
    flash("ログアウトしました。", "info")
    return redirect(url_for("main.index"))


@bp.get("/recovery-code")
@login_required
def show_recovery_code():
    """登録直後に復旧コードを一度だけ表示する。"""
    recovery_code = session.pop("pending_recovery_code", None)
    if not recovery_code:
        flash("復旧コードは一度だけ表示されます。", "info")
        return redirect(url_for("account.show_account"))
    return render_template(
        "auth/recovery_code.html",
        recovery_code=format_recovery_code(recovery_code),
    )


@bp.route("/recover", methods=["GET", "POST"])
def reset_password():
    """ユーザー名と復旧コードでパスワードを再設定する。"""
    if current_user.is_authenticated:
        return redirect(url_for("account.show_account"))

    form = RecoverForm()
    if form.validate_on_submit():
        try:
            auth_service.reset_password(
                form.username.data,
                form.recovery_code.data,
                form.password.data,
            )
        except BusinessError as error:
            form.recovery_code.errors.append(str(error))
        else:
            flash(
                "パスワードを再設定しました。新しいパスワードでログインしてください。"
                "使用した復旧コードは無効になりました。",
                "success",
            )
            return redirect(url_for("auth.login"))

    return render_template("auth/recover.html", form=form)
