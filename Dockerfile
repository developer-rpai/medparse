# Local medparse image. Not a clinical runtime.
FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        poppler-utils \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE CHANGELOG.md ./
COPY src ./src

RUN pip install --no-cache-dir ".[app,ecg,llm,ui]"

EXPOSE 8731 8000
ENTRYPOINT ["medparse"]
CMD ["--help"]
