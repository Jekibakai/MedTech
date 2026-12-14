"""Один небольшой файл и язык. Ограничиваем поток до разбора, не пишем на диск."""

from collections import deque
from email.message import Message
from email.parser import BytesHeaderParser
from time import monotonic

from fastapi import Request

from app.integrations.mydoc.client import MyDocError, MyDocValidationError
from app.services.uploads import FileTooLarge

OVERHEAD = 8192


class MediaRateLimit(MyDocError):
    code = "too_many_attempts"


def throttle(request: Request, user: str, action: str, per_minute: int) -> None:
    # Ограничение на пользователя во всех филиалах, независимо от номера сессии.
    state = request.app.state
    now = monotonic()
    state.media_calls = {
        key: ticks
        for key, ticks in getattr(state, "media_calls", {}).items()
        if ticks[-1] > now - 60
    }
    recent = state.media_calls.setdefault((user, action), deque())
    while recent and recent[0] <= now - 60:
        recent.popleft()
    if len(recent) >= per_minute:
        raise MediaRateLimit
    recent.append(now)


async def read_media(request: Request, field: str, max_bytes: int) -> tuple[bytes, str, str | None]:
    header = Message()
    header["Content-Type"] = request.headers.get("content-type", "")
    boundary = header.get_boundary()
    if (
        header.get_content_type() != "multipart/form-data"
        or not boundary
        or len(boundary) > 70
        or not boundary.isascii()
        or not boundary.isprintable()
    ):
        raise MyDocValidationError
    delimiter = b"--" + boundary.encode("ascii")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > max_bytes + OVERHEAD:
            raise FileTooLarge
        body.extend(chunk)
    parts = body.split(b"\r\n" + delimiter, 3)
    if (
        len(parts) not in (2, 3)
        or parts.pop() not in (b"--", b"--\r\n")
        or not parts[0].startswith(delimiter)
    ):
        raise MyDocValidationError
    parts[0] = parts[0][len(delimiter) :]
    content = language = None
    content_type = ""
    for part in parts:
        split = part.find(b"\r\n\r\n", 0, OVERHEAD)
        if not part.startswith(b"\r\n") or split < 2:
            raise MyDocValidationError
        headers = BytesHeaderParser().parsebytes(bytes(part[2:split]))
        if headers.get_content_disposition() != "form-data":
            raise MyDocValidationError
        name = headers.get_param("name", header="content-disposition")
        payload = part[split + 4 :]
        if name == field and content is None:
            if len(payload) > max_bytes:
                raise FileTooLarge
            content = bytes(payload)
            content_type = headers.get_content_type()
        elif name == "language" and language is None and payload in (b"ru", b"kk"):
            language = payload.decode("ascii")
        else:
            raise MyDocValidationError
    if not content:
        raise MyDocValidationError
    return content, content_type, language
