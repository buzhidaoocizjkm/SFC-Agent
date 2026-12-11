FROM python:3.12-slim AS native_builder
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY native /app/native
COPY scripts/build_native.py /app/scripts/build_native.py
RUN python -m scripts.build_native

FROM python:3.12-slim
WORKDIR /app
COPY requirements.lock.txt /app/requirements.lock.txt
RUN pip install --no-cache-dir -r requirements.lock.txt
COPY . /app
COPY --from=native_builder /app/native/build /app/native/build
RUN useradd -m -u 1000 sfc && mkdir -p /data && chown -R sfc:sfc /app /data
USER sfc
ENV SFC_DATA_DIR=/data
HEALTHCHECK --interval=15s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=2)" || exit 1
CMD ["python","-m","uvicorn","api.main:create_app","--factory","--host","0.0.0.0","--port","8000"]
