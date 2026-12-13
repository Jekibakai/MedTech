FROM node:22-bookworm-slim AS website
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/index.html web/tsconfig.json ./
COPY web/src src
RUN npm run build

FROM python:3.12-slim AS build
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv==0.13.9 && uv sync --locked --no-dev --no-install-project --no-cache

FROM python:3.12-slim
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends \
    util-linux poppler-utils fonts-dejavu-core heif-thumbnailer libheif-plugin-libde265 \
    tesseract-ocr tesseract-ocr-eng tesseract-ocr-rus tesseract-ocr-kaz \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/srv/.venv/bin:$PATH"
COPY --from=build /srv/.venv .venv
COPY main.py ./
COPY app app
COPY --from=website /build/web/dist web/dist
COPY docs/api/openapi.yaml docs/api/openapi.yaml
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "from http.client import HTTPConnection; c=HTTPConnection('127.0.0.1',8000,timeout=3); c.request('GET','/health'); exit(c.getresponse().status != 200)"]
# Sessions and DemoStore live in one process.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
