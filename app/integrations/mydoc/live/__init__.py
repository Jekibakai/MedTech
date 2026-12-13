"""Клиент настоящего API MyDoc v1.1 (клиника тестового подписчика «MD»)."""

from .client import CLINIC, LiveAccount, LiveMyDocClient
from .http import MyDocHttp

__all__ = ["CLINIC", "LiveAccount", "LiveMyDocClient", "MyDocHttp"]
