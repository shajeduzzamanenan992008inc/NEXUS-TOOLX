# Dedicated hardened sandbox runtime image for NEXUS TOOLX untrusted Python tools.
#
# Build:
#   docker build -f deploy/sandbox/Dockerfile -t nexus-toolx-sandbox:local .
# Pin the base image by digest for production and set SANDBOX_CONTAINER_IMAGE
# to the pinned reference. The application itself runs the container with
# --read-only, --network none, --cap-drop ALL, no-new-privileges, a non-root
# user, cgroup memory/CPU/PID limits, and a read-only bind mount of the tool.
ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONNOUSERSITE=1 \
    PYTHONIOENCODING=utf-8

# The runtime passes --entrypoint python and mounts the tool at /sandbox.
RUN mkdir -p /sandbox && chmod 0555 /sandbox
WORKDIR /sandbox
USER 65534:65534
ENTRYPOINT ["python", "-I"]
