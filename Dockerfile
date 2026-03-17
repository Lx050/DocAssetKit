FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src/ ./src/

RUN pip install --no-cache-dir ".[service]"

ENV DOCASSETKIT_UPLOAD_DIR=/data/uploads
ENV DOCASSETKIT_ASSET_DIR=/data/assets

EXPOSE 8300

CMD ["uvicorn", "docassetkit.service.app:app", "--host", "0.0.0.0", "--port", "8300"]
