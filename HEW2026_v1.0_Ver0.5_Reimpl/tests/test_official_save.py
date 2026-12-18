"""M2 正式保存: PNG/ZIP・検証・猶予・ボーナス・ダウンロード。"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.constants import BONUS_DAILY_DRAW
from app.extensions import db
from app.models import Artwork, BonusGrant, DrawingSession, User, WalletTransaction
from app.services import artwork_service
from app.services.errors import BusinessError
from app.timeutil import utcnow
from tests.helpers import (
    logout,
    png_with_padding,
    register,
    solid_png,
)

_MISSING = object()


class FakeUpload:
    """``read`` だけを持つ簡易アップロード（サービス単体テスト用）。"""

    def __init__(self, data: bytes, filename: str = "upload.png") -> None:
        self._data = data
        self._position = 0
        self.filename = filename

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunk = self._data[self._position:]
            self._position = len(self._data)
            return chunk
        chunk = self._data[self._position:self._position + size]
        self._position += len(chunk)
        return chunk


def _latest_artwork_id(app) -> int:
    with app.app_context():
        return Artwork.query.order_by(Artwork.id.desc()).first().id


def _prepare(client, app, seconds: int = 60) -> int:
    register(client)
    client.post("/artworks/draw/start", data={"duration_seconds": seconds})
    artwork_id = _latest_artwork_id(app)
    response = client.post(f"/artworks/{artwork_id}/finish")
    assert response.status_code == 200
    return artwork_id


def _manifest(count: int, opacity: float = 1.0) -> str:
    return json.dumps(
        {
            "version": 1,
            "width": 1024,
            "height": 1024,
            "layers": [
                {
                    "name": f"レイヤー{index + 1}",
                    "order": index + 1,
                    "visible": True,
                    "opacity": opacity,
                }
                for index in range(count)
            ],
        }
    )


def _layer_files(count: int = 2, width: int = 1024, height: int = 1024):
    return [
        (io.BytesIO(solid_png(width, height)), f"layer-{index + 1}.png")
        for index in range(count)
    ]


def _post_save(
    client,
    artwork_id: int,
    *,
    png=_MISSING,
    layers=_MISSING,
    manifest=_MISSING,
):
    data = {}
    if png is not _MISSING:
        data["png"] = (io.BytesIO(png), "composite.png")
    if layers is not _MISSING:
        data["layers"] = layers
    if manifest is not _MISSING:
        data["manifest"] = manifest
    return client.post(
        f"/artworks/{artwork_id}/save",
        data=data,
        content_type="multipart/form-data",
    )


def _successful_save(client, artwork_id: int, count: int = 2):
    png = solid_png()
    response = _post_save(
        client,
        artwork_id,
        png=png,
        layers=_layer_files(count),
        manifest=_manifest(count),
    )
    return png, response


def test_save_writes_png_zip_and_grants_draw_bonus(client, app):
    artwork_id = _prepare(client, app, seconds=60)
    png, response = _successful_save(client, artwork_id, count=2)
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert payload["created"] is True
    assert payload["bonus_granted"] is True

    with app.app_context():
        artwork = Artwork.query.one()
        assert artwork.status == "draft"
        assert artwork.official_saved_at is not None
        assert artwork.layer_count == 2
        assert artwork.png_bytes == len(png)
        assert artwork.zip_bytes and artwork.zip_bytes > 0
        assert artwork.preview_path.startswith("previews/")
        assert artwork.original_png_path.startswith("originals/")
        assert artwork.layer_zip_path.startswith("layers/")
        assert artwork.is_officially_saved

        session = DrawingSession.query.one()
        assert session.status == "saved"

        user = User.query.one()
        assert user.point_balance == 1100
        grant = BonusGrant.query.filter_by(
            user_id=user.id, bonus_type=BONUS_DAILY_DRAW
        ).one()
        assert grant.amount == 100
        assert grant.artwork_id == artwork.id
        transaction = WalletTransaction.query.filter_by(
            id=grant.wallet_transaction_id
        ).one()
        assert transaction.user_id == user.id
        assert transaction.amount == 100
        assert transaction.balance_after == 1100


def test_saved_files_can_be_downloaded_and_zip_has_no_history(client, app):
    artwork_id = _prepare(client, app)
    png, response = _successful_save(client, artwork_id, count=2)
    assert response.status_code == 200

    original = client.get(
        f"/artworks/{artwork_id}/download/original"
    )
    assert original.status_code == 200
    assert original.data == png

    archive_response = client.get(f"/artworks/{artwork_id}/download/layers")
    assert archive_response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive_response.data)) as archive:
        names = archive.namelist()
        assert "manifest.json" in names
        assert "layers/001.png" in names
        assert "layers/002.png" in names
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format"] == "hew2026-layers"
        assert len(manifest["layers"]) == 2
        assert manifest["layers"][0]["order"] == 1
        assert manifest["layers"][0]["visible"] is True
        assert manifest["layers"][0]["opacity"] == 1.0
        serialized = json.dumps(manifest, ensure_ascii=False)
        assert "undo" not in serialized
        assert "redo" not in serialized
        assert "history" not in serialized

    preview = client.get(f"/artworks/{artwork_id}/preview")
    assert preview.status_code == 200
    assert preview.data == png


def test_save_is_idempotent_and_does_not_replace_files(client, app):
    artwork_id = _prepare(client, app)
    png, first = _successful_save(client, artwork_id)
    assert first.status_code == 200

    second = _post_save(client, artwork_id)
    assert second.status_code == 200
    payload = second.get_json()
    assert payload["ok"] is True
    assert payload["already_saved"] is True

    with app.app_context():
        artwork = Artwork.query.one()
        assert artwork.png_bytes == len(png)
        assert BonusGrant.query.filter_by(
            bonus_type=BONUS_DAILY_DRAW
        ).count() == 1
        assert WalletTransaction.query.filter_by(
            transaction_type="bonus"
        ).count() == 2  # 登録ボーナス + 描画ボーナス
        assert User.query.one().point_balance == 1100


def test_png_layers_or_manifest_missing_fails(client, app):
    artwork_id = _prepare(client, app)
    cases = [
        {"layers": _layer_files(1), "manifest": _manifest(1)},
        {"png": solid_png(), "manifest": _manifest(1)},
        {"png": solid_png(), "layers": _layer_files(1)},
    ]
    for kwargs in cases:
        response = _post_save(client, artwork_id, **kwargs)
        assert response.status_code == 400, kwargs.keys()
        assert response.get_json()["ok"] is False

    with app.app_context():
        artwork = Artwork.query.one()
        assert artwork.official_saved_at is None
        assert artwork.original_png_path is None
        assert BonusGrant.query.filter_by(
            bonus_type=BONUS_DAILY_DRAW
        ).count() == 0


def test_wrong_dimensions_are_rejected(client, app):
    artwork_id = _prepare(client, app)

    wrong_composite = _post_save(
        client,
        artwork_id,
        png=solid_png(512, 512),
        layers=_layer_files(1),
        manifest=_manifest(1),
    )
    assert wrong_composite.status_code == 400
    assert "1024×1024" in wrong_composite.get_json()["message"]

    wrong_layer = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=_layer_files(1, width=512, height=512),
        manifest=_manifest(1),
    )
    assert wrong_layer.status_code == 400

    with app.app_context():
        assert Artwork.query.one().official_saved_at is None


def test_layer_count_and_manifest_mismatch_are_rejected(client, app):
    artwork_id = _prepare(client, app)

    empty = _post_save(
        client, artwork_id, png=solid_png(), layers=[], manifest=_manifest(0)
    )
    assert empty.status_code == 400

    too_many = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=_layer_files(11),
        manifest=_manifest(11),
    )
    assert too_many.status_code == 400
    assert "最大 10 枚" in too_many.get_json()["message"]

    mismatch = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=_layer_files(2),
        manifest=_manifest(1),
    )
    assert mismatch.status_code == 400


def test_manifest_problems_are_rejected(client, app):
    artwork_id = _prepare(client, app)

    broken_json = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=_layer_files(1),
        manifest="{not json",
    )
    assert broken_json.status_code == 400

    duplicate_order = json.loads(_manifest(2))
    duplicate_order["layers"][1]["order"] = 1
    duplicate = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=_layer_files(2),
        manifest=json.dumps(duplicate_order),
    )
    assert duplicate.status_code == 400

    invalid_opacity = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=_layer_files(1),
        manifest=_manifest(1, opacity=1.5),
    )
    assert invalid_opacity.status_code == 400

    not_png = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=[(io.BytesIO(b"not a png"), "layer.png")],
        manifest=_manifest(1),
    )
    assert not_png.status_code == 400


def test_oversized_png_and_layer_are_rejected(client, app):
    artwork_id = _prepare(client, app)
    padding = 5 * 1024 * 1024

    oversized_composite = _post_save(
        client,
        artwork_id,
        png=png_with_padding(padding),
        layers=_layer_files(1),
        manifest=_manifest(1),
    )
    assert oversized_composite.status_code == 400

    oversized_layer = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=[(io.BytesIO(png_with_padding(padding)), "layer.png")],
        manifest=_manifest(1),
    )
    assert oversized_layer.status_code == 400

    with app.app_context():
        assert Artwork.query.one().official_saved_at is None


def test_total_layer_bytes_limit_is_enforced(client, app):
    artwork_id = _prepare(client, app)
    layer_png = solid_png()
    original_limit = app.config["MAX_LAYER_TOTAL_BYTES"]
    app.config["MAX_LAYER_TOTAL_BYTES"] = len(layer_png) + 10
    try:
        response = _post_save(
            client,
            artwork_id,
            png=solid_png(),
            layers=_layer_files(2),
            manifest=_manifest(2),
        )
    finally:
        app.config["MAX_LAYER_TOTAL_BYTES"] = original_limit
    assert response.status_code == 400
    assert "合計サイズ" in response.get_json()["message"]


def test_save_after_grace_is_rejected_without_bonus(client, app):
    artwork_id = _prepare(client, app)
    with app.app_context():
        session = DrawingSession.query.one()
        session.save_grace_until = utcnow() - timedelta(seconds=1)
        db.session.commit()

    response = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=_layer_files(1),
        manifest=_manifest(1),
    )
    assert response.status_code == 409
    payload = response.get_json()
    assert payload["code"] == "grace_expired"

    with app.app_context():
        artwork = Artwork.query.one()
        session = DrawingSession.query.one()
        assert artwork.official_saved_at is None
        assert artwork.original_png_path is None
        assert session.status == "expired"
        assert BonusGrant.query.filter_by(
            bonus_type=BONUS_DAILY_DRAW
        ).count() == 0
        assert User.query.one().point_balance == 1000


def test_grace_boundary_is_inclusive(app):
    with app.app_context():
        user = User(
            username="boundary",
            disp_name="boundary",
            point_balance=0,
            auth_version=0,
        )
        user.set_password("password123")
        db.session.add(user)
        db.session.commit()

        started = datetime(2026, 3, 1, 0, 0, 0)
        artwork, session = artwork_service.start_drawing_session(
            user, 10, now=started
        )
        artwork_service.finish_drawing_session(
            session, now=started + timedelta(seconds=10)
        )
        db.session.flush()
        grace_until = session.save_grace_until

        saved, created, _grant = artwork_service.save_draft_assets(
            user,
            artwork,
            png_file=FakeUpload(solid_png()),
            layer_files=[FakeUpload(solid_png())],
            manifest_raw=_manifest(1),
            now=grace_until,
        )
        assert created is True
        assert saved.official_saved_at == grace_until

        # 1 マイクロ秒でも過ぎれば拒否する。
        second_artwork, second_session = artwork_service.start_drawing_session(
            user, 10, now=started
        )
        artwork_service.finish_drawing_session(
            second_session, now=started + timedelta(seconds=10)
        )
        db.session.flush()
        with pytest.raises(BusinessError) as error:
            artwork_service.save_draft_assets(
                user,
                second_artwork,
                png_file=FakeUpload(solid_png()),
                layer_files=[FakeUpload(solid_png())],
                manifest_raw=_manifest(1),
                now=second_session.save_grace_until + timedelta(microseconds=1),
            )
        assert error.value.code == "grace_expired"
        db.session.rollback()


def test_zip_failure_keeps_unsaved_and_cleans_files(client, app, monkeypatch):
    artwork_id = _prepare(client, app)
    with app.app_context():
        root = Path(app.config["UPLOAD_ROOT"])
        originals_before = set((root / "originals").glob("*"))
        previews_before = set((root / "previews").glob("*"))

    def boom(*args, **kwargs):
        raise OSError("zip failure")

    monkeypatch.setattr(artwork_service, "save_layer_archive", boom)
    response = _post_save(
        client,
        artwork_id,
        png=solid_png(),
        layers=_layer_files(1),
        manifest=_manifest(1),
    )
    assert response.status_code == 500

    with app.app_context():
        artwork = Artwork.query.one()
        assert artwork.official_saved_at is None
        assert artwork.original_png_path is None
        assert artwork.layer_zip_path is None
        assert BonusGrant.query.filter_by(
            bonus_type=BONUS_DAILY_DRAW
        ).count() == 0
        root = Path(app.config["UPLOAD_ROOT"])
        assert set((root / "originals").glob("*")) == originals_before
        assert set((root / "previews").glob("*")) == previews_before


def test_draw_bonus_is_once_per_jst_day_across_artworks(client, app):
    first_id = _prepare(client, app)
    _, first = _successful_save(client, first_id, count=1)
    assert first.status_code == 200

    client.post("/artworks/draw/start", data={"duration_seconds": 10})
    second_id = _latest_artwork_id(app)
    assert second_id != first_id
    client.post(f"/artworks/{second_id}/finish")
    _, second = _successful_save(client, second_id, count=1)
    assert second.status_code == 200
    assert second.get_json()["bonus_granted"] is False

    with app.app_context():
        assert BonusGrant.query.filter_by(
            bonus_type=BONUS_DAILY_DRAW
        ).count() == 1
        assert User.query.one().point_balance == 1100


def test_download_requires_author(client, app):
    artwork_id = _prepare(client, app)
    _, response = _successful_save(client, artwork_id)
    assert response.status_code == 200

    logout(client)
    guest = client.get(f"/artworks/{artwork_id}/download/original")
    assert guest.status_code == 302

    register(client, username="artist02")
    other = client.get(f"/artworks/{artwork_id}/download/original")
    assert other.status_code == 403
    other_zip = client.get(f"/artworks/{artwork_id}/download/layers")
    assert other_zip.status_code == 403


def test_saved_artwork_cannot_be_drawn_again(client, app):
    artwork_id = _prepare(client, app)
    _, response = _successful_save(client, artwork_id)
    assert response.status_code == 200

    canvas = client.get(f"/artworks/{artwork_id}/canvas")
    assert canvas.status_code == 302
    assert f"/artworks/{artwork_id}/draft" in canvas.headers["Location"]

    draft = client.get(f"/artworks/{artwork_id}/draft")
    assert draft.status_code == 200
    assert "正式保存済み" in draft.get_data(as_text=True)


def test_draft_is_visible_only_to_author(client, app):
    artwork_id = _prepare(client, app)
    _, response = _successful_save(client, artwork_id)
    assert response.status_code == 200
    assert client.get(f"/artworks/{artwork_id}/draft").status_code == 200

    logout(client)
    assert client.get(f"/artworks/{artwork_id}/draft").status_code == 302
    assert client.get(f"/artworks/{artwork_id}/preview").status_code == 404

    register(client, username="artist02")
    assert client.get(f"/artworks/{artwork_id}/draft").status_code == 403
