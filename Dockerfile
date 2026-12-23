# Local (stdio) server for MCP clients and directories that run servers in a container:
#   docker build -t sarvam-mcp .
#   docker run -i --rm --user "$(id -u):$(id -g)" -e SARVAM_API_KEY -v "$PWD:/data" sarvam-mcp
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 1001 app \
    && mkdir /data && chown app /data
# HOME is writable for any --user, so sarvam_tools_set_api_key works too.
ENV SARVAM_MCP_BASE_PATH=/data HOME=/tmp
USER app
ENTRYPOINT ["sarvam-mcp"]
