FROM python:3.12-slim
LABEL org.opencontainers.image.title="AxiorHub Pilote" \
      org.opencontainers.image.version="5.6.134" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.authors="Timo RAINIO" \
      org.opencontainers.image.description="Production juridique utile, déposée et vérifiée pour cabinets d’avocats"
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-fra libreoffice-writer curl tini minisign espeak-ng tzdata && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir waitress==3.0.2 cryptography==44.0.0 piper-tts==1.9.0 onnxruntime==1.32.0 numpy==2.5.5 flatbuffers==25.12.19 packaging==26.4 protobuf==7.36.2 pathvalidate==3.3.1   # 5.6.118 (lot N2) : moteur des voix Piper
RUN pip install --no-cache-dir markitdown==0.1.10 magika==1.0.3 click==8.5.1 beautifulsoup4==4.15.0 soupsieve==4.1.4 typing-extensions==4.16.0 markdownify==1.2.4 defusedxml==0.7.1 charset-normalizer==3.5.3 requests==2.34.2 idna==3.21 urllib3==2.8.0 certifi==2026.11.20 mammoth==1.13.1 cobble==0.1.4 lxml==6.2.1 python-pptx==1.0.2 xlsxwriter==3.3.5 olefile==0.47   # 5.6.118 (lot P2) : MarkItDown (extras docx, pptx, outlook) pour les archives ZIP
RUN pip install --no-cache-dir psycopg==3.3.11 psycopg-binary==3.3.11   # 5.6.134 (lot AZ) : pilote PostgreSQL de la conduite des dossiers
# 5.6.118 (lot P1) : Pandoc 3.14 (GPL-2.0-or-later, programme distinct) depuis la publication officielle du 2026-11-12, empreinte sha256
# contrôlée (relevée par l'API GitHub le 2026-12-06) ; seul le programme est gardé (aucun lien symbolique ni autre fichier de l'archive)
ARG TARGETARCH
RUN set -e; case "${TARGETARCH:-amd64}" in \
      amd64) f=pandoc-3.14-linux-amd64.tar.gz; s=c5f4720cdefb3f7bdc5d07202ef579feef0d1370773c873804dd8fdaa8c4f1b8 ;; \
      arm64) f=pandoc-3.14-linux-arm64.tar.gz; s=c692f3d78a415741bbbac4cdbbbe26fa7edca1f43d2301b982fbf4009cc8cf7f ;; \
      *) echo "Pandoc : architecture ${TARGETARCH} non prise en charge" >&2; exit 1 ;; esac; \
    curl -fsSL -o /tmp/pandoc.tar.gz "https://github.com/jgm/pandoc/releases/download/3.14/$f"; \
    echo "$s  /tmp/pandoc.tar.gz" | sha256sum -c -; \
    mkdir /tmp/pandoc; tar -xzf /tmp/pandoc.tar.gz -C /tmp/pandoc --wildcards --no-wildcards-match-slash '*/bin/pandoc'; \
    install -m 0755 /tmp/pandoc/*/bin/pandoc /usr/local/bin/pandoc; rm -rf /tmp/pandoc.tar.gz /tmp/pandoc; /usr/local/bin/pandoc --version | head -n 1
RUN useradd --system --uid 10001 --create-home axiorhub
WORKDIR /app
COPY . /app
RUN chmod 0755 /app/docker/entrypoint.sh && mkdir -p /data && chown -R axiorhub:axiorhub /data /app
USER axiorhub
EXPOSE 8626
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 CMD curl -fsS http://127.0.0.1:8626/healthz || exit 1
ENTRYPOINT ["/usr/bin/tini","--","/app/docker/entrypoint.sh"]
