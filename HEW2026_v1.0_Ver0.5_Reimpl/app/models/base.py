"""モデル共通の型ヘルパー。

MySQL では主キー・外部キー・ポイントを UNSIGNED にそろえ、
テーブルは InnoDB / utf8mb4 を明示する。SQLite など他方言では
符号なし指定が無視されるだけで、同じモデル定義を使える。
"""

from __future__ import annotations

from sqlalchemy import BigInteger, Integer, SmallInteger
from sqlalchemy.dialects import mysql

TABLE_OPTIONS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


def id_type():
    """主キー・外部キー用の BIGINT UNSIGNED。"""
    return BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql")


def uint_type():
    """0 以上を保証する INT UNSIGNED。"""
    return Integer().with_variant(mysql.INTEGER(unsigned=True), "mysql")


def usmallint_type():
    """0 以上を保証する SMALLINT UNSIGNED。"""
    return SmallInteger().with_variant(mysql.SMALLINT(unsigned=True), "mysql")
