FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    ROBOCHATTO_DB=/data/robochatto.db

RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Track chattolib 0.5.0-beta.4. b4's protoc plugin regenerated the cross-file
# RPC stubs (the 0.5.0a5.post1 fix is now on main), so main is safe to pin.
# Pinned to the b4 tip commit for reproducible builds.
ARG CHATTOLIB_REF=f26e375
RUN pip install "chattolib[realtime] @ git+https://github.com/TheCodemancerLtd/chattolib.git@${CHATTOLIB_REF}"

COPY pyproject.toml bot.py ./
RUN pip install .

RUN apt-get purge -y --auto-remove git \
 && rm -rf /var/lib/apt/lists/*

VOLUME ["/data"]

CMD ["python", "bot.py"]
