FROM python:3.12-slim

# Install system dependencies including git
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Clone pallets/click and pin base commit 8.1.8 (934813e4d421071a1b3db3973c02fe2721359a6e)
WORKDIR /repo
RUN git clone https://github.com/pallets/click.git . && \
    git checkout 934813e4d421071a1b3db3973c02fe2721359a6e

# Install Click in editable mode with testing dependencies pinned
RUN pip install --no-cache-dir -e . pytest==8.3.4
