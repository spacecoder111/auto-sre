FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --upgrade pip && pip install \
    pytest==8.3.4 \
    fastapi==0.115.6 \
    pydantic==2.10.4 \
    httpx==0.28.1 \
    uvicorn==0.34.0

RUN useradd --create-home --shell /bin/bash sandbox
WORKDIR /app
RUN chown -R sandbox:sandbox /app

CMD ["pytest", "-v", "--tb=short"]
