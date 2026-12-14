"""Выбор клиента МИС по настройкам.

- ``MYDOC_API_KEY`` задан → ``LiveMyDocClient``: клиника «MD» идёт в API MyDoc, демо-клиники
  «Арай»/«Самал» остаются для функций, которых нет в API;
- ключа нет, ``MYDOC_USE_FAKE=true`` → только демо-МИС;
- иначе клиента нет: запросы к МИС отвечают 503.
"""

from app.core.config import Settings
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.notifications import Delivery


def build_client(settings: Settings) -> FakeMyDocClient | None:
    token = settings.mydoc_api_key.get_secret_value() if settings.mydoc_api_key else ""
    if token:
        from app.integrations.mydoc.live import LiveAccount, LiveMyDocClient, MyDocHttp

        http = MyDocHttp(
            settings.mydoc_base_url,
            token,
            min_interval=settings.mydoc_min_interval_seconds,
            timeout=settings.mydoc_timeout_seconds,
        )
        client: FakeMyDocClient = LiveMyDocClient.connect(
            http,
            accounts=[
                LiveAccount(
                    a.role, a.phone, a.password.get_secret_value(), a.mydoc_id, tuple(a.branches)
                )
                for a in settings.mydoc_accounts
            ],
            branch_ids=settings.mydoc_branches,
            clinic_name=settings.mydoc_clinic_name,
            source_id=settings.mydoc_patient_source,
        )
        client.green = Delivery(settings)
    elif settings.mydoc_use_fake:
        client = FakeMyDocClient.with_visits()
    else:
        return None
    client.faults.update(settings.mydoc_fake_faults)
    client.show_codes = settings.mydoc_fake_show_codes
    client.drug_scan_branches = settings.drug_scan_branches
    client.voice_angime_branches = settings.voice_angime_branches
    client.care.policies.update(settings.mydoc_fake_contact_policies)
    return client


def mode(settings: Settings) -> str:
    """Для /health: ``live`` — API MyDoc и демо-клиники, ``fake`` — демо, ``api`` — без МИС."""
    if settings.mydoc_api_key and settings.mydoc_api_key.get_secret_value():
        return "live"
    return "fake" if settings.mydoc_use_fake else "api"
