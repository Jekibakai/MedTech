"""Local web demo on the same origin as the gateway. Never serve the source tree."""

import os
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles


def main() -> None:
    os.environ["MYDOC_USE_FAKE"] = "true"
    os.environ["MYDOC_FAKE_SHOW_CODES"] = "false"
    from app.main import app

    bundle = Path(__file__).resolve().parents[1] / "dist"
    if not (bundle / "index.html").is_file():
        raise SystemExit("Сначала соберите приложение командой npm run build:web")
    app.mount("/", StaticFiles(directory=bundle, html=True), name="mobile")
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8970")), access_log=False)


if __name__ == "__main__":
    main()
