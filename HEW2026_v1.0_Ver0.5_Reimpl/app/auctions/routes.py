"""商品詳細・手動入札・自動入札。"""

from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.auctions import bp
from app.extensions import db
from app.services import (
    artwork_service,
    bid_service,
    browse_service,
    favorite_service,
)
from app.services.errors import BusinessError, NotFoundError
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
    highest_bid = max(bids, key=lambda bid: bid.bid_amount) if bids else None
    now = utcnow()

    is_artwork_favorite = False
    is_auction_favorite = False
    my_auto_bid = None
    if current_user.is_authenticated:
        is_artwork_favorite = favorite_service.is_artwork_favorited(
            current_user, artwork.id
        )
        is_auction_favorite = favorite_service.is_auction_favorited(
            current_user, auction.id
        )
        my_auto_bid = bid_service.get_auto_bid_setting(
            current_user.id, auction.id
        )

    can_bid = (
        current_user.is_authenticated
        and current_user.id != artwork.artist_id
        and auction.status == "active"
        and now < auction.end_time
    )
    can_download = (
        current_user.is_authenticated
        and artwork_service.can_download_assets(artwork, current_user)
    )

    return render_template(
        "auctions/detail.html",
        auction=auction,
        artwork=artwork,
        bids=bids,
        highest_bid=highest_bid,
        highest_bidder_id=(
            highest_bid.bidder_id if highest_bid is not None else None
        ),
        min_bid=auction.current_price + 1,
        can_bid=can_bid,
        can_download=can_download,
        my_auto_bid=my_auto_bid,
        now=now,
        is_artwork_favorite=is_artwork_favorite,
        is_auction_favorite=is_auction_favorite,
    )


@bp.post("/<int:auction_id>/bids")
@login_required
def submit_bid(auction_id: int):
    """手動入札を受け付ける。"""
    try:
        auction = browse_service.get_public_auction(auction_id)
    except NotFoundError:
        abort(404)

    try:
        bid = bid_service.place_bid(
            auction.id,
            current_user,
            request.form.get("bid_amount"),
            expected_price=request.form.get("expected_price"),
        )
        db.session.commit()
    except BusinessError as error:
        db.session.rollback()
        flash(error.message, "error")
    else:
        flash(
            f"{bid.bid_amount}pt で入札を受け付けました。", "success"
        )

    return redirect(
        url_for("auctions.show_auction_detail", auction_id=auction_id)
    )


@bp.post("/<int:auction_id>/auto-bid")
@login_required
def configure_auto_bid(auction_id: int):
    """自動入札の上限額を設定・変更する。"""
    try:
        auction = browse_service.get_public_auction(auction_id)
    except NotFoundError:
        abort(404)

    try:
        _, placed = bid_service.configure_auto_bid(
            current_user,
            auction.id,
            request.form.get("max_amount"),
        )
        db.session.commit()
    except BusinessError as error:
        db.session.rollback()
        flash(error.message, "error")
    else:
        if placed:
            flash(
                "自動入札を設定し、"
                f"{len(placed)} 件の自動入札を行いました。",
                "success",
            )
        else:
            flash(
                "自動入札を設定しました。条件を満たすと自動で入札します。",
                "success",
            )

    return redirect(
        url_for("auctions.show_auction_detail", auction_id=auction_id)
    )


@bp.post("/<int:auction_id>/auto-bid/stop")
@login_required
def stop_auto_bid(auction_id: int):
    """自動入札を停止する。受理済みの入札は維持する。"""
    try:
        auction = browse_service.get_public_auction(auction_id)
    except NotFoundError:
        abort(404)

    try:
        bid_service.stop_auto_bid(current_user, auction.id)
        db.session.commit()
    except BusinessError as error:
        db.session.rollback()
        flash(error.message, "error")
    else:
        flash(
            "自動入札を停止しました。受理済みの入札は維持されます。",
            "success",
        )

    return redirect(
        url_for("auctions.show_auction_detail", auction_id=auction_id)
    )
