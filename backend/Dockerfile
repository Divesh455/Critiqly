# Production API image (supports GitHub OAuth, Gemini chat/embeddings, MCP, and RAG).
# Build from the project root:
#   docker build -f backend/Dockerfile -t critiqly-api .
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock \
    && pip install --no-cache-dir fastmcp==4.2.11 langchain-google-genai==4.6.1

COPY backend ./backend
COPY mcp_servers ./mcp_servers

RUN mkdir -p /srv/workspace /srv/artifacts \
    && chown -R 10001:10001 /srv/workspace /srv/artifacts

ENV PYTHONPATH=/srv/backend:/srv
ENV PORT=8000
USER 10001
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
