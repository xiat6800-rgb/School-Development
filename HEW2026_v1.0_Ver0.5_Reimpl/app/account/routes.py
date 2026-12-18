"""アカウント画面のルート。

すべてログイン必須。表示名の編集と復旧コードの再発行を扱う。
"""

from __future__ import annotations

from flask import flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.account import bp
from app.account.forms import DisplayNameForm, ReissueRecoveryForm
from app.models.bonus import BonusGrant
from app.services import (
    artwork_service,
    auth_service,
    browse_service,
    favorite_service,
)
from app.services.auth_service import format_recovery_code
from app.services.errors import BusinessError


def _recent_bonus_grants(limit: int = 5) -> list[BonusGrant]:
    """本人の最近のボーナス付与履歴を返す。"""
    return (
        BonusGrant.query.filter_by(user_id=current_user.id)
        .order_by(BonusGrant.created_at.desc())
        .limit(limit)
        .all()
    )


def _render_account(
    display_form: DisplayNameForm | None = None,
    reissue_form: ReissueRecoveryForm | None = None,
    status: int = 200,
):
    return (
        render_template(
            "account/index.html",
            display_form=display_form or DisplayNameForm(obj=current_user),
            reissue_form=reissue_form or ReissueRecoveryForm(),
            bonus_grants=_recent_bonus_grants(),
            drafts=artwork_service.list_user_drafts(current_user),
            listings=browse_service.list_user_artworks(current_user.id),
            artwork_favorites=favorite_service.list_artwork_favorites(
                current_user
            ),
            auction_favorites=favorite_service.list_auction_favorites(
                current_user
            ),
        ),
        status,
    )


@bp.get("/")
@login_required
def show_account():
    """本人のアカウント画面を表示する。"""
    return _render_account()


@bp.get("/charge")
@login_required
def show_charge():
    """チャージ画面（Ver0.5 では決済未提供の案内のみ）を表示する。"""
    return render_template("account/charge.html")


@bp.post("/display-name")
@login_required
def update_display_name():
    """表示名を更新する。"""
    form = DisplayNameForm()
    if not form.validate_on_submit():
        return _render_account(display_form=form, status=400)

    try:
        auth_service.update_display_name(current_user, form.disp_name.data)
    except BusinessError as error:
        form.disp_name.errors.append(str(error))
        return _render_account(display_form=form, status=400)

    flash("表示名を更新しました。", "success")
    return redirect(url_for("account.show_account"))


@bp.post("/recovery-code")
@login_required
def regenerate_recovery_code():
    """現在のパスワードを確認して復旧コードを再発行する。

    新しいコードはこの応答でのみ表示し、再読み込みでは表示しない。
    """
    form = ReissueRecoveryForm()
    if not form.validate_on_submit():
        return _render_account(reissue_form=form, status=400)

    try:
        recovery_code = auth_service.reissue_recovery_code(
            current_user, form.password.data
        )
    except BusinessError as error:
        form.password.errors.append(str(error))
        return _render_account(reissue_form=form, status=400)

    flash("復旧コードを再発行しました。以前のコードは無効です。", "success")
    return render_template(
        "account/recovery_code.html",
        recovery_code=format_recovery_code(recovery_code),
    )
