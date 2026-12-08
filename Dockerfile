# Hosted Sarvam MCP server (Streamable HTTP). Build from the repo root:
#   docker build -t sarvam-mcp-server .
#   docker run -p 8000:8000 -e SARVAM_MCP_SIGNING_SECRET=$(openssl rand -hex 32) sarvam-mcp-server
# The website (web/) has its own Dockerfile.
FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PORT=8000 \
    SARVAM_MCP_TRANSPORT=http \
    SARVAM_MCP_STORE_DIR=/data/store \
    HOME=/home/app
COPY --from=build /install /usr/local
RUN useradd --system --uid 1001 --create-home --home-dir /home/app app \
    && mkdir -p /data/store && chown -R app /data
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)" || exit 1
CMD ["sarvam-mcp", "--transport", "http"]
