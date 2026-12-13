"""Семейный кабинет (6.7, ТЗ стр. 13): представитель открывает данные ребёнка.

Приложение передаёт ID ребёнка в заголовке `X-Patient-Id`. На каждом запросе шлюз заново
спрашивает у МИС связь представителя и права ребёнка в выбранной клинике и филиале, и только
тогда подставляет ребёнка в контекст. Права — пересечение прав ребёнка и того, что клиника
разрешила представителю. Пути, не разрешённые явно, в режиме ребёнка закрыты: голос, анкета,
второе мнение, переписка, платежи и профиль остаются только у самого пациента.
"""

import re
from dataclasses import replace

from pydantic import BaseModel

from app.core.logging import get_logger
from app.integrations.mydoc.client import AccessDeniedError, MyDocClient
from app.integrations.mydoc.models import Access, RequestContext, Role
from app.services.auth import select_context

log = get_logger(__name__)

# Белый список «метод + путь» для представителя. Всё остальное — 403, даже при правах ребёнка.
# Напоминания (claim, время) закрыты: одно событие — одно сообщение на устройстве самого пациента.
_ID = r"[^/]+"
REPRESENTATIVE_ROUTES: dict[str, re.Pattern[str]] = {
    "GET": re.compile(
        r"/api/v1/(?:context/current"
        rf"|patient/(?:home|services|doctors|dates|slots(?:/{_ID})?|bookings/status"
        rf"|visits(?:/{_ID})?|history|analyses(?:/series)?|documents(?:/{_ID}/download)?"
        rf"|plans|tasks(?:/{_ID}(?:/(?:options|history))?)?|waitlist|operations/status))"
    ),
    "POST": re.compile(
        rf"/api/v1/patient/(?:bookings/confirm|visits/{_ID}/(?:cancel|reschedule)"
        rf"|tasks/{_ID}/completion|waitlist|waitlist/offers/{_ID}/(?:accept|decline))"
    ),
    "DELETE": re.compile(rf"/api/v1/patient/waitlist/{_ID}"),
}


def allowed_for_representative(method: str, path: str) -> bool:
    pattern = REPRESENTATIVE_ROUTES.get(method.upper())
    return pattern is not None and pattern.fullmatch(path) is not None


class FamilyBranch(BaseModel):
    id: str
    name: str
    address: str
    features: list[str]


class FamilyClinic(BaseModel):
    id: str
    name: str
    branches: list[FamilyBranch]


class FamilyMember(BaseModel):
    id: str
    name: str
    birth_year: int
    verified: bool
    clinics: list[FamilyClinic]


async def represent(
    client: MyDocClient,
    access: Access,
    role: Role,
    child_id: str,
    clinic_id: str,
    branch_id: str,
    path: str,
    method: str = "GET",
) -> RequestContext:
    """Контекст ребёнка. «Нет связи» и «не подтверждена» — одинаковый отказ."""
    if role != "patient" or not allowed_for_representative(method, path):
        raise AccessDeniedError
    link = next(
        (g for g in await client.guardianships(access.user_id) if g.child_id == child_id), None
    )
    if link is None or not link.verified:
        raise AccessDeniedError
    child = select_context(await client.access(child_id), "patient", clinic_id, branch_id)
    features = tuple(f for f in child.features if f in link.scope)
    if not features:
        raise AccessDeniedError
    if method.upper() != "GET":
        # Журнал действий представителя: только ID и метод, без имён и медданных.
        log.info(
            "representative_action",
            method=method.upper(),
            path=path,
            acting_user_id=access.user_id,
            patient_id=child_id,
        )
    return replace(child, features=features, acting_user_id=access.user_id)


async def members(client: MyDocClient, access: Access) -> list[FamilyMember]:
    """Дети представителя. У неподтверждённых — без клиник: открыть их данные нельзя."""
    result = []
    for link in await client.guardianships(access.user_id):
        clinics: list[FamilyClinic] = []
        if link.verified:
            child = await client.access(link.child_id)
            for grant in child.roles:
                if grant.role != "patient":
                    continue
                for clinic in grant.clinics:
                    branches = [
                        FamilyBranch(
                            id=b.id,
                            name=b.name,
                            address=b.address,
                            features=[f for f in b.features if f in link.scope],
                        )
                        for b in clinic.branches
                        if any(f in link.scope for f in b.features)
                    ]
                    if branches:
                        clinics.append(
                            FamilyClinic(id=clinic.id, name=clinic.name, branches=branches)
                        )
        result.append(
            FamilyMember(
                id=link.child_id,
                name=link.name,
                birth_year=link.birth_year,
                verified=link.verified,
                clinics=clinics,
            )
        )
    return result
