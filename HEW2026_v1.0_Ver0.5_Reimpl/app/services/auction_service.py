"""出品（競売の作成）の業務ロジック。

出品できるのは作者本人の正式保存済み下書きだけ。開始価格は 0 以上、
開催時間は 5・10・15・20 分から選ぶ。イベント終了までに開催時間を
確保できない場合は拒否する。初出品ボーナスは 1 アカウント 1 回。
"""

from __future__ import annotations

from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.constants import (
    ARTWORK_DRAFT,
    ARTWORK_LISTED,
    ARTWORK_SOLD,
    AUCTION_ACTIVE,
    AUCTION_CLOSING,
    AUCTION_DURATIONS,
    AUCTION_ENDED,
    AUTO_BID_AUCTION_ENDED,
    BID_ACCEPTED,
    BONUS_FIRST_LISTING,
    CLOSED_NO_BID,
    CLOSED_TIME_EXPIRED,
    DEFAULT_AUCTION_MINUTES,
    NOTIFICATION_AUCTION_NO_BID,
    NOTIFICATION_AUCTION_SOLD,
    NOTIFICATION_AUCTION_WON,
    TRANSACTION_PAYOUT,
)
from app.extensions import db
from app.models.artwork import Artwork
from app.models.auction import Auction
from app.models.auto_bid import AutoBidSetting
from app.models.bid import Bid
from app.models.tag import ArtworkTag
from app.models.user import User
from app.models.wallet import WalletTransaction
from app.services import notification_service, tag_service
from app.services.errors import (
    BusinessError,
    ConflictError,
    PermissionDeniedError,
    ValidationError,
)
from app.services.point_service import grant_bonus
from app.timeutil import jst_date, utcnow

TITLE_MAX_LENGTH = 200


def _parse_start_price(value) -> int:
    """開始価格を 0 以上の整数として解釈する。"""
    if isinstance(value, bool):
        raise ValidationError("開始価格は 0 以上の整数で入力してください。")
    try:
        price = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "開始価格は 0 以上の整数で入力してください。"
        ) from exc
    if price < 0:
        raise ValidationError("開始価格は 0 以上の整数で入力してください。")
    return price


def _parse_duration(value) -> int:
    """開催時間を 5・10・15・20 分から選ぶ。未指定は 10 分。"""
    if value in (None, ""):
        return DEFAULT_AUCTION_MINUTES
    try:
        minutes = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "開催時間は 5・10・15・20 分から選択してください。"
        ) from exc
    if minutes not in AUCTION_DURATIONS:
        raise ValidationError(
            "開催時間は 5・10・15・20 分から選択してください。"
        )
    return minutes


def _parse_title(value) -> str:
    """タイトルを検証する。"""
    title = (value or "").strip()
    if not title:
        raise ValidationError("タイトルを入力してください。")
    if len(title) > TITLE_MAX_LENGTH:
        raise ValidationError(
            "タイトルは %d 文字以内で入力してください。" % TITLE_MAX_LENGTH
        )
    return title


def _ensure_event_has_time(end_time: datetime, now: datetime) -> None:
    """イベント終了までに開催時間を確保できるか確認する。"""
    event_end = current_app.config.get("EVENT_END_AT")
    if event_end is None:
        return
    if event_end <= now:
        raise BusinessError(
            "イベントは終了しています。新しく出品することはできません。"
        )
    if end_time > event_end:
        raise BusinessError(
            "イベント終了までに開催時間を確保できないため出品できません。"
        )


def create_auction(
    user: User,
    artwork: Artwork,
    *,
    title,
    description,
    tag_ids,
    start_price,
    duration_minutes=None,
    now: datetime | None = None,
) -> tuple[Auction, bool]:
    """作品を公開し、開催中の競売を作成する。

    返り値は ``(auction, first_listing_bonus_created)``。
    """
    if artwork.artist_id != user.id:
        raise PermissionDeniedError("この作品を出品する権限がありません。")
    if not artwork.is_officially_saved:
        raise BusinessError(
            "正式保存が完了していない作品は出品できません。"
        )

    current = now or utcnow()
    existing = Auction.query.filter(
        Auction.artwork_id == artwork.id,
        Auction.status.in_((AUCTION_ACTIVE, AUCTION_CLOSING)),
    ).first()
    if existing is not None:
        raise ConflictError("この作品は既に出品中です。")

    if artwork.status != ARTWORK_DRAFT:
        raise ConflictError("この作品は出品できる状態ではありません。")

    normalized_title = _parse_title(title)
    normalized_description = (description or "").strip()
    price = _parse_start_price(start_price)
    minutes = _parse_duration(duration_minutes)
    tags = tag_service.validate_tag_selection(tag_ids)

    end_time = current + timedelta(minutes=minutes)
    _ensure_event_has_time(end_time, current)

    last_attempt = (
        Auction.query.filter_by(artwork_id=artwork.id)
        .order_by(Auction.attempt_no.desc())
        .first()
    )
    attempt_no = last_attempt.attempt_no + 1 if last_attempt else 1

    artwork.title = normalized_title
    artwork.description = normalized_description
    artwork.status = ARTWORK_LISTED

    auction = Auction(
        artwork_id=artwork.id,
        attempt_no=attempt_no,
        duration_minutes=minutes,
        start_price=price,
        current_price=price,
        status=AUCTION_ACTIVE,
        start_time=current,
        end_time=end_time,
    )
    db.session.add(auction)

    ArtworkTag.query.filter_by(artwork_id=artwork.id).delete()
    for tag in tags:
        db.session.add(ArtworkTag(artwork_id=artwork.id, tag_id=tag.id))

    granted_on = jst_date(current)
    _grant, bonus_created = grant_bonus(
        user,
        bonus_type=BONUS_FIRST_LISTING,
        amount=int(
            current_app.config.get("BONUS_FIRST_LISTING_POINTS", 300)
        ),
        scope_key=f"first_listing:{user.id}",
        granted_on=granted_on,
        artwork_id=artwork.id,
    )

    try:
        db.session.flush()
    except IntegrityError as exc:
        db.session.rollback()
        raise ConflictError(
            "この作品は既に出品中か、同時に出品されました。"
        ) from exc

    return auction, bonus_created


# ----------------------------------------------------------------------
# 落札確定（定期処理）
# ----------------------------------------------------------------------
def mark_expired_auctions_as_closing(
    now: datetime | None = None,
) -> list[int]:
    """終了日時を過ぎた開催中競売を ``closing`` に進める。"""
    current = now or utcnow()
    auctions = (
        Auction.query.filter(
            Auction.status == AUCTION_ACTIVE,
            Auction.end_time <= current,
        )
        .order_by(Auction.id.asc())
        .with_for_update(skip_locked=True)
        .populate_existing()
        .all()
    )
    auction_ids = []
    for auction in auctions:
        auction.status = AUCTION_CLOSING
        auction_ids.append(auction.id)
    db.session.flush()
    return auction_ids


def _stop_auto_bids_for_ended_auction(
    auction: Auction, now: datetime
) -> None:
    """終了した競売の自動入札設定を停止する。受理済み入札は維持する。"""
    settings = AutoBidSetting.query.filter_by(
        auction_id=auction.id, is_active=True
    ).all()
    for setting in settings:
        setting.is_active = False
        setting.stop_reason = AUTO_BID_AUCTION_ENDED
        setting.stopped_at = now


def _top_accepted_bid(auction: Auction) -> Bid | None:
    """最高の受理済み入札を返す。同額なら先着順。"""
    return (
        Bid.query.filter_by(
            auction_id=auction.id, bid_status=BID_ACCEPTED
        )
        .order_by(
            Bid.bid_amount.desc(), Bid.created_at.asc(), Bid.id.asc()
        )
        .populate_existing()
        .first()
    )


def _credit_seller(
    auction: Auction, seller: User, amount: int, bid_id: int
) -> None:
    """落札額を出品者へ加算し、payout 履歴を残す。"""
    balance_after = (seller.point_balance or 0) + amount
    seller.point_balance = balance_after
    db.session.add(
        WalletTransaction(
            user_id=seller.id,
            transaction_type=TRANSACTION_PAYOUT,
            amount=amount,
            balance_after=balance_after,
            related_auction_id=auction.id,
            related_bid_id=bid_id,
            idempotency_key=f"payout:{auction.id}",
        )
    )


def close_auction(
    auction_id: int, *, now: datetime | None = None
) -> tuple[Auction, bool]:
    """1 件の競売を確定する。確定済みなら何もしない。"""
    current = now or utcnow()
    auction = (
        Auction.query.filter_by(id=auction_id)
        .with_for_update()
        .populate_existing()
        .first()
    )
    if auction is None:
        raise BusinessError("オークションが見つかりません。")
    if auction.status == AUCTION_ENDED:
        return auction, False
    if auction.status not in (AUCTION_ACTIVE, AUCTION_CLOSING):
        return auction, False
    if auction.end_time > current:
        return auction, False

    top_bid = _top_accepted_bid(auction)
    auction.status = AUCTION_ENDED
    auction.closed_reason = CLOSED_TIME_EXPIRED
    _stop_auto_bids_for_ended_auction(auction, current)

    artwork = auction.artwork
    seller_id = artwork.artist_id
    title = artwork.title or f"作品 {artwork.id}"

    if top_bid is None:
        auction.winner_id = None
        auction.winner_bid_id = None
        auction.final_price = None
        auction.closed_reason = CLOSED_NO_BID
        notification_service.create_notification(
            user_id=seller_id,
            notification_type=NOTIFICATION_AUCTION_NO_BID,
            title="入札なしで終了しました",
            message=(
                f"「{title}」は入札がないまま終了し、落札不成立となりました。"
                "作品は公開履歴として残ります。"
            ),
            dedupe_key=f"auction_no_bid:{auction.id}",
            related_auction_id=auction.id,
            link_path=f"/auctions/{auction.id}",
        )
    else:
        auction.winner_id = top_bid.bidder_id
        auction.winner_bid_id = top_bid.id
        auction.final_price = top_bid.bid_amount
        artwork.status = ARTWORK_SOLD

        seller = (
            User.query.filter_by(id=seller_id)
            .with_for_update()
            .populate_existing()
            .first()
        )
        if seller is not None:
            _credit_seller(auction, seller, top_bid.bid_amount, top_bid.id)

        notification_service.create_notification(
            user_id=top_bid.bidder_id,
            notification_type=NOTIFICATION_AUCTION_WON,
            title="落札しました",
            message=(
                f"「{title}」を {top_bid.bid_amount}pt で落札しました。"
                "原寸 PNG とレイヤー ZIP をダウンロードできます。"
            ),
            dedupe_key=f"auction_won:{auction.id}",
            related_auction_id=auction.id,
            related_bid_id=top_bid.id,
            link_path=f"/auctions/{auction.id}",
        )
        notification_service.create_notification(
            user_id=seller_id,
            notification_type=NOTIFICATION_AUCTION_SOLD,
            title="作品が落札されました",
            message=(
                f"「{title}」が {top_bid.bid_amount}pt で落札されました。"
                f"落札額 {top_bid.bid_amount}pt が出品者残高に加算されます。"
            ),
            dedupe_key=f"auction_sold:{auction.id}",
            related_auction_id=auction.id,
            related_bid_id=top_bid.id,
            link_path=f"/auctions/{auction.id}",
        )

    db.session.flush()
    return auction, True


def close_expired_auctions(
    now: datetime | None = None,
) -> list[tuple[int, bool]]:
    """期限切れ競売を closing に進め、1 件ずつ確定する。"""
    current = now or utcnow()
    mark_expired_auctions_as_closing(current)
    db.session.commit()

    closing_ids = [
        auction.id
        for auction in Auction.query.filter(
            Auction.status == AUCTION_CLOSING,
            Auction.end_time <= current,
        )
        .order_by(Auction.id.asc())
        .all()
    ]

    results: list[tuple[int, bool]] = []
    for auction_id in closing_ids:
        try:
            _, changed = close_auction(auction_id, now=current)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                "競売の確定に失敗しました: auction_id=%s", auction_id
            )
            results.append((auction_id, False))
            continue
        results.append((auction_id, changed))
    return results
