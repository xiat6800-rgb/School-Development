"""レイヤー画像と構成情報（manifest）の検証・ZIP 化。

仕様決定事項 3 章：
- レイヤーは 1〜10 枚、各 PNG は 5MiB 以内、展開後合計 50MiB 以内
- ZIP は全レイヤー PNG と構成情報（名前・順序・表示・不透明度）を持つ
- 元に戻す・やり直すの編集履歴は ZIP に含めない
"""

from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

from flask import current_app

from app.services.errors import ValidationError
from app.services.image_service import validate_png


def _parse_manifest(manifest_raw: str | None) -> dict:
    """manifest（JSON 文字列）を読み取る。"""
    if not manifest_raw or not manifest_raw.strip():
        raise ValidationError("レイヤー構成情報（manifest）がありません。")
    try:
        manifest = json.loads(manifest_raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError("レイヤー構成情報を読み取れませんでした。") from exc
    if not isinstance(manifest, dict):
        raise ValidationError("レイヤー構成情報の形式が不正です。")
    return manifest


def _as_bool(value) -> bool:
    """真偽値を解釈する。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def validate_layer_assets(files, manifest_raw: str | None) -> list[dict]:
    """アップロードされたレイヤー PNG と manifest を検証する。

    返り値は manifest の ``order`` 昇順に並べた
    ``[{"name", "order", "visible", "opacity", "data"}]``。
    """
    manifest = _parse_manifest(manifest_raw)
    entries = manifest.get("layers")
    if not isinstance(entries, list):
        raise ValidationError("レイヤー構成情報に layers がありません。")

    size = int(current_app.config["CANVAS_SIZE"])
    for key in ("width", "height"):
        if key not in manifest:
            continue
        try:
            declared = int(manifest[key])
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                "レイヤーの寸法が不正です。"
            ) from exc
        if declared != size:
            raise ValidationError(
                "レイヤーの寸法は %d×%dpx にしてください。" % (size, size)
            )

    usable_files = [file for file in files if file and file.filename]
    max_layers = int(current_app.config["MAX_LAYERS"])
    if not usable_files:
        raise ValidationError("レイヤー画像がありません。")
    if len(usable_files) > max_layers:
        raise ValidationError(
            "レイヤー数は最大 %d 枚です。" % max_layers
        )
    if len(entries) != len(usable_files):
        raise ValidationError(
            "レイヤー画像の数と構成情報が一致しません。"
        )

    max_layer_bytes = int(current_app.config["MAX_LAYER_BYTES"])
    max_total_bytes = int(current_app.config["MAX_LAYER_TOTAL_BYTES"])

    validated: list[dict] = []
    orders: set[int] = set()
    total = 0
    for index, (file, entry) in enumerate(
        zip(usable_files, entries, strict=True)
    ):
        if not isinstance(entry, dict):
            raise ValidationError("レイヤー構成情報の形式が不正です。")

        try:
            order = int(entry.get("order", index + 1))
        except (TypeError, ValueError) as exc:
            raise ValidationError("レイヤーの順序が不正です。") from exc
        if order < 1 or order > len(entries) or order in orders:
            raise ValidationError("レイヤーの順序が重複しています。")
        orders.add(order)

        name = str(entry.get("name") or "レイヤー%d" % order).strip()
        if not name:
            name = "レイヤー%d" % order
        if len(name) > 50:
            name = name[:50]

        try:
            opacity = float(entry.get("opacity", 1.0))
        except (TypeError, ValueError) as exc:
            raise ValidationError("レイヤーの不透明度が不正です。") from exc
        if not 0.0 <= opacity <= 1.0:
            raise ValidationError(
                "レイヤーの不透明度は 0〜100%% で指定してください。"
            )

        data = file.read(max_layer_bytes + 1) or b""
        if len(data) > max_layer_bytes:
            raise ValidationError(
                "レイヤー「%s」が上限（%dMiB）を超えています。"
                % (name, max_layer_bytes // 1024 // 1024)
            )
        validate_png(data, max_bytes=max_layer_bytes, expected_size=size)

        total += len(data)
        if total > max_total_bytes:
            raise ValidationError(
                "レイヤーの合計サイズが上限（%dMiB）を超えています。"
                % (max_total_bytes // 1024 // 1024)
            )

        validated.append(
            {
                "name": name,
                "order": order,
                "visible": _as_bool(entry.get("visible", True)),
                "opacity": round(opacity, 4),
                "data": data,
            }
        )

    validated.sort(key=lambda layer: layer["order"])
    return validated


def build_layer_archive(
    layers: list[dict],
    *,
    artwork_id: int,
    saved_at: datetime,
) -> bytes:
    """検証済みレイヤーから ZIP バイト列を作る。

    構成情報には編集履歴を含めない。
    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        manifest_layers = []
        for index, layer in enumerate(layers, start=1):
            filename = "layers/%03d.png" % index
            archive.writestr(filename, layer["data"])
            manifest_layers.append(
                {
                    "file": filename,
                    "name": layer["name"],
                    "order": index,
                    "visible": layer["visible"],
                    "opacity": layer["opacity"],
                }
            )

        manifest = {
            "format": "hew2026-layers",
            "version": 1,
            "artwork_id": artwork_id,
            "width": int(current_app.config["CANVAS_SIZE"]),
            "height": int(current_app.config["CANVAS_SIZE"]),
            "saved_at": saved_at.replace(microsecond=0).isoformat() + "Z",
            "layers": manifest_layers,
            "note": "編集履歴（元に戻す・やり直す）は含みません。",
        }
        archive.writestr(
            "manifest.json",
            json.dumps(manifest, ensure_ascii=False, indent=2),
        )
    return buffer.getvalue()


def save_layer_archive(
    layers: list[dict],
    *,
    artwork_id: int,
    saved_at: datetime,
) -> tuple[str, int]:
    """レイヤー ZIP を UUID 名で保存し、相対パスとサイズを返す。"""
    archive = build_layer_archive(
        layers, artwork_id=artwork_id, saved_at=saved_at
    )
    target_dir: Path = Path(current_app.config["UPLOAD_ROOT"]) / "layers"
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.zip"
    (target_dir / filename).write_bytes(archive)
    return f"layers/{filename}", len(archive)
