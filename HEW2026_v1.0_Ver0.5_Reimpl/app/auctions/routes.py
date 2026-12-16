"""商品詳細画面。入札フォームは M4 まで送信できない。"""

from __future__ import annotations

from flask import abort, render_template
from flask_login import current_user

from app.auctions import bp
from app.services import browse_service, favorite_service
from app.services.errors import NotFoundError
from app.timeutil import utcnow


@bp.get("/<int:auction_id>")
def show_auction_detail(auction_id: int):
    """公開作品の競売詳細を表示する。"""
    try:
        auction = browse_service.get_public_auction(auction_id)
    except NotFoundError:
        abort(404)

    artwork = auction.artwork
    bids = browse_service.list_auction_bids(auction.id)
    highest_bid = bids[0].bid_amount if bids else None

    is_artwork_favorite = False
    is_auction_favorite = False
    if current_user.is_authenticated:
        is_artwork_favorite = favorite_service.is_artwork_favorited(
            current_user, artwork.id
        )
        is_auction_favorite = favorite_service.is_auction_favorited(
            current_user, auction.id
        )

    return render_template(
        "auctions/detail.html",
        auction=auction,
        artwork=artwork,
        bids=bids,
        highest_bid=highest_bid,
        now=utcnow(),
        is_artwork_favorite=is_artwork_favorite,
        is_auction_favorite=is_auction_favorite,
    )
