FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ROBOCHATTO_DB=/data/robochatto.db

RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Pin to the commit that fixes the cross-file RPC stubs (0.5.0a5.post1).
# Chattolib main is at 0.5.0a5 (bb71ccb) and still ships the broken stubs;
# move this to `main` once adf83ba is merged upstream.
ARG CHATTOLIB_REF=adf83ba
RUN pip install "chattolib[realtime] @ git+https://github.com/TheCodemancerLtd/chattolib.git@${CHATTOLIB_REF}"

COPY pyproject.toml bot.py ./
RUN pip install .

RUN apt-get purge -y --auto-remove git \
 && rm -rf /var/lib/apt/lists/*

VOLUME ["/data"]

CMD ["python", "bot.py"]
