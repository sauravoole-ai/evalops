FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EVALOPS_REQUIRE_POSTGRES=1 \
    PORT=10000

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 evalops
COPY app.py evaluation.py history.py imaging.py media.py ./
COPY static/ static/
COPY models/tiny-genimage-baseline.json models/

USER evalops
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port \"$PORT\""]
