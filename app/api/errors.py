"""Стабильные коды API без данных запроса и текста внутренних исключений."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.integrations.mydoc.client import MyDocError
from app.services.auth import SessionExpired
from app.services.multipart import MediaRateLimit

ERRORS = {
    "ai_unavailable": (
        503,
        "Помощник временно недоступен. Откройте расписание или обратитесь в регистратуру.",
    ),
    "empty_transcript": (
        422,
        "В записи не слышно речи. Запишите ещё раз или заполните поля вручную.",
    ),
    "voice_too_long": (413, "Запишите сообщение не длиннее 30 секунд и не больше 5 МиБ."),
    "unsupported_audio": (415, "Выберите аудио M4A, WebM или WAV."),
    "external_ai_disabled": (
        403,
        "Автоматическая обработка не разрешена. Заполните протокол вручную.",
    ),
    "too_many_attempts": (
        429,
        "Слишком много попыток. Повторите через час или обратитесь в клинику.",
    ),
    "state_conflict": (409, "Состояние изменилось. Обновите данные."),
    "file_too_large": (413, "Размер файла превышает 10 МиБ."),
    "unsupported_file_type": (415, "Выберите файл PDF, JPG, PNG или HEIC."),
    "mydoc_unavailable": (503, "Ответ от MyDoc не получен."),
    "slot_taken": (409, "Время уже занято. Выберите другой вариант."),
    "access_denied": (403, "Нет доступа к выбранному контексту или действию."),
    "session_expired": (401, "Сессия недействительна. Обновите её или войдите снова."),
    "invalid_credentials": (401, "Неверный номер, пароль или одноразовый код."),
    "not_found": (404, "Данные не найдены."),
    "validation_error": (422, "Проверьте формат запроса и обязательные поля."),
}


def error(code: str) -> JSONResponse:
    status, message = ERRORS[code]
    headers = {"WWW-Authenticate": "Bearer"} if code == "session_expired" else {}
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers)


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(MyDocError)
    async def mydoc_error(request: Request, exc: MyDocError) -> JSONResponse:
        if isinstance(exc, MediaRateLimit):
            return JSONResponse(
                {"error": {"code": exc.code, "message": "Повторите через минуту."}},
                429,
                {"Retry-After": "60"},
            )
        return error(exc.code if exc.code in ERRORS else "mydoc_unavailable")

    @app.exception_handler(SessionExpired)
    async def expired(request: Request, exc: SessionExpired) -> JSONResponse:
        return error("session_expired")

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error("validation_error")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return error("not_found")
        return JSONResponse(
            {"error": {"code": "http_error", "message": "Запрос не выполнен."}},
            exc.status_code,
            exc.headers,
        )
