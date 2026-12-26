FROM node:22-alpine AS ui
WORKDIR /app
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ .
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TIKTOKEN_CACHE_DIR=/opt/enc
COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN python -c "import tiktoken;tiktoken.get_encoding('cl100k_base');tiktoken.get_encoding('o200k_base')"
COPY api/lcqa ./lcqa
COPY --from=ui /app/dist ./static
CMD ["uvicorn","lcqa.main:app","--host","0.0.0.0","--port","8000"]
