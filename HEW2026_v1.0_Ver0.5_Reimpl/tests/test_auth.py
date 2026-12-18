"""M1 認証: 登録・ログイン・ログアウト・復旧コード・セッション失効。"""

from __future__ import annotations

from app.models import BonusGrant, User, WalletTransaction
from tests.helpers import (
    DEFAULT_PASSWORD,
    extract_recovery_code,
    login,
    logout,
    register,
)


def test_registration_normalizes_username_and_grants_bonus(client, app):
    code = register(client, username="Artist_01")

    with app.app_context():
        user = User.query.filter_by(username="artist_01").one()
        assert user.disp_name == f"user{user.id}"
        assert user.point_balance == 1000
        assert user.password_hash != DEFAULT_PASSWORD
        assert user.recovery_code_hash not in (None, code.replace("-", ""))
        assert user.check_password(DEFAULT_PASSWORD)
        assert user.check_recovery_code(code.replace("-", ""))

        transaction = WalletTransaction.query.filter_by(user_id=user.id).one()
        assert (transaction.transaction_type, transaction.amount) == (
            "bonus",
            1000,
        )
        assert transaction.balance_after == 1000
        assert transaction.idempotency_key == f"bonus:{transaction.id}"

        grant = BonusGrant.query.filter_by(user_id=user.id).one()
        assert (grant.bonus_type, grant.amount) == ("signup", 1000)
        assert grant.scope_key == f"signup:{user.id}"
        assert grant.wallet_transaction_id == transaction.id


def test_registration_shows_recovery_code_only_once(client):
    first = register(client)
    assert len(first.replace("-", "")) == 16

    second = client.get("/auth/recovery-code", follow_redirects=True)
    assert "復旧コードは一度だけ表示されます" in second.get_data(as_text=True)


def test_duplicate_username_is_case_insensitive(client, app):
    register(client, username="artist01")
    logout(client)

    response = client.post(
        "/auth/register",
        data={
            "username": "ARTIST01",
            "password": DEFAULT_PASSWORD,
            "password_confirm": DEFAULT_PASSWORD,
        },
    )
    assert response.status_code == 200
    assert "このユーザー名は既に使われています" in response.get_data(as_text=True)
    with app.app_context():
        assert User.query.filter_by(username="artist01").count() == 1


def test_registration_validation_errors(client, app):
    response = client.post(
        "/auth/register",
        data={
            "username": "ab",
            "password": "short",
            "password_confirm": "different",
        },
    )
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "ユーザー名は 3〜20 文字" in html
    assert "パスワードは 8〜128 文字" in html
    assert "パスワードが一致しません" in html
    with app.app_context():
        assert User.query.count() == 0


def test_invalid_username_characters_are_rejected(client):
    response = client.post(
        "/auth/register",
        data={
            "username": "artist 01",
            "password": DEFAULT_PASSWORD,
            "password_confirm": DEFAULT_PASSWORD,
        },
    )
    assert "半角英小文字・数字・アンダースコア" in response.get_data(as_text=True)


def test_login_and_logout(client):
    register(client)
    logout(client)

    bad = login(client, password="wrong-password")
    assert "ユーザー名またはパスワードが正しくありません" in bad.get_data(
        as_text=True
    )

    good = login(client)
    assert "ログインしました" in good.get_data(as_text=True)
    assert client.get("/account/").status_code == 200

    out = logout(client)
    assert "ログアウトしました" in out.get_data(as_text=True)
    assert client.get("/account/").status_code == 302


def test_recovery_code_resets_password_and_is_single_use(client):
    code = register(client)
    logout(client)

    response = client.post(
        "/auth/recover",
        data={
            "username": "artist01",
            "recovery_code": code,
            "password": "newpassword123",
            "password_confirm": "newpassword123",
        },
        follow_redirects=True,
    )
    assert "パスワードを再設定しました" in response.get_data(as_text=True)

    # 再設定後はログインしていない。旧パスワードでは入れない。
    old_password_login = login(client, password=DEFAULT_PASSWORD)
    assert old_password_login.status_code == 200
    assert client.get("/account/").status_code == 302

    reused = client.post(
        "/auth/recover",
        data={
            "username": "artist01",
            "recovery_code": code,
            "password": "anotherpass123",
            "password_confirm": "anotherpass123",
        },
    )
    assert "ユーザー名または復旧コードが正しくありません" in reused.get_data(
        as_text=True
    )

    login(client, password="newpassword123")
    assert client.get("/account/").status_code == 200


def test_password_reset_invalidates_existing_sessions(app):
    first = app.test_client()
    second = app.test_client()

    code = register(first)
    login(second)
    assert second.get("/account/").status_code == 200

    other = app.test_client()
    other.post(
        "/auth/recover",
        data={
            "username": "artist01",
            "recovery_code": code,
            "password": "newpassword123",
            "password_confirm": "newpassword123",
        },
    )

    for stale_client in (first, second):
        response = stale_client.get("/account/")
        assert response.status_code == 302
        assert "/auth/login" in response.headers["Location"]


def test_reissue_requires_password_and_invalidates_old_code(client):
    old_code = register(client)

    wrong = client.post(
        "/account/recovery-code", data={"password": "wrong-password"}
    )
    assert wrong.status_code == 400
    assert "現在のパスワードが正しくありません" in wrong.get_data(as_text=True)

    issued = client.post(
        "/account/recovery-code", data={"password": DEFAULT_PASSWORD}
    )
    assert issued.status_code == 200
    new_code = extract_recovery_code(issued)
    assert new_code != old_code

    logout(client)

    old_attempt = client.post(
        "/auth/recover",
        data={
            "username": "artist01",
            "recovery_code": old_code,
            "password": "brandnewpass1",
            "password_confirm": "brandnewpass1",
        },
    )
    assert "ユーザー名または復旧コードが正しくありません" in old_attempt.get_data(
        as_text=True
    )

    new_attempt = client.post(
        "/auth/recover",
        data={
            "username": "artist01",
            "recovery_code": new_code,
            "password": "brandnewpass1",
            "password_confirm": "brandnewpass1",
        },
        follow_redirects=True,
    )
    assert "パスワードを再設定しました" in new_attempt.get_data(as_text=True)


def test_register_page_warns_that_lost_credentials_are_unrecoverable(client):
    """パスワードと復旧コードの両方を失うと復旧不可であることを明示する。"""
    html = client.get("/auth/register").get_data(as_text=True)
    assert "パスワードと復旧コードの両方を失った場合" in html
    assert "アカウントを復旧できません" in html
