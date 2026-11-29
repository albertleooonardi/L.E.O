FROM node:24-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS python
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock LICENSE THIRD_PARTY.md ./
COPY leo-cli/pyproject.toml leo-cli/LICENSE ./leo-cli/
# Dependencies only (the server extra, no CLI); the code is copied in later and run from /app.
RUN UV_HTTP_TIMEOUT=300 uv sync --frozen --no-dev --extra server --no-install-project --no-install-workspace
ENV PATH="/app/.venv/bin:$PATH"
# Each final stage copies backend/ last, so a source change never invalidates the dependency or apt layers.

# sandboxd: the only service with the Docker socket. It runs agent workspaces and does their git clone and push,
# so it needs git; it runs as root because the socket is root-owned.
FROM python AS sandboxd
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get -o Acquire::Retries=10 -o Acquire::http::Timeout=30 update \
 && apt-get -o Acquire::Retries=10 -o Acquire::http::Timeout=30 install -y --no-install-recommends git ca-certificates
COPY backend/ ./backend/
EXPOSE 8100
CMD ["uvicorn", "backend.sandboxd:create_app", "--factory", "--host", "0.0.0.0", "--port", "8100"]

# The agent browser (compose.browser.yaml, optional): Playwright MCP behind deploy/browser/server.js, and the headless
# Chromium shell that the lockfile's Playwright pins. The user's Chrome is never involved, and no package runs code at
# install time. Runs as the image's non-root `node` user; run.sh empties its state folder at every start.
FROM node:24-slim AS browser
WORKDIR /opt/leo-browser
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/leo-browser/runtime
COPY deploy/browser/package.json deploy/browser/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund --loglevel=error \
 && node_modules/.bin/playwright install --with-deps chromium --only-shell \
 && rm -rf /var/lib/apt/lists/* /root/.npm
COPY deploy/browser/server.js deploy/browser/run.sh ./
# A Windows checkout can carry CRLF line endings, which bash refuses to run.
RUN sed -i 's/\r$//' run.sh && chmod 755 run.sh && node server.js --check
USER node
EXPOSE 8931
CMD ["./run.sh", "8931", "http://browser-egress:3128", "/state/browser"]

# The relay between the API/worker and the agent browser (compose.browser.yaml): deploy/browser/relay.js, nothing else.
FROM node:24-slim AS browser-relay
WORKDIR /opt/leo-relay
COPY deploy/browser/relay.js ./
USER node
CMD ["node", "relay.js", "browser-relay-listener:8931", "browser:8931"]

# The app (api, worker, the egress proxies) stays the last stage, so a plain `docker build .` builds it.
FROM python AS app
COPY backend/ ./backend/
COPY deploy/start.sh ./deploy/start.sh
COPY --from=frontend /build/dist/ ./frontend/dist/
# A Windows checkout can carry CRLF line endings, which bash refuses to run.
RUN sed -i 's/\r$//' deploy/start.sh && chmod +x deploy/start.sh
RUN useradd --uid 10001 --create-home leo && mkdir /app/.leo && chown leo:leo /app/.leo
USER leo
ENV LEO_DATA_DIR=/app/.leo
EXPOSE 8000
CMD ["uvicorn", "backend.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
