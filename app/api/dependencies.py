"""Зависимости API. Выбор клиента проверяется заново в каждом HTTP-запросе."""

from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.integrations.mydoc.client import AccessDeniedError, MyDocClient, UnavailableError
from app.integrations.mydoc.models import Access, RequestContext, Role
from app.services.auth import SessionExpired, Sessions, select_context
from app.services.family import represent


def get_mydoc(request: Request) -> MyDocClient:
    if request.app.state.mydoc is None:
        raise UnavailableError
    return request.app.state.mydoc


def get_sessions(request: Request) -> Sessions:
    return request.app.state.sessions


def bearer_token(
    request: Request,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> str:
    if credentials:
        return credentials.credentials
    # Browser clients keep the session in an HttpOnly cookie. Never export it to JS.
    from app.web.api import COOKIE

    ws = getattr(request.app.state, "web", None)
    token = request.cookies.get(COOKIE)
    profile = ws.profiles.get(token) if ws and token else None
    if not profile or profile["role"] not in ("patient", "doctor"):
        raise SessionExpired
    if request.headers.get("x-web-context") != profile["context"]:
        raise AccessDeniedError
    if request.method != "GET":
        origin = request.headers.get("origin")
        if not origin or origin not in {
            f"{request.url.scheme}://{request.url.netloc}",
            ws.panel_origin,
        }:
            raise AccessDeniedError
        if request.headers.get("x-csrf-token") != profile["csrf"]:
            raise AccessDeniedError
    if request.headers.get("x-role", profile["role"]) != profile["role"]:
        raise AccessDeniedError
    return token


IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"\S")
]
MyDoc = Annotated[MyDocClient, Depends(get_mydoc)]
SessionStore = Annotated[Sessions, Depends(get_sessions)]
BearerToken = Annotated[str, Depends(bearer_token)]


async def get_access(token: BearerToken, sessions: SessionStore, client: MyDoc) -> Access:
    return await client.access(sessions.user(token))


CurrentAccess = Annotated[Access, Depends(get_access)]


async def get_request_context(
    request: Request,
    access: CurrentAccess,
    client: MyDoc,
    role: Annotated[Role, Header(alias="X-Role")],
    clinic_id: Annotated[str, Header(alias="X-Clinic-Id", min_length=1)],
    branch_id: Annotated[str, Header(alias="X-Branch-Id", min_length=1)],
) -> RequestContext:
    # X-Patient-Id читается без объявления: иначе он появился бы параметром в каждой операции
    # контракта. Описан в `docs/api/openapi.yaml` у `GET /patient/family` и в info.
    child_id = request.headers.get("X-Patient-Id")
    if child_id is None or child_id == access.user_id:
        return select_context(access, role, clinic_id, branch_id)
    return await represent(
        client, access, role, child_id, clinic_id, branch_id, request.url.path, request.method
    )


CurrentContext = Annotated[RequestContext, Depends(get_request_context)]


def require_role(role: Role, feature: str | None = None):
    async def check(ctx: CurrentContext) -> RequestContext:
        if ctx.role != role or (feature is not None and feature not in ctx.features):
            raise AccessDeniedError
        return ctx

    return check
