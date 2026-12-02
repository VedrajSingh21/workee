# Dedicated digest-pinned G4 Blind Solver execution image (P1-2, P2-1).
# Built strictly from scrubbed `git archive` source (zero /repo/.git metadata).
ARG BASE_IMAGE=python
ARG BASE_IMAGE_DIGEST
FROM ${BASE_IMAGE}@${BASE_IMAGE_DIGEST}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp \
    TMPDIR=/tmp

WORKDIR /repo

# Copy scrubbed base commit repository tree (build script enforces zero .git)
COPY repo_scrubbed/ /repo/

# Fail build immediately if any .git metadata slipped into the build context
RUN test ! -e /repo/.git

# Install Click in editable/standard form plus pinned pytest without keeping caches
RUN pip install --no-cache-dir -e /repo pytest==8.3.4 && \
    chmod -R a+rX /repo && \
    mkdir -p /verifier_rpc /verifier_driver /verifier_tests /verifier_out && \
    chmod 0555 /verifier_rpc /verifier_driver /verifier_tests

USER 65534:65534
