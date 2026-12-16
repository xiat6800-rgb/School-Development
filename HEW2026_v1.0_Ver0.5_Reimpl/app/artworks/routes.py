"""描画画面・正式保存・下書き・ダウンロードのルート。

- 描画時間は開始時に確定し、開始後は変更しない
- 完成・期限で描画を固定し、60 秒の保存猶予だけ再試行できる
- 合成 PNG とレイヤー ZIP の両方を保存できた時点で正式保存成功
- 保存後の加筆は認めず、下書きの閲覧は作者だけに限る
"""

from __future__ import annotations

from flask import (
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required

from app.artworks import bp
from app.constants import (
    ARTWORK_DRAFT,
    ARTWORK_LISTED,
    ARTWORK_SOLD,
    AUCTION_DURATIONS,
    DEFAULT_AUCTION_MINUTES,
    DRAW_DURATION_OPTIONS,
    VISIBILITY_PUBLIC,
)
from app.extensions import db
from app.services import artwork_service, auction_service, tag_service
from app.services.errors import BusinessError, NotFoundError, PermissionDeniedError
from app.services.image_service import upload_root
from app.timeutil import utcnow


def _iso_z(value) -> str:
    """naive UTC の datetime を JavaScript 用の ISO 文字列にする。"""
    if value is None:
        return ""
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _duration_options() -> list[dict]:
    """描画時間の選択肢を画面用に整形する。"""
    return [
        {"seconds": seconds, "label": label, "hint": hint}
        for seconds, label, hint in DRAW_DURATION_OPTIONS
    ]


def _json_error(error: BusinessError):
    """業務例外を JSON レスポンスへ変換する。"""
    return (
        jsonify({"ok": False, "code": error.code, "message": error.message}),
        error.status_code,
    )


@bp.get("/draw")
@login_required
def show_drawing_setup():
    """描画時間を選ぶ画面を表示する。"""
    return render_template(
        "artworks/draw_setup.html",
        duration_options=_duration_options(),
        canvas_size=current_app.config["CANVAS_SIZE"],
        max_layers=current_app.config["MAX_LAYERS"],
    )


@bp.post("/draw/start")
@login_required
def start_drawing():
    """描画時間を確定し、キャンバスへ進む。"""
    try:
        artwork, _session = artwork_service.start_drawing_session(
            current_user, request.form.get("duration_seconds")
        )
        db.session.commit()
    except BusinessError as error:
        db.session.rollback()
        flash(error.message, "error")
        return redirect(url_for("artworks.show_drawing_setup"))
    return redirect(url_for("artworks.show_canvas", artwork_id=artwork.id))


@bp.get("/<int:artwork_id>/canvas")
@login_required
def show_canvas(artwork_id: int):
    """描画画面を表示する。保存済みなら加筆させず下書き画面へ送る。"""
    try:
        artwork = artwork_service.get_owned_artwork(artwork_id, current_user)
    except NotFoundError:
        abort(404)
    except PermissionDeniedError:
        abort(403)

    session = artwork.drawing_session
    if session is None:
        flash("描画セッションが見つかりません。", "error")
        return redirect(url_for("artworks.show_drawing_setup"))

    now = utcnow()
    artwork_service.refresh_drawing_session(session, now=now)
    db.session.commit()

    if artwork.official_saved_at is not None:
        flash("正式保存済みの作品には加筆できません。", "warning")
        return redirect(
            url_for("artworks.show_draft", artwork_id=artwork.id)
        )

    state = artwork_service.drawing_state(artwork, now=now)
    return render_template(
        "artworks/canvas.html",
        artwork=artwork,
        session=session,
        state=state,
        duration_options=_duration_options(),
        canvas_size=current_app.config["CANVAS_SIZE"],
        max_layers=current_app.config["MAX_LAYERS"],
        save_grace_seconds=current_app.config["SAVE_GRACE_SECONDS"],
        deadline_iso=_iso_z(session.deadline_at),
        server_now_iso=_iso_z(now),
        grace_until_iso=_iso_z(session.save_grace_until),
    )


@bp.post("/<int:artwork_id>/finish")
@login_required
def finish_drawing(artwork_id: int):
    """完成操作・期限到達で描画を固定し、保存猶予を返す。"""
    now = utcnow()
    try:
        artwork = artwork_service.get_owned_artwork(artwork_id, current_user)
        session = artwork.drawing_session
        if session is None:
            raise BusinessError("描画セッションが見つかりません。")
        artwork_service.refresh_drawing_session(session, now=now)
        artwork_service.finish_drawing_session(session, now=now)
        db.session.commit()
    except BusinessError as error:
        db.session.rollback()
        return _json_error(error)

    state = artwork_service.drawing_state(artwork, now=now)
    return jsonify(
        ok=True,
        status=session.status,
        finished_at=_iso_z(session.finished_at),
        save_grace_until=_iso_z(session.save_grace_until),
        can_save=state["can_save"],
        grace_remaining_seconds=state["grace_remaining_seconds"],
        server_now=_iso_z(utcnow()),
    )


@bp.post("/<int:artwork_id>/save")
@login_required
def save_draft(artwork_id: int):
    """合成 PNG・各レイヤー PNG・manifest を受け取り正式保存する。"""
    try:
        artwork = artwork_service.get_owned_artwork(artwork_id, current_user)
        artwork, created, bonus = artwork_service.save_draft_assets(
            current_user,
            artwork,
            png_file=request.files.get("png"),
            layer_files=request.files.getlist("layers"),
            manifest_raw=request.form.get("manifest"),
        )
        db.session.commit()
    except BusinessError as error:
        # 保存猶予切れの記録は残す。それ以外の失敗は未保存のまま戻す。
        if error.code == "grace_expired":
            db.session.commit()
        else:
            db.session.rollback()
        return _json_error(error)
    except Exception:  # pragma: no cover - 予期しない保存失敗
        db.session.rollback()
        current_app.logger.exception("正式保存に失敗しました")
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "server_error",
                    "message": "保存に失敗しました。時間をおいて再試行してください。",
                }
            ),
            500,
        )

    return jsonify(
        ok=True,
        artwork_id=artwork.id,
        created=created,
        already_saved=not created,
        bonus_granted=bonus is not None,
        draft_url=url_for("artworks.show_draft", artwork_id=artwork.id),
        download_url=url_for(
            "artworks.download_artwork_asset",
            artwork_id=artwork.id,
            kind="original",
        ),
    )


def _listing_form_data() -> dict:
    """出品フォームの入力を画面用に取り出す。"""
    tag_ids = []
    for raw in request.form.getlist("tag_ids"):
        try:
            tag_ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    return {
        "title": request.form.get("title", ""),
        "description": request.form.get("description", ""),
        "tag_ids": tag_ids,
        "start_price": request.form.get("start_price", "0"),
        "duration_minutes": request.form.get(
            "duration_minutes", str(DEFAULT_AUCTION_MINUTES)
        ),
    }


def _render_listing(artwork, form_data=None, status: int = 200):
    """出品設定画面を描画する。"""
    defaults = form_data or {
        "title": artwork.title,
        "description": artwork.description or "",
        "tag_ids": [],
        "start_price": "0",
        "duration_minutes": str(DEFAULT_AUCTION_MINUTES),
    }
    return (
        render_template(
            "artworks/listing.html",
            artwork=artwork,
            tags=tag_service.list_tags(),
            durations=AUCTION_DURATIONS,
            default_minutes=DEFAULT_AUCTION_MINUTES,
            form_data=defaults,
            event_end=current_app.config.get("EVENT_END_AT"),
        ),
        status,
    )


@bp.get("/<int:artwork_id>/listing")
@login_required
def show_listing_form(artwork_id: int):
    """作者に出品設定画面を表示する。"""
    try:
        artwork = artwork_service.get_owned_artwork(artwork_id, current_user)
    except NotFoundError:
        abort(404)
    except PermissionDeniedError:
        abort(403)

    if not artwork.is_officially_saved:
        flash("正式保存が完了していない作品は出品できません。", "error")
        return redirect(url_for("artworks.show_draft", artwork_id=artwork.id))
    if artwork.status != ARTWORK_DRAFT:
        flash("この作品は既に出品済みです。", "warning")
        return redirect(url_for("artworks.show_draft", artwork_id=artwork.id))

    return _render_listing(artwork)


@bp.post("/<int:artwork_id>/listing")
@login_required
def publish_auction(artwork_id: int):
    """出品情報を受け付け、作品を公開して競売を開始する。"""
    try:
        artwork = artwork_service.get_owned_artwork(artwork_id, current_user)
    except NotFoundError:
        abort(404)
    except PermissionDeniedError:
        abort(403)

    try:
        auction, bonus_created = auction_service.create_auction(
            current_user,
            artwork,
            title=request.form.get("title"),
            description=request.form.get("description"),
            tag_ids=request.form.getlist("tag_ids"),
            start_price=request.form.get("start_price"),
            duration_minutes=request.form.get("duration_minutes"),
        )
        db.session.commit()
    except BusinessError as error:
        db.session.rollback()
        flash(error.message, "error")
        return _render_listing(
            artwork, form_data=_listing_form_data(), status=400
        )

    flash("出品しました。オークションを開始しました。", "success")
    if bonus_created:
        flash("初出品ボーナス 300pt を付与しました。", "success")
    return redirect(
        url_for("auctions.show_auction_detail", auction_id=auction.id)
    )


@bp.get("/<int:artwork_id>/draft")
@login_required
def show_draft(artwork_id: int):
    """作者本人に下書きの管理画面を表示する。"""
    try:
        artwork = artwork_service.get_owned_artwork(artwork_id, current_user)
    except NotFoundError:
        abort(404)
    except PermissionDeniedError:
        abort(403)

    session = artwork.drawing_session
    now = utcnow()
    if session is not None:
        artwork_service.refresh_drawing_session(session, now=now)
        db.session.commit()
    state = artwork_service.drawing_state(artwork, now=now)

    return render_template(
        "artworks/draft.html",
        artwork=artwork,
        session=session,
        state=state,
    )


@bp.get("/<int:artwork_id>/preview")
def show_artwork_preview(artwork_id: int):
    """公開用画像を返す。未公開の下書きは作者だけに返す。"""
    try:
        artwork = artwork_service.get_artwork(artwork_id)
    except NotFoundError:
        abort(404)
    if not artwork.preview_path:
        abort(404)

    is_public = (
        artwork.visibility == VISIBILITY_PUBLIC
        and artwork.status in (ARTWORK_LISTED, ARTWORK_SOLD)
    )
    is_owner = (
        current_user.is_authenticated and artwork.artist_id == current_user.id
    )
    if not is_public and not is_owner:
        abort(404)

    return send_from_directory(
        upload_root(), artwork.preview_path, max_age=3600
    )


@bp.get("/<int:artwork_id>/download/<kind>")
@login_required
def download_artwork_asset(artwork_id: int, kind: str):
    """原寸 PNG・レイヤー ZIP を作者または落札確定済みの落札者へ返す。

    開催中・確定待ちの間は作者を含めて取得できない。第三者は 403。
    """
    try:
        artwork = artwork_service.get_artwork(artwork_id)
    except NotFoundError:
        abort(404)

    if not artwork_service.can_download_assets(artwork, current_user):
        abort(403)

    if kind == "original" and artwork.original_png_path:
        return send_from_directory(
            upload_root(),
            artwork.original_png_path,
            as_attachment=True,
            download_name="hew2026-artwork-%d.png" % artwork.id,
        )
    if kind == "layers" and artwork.layer_zip_path:
        return send_from_directory(
            upload_root(),
            artwork.layer_zip_path,
            as_attachment=True,
            download_name="hew2026-artwork-%d-layers.zip" % artwork.id,
        )
    abort(404)
