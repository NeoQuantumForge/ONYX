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
    && groupadd -g "${ONYX_GID}" -o onyx \
    && useradd -m -u "${ONYX_UID}" -g "${ONYX_GID}" -o -s /usr/sbin/nologin onyx

WORKDIR /app
COPY backend/labd ./labd

RUN mkdir -p /run/onyx /captures /logs \
    && chown -R "${ONYX_UID}:${ONYX_GID}" /run/onyx /captures /logs /app

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python -m labd.healthcheck

# Runs as uid 0 with only NET_ADMIN, NET_RAW, SYS_ADMIN (never privileged); Phase 7 drops to ONYX_UID for children.
CMD ["python", "-m", "labd"]
