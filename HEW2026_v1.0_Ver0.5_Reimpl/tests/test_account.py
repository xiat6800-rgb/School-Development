"""M1 アカウント: 表示名編集・ポイント表示・ボーナス履歴。"""

from __future__ import annotations

from app.models import User
from tests.helpers import DEFAULT_PASSWORD, login, logout, register


def test_account_page_shows_profile_points_and_bonus(client):
    register(client)
    response = client.get("/account/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "@artist01" in html
    assert "1,000" in html
    assert "登録ボーナス" in html


def test_display_name_can_be_updated(client, app):
    register(client)

    response = client.post(
        "/account/display-name",
        data={"disp_name": "月白アーティスト"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "表示名を更新しました" in response.get_data(as_text=True)
    with app.app_context():
        assert User.query.filter_by(username="artist01").one().disp_name == (
            "月白アーティスト"
        )


def test_display_name_rejects_blank_and_too_long(client):
    register(client)

    blank = client.post("/account/display-name", data={"disp_name": "   "})
    assert blank.status_code == 400
    assert "表示名を入力してください" in blank.get_data(as_text=True)

    too_long = client.post(
        "/account/display-name", data={"disp_name": "あ" * 51}
    )
    assert too_long.status_code == 400
    assert "50 文字以内" in too_long.get_data(as_text=True)


def test_guest_cannot_update_display_name(client):
    response = client.post("/account/display-name", data={"disp_name": "x"})
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_reissued_code_is_shown_once(client):
    register(client)
    issued = client.post(
        "/account/recovery-code", data={"password": DEFAULT_PASSWORD}
    )
    assert issued.status_code == 200
    assert "この画面を離れると" in issued.get_data(as_text=True)

    again = client.get("/account/recovery-code")
    assert again.status_code == 405


def test_account_requires_login_after_logout(client):
    register(client)
    logout(client)
    assert client.get("/account/").status_code == 302
    login(client)
    assert client.get("/account/").status_code == 200
