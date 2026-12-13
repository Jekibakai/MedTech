from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import CurrentContext, IdempotencyKey, MyDoc, require_role
from app.api.routes.patient import attachment
from app.domain.opinions import (
    Opinion,
    OpinionAnswer,
    OpinionConsent,
    OpinionSupplement,
    RequestOpinion,
    Specialist,
)
from app.integrations.mydoc.models import RequestContext
from app.services.patient import Document

router = APIRouter(prefix="/opinions", tags=["Второе мнение"])
Treating = Annotated[RequestContext, Depends(require_role("doctor", "chart"))]
Patient = Annotated[RequestContext, Depends(require_role("patient", "messages"))]
Reviewer = Annotated[RequestContext, Depends(require_role("doctor", "opinions"))]


@router.get(
    "/specialists", operation_id="opinionSpecialists", summary="Доступные консультанты и тарифы"
)
async def specialists(ctx: Treating, client: MyDoc) -> list[Specialist]:
    return await client.opinion_specialists(ctx)


@router.get("", operation_id="opinions", summary="Мои запросы второго мнения")
async def opinions(ctx: CurrentContext, client: MyDoc) -> list[Opinion]:
    return await client.opinions(ctx)


@router.post("", operation_id="requestOpinion", summary="Предложить пациенту консультацию")
async def propose(
    ctx: Treating, client: MyDoc, data: RequestOpinion, key: IdempotencyKey
) -> Opinion:
    return await client.change_opinion(ctx, None, data, key)


@router.post(
    "/{opinion_id}/consent", operation_id="opinionConsent", summary="Принять условия или отказаться"
)
async def consent(
    ctx: Patient, client: MyDoc, opinion_id: str, data: OpinionConsent, key: IdempotencyKey
) -> Opinion:
    return await client.change_opinion(ctx, opinion_id, data, key)


@router.post("/{opinion_id}/answer", operation_id="answerOpinion", summary="Ответ специалиста")
async def answer(
    ctx: Reviewer, client: MyDoc, opinion_id: str, data: OpinionAnswer, key: IdempotencyKey
) -> Opinion:
    return await client.change_opinion(ctx, opinion_id, data, key)


@router.post(
    "/{opinion_id}/supplement",
    operation_id="supplementOpinion",
    summary="Передать запрошенные сведения",
)
async def supplement(
    ctx: Patient, client: MyDoc, opinion_id: str, data: OpinionSupplement, key: IdempotencyKey
) -> Opinion:
    return await client.change_opinion(ctx, opinion_id, data, key)


@router.get(
    "/{opinion_id}/files/{document_id}",
    operation_id="opinionFile",
    summary="Открыть согласованный файл",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
async def download(
    ctx: CurrentContext, client: MyDoc, opinion_id: str, document_id: str
) -> Response:
    doc, body = await client.opinion_file(ctx, opinion_id, document_id)
    return Response(
        body,
        media_type="application/octet-stream",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": attachment(Document(**doc), document_id),
        },
    )
