"""Green API: один нейтральный запрос с кнопками и цифровой альтернативой."""

import re
from dataclasses import dataclass
from datetime import datetime

from app.integrations.mydoc.client import UnavailableError
from app.integrations.notifications import Delivery


def invitation(at: datetime, clinic: str, language: str):
    if language == "kk":
        return (
            f"{clinic} клиникасына {at:%d.%m} күні сағат {at:%H:%M} жазылдыңыз. "
            "Растаңыз. 1 — келемін, 2 — ауыстыру, 3 — бас тарту. 1, 2 немесе 3 деп жауап беріңіз.",
            ["Келемін", "Ауыстыру", "Бас тарту"],
        )
    return (
        f"Напоминаем о визите {at:%d.%m} в {at:%H:%M} в клинику {clinic}. "
        "Подтвердите, пожалуйста. 1 — приду, 2 — перенести, 3 — отменить. Ответьте 1, 2 или 3.",
        ["Приду", "Перенести", "Отменить"],
    )


async def request_confirmation(
    channel: Delivery, phone: str, at: datetime, clinic: str, language: str
) -> str:
    if not channel.green or not re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
        raise UnavailableError
    cfg = channel.config
    base = f"{cfg.green_api_url.rstrip('/')}/waInstance{cfg.green_api_instance_id}"
    url = f"{base}/sendInteractiveButtons/{cfg.green_api_token.get_secret_value()}"
    text, labels = invitation(at, clinic, language)
    data = await channel._send(
        url,
        {
            "chatId": phone[1:] + "@c.us",
            "body": text,
            "buttons": [
                {"type": "reply", "buttonId": str(i), "buttonText": label}
                for i, label in enumerate(labels, 1)
            ],
        },
    )
    if not data.get("idMessage"):
        raise UnavailableError
    return str(data["idMessage"])


@dataclass(frozen=True)
class Answer:
    id: str
    phone: str
    choice: str
    reply_to: str | None
    numeric: bool = False
    timestamp: int | None = None


def incoming(payload: dict) -> Answer | None:
    if payload.get("typeWebhook") != "incomingMessageReceived":
        return None
    sender, data = payload.get("senderData"), payload.get("messageData")
    key = payload.get("idMessage")
    if not isinstance(sender, dict) or not isinstance(data, dict) or not isinstance(key, str):
        return None
    address = str(sender.get("sender", ""))
    if not (
        0 < len(key) <= 128
        and address == sender.get("chatId")
        and re.fullmatch(r"[1-9]\d{7,14}@c\.us", address)
    ):
        return None
    phone = "+" + address.split("@")[0]
    at = payload.get("timestamp")
    if at is not None and type(at) is not int:
        return None
    for kind in (
        "templateButtonReplyMessage",
        "buttonsResponseMessage",
        "interactiveButtonsResponse",
    ):
        if isinstance(button := data.get(kind), dict):
            choice = button.get("selectedId") or button.get("selectedButtonId")
            if button.get("stanzaId"):
                return Answer(key, phone, str(choice), button["stanzaId"], timestamp=at)
            return None
    message = data.get("textMessageData") or data.get("extendedTextMessageData")
    if not isinstance(message, dict):
        return None
    choice = str(message.get("textMessage") or message.get("text") or "").casefold().strip()
    labels = {
        "приду": "1",
        "келемін": "1",
        "перенести": "2",
        "ауыстыру": "2",
        "отменить": "3",
        "бас тарту": "3",
    }
    return Answer(
        key, phone, labels.get(choice, choice), message.get("stanzaId"), choice.isdigit(), at
    )
