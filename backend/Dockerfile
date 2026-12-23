# The offline build supplies this named context. No cache is copied into a layer.
FROM scratch AS worker_cache
FROM python@sha256:1475c4f5b6bcb7d35e57661d6f5d7429ec4041275633c15f2b49350ac898276d
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY backend/requirements.txt .
ARG OFFLINE_BUILD=0
RUN --mount=type=bind,from=worker_cache,target=/packages \
    --mount=type=bind,source=backend/worker-linux-amd64.csv,target=/lock.csv \
    --mount=type=bind,source=scripts/worker_cache.py,target=/verify.py \
    set -e; if [ "$OFFLINE_BUILD" = 1 ]; then \
      python /verify.py verify /packages --lock /lock.csv; \
      export PIP_NO_INDEX=1 PIP_FIND_LINKS=/packages/wheels; fi; \
    python /verify.py pin requirements.txt --lock /lock.csv >/tmp/base.lock; \
    pip install --require-hashes --no-cache-dir --only-binary=:all: -r /tmp/base.lock && pip check
# Only the worker opts into the offline engines. Never fetch packages at job time.
ARG WITH_OFFICE=0
ARG WITH_OCR=0
COPY backend/requirements-ocr.txt .
RUN --mount=type=bind,from=worker_cache,target=/packages \
    set -e; if [ "$WITH_OFFICE" = 1 ]; then \
      export DEBIAN_FRONTEND=noninteractive; \
      if [ "$OFFLINE_BUILD" = 1 ]; then \
        apt-get install -y --no-install-recommends /packages/debs/*.deb; \
      else \
        apt-get update -o APT::Update::Error-Mode=any; \
        apt-get install -y --no-install-recommends libreoffice-writer fontconfig fonts-wqy-zenhei; \
      fi; fc-list :lang=zh | grep -q .; soffice --version; apt-get clean; fi
RUN --mount=type=bind,from=worker_cache,target=/packages \
    --mount=type=bind,source=backend/worker-linux-amd64.csv,target=/lock.csv \
    --mount=type=bind,source=scripts/worker_cache.py,target=/verify.py \
    set -e; if [ "$WITH_OCR" = 1 ]; then \
      if [ "$OFFLINE_BUILD" = 1 ]; then export PIP_NO_INDEX=1 PIP_FIND_LINKS=/packages/wheels; fi; \
      python /verify.py pin requirements-ocr.txt --lock /lock.csv >/tmp/ocr.lock; \
      pip install --require-hashes --no-cache-dir --only-binary=:all: -r /tmp/ocr.lock; pip check; \
      cd /usr/local/lib/python3.12/site-packages/onnxruntime/datasets; \
      rm logreg_iris.onnx mul_1.onnx sigmoid.onnx; \
      test "$(find /usr/local -name '*.onnx' -type f | wc -l)" -eq 3; fi
COPY backend/alembic.ini .
COPY backend/alembic ./alembic
COPY backend/app ./app
COPY frontend/src/tools ./tools
COPY backend/notices /usr/share/doc/biztoolbox-oss
COPY backend/worker-linux-amd64.csv /usr/share/doc/biztoolbox-oss/
RUN set -e; test -s /usr/share/common-licenses/LGPL-2.1; \
    echo "7f7b66f23fdac4f68fe3b342dd16b329d511017a901784a5ceb83f505f2de7c6  /usr/share/doc/biztoolbox-oss/xlwt-1.3.0/licenses.rst" | sha256sum -c -; \
    if [ "$WITH_OFFICE" = 1 ]; then test -s /usr/share/doc/libreoffice-writer/copyright; \
      test -s /usr/share/doc/fonts-wqy-zenhei/copyright; fi; \
    if [ "$WITH_OCR" = 1 ]; then python -m app.processors.ocr_assets; fi
RUN mkdir -p /files /library && chown 10001:10001 /files /library && chmod 700 /files /library
USER 10001:10001
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","2","--no-access-log"]
