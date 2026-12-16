"""M3 出品: 入力検証・競売作成・初出品ボーナス。"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.constants import BONUS_FIRST_LISTING
from app.extensions import db
from app.models import Artwork, Auction, BonusGrant, Tag, User
from app.timeutil import utcnow
from tests.helpers import (
    login,
    logout,
    make_saved_artwork,
    register,
)


def _make_tag(app, name: str) -> int:
    with app.app_context():
        tag = Tag.query.filter_by(name=name).first()
        if tag is None:
            tag = Tag(name=name)
            db.session.add(tag)
            db.session.commit()
        return tag.id


def _setup(client, app, username: str = "artist01") -> int:
    register(client, username=username)
    return make_saved_artwork(app, username=username)


def _post_listing(client, artwork_id: int, **overrides):
    data = {
        "title": "夕暮れの街",
        "description": "時間制限の中で描いた一枚です。",
        "tag_ids": [],
        "start_price": "100",
        "duration_minutes": "10",
    }
    data.update(overrides)
    return client.post(f"/artworks/{artwork_id}/listing", data=data)


def _auction(app) -> Auction:
    return Auction.query.one()


def test_listing_form_rejects_other_user_and_draft(client, app):
    artwork_id = _setup(client, app)
    logout(client)
    register(client, username="artist02")
    response = client.get(f"/artworks/{artwork_id}/listing")
    assert response.status_code == 403

    with app.app_context():
        user = User.query.filter_by(username="artist02").one()
        draft = Artwork(artist_id=user.id, title="未保存", status="making")
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id

    response = client.get(f"/artworks/{draft_id}/listing", follow_redirects=True)
    assert "正式保存が完了していない" in response.get_data(as_text=True)

    logout(client)
    guest = client.get(f"/artworks/{artwork_id}/listing")
    assert guest.status_code == 302
    assert "/auth/login" in guest.headers["Location"]


def test_publish_creates_active_auction_and_bonus(client, app):
    artwork_id = _setup(client, app)
    tag_id = _make_tag(app, "風景")
    with app.app_context():
        balance_before = User.query.one().point_balance

    response = _post_listing(
        client,
        artwork_id,
        description="夕暮れの街を描きました。",
        tag_ids=[tag_id],
        start_price="150",
        duration_minutes="15",
    )
    assert response.status_code == 302
    assert "/auctions/" in response.headers["Location"]

    with app.app_context():
        artwork = db.session.get(Artwork, artwork_id)
        auction = _auction(app)
        user = User.query.one()

        assert artwork.status == "listed"
        assert artwork.title == "夕暮れの街"
        assert artwork.description == "夕暮れの街を描きました。"
        assert [tag.name for tag in artwork.tags] == ["風景"]

        assert auction.artwork_id == artwork.id
        assert auction.status == "active"
        assert auction.attempt_no == 1
        assert auction.duration_minutes == 15
        assert auction.start_price == 150
        assert auction.current_price == 150
        assert auction.end_time - auction.start_time == timedelta(minutes=15)

        grant = BonusGrant.query.filter_by(
            user_id=user.id, bonus_type=BONUS_FIRST_LISTING
        ).one()
        assert grant.amount == 300
        assert user.point_balance == balance_before + 300

    detail = client.get(response.headers["Location"])
    assert detail.status_code == 200
    html = detail.get_data(as_text=True)
    assert "夕暮れの街" in html
    assert "150" in html
    assert "自分の作品には入札できません" in html


def test_default_duration_is_ten_minutes(client, app):
    artwork_id = _setup(client, app)
    response = _post_listing(client, artwork_id)
    assert response.status_code == 302
    with app.app_context():
        assert _auction(app).duration_minutes == 10


@pytest.mark.parametrize("minutes", [5, 10, 15, 20])
def test_allowed_durations_are_accepted(client, app, minutes):
    artwork_id = _setup(client, app)
    response = _post_listing(
        client, artwork_id, duration_minutes=str(minutes)
    )
    assert response.status_code == 302
    with app.app_context():
        auction = _auction(app)
        assert auction.duration_minutes == minutes
        assert auction.end_time - auction.start_time == timedelta(
            minutes=minutes
        )


def test_invalid_duration_is_rejected(client, app):
    artwork_id = _setup(client, app)
    response = _post_listing(client, artwork_id, duration_minutes="7")
    assert response.status_code == 400
    assert "5・10・15・20 分" in response.get_data(as_text=True)
    with app.app_context():
        assert Auction.query.count() == 0
        assert db.session.get(Artwork, artwork_id).status == "draft"


def test_title_is_required_and_limited(client, app):
    artwork_id = _setup(client, app)

    blank = _post_listing(client, artwork_id, title="   ")
    assert blank.status_code == 400
    assert "タイトルを入力" in blank.get_data(as_text=True)

    too_long = _post_listing(client, artwork_id, title="あ" * 201)
    assert too_long.status_code == 400
    assert "200 文字以内" in too_long.get_data(as_text=True)

    with app.app_context():
        assert Auction.query.count() == 0


def test_start_price_must_be_non_negative_integer(client, app):
    artwork_id = _setup(client, app)

    negative = _post_listing(client, artwork_id, start_price="-1")
    assert negative.status_code == 400
    assert "0 以上の整数" in negative.get_data(as_text=True)

    text = _post_listing(client, artwork_id, start_price="abc")
    assert text.status_code == 400

    zero = _post_listing(client, artwork_id, start_price="0")
    assert zero.status_code == 302
    with app.app_context():
        assert _auction(app).start_price == 0


def test_tags_are_limited_and_must_exist(client, app):
    artwork_id = _setup(client, app)
    tag_ids = [_make_tag(app, "タグ%d" % index) for index in range(6)]

    too_many = _post_listing(client, artwork_id, tag_ids=tag_ids)
    assert too_many.status_code == 400
    assert "最大 5 個" in too_many.get_data(as_text=True)

    unknown = _post_listing(client, artwork_id, tag_ids=[999999])
    assert unknown.status_code == 400
    assert "見つかりません" in unknown.get_data(as_text=True)

    with app.app_context():
        assert Auction.query.count() == 0

    no_tags = _post_listing(client, artwork_id)
    assert no_tags.status_code == 302


def test_event_end_limits_listing(client, app):
    artwork_id = _setup(client, app)
    original = app.config.get("EVENT_END_AT")
    try:
        app.config["EVENT_END_AT"] = utcnow() + timedelta(minutes=4)
        too_late = _post_listing(
            client, artwork_id, duration_minutes="5"
        )
        assert too_late.status_code == 400
        assert "イベント終了" in too_late.get_data(as_text=True)

        app.config["EVENT_END_AT"] = utcnow() - timedelta(minutes=1)
        ended = _post_listing(client, artwork_id, duration_minutes="5")
        assert ended.status_code == 400

        app.config["EVENT_END_AT"] = utcnow() + timedelta(minutes=30)
        allowed = _post_listing(
            client, artwork_id, duration_minutes="5"
        )
        assert allowed.status_code == 302
    finally:
        app.config["EVENT_END_AT"] = original


def test_unsaved_artwork_cannot_be_listed(client, app):
    register(client)
    with app.app_context():
        user = User.query.one()
        artwork = Artwork(
            artist_id=user.id,
            title="未保存",
            status="draft",
            official_saved_at=None,
        )
        db.session.add(artwork)
        db.session.commit()
        artwork_id = artwork.id

    response = _post_listing(client, artwork_id)
    assert response.status_code == 400
    assert "正式保存" in response.get_data(as_text=True)
    with app.app_context():
        assert Auction.query.count() == 0


def test_artwork_cannot_have_two_active_auctions(client, app):
    artwork_id = _setup(client, app)
    first = _post_listing(client, artwork_id)
    assert first.status_code == 302

    second = _post_listing(client, artwork_id, title="二重出品")
    assert second.status_code == 400
    assert "既に出品" in second.get_data(as_text=True)
    with app.app_context():
        assert Auction.query.count() == 1


def test_first_listing_bonus_is_once_per_account(client, app):
    register(client)
    first_artwork = make_saved_artwork(app, "artist01")
    second_artwork = make_saved_artwork(app, "artist01")
    with app.app_context():
        balance_after_saves = User.query.one().point_balance

    assert _post_listing(client, first_artwork).status_code == 302
    assert _post_listing(
        client, second_artwork, title="二枚目"
    ).status_code == 302

    with app.app_context():
        assert BonusGrant.query.filter_by(
            bonus_type=BONUS_FIRST_LISTING
        ).count() == 1
        assert Auction.query.count() == 2
        assert User.query.one().point_balance == balance_after_saves + 300


def test_account_shows_listing_history(client, app):
    artwork_id = _setup(client, app)
    response = _post_listing(client, artwork_id)
    assert response.status_code == 302

    account = client.get("/account/")
    html = account.get_data(as_text=True)
    assert account.status_code == 200
    assert "出品履歴" in html
    assert "夕暮れの街" in html
    assert "出品中" in html


def test_login_required_for_listing_post(client):
    response = client.post("/artworks/1/listing", data={})
    assert response.status_code == 302
    assert "/auth/login" in response.headers["Location"]


def test_login_after_logout_can_list(client, app):
    artwork_id = _setup(client, app)
    logout(client)
    login(client)
    assert client.get(f"/artworks/{artwork_id}/listing").status_code == 200


def test_duplicate_tag_ids_are_deduplicated(client, app):
    """同じタグを複数回送っても 1 件だけ関連付ける。"""
    artwork_id = _setup(client, app)
    tag_id = _make_tag(app, "風景")

    response = _post_listing(
        client, artwork_id, tag_ids=[str(tag_id)] * 6
    )
    assert response.status_code == 302

    with app.app_context():
        artwork = db.session.get(Artwork, artwork_id)
        assert len(artwork.tags) == 1
        assert len(artwork.tag_links) == 1
