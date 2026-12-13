"""Local, bounded OCR. No medical content in command arguments, logs or external APIs."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic

from anyio import CapacityLimiter, to_thread

from app.domain.digitization import Digitization, extract_fields
from app.integrations.mydoc.client import MyDocClient, NotFoundError
from app.integrations.mydoc.models import RequestContext
from app.services.uploads import UnsupportedFileType, detect_type

MAX_PAGES = 30
MAX_TEXT = 128_000
_LIMITER = CapacityLimiter(2)


def _run(content: bytes, *command: str, timeout: float = 6) -> bytes:
    # Fixed tools only. prlimit confines CPU, virtual memory and temporary output per process.
    try:
        env = {
            k: os.environ[k]
            for k in ("PATH", "TESSDATA_PREFIX", "LD_LIBRARY_PATH")
            if k in os.environ
        }
        with TemporaryFile() as output:
            subprocess.run(  # noqa: S603
                [
                    "/usr/bin/prlimit",
                    "--as=536870912",
                    "--cpu=8",
                    "--fsize=16777216",
                    "--",
                    *command,
                ],
                input=content,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                env={**env, "OMP_THREAD_LIMIT": "1", "LC_ALL": "C"},
                check=True,
            )
            output.seek(0)
            return output.read()
    except (OSError, subprocess.SubprocessError):
        return b""


def _page_count(content: bytes, media_type: str) -> int:
    if media_type == "application/pdf":
        for line in _run(content, "pdfinfo", "-").splitlines():
            if line.startswith(b"Pages:") and line[6:].strip().isdigit():
                return max(1, int(line[6:]))
    return 1


async def page_count(content: bytes, media_type: str) -> int:
    return await to_thread.run_sync(_page_count, content, media_type, limiter=_LIMITER)


def _render(content: bytes, media_type: str, page: int) -> tuple[bytes, str]:
    if page < 1 or (media_type != "application/pdf" and page != 1):
        raise NotFoundError
    if media_type == "application/pdf":
        image = _run(
            content, "pdftoppm", "-f", str(page), "-singlefile", "-scale-to", "2200", "-png", "-"
        )
        if image.startswith(b"\x89PNG"):
            return image, "image/png"
    elif media_type == "image/heic":
        # heif-thumbnailer requires file paths. Use a private directory removed at completion.
        with TemporaryDirectory() as directory:
            source = Path(directory, "source.heic")
            target = Path(directory, "page.png")
            source.write_bytes(content)
            _run(b"", "heif-thumbnailer", "-p", "-s", "2200", str(source), str(target))
            if target.is_file():
                return target.read_bytes(), "image/png"
    elif media_type in {"image/jpeg", "image/png"}:
        return content, media_type
    raise UnsupportedFileType


async def render_page(content: bytes, media_type: str, page: int) -> tuple[bytes, str]:
    return await to_thread.run_sync(_render, content, media_type, page, limiter=_LIMITER)


def _extract(document_id: str, content: bytes) -> Digitization:
    media_type = detect_type(content[:256])
    count = _page_count(content, media_type)
    pages = []
    used_ocr = False
    incomplete = count > MAX_PAGES
    deadline = monotonic() + 32
    for number in range(1, min(count, MAX_PAGES) + 1):
        if monotonic() >= deadline:
            incomplete = True
            break
        text = b""
        if media_type == "application/pdf":
            text = _run(
                content, "pdftotext", "-f", str(number), "-l", str(number), "-layout", "-", "-"
            )
        if not text.strip():
            used_ocr = True
            try:
                image, _ = _render(content, media_type, number)
                text = _run(
                    image, "tesseract", "stdin", "stdout", "-l", "rus+kaz+eng", "--psm", "6"
                )
            except UnsupportedFileType:
                pass
        incomplete |= not text.strip() or len(text) > MAX_TEXT
        pages.append(text[:MAX_TEXT].decode("utf-8", errors="replace"))
    return extract_fields(document_id, pages, count, ocr=used_ocr, partial=incomplete)


async def digitize(client: MyDocClient, ctx: RequestContext, document_id: str) -> Digitization:
    current = await client.digitizations(ctx, ctx.user_id)
    for item in current:
        if item.document_id == document_id:
            return item
    docs = await client.patient_documents(ctx)
    if not any(d["id"] == document_id and d["kind"] == "upload" for d in docs):
        raise NotFoundError
    content = await client.download_document(ctx, document_id)
    draft = await to_thread.run_sync(_extract, document_id, content, limiter=_LIMITER)
    return await client.save_digitization(ctx, draft)
