ARG PYTHON_IMAGE=python:3.13-slim
FROM ${PYTHON_IMAGE} AS dependencies
ARG TARGETARCH
# Optional offline wheels and verified CFST archives stay in this build stage.
COPY requirements.txt /build/
COPY tools/install.py /build/tools/
COPY offline/ /build/offline/
RUN python -m venv --without-pip /opt/pta && \
    TARGETARCH="${TARGETARCH}" python /build/tools/install.py

FROM ${PYTHON_IMAGE}
LABEL org.opencontainers.image.title="PT-Accelerator" \
      org.opencontainers.image.version="1.3.0" \
      org.opencontainers.image.source="https://github.com/eternalcurse/PT-Accelerator"
COPY --from=dependencies /opt/pta /opt/pta
WORKDIR /app
COPY app /app/app
COPY CloudflareST_linux_amd64/*.txt /app/CloudflareST_linux_amd64/
COPY third_party /app/third_party
COPY start.sh /app/start.sh
RUN mkdir -p /app/config /app/logs && chmod 755 /app/start.sh
ENV PATH="/opt/pta/bin:$PATH" TZ=Asia/Shanghai APP_PORT=23333 HOSTS_PATH=/etc/hosts \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 23333
HEALTHCHECK --interval=30s --timeout=6s --start-period=15s --retries=3 \
  CMD python -c "import os,urllib.request as u; u.build_opener(u.ProxyHandler({})).open('http://127.0.0.1:'+os.environ['APP_PORT']+'/healthz',timeout=4).read()"
CMD ["/bin/sh", "/app/start.sh"]
