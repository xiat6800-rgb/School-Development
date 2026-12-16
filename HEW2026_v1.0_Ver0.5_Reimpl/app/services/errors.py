"""業務例外。

ルートはこれらの例外を捕捉し、利用者向けの日本語メッセージとして表示する。
"""

from __future__ import annotations


class BusinessError(ValueError):
    """利用者にそのまま表示してよい業務ルール違反。"""


class ValidationError(BusinessError):
    """入力値の検証で見つかった業務ルール違反。"""
