# Ashyq Qor app: API + public page (+ the same image runs the bot: `python -m bot`).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY core core
COPY api api
COPY bot bot
COPY web web
COPY infra/fund.json infra/fund.ufvk.txt infra/fund.birthday.txt infra/
RUN useradd -r -u 10002 app && mkdir -p /app/data && chown app /app/data
USER app
EXPOSE 8000
# access logs stay off (python -m api): no IP address next to a donor code
CMD ["python", "-m", "api", "--host", "0.0.0.0", "--port", "8000"]
