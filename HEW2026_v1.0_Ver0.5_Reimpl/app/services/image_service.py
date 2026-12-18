"""PNG の検証と保存。

仕様決定事項 2・3 章：
- キャンバスは 1,024×1,024px 固定
- 合成 PNG は 5MiB 以内
- 保存先は公開用 previews・原寸 originals・レイヤー layers を分離し、
  UUID 名で保存する（static 配下には置かない）
"""

from __future__ import annotations

import uuid
from pathlib import Path

from flask import current_app

from app.services.errors import ValidationError

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
IHDR_OFFSET = 12
MIN_PNG_BYTES = 33


def upload_root() -> Path:
    """保存先のルートディレクトリを返す。"""
    return Path(current_app.config["UPLOAD_ROOT"])


def read_upload(file_storage, *, max_bytes: int) -> bytes:
    """アップロードされたファイルを読み、上限を超えていれば拒否する。

    ``max_bytes`` を超えた分は読まないため、巨大ファイルでもメモリを
    使い切らない。
    """
    if file_storage is None:
        raise ValidationError("画像ファイルがありません。")
    data = file_storage.read(max_bytes + 1) or b""
    if not data:
        raise ValidationError("画像ファイルが空です。")
    if len(data) > max_bytes:
        raise ValidationError(
            "画像サイズが上限（%dMiB）を超えています。"
            % (max_bytes // 1024 // 1024)
        )
    return data


def validate_png(
    data: bytes,
    *,
    max_bytes: int | None = None,
    expected_size: int | None = None,
) -> dict:
    """PNG の署名・ヘッダー・寸法・容量を検証し、情報を返す。"""
    limit = (
        max_bytes
        if max_bytes is not None
        else int(current_app.config["MAX_IMAGE_BYTES"])
    )
    if not data:
        raise ValidationError("画像データが空です。")
    if len(data) > limit:
        raise ValidationError(
            "画像サイズが上限（%dMiB）を超えています。"
            % (limit // 1024 // 1024)
        )
    if not data.startswith(PNG_SIGNATURE):
        raise ValidationError("PNG 形式の画像ではありません。")
    if len(data) < MIN_PNG_BYTES or data[IHDR_OFFSET:IHDR_OFFSET + 4] != b"IHDR":
        raise ValidationError("PNG のヘッダーが壊れています。")

    width = int.from_bytes(data[16:20], "big")
    height = int.from_bytes(data[20:24], "big")
    if width <= 0 or height <= 0:
        raise ValidationError("画像の寸法が不正です。")

    size = expected_size or int(current_app.config["CANVAS_SIZE"])
    if width != size or height != size:
        raise ValidationError(
            "画像は %d×%dpx で保存してください。" % (size, size)
        )

    return {"width": width, "height": height, "size": len(data)}


def save_png(data: bytes, subdir: str) -> str:
    """検証済み PNG を UUID 名で保存し、相対パスを返す。

    ``subdir`` は ``previews`` または ``originals`` を想定する。
    """
    validate_png(data)
    target_dir = upload_root() / subdir
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.png"
    (target_dir / filename).write_bytes(data)
    return f"{subdir}/{filename}"


def remove_saved(relative_paths: list[str]) -> None:
    """保存途中で失敗したファイルを可能な範囲で削除する。"""
    root = upload_root()
    for relative in relative_paths:
        try:
            (root / relative).unlink()
        except OSError:  # pragma: no cover - 後片付けの失敗は無視する
            pass
