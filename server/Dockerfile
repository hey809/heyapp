# Hey server — production image.
#
#   docker build -t hey-server ./server          (deploy/docker-compose.yml does this for you)
#
# What is in it: the FastAPI app, the face-check models (models/, ~41 MB), the built web client (web/) and the
# Python packages from requirements.txt. What is NOT in it: any .env, any key, any user data — those come from the
# environment and from the /data volume at run time (.dockerignore keeps them out of the build context).
#
# Python 3.12 is what CI tests on (.github/workflows/server.yml). Debian bookworm because the packages OpenCV needs
# have the same names there as in every guide (trixie renamed libglib2.0-0 to libglib2.0-0t64).
# The tag pins Python's minor version and the Debian release; the patch level floats so a rebuild picks up security
# fixes. To pin it byte-for-byte, build with --build-arg PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:<digest>
# (deploy/README.md, "Pinning images").
ARG PYTHON_IMAGE=python:3.12-slim-bookworm

# ---- 1. build the virtualenv (wheels only: nothing is compiled, so no compiler in either stage) -------------------
FROM ${PYTHON_IMAGE} AS deps
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
# requirements-scale.txt (optional, docs/SCALING.md): the Redis client the server needs only with REDIS_URL set.
# requirements.lock (N3-I8): the whole dependency closure, requirements-scale.txt included, pinned with sha256 hashes
# (how to regenerate: its header). When it is there it
# is what gets installed, with --require-hashes, so a package changed on PyPI after the lock was made fails the build
# instead of landing on the production host. The globs copy whichever exist; a tree with neither builds as before.
COPY requirements*.txt requirements*.lock /tmp/
RUN if [ -f /tmp/requirements.lock ]; then \
      /opt/venv/bin/pip install --only-binary=:all: --require-hashes --no-deps -r /tmp/requirements.lock; \
    else \
      /opt/venv/bin/pip install --only-binary=:all: -r /tmp/requirements.txt \
      && if [ -f /tmp/requirements-scale.txt ]; then /opt/venv/bin/pip install --only-binary=:all: -r /tmp/requirements-scale.txt; fi; \
    fi

# ---- 2. the runtime image ------------------------------------------------------------------------------------------
FROM ${PYTHON_IMAGE}

# opencv-python (pulled in by rapidocr-onnxruntime, see requirements.txt) loads its bundled Qt at import, which needs
# these system libraries: libGL, glib/gthread, X11/xcb, SM/ICE, Xext. Checked with readelf against the wheel's
# NEEDED entries; without them `import cv2` fails and every face/ID check answers 500.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libsm6 libice6 libx11-6 libxext6 libxcb1 \
 && rm -rf /var/lib/apt/lists/*

# A fixed, unprivileged uid/gid so the /data volume's owner is predictable (deploy/README.md, Troubleshooting).
RUN groupadd --system --gid 10001 hey \
 && useradd --system --uid 10001 --gid hey --create-home --home-dir /home/hey --shell /usr/sbin/nologin hey \
 && mkdir -p /data/attachments \
 && chown -R hey:hey /data

COPY --from=deps /opt/venv /opt/venv

WORKDIR /app
# Code, models and web client stay owned by root and read-only to the server process.
COPY app ./app
COPY models ./models
COPY web ./web

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_DIR=/data \
    MODELS_DIR=/app/models \
    HEY_ENV=production \
    DEMO_OTP=false \
    FORWARDED_ALLOW_IPS=127.0.0.1

USER hey
EXPOSE 8000
VOLUME ["/data"]

# /api/health asks the database (3 s limit) and answers 503 when it is down; urlopen raises on 503, so the check
# fails. start-period covers the first start, when the tables are created. This is the gate deploy/upgrade.sh waits
# on before it lets a new image take over. (/api/live and /api/ready from app/metrics.py are the finer-grained pair;
# the check stays on /api/health because it exists in every version an upgrade or rollback can land on.)
HEALTHCHECK --interval=30s --timeout=6s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=5).status == 200 else 1)"]

# ONE process per container, never --workers: without REDIS_URL, live events, call signalling and rate limits are
# held in memory (docs/DEPLOY.md). To run more, add replicas with REDIS_URL set (HEY_REPLICAS, docs/SCALING.md).
# --proxy-headers: trust X-Forwarded-For/-Proto from FORWARDED_ALLOW_IPS only (compose sets it to Caddy's fixed
# address), so rate limits see each phone's real IP and /admin knows the request came over HTTPS.
# --log-level warning: no access log — it would hold every user's IP address and request paths.
# --ws-max-size 1048576: a WebSocket frame over 1 MiB is refused (security W3); uvicorn's default is 16 MiB.
# --timeout-graceful-shutdown 20: on SIGTERM, finish what is in flight for up to 20 s (compose gives it 30 s).
# --timeout-keep-alive 75: longer than Caddy's 60 s upstream keep-alive (deploy/Caddyfile), so the server never closes
#   an idle connection that Caddy is about to reuse; uvicorn's default of 5 s made that race possible.
# --ws-per-message-deflate false: compression keeps ~180 KB of zlib state per open socket (DO5: 240 KB vs 60 KB per
#   phone) and saves nothing — every event carries end-to-end encrypted, incompressible ciphertext.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--log-level", "warning", "--ws-max-size", "1048576", "--timeout-graceful-shutdown", "20", "--timeout-keep-alive", "75", "--ws-per-message-deflate", "false"]
