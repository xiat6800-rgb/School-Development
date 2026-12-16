"""チャージ画面と残高不足時の導線を確認する。"""

from __future__ import annotations

from app.models.user import User
from tests.helpers import (
    create_listed_artwork,
    logout,
    register,
    set_user_balance,
)


def test_charge_screen_explains_payment_is_not_available(client, app):
    register(client, username="artist01")

    response = client.get("/account/charge")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "チャージ画面" in html
    assert "Stripe" in html
    assert "決済" in html
    assert "stripe.com" not in html

    with app.app_context():
        user = User.query.filter_by(username="artist01").one()
        assert user.point_balance == 1000


def test_charge_screen_requires_login(client):
    response = client.get("/account/charge")
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_detail_shows_charge_link_only_when_balance_is_short(client, app):
    register(client, username="artist01")
    logout(client)
    register(client, username="artist02")
    set_user_balance(app, "artist02", 50)
    _, auction_id = create_listed_artwork(
        app, username="artist01", title="残高不足の導線", start_price=100
    )

    html = client.get(f"/auctions/{auction_id}").get_data(as_text=True)
    assert "残高が不足しています" in html
    assert "/account/charge" in html

    set_user_balance(app, "artist02", 1000)
    html = client.get(f"/auctions/{auction_id}").get_data(as_text=True)
    assert "残高が不足しています" not in html
    assert "/account/charge" not in html
