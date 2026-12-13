"""Временный доступ к документу через одноразовый QR."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.api.dependencies import IdempotencyKey, MyDoc, require_role
from app.domain.follow_up import Identifier
from app.domain.sharing import ClaimShare, CreateShare, DocumentShare, IssuedShare, ShareRecipient
from app.integrations.mydoc.client import NotFoundError
from app.integrations.mydoc.models import RequestContext
from app.services.digitization import page_count, render_page


async def no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(tags=["Временный доступ"], dependencies=[Depends(no_cache)])
Patient = Annotated[RequestContext, Depends(require_role("patient", "documents"))]
Doctor = Annotated[RequestContext, Depends(require_role("doctor", "shared_documents"))]


@router.get("/patient/share-recipients", summary="Врачи, принимающие документы по QR")
async def recipients(ctx: Patient, client: MyDoc) -> list[ShareRecipient]:
    return await client.share_recipients(ctx)


@router.post("/patient/document-shares", summary="Создать одноразовый QR для одного документа")
async def create_share(
    body: CreateShare, ctx: Patient, client: MyDoc, key: IdempotencyKey
) -> IssuedShare:
    return await client.create_share(ctx, body, key)


@router.get("/patient/document-shares", summary="Кому открыт доступ и кто смотрел документ")
async def issued_shares(ctx: Patient, client: MyDoc) -> list[DocumentShare]:
    return await client.list_shares(ctx)


@router.post("/patient/document-shares/{share_id}/revoke", summary="Отозвать доступ")
async def revoke_share(share_id: Identifier, ctx: Patient, client: MyDoc) -> DocumentShare:
    return await client.revoke_share(ctx, share_id)


@router.post("/doctor/document-shares/claim", summary="Активировать одноразовый QR получателя")
async def claim_share(body: ClaimShare, ctx: Doctor, client: MyDoc) -> DocumentShare:
    return await client.claim_share(ctx, body.token)


@router.get("/doctor/document-shares", summary="Документы с действующим доступом")
async def active_shares(ctx: Doctor, client: MyDoc) -> list[DocumentShare]:
    return await client.list_shares(ctx)


@router.get(
    "/doctor/document-shares/{share_id}/content",
    summary="Просмотреть страницу переданного документа",
    response_class=Response,
    responses={
        200: {
            "headers": {"X-Page-Count": {"schema": {"type": "integer"}}},
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in ("image/png", "image/jpeg", "text/plain")
            },
        }
    },
)
async def shared_page(
    share_id: Identifier,
    ctx: Doctor,
    client: MyDoc,
    page: Annotated[int, Query(ge=1)] = 1,
    index: Annotated[int, Query(ge=0, le=1)] = 0,
) -> Response:
    media, source = await client.shared_document(ctx, share_id, index=index, record_open=False)
    count = await page_count(source, media)
    if page > count:
        raise NotFoundError
    if media == "text/plain":
        content = source
    else:
        content, media = await render_page(source, media, page)
    # Отзыв или истечение срока во время обработки PDF также запрещает выдачу.
    await client.shared_document(ctx, share_id, index=index, record_open=True)
    return Response(
        content,
        media_type=media,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Page-Count": str(count),
            "Access-Control-Expose-Headers": "X-Page-Count",
        },
    )
