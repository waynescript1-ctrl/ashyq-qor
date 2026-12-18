# Ashyq Qor app: API + public page (+ the same image runs the bot: `python -m bot`).
# base image pinned by digest (tag kept for reading); bump on purpose: docker buildx imagetools inspect
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY core core
COPY api api
COPY bot bot
COPY web web
# the auditor pack (the export pack endpoint) imports tools/export.py; the Ask helper reads knowledge/
COPY tools tools
COPY knowledge/qa.jsonl knowledge/refuse.jsonl knowledge/
COPY infra/fund.json infra/fund.ufvk.txt infra/fund.birthday.txt infra/
RUN useradd -r -u 10002 app && mkdir -p /app/data && chown app /app/data
USER app
EXPOSE 8000
# liveness only; /healthz answers {"status":"ok"} and nothing else
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"
# access logs stay off (python -m api): no IP address next to a donor code
CMD ["python", "-m", "api", "--host", "0.0.0.0", "--port", "8000"]
