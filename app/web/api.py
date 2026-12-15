"""Same-origin BFF. The mounted API has its own OpenAPI and cookie authentication."""

import hmac
import json
import re
import secrets
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr
from starlette.routing import Match, Mount

from app.api.errors import ERRORS, error
from app.integrations.mydoc.client import InvalidCredentialsError, MyDocError
from app.integrations.mydoc.fake import FakeMyDocClient
from app.integrations.mydoc.live import LiveMyDocClient
from app.services.auth import SessionExpired, select_context
from app.web import radar
from app.web.core import FEATURES, PHONES, STAFF, Context, Web, Workspace, require

COOKIE = "__Host-mydoc"
NONCE = "__Host-login"
CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
    "img-src 'self' data:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)
DIST = Path(__file__).resolve().parents[2] / "web/dist"


class Login(BaseModel):
    login: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=256)
    role: Literal["patient", "doctor", "registrar", "manager", "helper"]


def login_phone(value: str) -> str:
    """Accept local phone notation without changing staff logins or passwords."""
    phone = re.sub(r"[\s()-]", "", value)
    if re.fullmatch(r"[78][0-9]{10}", phone):
        return "+7" + phone[1:]
    if re.fullmatch(r"7[0-9]{9}", phone):
        return "+7" + phone
    return phone if re.fullmatch(r"\+[1-9][0-9]{7,14}", phone) else value


def live_staff(ws):
    if not isinstance(ws.live, LiveMyDocClient):
        return {}
    return {
        "staff-" + ws.radar.digest((account.login, account.role)): account
        for account in ws.radar.config.radar_accounts
        if any(ws.radar.enabled(f"md-{b}") for b in account.branches)
    }


def check_staff(ws, body):
    password = body.password.get_secret_value().encode()
    if (
        ws.demo
        and body.role in STAFF
        and body.login == body.role
        and secrets.compare_digest(password, f"{body.role}-demo".encode())
    ):
        return body.role, False
    for uid, account in live_staff(ws).items():
        if (
            account.role == body.role
            and account.login == body.login
            and secrets.compare_digest(password, account.password.get_secret_value().encode())
        ):
            return uid, True
    raise HTTPException(401, "credentials")


class Selection(BaseModel):
    role: str
    clinic: str
    branch: str


async def choices(ws, user, live=False, state=None):
    demo = ws.demo and not live
    if user.startswith("staff-"):
        account = live_staff(ws).get(user)
        if not live or account is None:
            return []
        await ws.live._ensure()
        return [
            dict(
                role=account.role,
                clinic="md",
                branch=f"md-{b}",
                name=ws.live.live_clinic_name,
                title=ws.live.live_branches[b],
                features=["radar", "A01"] if account.role == "registrar" else ["radar"],
            )
            for b in account.branches
            if b in ws.live.live_branches and ws.radar.enabled(f"md-{b}")
        ]
    if demo and user in STAFF:
        return [
            dict(
                role=user,
                clinic="arai",
                branch="arai-center",
                name="Арай",
                title="Центральный филиал",
                features=list(FEATURES[user])
                + (["radar"] if user != "helper" and ws.radar.enabled("arai-center") else []),
            )
        ]
    access = await ws.mis(live).access(user)
    if state is not None:
        # One MIS rights check per request: handlers reuse it instead of asking MyDoc again.
        state.access = access
    result = []
    for grant in access.roles:
        for clinic in grant.clinics:
            if not demo and clinic.id != "md":
                continue
            for branch in clinic.branches:
                features = {}
                if demo and branch.id == "arai-center":
                    features = FEATURES.get(grant.role, {})
                result.append(
                    dict(
                        role=grant.role,
                        clinic=clinic.id,
                        branch=branch.id,
                        name=clinic.name,
                        title=branch.name,
                        features=[k for k, v in features.items() if v in branch.features],
                        care_features=[
                            k for k in ("drug_scan", "voice_angime") if k in branch.features
                        ],
                    )
                )
    return result


def is_live(ws, profile):
    """Real MyDoc session: the whole site without demo, or a clinic account in demo mode."""
    return not ws.demo or bool(profile and profile.get("live"))


def client_support(ws):
    # Advertise only what this deployment actually serves. No credentials or user data.
    return {
        "clinic_api": 1,
        "care_web": (DIST / "care" / "index.html").is_file(),
        "staff_demo": ws.demo,
        **({"staff_live": True} if live_staff(ws) else {}),
    }


def view(ws, user, profile, options):
    demo = not is_live(ws, profile)
    return {
        "user": user,
        "support": client_support(ws),
        "demo": demo,
        "options": options,
        **profile,
        "now": ws.clock.isoformat() if demo else None,
    }


def cookie(response, name, value):
    response.set_cookie(
        name, value, max_age=3600, httponly=True, secure=True, samesite="strict", path="/"
    )


def module(path):
    parts = path.split("/")
    resource = parts[2] if len(parts) > 2 else ""
    if resource == "radar":
        return "radar"
    if resource == "angime":
        return "A01"
    if resource == "reuse":
        return "W02"
    if resource in {"demand", "demand-events", "shifts"}:
        return "W03"
    if resource in {"moves", "absences"}:
        return "W04"
    if resource == "grants":
        return "W05"
    if resource in {"commitments", "visits"}:
        return "W06"
    if resource == "trips":
        return "W07"
    return "W01"


def reject(status, code):
    return JSONResponse({"detail": code}, status)


async def dispatch(ws, req, path, call_next):
    token = req.cookies.get(COOKIE, "")
    changing = req.method != "GET"
    profile = ws.profiles.get(token)
    login = path == "/web/session"
    native = "authorization" in req.headers
    if path == "/web/staff-session" and req.method == "POST":
        return await call_next(req)
    if native:
        scheme, _, token = req.headers["authorization"].partition(" ")
        if scheme.lower() != "bearer" or not token:
            return reject(401, "expired")
        if req.headers.get("x-patient-id"):
            return reject(403, "forbidden")
        role = req.headers.get("x-role")
        clinic = req.headers.get("x-clinic-id")
        branch = req.headers.get("x-branch-id")
        if role in STAFF:
            store = ws.staff
        else:
            store = getattr(ws.gateway.state, "sessions", None)
        if not store:
            return reject(401, "expired")
        try:
            user = store.user(token)
        except SessionExpired:
            return JSONResponse({"error": {"code": "session_expired"}}, 401)
        if role in STAFF and not (
            (role == user and ws.demo and clinic == "arai")
            or (clinic == "md" and (staff := live_staff(ws).get(user)) and role == staff.role)
        ):
            return reject(403, "forbidden")
        if (login and changing) or path == "/web/context":
            return reject(403, "forbidden")
        if path == "/web/staff-session" and req.method == "DELETE" and role in STAFF:
            store.logout(token)
            return JSONResponse({"ok": True})
        profile = dict(
            role=role, clinic=clinic, branch=branch, live=clinic == "md", context="", csrf=""
        )
    elif changing:
        origin = req.headers.get("origin", "")
        # The panel may sit on another host behind a rewrite proxy (Vercel -> Railway).
        allowed = {f"{req.url.scheme}://{req.url.netloc}", ws.panel_origin} - {""}
        if origin not in allowed:
            return reject(403, "origin")
        csrf = profile["csrf"] if profile else req.cookies.get(NONCE, "")
        if not csrf or req.headers.get("x-csrf-token") != csrf:
            return reject(403, "csrf")
    if login and req.method == "POST":
        return await call_next(req)
    try:
        if not native:
            user = ws.sessions.user(token)
    except SessionExpired:
        ws.profiles.pop(token, None)
        if login and req.method == "GET":
            nonce = secrets.token_urlsafe()
            response = JSONResponse({"csrf": nonce, "demo": ws.demo, "support": client_support(ws)})
            cookie(response, NONCE, nonce)
            return response
        return reject(401, "expired")
    if login and req.method == "DELETE":
        return await call_next(req)
    live = is_live(ws, profile)
    options = await choices(ws, user, live, req.state)
    req.state.options = options
    req.state.profile = profile
    req.state.user = user
    if login and not native:
        return await call_next(req)
    if not native and req.headers.get("x-web-context") != profile["context"]:
        return reject(403, "context")
    if path == "/web/context":
        return await call_next(req)
    opt = next(
        (v for v in options if all(v[k] == profile[k] for k in ("role", "clinic", "branch"))), None
    )
    if opt is None:
        return reject(403, "forbidden")
    if path == "/web/attach":
        if (
            not native
            or profile["role"] not in ("patient", "doctor")
            or (not ws.shared and not live)
        ):
            return reject(403, "forbidden")
        origin = req.headers.get("origin")
        nonce = req.cookies.get(NONCE)
        if (
            not origin
            or origin not in {f"{req.url.scheme}://{req.url.netloc}", ws.panel_origin}
            or not nonce
            or nonce != req.headers.get("x-csrf-token")
            or token in ws.profiles
        ):
            return reject(403, "csrf")
        req.state.selection = opt
        req.state.exchange = token
        return await call_next(req)
    if login:
        return await call_next(req)
    role, clinic, branch = opt["role"], opt["clinic"], opt["branch"]
    if not path.startswith("/web/") and module(path) not in opt["features"]:
        return reject(403, "unavailable")
    if (
        live
        and path not in {"/web/capabilities", "/web/overview"}
        and not (
            role in STAFF
            and (module(path) in {"radar", "A01"} or path.startswith("/web/operations/"))
        )
    ):
        return reject(403, "unavailable")
    key = req.headers.get("idempotency-key", "")
    scope = (user, role, clinic, branch)
    sensitive = path.startswith(
        ("/helper/", "/patient/grants", "/patient/reuse/preview")
    ) or path.endswith("/commitments/preview")
    if changing:
        if not re.fullmatch(r"[a-zA-Z0-9._:-]{1,128}", key):
            return reject(422, "key")
        action = f"{req.method} {path}"
        raw = await req.body()
        if len(raw) > 131072:
            return reject(413, "size")
        digest = hmac.new(ws.secret, req.scope["query_string"] + b"\x00" + raw, sha256).hexdigest()
        previous = ws.db.execute(
            "SELECT * FROM operation WHERE actor=? AND role=? AND clinic=? AND branch=? AND key=?",
            (*scope, key),
        ).fetchone()
        if previous:
            if previous["action"] != action or previous["fingerprint"] != digest:
                return reject(422, "key_reused")
            if not sensitive:
                return Response(
                    previous["result"], previous["status"], media_type="application/json"
                )
    state = {
        r["module"]: json.loads(r["payload"])
        for r in ws.db.execute(
            "SELECT module,payload FROM workflow WHERE clinic=? AND branch=?", (clinic, branch)
        )
    }
    ctx = Context(ws, *scope, key, state, opt["features"], live)
    req.state.ctx = ctx
    response = await call_next(req)
    if live and role not in STAFF:
        return response
    status = response.status_code
    if module(path) != "radar" and (status < 300 or status == 409):
        ctx.save()
    if changing:
        template = getattr(req.scope.get("route"), "path", "unknown")
        ws.db.execute(
            "INSERT INTO audit(actor,role,clinic,branch,action,created,status)"
            " VALUES(?,?,?,?,?,?,?)",
            (*scope, template, ctx.now.isoformat(), status),
        )
        if status < 300:
            payload = b"".join([part async for part in response.body_iterator])
            ws.db.execute(
                "INSERT OR IGNORE INTO operation VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    *scope,
                    key,
                    action,
                    digest,
                    status,
                    None if sensitive else payload,
                    ctx.now.isoformat(),
                ),
            )
            return Response(payload, status, headers=dict(response.headers))
    return response


def create_api(ws):
    from app.web import angime, booking, clinical, demand, travel
    from app.web.commitments import notify_due

    web = FastAPI(
        title="MyDoc · Angime Web",
        version="1.0",
        servers=[{"url": "/api/v1"}],
        docs_url="/web/docs",
        openapi_url="/web/openapi.json",
        redoc_url=None,
    )
    web.state.radar = ws.radar
    for router in (
        booking.router,
        clinical.router,
        travel.router,
        demand.router,
        angime.router,
        radar.router,
    ):
        web.include_router(router)

    @web.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse(
            {"detail": "invalid", "fields": [list(e["loc"])[1:] for e in exc.errors()]}, 422
        )

    @web.exception_handler(MyDocError)
    async def mis_error(request, exc):
        return error(exc.code if exc.code in ERRORS else "mydoc_unavailable")

    @web.middleware("http")
    async def protect(request, call_next):
        path = request.url.path.removeprefix("/api/v1")
        if path in {"/web/docs", "/web/openapi.json"}:
            return await call_next(request)
        try:
            if path == radar.WEBHOOK:
                async with ws.radar.lock:
                    result = await call_next(request)
            elif module(path) == "radar":
                # A slow MD request must not lock unrelated sessions and workflows.
                async with ws.radar.lock:
                    result = await dispatch(ws, request, path, call_next)
                    ws.db.commit()
            else:
                async with ws.lock:
                    with ws.db:
                        result = await dispatch(ws, request, path, call_next)
        except MyDocError as exc:
            result = await mis_error(request, exc)
        result.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        return result

    @web.post("/web/staff-session")
    async def staff_login(body: Login):
        user, live = check_staff(ws, body)
        options = await choices(ws, user, live)
        if not options:
            raise HTTPException(403, "forbidden")
        return {
            "access_token": ws.staff.issue(user).access_token,
            "clinic": options[0]["clinic"],
            "branch": options[0]["branch"],
        }

    @web.delete("/web/staff-session")
    async def staff_logout():
        raise HTTPException(401, "expired")

    @web.get("/web/session")
    async def session(request: Request):
        s = request.state
        return view(ws, s.user, s.profile, s.options)

    @web.post("/web/session")
    async def signin(body: Login, request: Request, response: Response):
        password = body.password.get_secret_value()
        if body.role in STAFF:
            user, live = check_staff(ws, body)
        elif body.role in ("patient", "doctor"):
            phone = login_phone(body.login)
            user, live = None, not ws.demo
            if ws.demo:
                try:
                    demo_phone = PHONES.get(body.login, phone)
                    user = await ws.client.authenticate(body.role, demo_phone, password)
                    if ws.shared:
                        live = any(
                            c.id == "md"
                            for r in (await ws.client.access(user)).roles
                            for c in r.clinics
                        )
                except InvalidCredentialsError:
                    # Not a demo profile: try the clinic account in MyDoc (clinic md).
                    live = True
            if live and user is None:
                if ws.live is None:
                    raise HTTPException(401, "credentials")
                user = await ws.live.authenticate(body.role, phone, password)
        else:
            raise HTTPException(401, "credentials")
        options = await choices(ws, user, live)
        selected = next((v for v in options if v["role"] == body.role), None)
        if not selected:
            raise HTTPException(403, "forbidden")
        return open_browser(request, response, user, live, options, selected)

    @web.post("/web/attach")
    async def attach(request: Request, response: Response):
        # Convert a successful OTP/password login to an HttpOnly browser session once.
        state = request.state
        ws.sessions.logout(state.exchange)
        return open_browser(
            request,
            response,
            state.user,
            is_live(ws, state.profile),
            state.options,
            state.selection,
        )

    def open_browser(request, response, user, live, options, selected):
        old = request.cookies.get(COOKIE)
        if old in ws.profiles:
            ws.profiles.pop(old)
            try:
                ws.sessions.logout(old)
            except SessionExpired:
                pass
        token = ws.sessions.issue(user, browser=True).access_token
        profile = {
            "csrf": secrets.token_urlsafe(),
            "context": secrets.token_urlsafe(),
            **{k: selected[k] for k in ("role", "clinic", "branch")},
            "live": live,
        }
        for expired in list(ws.profiles):
            try:
                ws.sessions.user(expired)
            except SessionExpired:
                ws.profiles.pop(expired)
        ws.profiles[token] = profile
        cookie(response, COOKIE, token)
        response.delete_cookie(NONCE, secure=True, httponly=True, samesite="strict")
        return view(ws, user, profile, options)

    @web.delete("/web/session")
    async def logout(request: Request, response: Response):
        token = request.cookies[COOKIE]
        ws.sessions.logout(token)
        ws.profiles.pop(token, None)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return {"ok": True}

    @web.post("/web/context")
    async def switch(request: Request, body: Selection):
        s = request.state
        if not any(all(v[k] == val for k, val in body.model_dump().items()) for v in s.options):
            raise HTTPException(403, "forbidden")
        s.profile.update(**body.model_dump(), context=secrets.token_urlsafe())
        return view(ws, s.user, s.profile, s.options)

    @web.get("/web/capabilities")
    async def capabilities(ctx: Web, request: Request):
        return {
            "options": request.state.options,
            "features": {
                f"W0{i}": "demo" if f"W0{i}" in ctx.features else "unavailable" for i in range(1, 8)
            },
            "integrations": {
                "reserve": False,
                "external_messages": False,
                "payments": "unavailable" if ctx.live else "demo",
            },
        }

    @web.get("/web/overview")
    async def overview(ctx: Web, request: Request):
        require(ctx, "patient", "doctor")
        access = getattr(request.state, "access", None) or await ctx.client.access(ctx.user)
        selected = select_context(access, ctx.role, ctx.clinic, ctx.branch)
        return await ctx.client.context_overview(selected)

    def events(ctx):
        prefixes = {
            "registrar": ("/clinic/queue", "/clinic/changes", "/clinic/angime"),
            "manager": ("/clinic/demand", "/clinic/settings"),
        }
        return [
            dict(r)
            for r in ws.db.execute(
                "SELECT id,kind,path,created,seen FROM event"
                " WHERE clinic=? AND branch=? AND recipient=? ORDER BY rowid DESC",
                (ctx.clinic, ctx.branch, ctx.user),
            )
            if r["path"].startswith(prefixes.get(ctx.role, "/" + ctx.role))
        ]

    @web.get("/web/notifications")
    async def notifications(ctx: Web):
        if ctx.features:
            booking.expire(ctx)
        if ctx.role == "doctor" and "W06" in ctx.features:
            notify_due(ctx)
        return events(ctx)

    @web.post("/web/notifications/{id}/read")
    async def mark(ctx: Web, id: str):
        if not any(e["id"] == id for e in events(ctx)):
            raise HTTPException(403, "forbidden")
        ws.db.execute("UPDATE event SET seen=1 WHERE id=?", (id,))
        return {"seen": True}

    @web.get("/web/operations/{id}")
    async def operation(ctx: Web, id: str):
        row = ws.db.execute(
            "SELECT result,action,status FROM operation"
            " WHERE actor=? AND role=? AND clinic=? AND branch=? AND key=?",
            (ctx.user, ctx.role, ctx.clinic, ctx.branch, id),
        ).fetchone()
        if (
            not row
            or not row["result"]
            or module(row["action"].split(" ", 1)[1]) not in ctx.features
        ):
            raise HTTPException(404, "unknown")
        if row["status"] == 202 and (
            "/patient/offers/" in row["action"] or "/patient/lab-options/confirm" in row["action"]
        ):
            await booking.reconcile(ctx, id)
            row = ws.db.execute(
                "SELECT result,status FROM operation"
                " WHERE actor=? AND role=? AND clinic=? AND branch=? AND key=?",
                (ctx.user, ctx.role, ctx.clinic, ctx.branch, id),
            ).fetchone()
        return {"status": row["status"], "result": json.loads(row["result"])}

    @web.post("/web/demo/reset")
    async def reset(ctx: Web):
        require(ctx, "manager")
        ws.reset()
        for profile in ws.profiles.values():
            profile["context"] = secrets.token_urlsafe()
        ctx.data.clear()
        return {"now": ctx.now}

    @web.post("/web/demo/advance")
    async def advance(ctx: Web, minutes: int):
        require(ctx, "manager")
        if not 1 <= minutes <= 14400:
            raise HTTPException(422, "minutes")
        if ws.shared and type(ctx.client) is not FakeMyDocClient:
            ws.demo_now += timedelta(minutes=minutes)
        else:
            ctx.client.now += timedelta(minutes=minutes)
        booking.expire(ctx)
        return {"now": ctx.now}

    return web


class WebMount(Mount):
    """Claim only paths of the web API.

    The mobile API shares the /api/v1 prefix. A mobile route with a wrong method is only a partial
    match, so Starlette keeps looking and a plain Mount would take the request (403 instead of 405).
    """

    def matches(self, scope):
        match, child = super().matches(scope)
        if match is Match.NONE:
            return match, child
        inner = {**scope, **child}
        if any(route.matches(inner)[0] is not Match.NONE for route in self.app.router.routes):
            return match, child
        return Match.NONE, {}


def install_web(gateway: FastAPI, demo: bool, panel_origin: str = ""):
    ws = Workspace(gateway, demo)
    ws.panel_origin = panel_origin
    gateway.router.routes.append(WebMount("/api/v1", app=create_api(ws)))
    gateway.mount("/assets", StaticFiles(directory=DIST / "assets", check_dir=False))

    # A separate Expo Router base prevents collisions with the cabinet routes.
    for folder in ("assets", "_expo"):
        gateway.mount(
            f"/care/{folder}", StaticFiles(directory=DIST / "care" / folder, check_dir=False)
        )

    @gateway.head("/", include_in_schema=False)
    async def online():
        return Response(status_code=204)

    @gateway.get("/care/favicon.ico", include_in_schema=False)
    async def favicon():
        icon = DIST / "care" / "favicon.ico"
        return FileResponse(icon) if icon.is_file() else Response(status_code=404)

    async def index(request: Request):
        care = request.url.path == "/care" or request.url.path.startswith("/care/")
        file = (DIST / "care" if care else DIST) / "index.html"
        if not file.exists():
            return Response("Build the web client first: cd web && npm ci && npm run build", 503)
        return FileResponse(
            file,
            headers={
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": (
                    CSP.replace(
                        "img-src 'self' data:;",
                        "img-src 'self' data: blob:; connect-src 'self' blob:; "
                        "media-src 'self' blob:;",
                    )
                    if care
                    else CSP
                ),
            },
        )

    for route in (
        "/",
        "/login",
        "/care",
        "/care/{path:path}",
        "/helper",
        "/patient/{path:path}",
        "/doctor/{path:path}",
        "/clinic/{path:path}",
    ):
        gateway.add_api_route(route, index, include_in_schema=False)
    return ws
