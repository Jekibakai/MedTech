"""Загрузка без копии в шлюзе. При повторе сравниваем поток с хешем из МИС."""

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from hashlib import sha256

from app.integrations.mydoc.client import (
    AccessDeniedError,
    MyDocClient,
    MyDocError,
    MyDocValidationError,
    NotFoundError,
    UploadResult,
)
from app.integrations.mydoc.models import RequestContext
from app.services.patient import Document

MAX_BYTES = 10 * 1024 * 1024
HEADER_BYTES = 256


class FileTooLarge(MyDocError):
    code = "file_too_large"


class UnsupportedFileType(MyDocError):
    code = "unsupported_file_type"


def detect_type(head: bytes) -> str:
    if re.match(rb"%PDF-(?:1\.[0-7]|2\.0)[\r\n]", head):
        return "application/pdf"
    if head.startswith(b"\xff\xd8\xff") and len(head) > 4 and 0xC0 <= head[3] <= 0xFE:
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"):
        return "image/png"
    # ISO BMFF. mif1 без совместимого HEIC-бренда встречается и в AVIF.
    size = int.from_bytes(head[:4])
    if (
        head[4:8] == b"ftyp"
        and 16 <= size <= len(head) - 8
        and size % 4 == 0
        and head[size + 4 : size + 8]
        in {b"meta", b"mdat", b"free", b"skip", b"moov", b"wide", b"uuid"}
    ):
        brands = {head[8:12], *(head[i : i + 4] for i in range(16, size, 4))}
        if brands & {b"heic", b"heix", b"hevc", b"hevx"} and not brands & {b"avif", b"avis"}:
            return "image/heic"
    raise UnsupportedFileType


async def limited(source: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    total = 0
    async for chunk in source:
        total += len(chunk)
        if total > MAX_BYTES:
            raise FileTooLarge
        # Ограничиваем и первую порцию, если ASGI передал всё тело сразу.
        for offset in range(0, len(chunk), 64 * 1024):
            yield chunk[offset : offset + 64 * 1024]


async def checked_stream(
    first: bytes, rest: AsyncIterator[bytes], media_type: str
) -> AsyncIterator[bytes]:
    # Завершение итератора — сигнал МИС, что можно зафиксировать запись.
    tail = first[-1024:]
    yield first
    async for chunk in rest:
        tail = (tail + chunk[-1024:])[-1024:]
        yield chunk
    if (
        (media_type == "application/pdf" and not tail.rstrip().endswith(b"%%EOF"))
        or (media_type == "image/jpeg" and not tail.endswith(b"\xff\xd9"))
        or (media_type == "image/png" and not tail.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82"))
    ):
        raise UnsupportedFileType


@dataclass
class UploadService:
    client: MyDocClient
    ctx: RequestContext

    def _document(self, result: UploadResult) -> Document:
        doc = Document(**result.document)
        if doc.clinic_id != self.ctx.clinic_id or doc.branch_id != self.ctx.branch_id:
            raise AccessDeniedError
        return doc

    async def status(self, key: str) -> Document:
        return self._document(await self.client.upload_status(self.ctx, key))

    async def upload(self, key: str, source: AsyncIterator[bytes], length: str | None) -> Document:
        if length is not None:
            if not length.isdecimal() or len(length) > 20:
                raise MyDocValidationError
            if int(length) > MAX_BYTES:
                raise FileTooLarge
        try:
            existing = await self.client.upload_status(self.ctx, key)
        except NotFoundError:
            existing = None

        chunks = limited(source)
        if existing is not None:
            doc = self._document(existing)
            digest = sha256()
            async for part in chunks:
                digest.update(part)
            if digest.hexdigest() != existing.sha256:
                raise MyDocValidationError
            return doc

        first = bytearray()
        async for part in chunks:
            first.extend(part)
            if len(first) >= HEADER_BYTES:
                break
        media_type = detect_type(bytes(first[:HEADER_BYTES]))
        stream = checked_stream(bytes(first), chunks, media_type)
        return self._document(await self.client.upload_file(self.ctx, key, media_type, stream))
