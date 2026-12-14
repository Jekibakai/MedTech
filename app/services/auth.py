"""Однопроцессные демо-сессии. Права и выбранный контекст в токен не входят."""

from collections.abc import Callable
from dataclasses import dataclass, field
from secrets import token_urlsafe
from time import monotonic

from app.integrations.mydoc.client import AccessDeniedError, MyDocClient
from app.integrations.mydoc.models import Access, RequestContext, Role


class SessionExpired(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Tokens:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_in: int
    refresh_expires_in: int


@dataclass(frozen=True, slots=True)
class LoginResult:
    tokens: Tokens
    access: Access
    role_selection_required: bool


@dataclass(frozen=True, slots=True)
class Session:
    user_id: str
    tokens: Tokens
    expires_at: float
    refresh_until: float
    session_id: str


class Sessions:
    def __init__(
        self,
        access_ttl: int = 900,
        refresh_ttl: int = 604800,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self.access_ttl = access_ttl
        self.refresh_ttl = refresh_ttl
        self.clock = clock
        self._access: dict[str, Session] = {}
        self._refresh: dict[str, Session] = {}

    def _revoke(self, session: Session) -> None:
        del self._access[session.tokens.access_token]
        del self._refresh[session.tokens.refresh_token]

    def session_id(self, token: str) -> str:
        self.user(token)
        return self._access[token].session_id

    def active(self, session_id: str) -> bool:
        return any(
            s.session_id == session_id and self.clock() < s.refresh_until
            for s in self._refresh.values()
        )

    def issue(
        self, user_id: str, session_id: str | None = None, *, browser: bool = False
    ) -> Tokens:
        now = self.clock()
        for session in list(self._refresh.values()):
            if now >= session.refresh_until:
                self._revoke(session)
        tokens = Tokens(
            token_urlsafe(32),
            token_urlsafe(32),
            3600 if browser else self.access_ttl,
            3600 if browser else self.refresh_ttl,
        )
        session = Session(
            user_id,
            tokens,
            now + tokens.expires_in,
            now + tokens.refresh_expires_in,
            session_id or token_urlsafe(24),
        )
        self._access[tokens.access_token] = self._refresh[tokens.refresh_token] = session
        return tokens

    def user(self, token: str) -> str:
        session = self._access.get(token)
        if not session or self.clock() >= session.expires_at:
            raise SessionExpired
        return session.user_id

    def refresh(self, token: str) -> Tokens:
        session = self._refresh.get(token)
        if not session or self.clock() >= session.refresh_until:
            raise SessionExpired
        self._revoke(session)
        return self.issue(session.user_id, session.session_id)

    def logout(self, token: str) -> None:
        self.user(token)
        self._revoke(self._access[token])


async def login(client: MyDocClient, sessions: Sessions, user_id: str) -> LoginResult:
    access = await client.access(user_id)
    return LoginResult(sessions.issue(user_id), access, len(access.roles) > 1)


def select_context(access: Access, role: Role, clinic_id: str, branch_id: str) -> RequestContext:
    for grant in access.roles:
        if grant.role != role:
            continue
        for clinic in grant.clinics:
            if clinic.id != clinic_id:
                continue
            for branch in clinic.branches:
                if branch.id == branch_id and branch.clinic_id == clinic_id:
                    return RequestContext(
                        access.user_id, role, clinic_id, branch_id, branch.features
                    )
    raise AccessDeniedError
