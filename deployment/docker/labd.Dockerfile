FROM python:3.12-slim AS labd

ARG ONYX_UID=1000
ARG ONYX_GID=1000

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        iproute2 \
        nftables \
        tcpdump \
        tshark \
        ethtool \
        tor \
        tor-geoipdb \
        obfs4proxy \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir "pydantic>=2.9,<3" \
    && groupadd -g "${ONYX_GID}" -o onyx \
    && useradd -m -u "${ONYX_UID}" -g "${ONYX_GID}" -o -s /usr/sbin/nologin onyx

WORKDIR /app
COPY backend/labd ./labd

# Dedicated group-writable POSIX lab runtime directory (2770, gid=ONYX_GID) avoids CAP_DAC_OVERRIDE
# while keeping /run/onyx strictly 0700 for backend api-token and loopback state.
RUN mkdir -p /run/onyx-lab /captures /logs \
    && chown -R "${ONYX_UID}:${ONYX_GID}" /run/onyx-lab /captures /logs /app \
    && chmod 2770 /run/onyx-lab

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python -m labd.healthcheck

# Runs as uid 0, gid ONYX_GID with ONLY NET_ADMIN, NET_RAW, SYS_ADMIN (never privileged; no CAP_DAC_OVERRIDE).
# All child processes (tor, onyx-httpd, onyx-probe, onyx-trafficgen) drop ALL Linux capabilities before exec.
CMD ["python", "-m", "labd"]
