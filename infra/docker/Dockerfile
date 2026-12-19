# Ashyq Qor app image for infra/docker/docker-compose.yml: the API and the public page (`ashyq-api`); the
# same image runs the bot (`python -m bot`) and every `ashyq` command. Build context: the repository root.
#   docker compose -f infra/docker/docker-compose.yml build
# Differs from the root Dockerfile only in that the code is installed as the package (pyproject.toml), so
# the console scripts exist. Base image pinned by digest; bump on purpose: docker buildx imagetools inspect
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
# exact, pip-audited pins first (a layer that changes only when they do)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY pyproject.toml README.md ./
COPY core core
COPY api api
COPY bot bot
COPY tools tools
COPY web web
COPY knowledge/qa.jsonl knowledge/refuse.jsonl knowledge/
# the testnet demo fund's PUBLIC viewing key and campaigns; mount your own over them (docker-compose.yml)
COPY infra/fund.json infra/fund.ufvk.txt infra/fund.birthday.txt infra/
# --no-deps: the dependencies are the pinned ones above; editable, so the page files stay next to api/
RUN pip install --no-cache-dir --no-deps -e . \
    && useradd -r -u 10002 app && mkdir -p /app/data && chown app /app/data
USER app
EXPOSE 8000
# liveness only; /healthz answers {"status":"ok"} and nothing else
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"
# access logs stay off (api/__main__.py): no IP address next to a donor code
CMD ["ashyq-api", "--host", "0.0.0.0", "--port", "8000"]
