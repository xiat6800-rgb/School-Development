"""M3 公開閲覧・商品詳細・タグ AND 検索・プレビュー権限。"""

from __future__ import annotations

from datetime import timedelta

from app.extensions import db
from app.models import Artwork, Auction, Bid, Tag, User
from app.services import browse_service
from app.timeutil import utcnow
from tests.helpers import (
    create_listed_artwork,
    login,
    logout,
    make_saved_artwork,
    register,
)


def _tag_id(app, name: str) -> int:
    with app.app_context():
        return Tag.query.filter_by(name=name).one().id


def _post_listing(client, artwork_id: int, title: str = "公開する作品"):
    return client.post(
        f"/artworks/{artwork_id}/listing",
        data={
            "title": title,
            "description": "説明",
            "tag_ids": [],
            "start_price": "100",
            "duration_minutes": "10",
        },
    )


def test_home_lists_public_artworks_and_active_auctions(client, app):
    register(client)
    active_id, active_auction_id = create_listed_artwork(
        app, title="開催中の作品", end_in_minutes=10
    )
    create_listed_artwork(app, title="終了した作品", end_in_minutes=-10)

    with app.app_context():
        user = User.query.one()
        draft = Artwork(
            artist_id=user.id,
            title="非公開の下書き",
            status="draft",
            official_saved_at=utcnow(),
            original_png_path="originals/draft.png",
            layer_zip_path="layers/draft.zip",
        )
        hidden = Artwork(
            artist_id=user.id,
            title="非表示の作品",
            status="listed",
            visibility="hidden",
            official_saved_at=utcnow(),
            original_png_path="originals/hidden.png",
            layer_zip_path="layers/hidden.zip",
        )
        db.session.add_all([draft, hidden])
        db.session.commit()

        active = browse_service.list_active_auctions()
        assert [auction.artwork.title for auction in active] == [
            "開催中の作品"
        ]

    home = client.get("/")
    html = home.get_data(as_text=True)
    assert home.status_code == 200
    assert "開催中のオークション" in html
    assert "開催中の作品" in html
    assert f"/artworks/{active_id}/preview" in html
    assert f"/auctions/{active_auction_id}" in html
    assert "非公開の下書き" not in html
    assert "非表示の作品" not in html


def test_auction_detail_shows_read_only_information(client, app):
    register(client)
    artwork_id, auction_id = create_listed_artwork(
        app, title="詳細を見る作品", start_price=100
    )
    with app.app_context():
        artwork = db.session.get(Artwork, artwork_id)
        db.session.add(
            Bid(
                auction_id=auction_id,
                bidder_id=artwork.artist_id,
                bid_amount=120,
                charged_amount=120,
                bid_status="accepted",
            )
        )
        db.session.commit()

    response = client.get(f"/auctions/{auction_id}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "詳細を見る作品" in html
    assert "現在価格" in html
    assert "120" in html
    assert "入札履歴" in html
    assert "自分の作品には入札できません" in html
    assert "作品をお気に入りに追加" in html
    assert "オークションをお気に入りに追加" in html

    logout(client)
    register(client, username="artist02")
    bidder_view = client.get(f"/auctions/{auction_id}")
    bidder_html = bidder_view.get_data(as_text=True)
    assert bidder_view.status_code == 200
    assert 'id="bid-form"' in bidder_html
    assert 'name="expected_price"' in bidder_html
    assert "確認へ" in bidder_html
    assert "自動入札を設定" in bidder_html
    assert "作品をお気に入りに追加" in bidder_html
    assert "オークションをお気に入りに追加" in bidder_html

    logout(client)
    guest = client.get(f"/auctions/{auction_id}")
    guest_html = guest.get_data(as_text=True)
    assert guest.status_code == 200
    assert "ログインして入札する" in guest_html
    assert "ログインして自動入札を設定" in guest_html


def test_auction_detail_hides_draft_and_hidden_artworks(client, app):
    register(client)
    artwork_id, auction_id = create_listed_artwork(app, title="公開作品")

    with app.app_context():
        artwork = db.session.get(Artwork, artwork_id)
        draft = Artwork(
            artist_id=artwork.artist_id,
            title="下書き",
            status="draft",
            official_saved_at=utcnow(),
            original_png_path="originals/draft.png",
            layer_zip_path="layers/draft.zip",
        )
        db.session.add(draft)
        db.session.flush()
        draft_auction = Auction(
            artwork_id=draft.id,
            attempt_no=1,
            duration_minutes=10,
            start_price=0,
            current_price=0,
            status="active",
            start_time=utcnow(),
            end_time=utcnow() + timedelta(minutes=10),
        )
        db.session.add(draft_auction)

        hidden = Artwork(
            artist_id=artwork.artist_id,
            title="非表示作品",
            status="listed",
            visibility="hidden",
            official_saved_at=utcnow(),
            original_png_path="originals/hidden.png",
            layer_zip_path="layers/hidden.zip",
        )
        db.session.add(hidden)
        db.session.flush()
        hidden_auction = Auction(
            artwork_id=hidden.id,
            attempt_no=1,
            duration_minutes=10,
            start_price=0,
            current_price=0,
            status="active",
            start_time=utcnow(),
            end_time=utcnow() + timedelta(minutes=10),
        )
        db.session.add(hidden_auction)
        db.session.commit()
        draft_auction_id = draft_auction.id
        hidden_auction_id = hidden_auction.id

    assert client.get(f"/auctions/{draft_auction_id}").status_code == 404
    assert client.get(f"/auctions/{hidden_auction_id}").status_code == 404
    assert client.get(f"/auctions/{auction_id}").status_code == 200


def test_preview_is_public_only_for_listed_artworks(client, app):
    register(client)
    artwork_id = make_saved_artwork(app, "artist01")

    as_author = client.get(f"/artworks/{artwork_id}/preview")
    assert as_author.status_code == 200
    assert as_author.data.startswith(b"\x89PNG")

    logout(client)
    assert client.get(f"/artworks/{artwork_id}/preview").status_code == 404

    login(client)
    response = _post_listing(client, artwork_id, title="公開プレビュー")
    assert response.status_code == 302

    logout(client)
    public = client.get(f"/artworks/{artwork_id}/preview")
    assert public.status_code == 200
    assert public.data.startswith(b"\x89PNG")


def test_tag_search_uses_and_condition(client, app):
    register(client)
    create_listed_artwork(app, title="風景だけ", tag_names=["風景"])
    create_listed_artwork(
        app, title="風景と人物", tag_names=["風景", "人物"]
    )
    create_listed_artwork(app, title="人物だけ", tag_names=["人物"])

    with app.app_context():
        user = User.query.one()
        draft = Artwork(
            artist_id=user.id,
            title="下書きの風景",
            status="draft",
            official_saved_at=utcnow(),
            original_png_path="originals/draft.png",
            layer_zip_path="layers/draft.zip",
        )
        db.session.add(draft)
        db.session.flush()
        tag = Tag.query.filter_by(name="風景").one()
        from app.models.tag import ArtworkTag

        db.session.add(ArtworkTag(artwork_id=draft.id, tag_id=tag.id))
        db.session.commit()

    scenery = _tag_id(app, "風景")
    person = _tag_id(app, "人物")

    only_scenery = client.get(f"/search?tags={scenery}")
    scenery_html = only_scenery.get_data(as_text=True)
    assert only_scenery.status_code == 200
    assert "風景だけ" in scenery_html
    assert "風景と人物" in scenery_html
    assert "人物だけ" not in scenery_html
    assert "下書きの風景" not in scenery_html

    both = client.get(f"/search?tags={scenery}&tags={person}")
    both_html = both.get_data(as_text=True)
    assert "風景と人物" in both_html
    assert "風景だけ" not in both_html
    assert "人物だけ" not in both_html

    all_public = client.get("/search")
    all_html = all_public.get_data(as_text=True)
    assert "風景だけ" in all_html
    assert "人物だけ" in all_html
    assert "下書きの風景" not in all_html


def test_home_shows_tag_filter(client, app):
    register(client)
    create_listed_artwork(app, title="タグ付き作品", tag_names=["静物"])
    home = client.get("/")
    html = home.get_data(as_text=True)
    assert "タグで絞り込む" in html
    assert "静物" in html
