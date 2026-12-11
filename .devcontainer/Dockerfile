FROM python:3.14.10-slim@sha256:3cabfd7d7aaf394e6040e79fa1eec6ca1c52b74ed9188650472695d9a9326999

COPY --from=ghcr.io/astral-sh/uv:0.12.5@sha256:e85be844203885286c60ffad8a858d48afb6c5a5c237ca0e67f12e74b8f174b1 /uv /uvx /usr/local/bin/

RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates xz-utils libatomic1 \
    && curl -fsSL https://nodejs.org/dist/v26.12.1/node-v26.12.1-linux-$(dpkg --print-architecture | sed 's/amd64/x64/').tar.xz \
       | tar -xJ --strip-components=1 -C /usr/local \
    && useradd --create-home --shell /bin/bash vscode \
    && rm -rf /var/lib/apt/lists/*
