from functools import wraps

from app.integrations.mydoc.client import UnavailableError


def mis_call(method):
    """Точки обрыва до вызова и после изменения в МИС. В журнале только имя метода."""

    @wraps(method)
    async def call(self, *args, **kwargs):
        name = method.__name__
        self.calls.append(name)
        fault = self.faults.get(name, self.faults.get("*"))
        if fault == "failure":
            raise UnavailableError from ConnectionError()
        if fault == "timeout":
            raise UnavailableError from TimeoutError()
        result = await method(self, *args, **kwargs)
        if fault == "lost_response":
            raise UnavailableError from TimeoutError()
        return result

    return call
