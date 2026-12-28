# The daily job: sends one lesson and exits. Built for Cloud Run Jobs.
# The image holds code and the pack (prompts, manifest, talk sequence). It holds no
# transcripts, no canon snapshot and no secrets; those are read at run time from the
# private bucket and from Secret Manager.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY gita ./gita
COPY packs ./packs
RUN pip install .

RUN useradd --create-home --uid 10001 gita
USER gita

# Working data is fetched into a writable temporary folder on each run.
ENTRYPOINT ["gita", "--data-dir", "/tmp/gita-data", "deliver"]
