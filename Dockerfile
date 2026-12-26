FROM postgres:17-bookworm AS pgtools
RUN mkdir /pgtools && cp /usr/lib/postgresql/17/bin/pg_dump /usr/lib/postgresql/17/bin/pg_restore /pgtools/ && cp -L /usr/lib/*/libpq.so.5 /pgtools/

FROM python:3.12-slim-bookworm
COPY --from=pgtools /pgtools/ /usr/local/lib/pgtools/
ENV PATH="/usr/local/lib/pgtools:${PATH}" LD_LIBRARY_PATH="/usr/local/lib/pgtools"
ARG EXTRAS=api,local
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/var/lib/docgems
WORKDIR /opt/docgems
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 ca-certificates libpq5 liblz4-1 libzstd1 \
    && rm -rf /var/lib/apt/lists/* && pg_dump --version && pg_restore --version && useradd --uid 10001 --home-dir /var/lib/docgems --create-home docgems
COPY pyproject.toml requirements.txt ./
COPY rag_training ./rag_training
RUN python -m pip install --no-cache-dir ".[${EXTRAS}]" && python -m pip check
WORKDIR /var/lib/docgems
USER docgems
RUN mkdir .rag && python -c "import onnxruntime, qdrant_client, psycopg, rag_training.api"
HEALTHCHECK --interval=30s --timeout=6s --start-period=60s --retries=3 CMD ["python","-m","rag_training.server","--probe"]
ENTRYPOINT ["python","-m","rag_training.server"]
