"""Сценарии очереди Angime: связь чата пациента с панелью администратора."""

from datetime import datetime, timedelta

from app.domain.angime_inbox import Dialog, Fact, Inbox
from app.integrations.mydoc.client import MyDocClient, MyDocError
from app.integrations.mydoc.fake.store import ALMATY
from app.integrations.mydoc.models import RequestContext

STAFF_REPLY = {
    "ru": "Ваш вопрос у администратора клиники. Ответ появится в этом чате.",
    "kk": "Сұрағыңыз емхана әкімшісінде. Жауап осы чатта шығады.",
}
REVIEW_REPLY = {
    "ru": "Ответ готовится и будет проверен администратором. Он появится в этом чате.",
    "kk": "Жауап дайындалып, әкімші тексереді. Ол осы чатта шығады.",
}


def now() -> datetime:
    return datetime.now(ALMATY)


async def patient_label(client: MyDocClient, ctx: RequestContext) -> str:
    """Имя для очереди сотрудника — только имя и первая буква фамилии."""
    try:
        name = (await client.patient_profile(ctx)).full_name.split()
    except MyDocError:
        return ctx.user_id
    return " ".join([*name[1:2], *(f"{n[:1]}." for n in name[:1])]) or ctx.user_id


async def incoming(
    inbox: Inbox, client: MyDocClient, ctx: RequestContext, language: str, text: str
) -> Dialog:
    current = inbox.current(ctx.clinic_id, ctx.branch_id, ctx.user_id)
    label = current.patient_label if current else await patient_label(client, ctx)
    return inbox.patient_message(
        ctx.clinic_id,
        ctx.branch_id,
        ctx.user_id,
        label,
        "kk" if language == "kk" else "ru",
        text,
        now(),
    )


def offer_facts(offers: list[dict], language: str) -> list[Fact]:
    """Каждый вариант — как его вернул API MyDoc: врач, время, филиал, цена."""
    facts = []
    for o in offers:
        price = o.get("price") or ("уточнить" if language != "kk" else "нақтылау")
        facts.append(
            Fact(
                label=f"{o['doctor']} · {o['service']}",
                value=f"{o['date']} {o['time']} · {o.get('branch') or o['clinic']} · {price}",
            )
        )
    return facts


def seed(inbox: Inbox) -> None:
    """Пример из ТЗ (стр. 15): Алия записана на 19 декабря и хочет утро 16-го."""
    start = now() - timedelta(minutes=7)
    dialog = inbox.patient_message(
        "arai",
        "arai-center",
        "aliya",
        "Алия Н.",
        "ru",
        "Здравствуйте! Я записана к терапевту на 19 декабря. Можно перенести на 16 декабря утром?",
        start,
    )
    inbox.ai_reply(
        dialog,
        "На 16 декабря до обеда свободного времени у терапевта нет. Позвать администратора?",
        start + timedelta(seconds=4),
        [],
    )
    inbox.patient_message(
        "arai",
        "arai-center",
        "aliya",
        "Алия Н.",
        "ru",
        "Да, позовите администратора",
        start + timedelta(minutes=1),
    )
    inbox.hand_off(dialog, "patient_request")


def inbox_of(state) -> Inbox:
    """Очередь процесса. Тесты подменяют `app.state` целиком — создаём её при первом обращении."""
    box = getattr(state, "angime", None)
    if box is None:
        box = state.angime = Inbox()
    return box
