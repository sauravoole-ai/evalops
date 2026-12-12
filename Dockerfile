FROM mcr.microsoft.com/playwright/python:v1.62.0-noble

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EVALOPS_DB=/var/lib/evalops/evalops.sqlite3 \
    PORT=10000

COPY requirements.txt requirements-browser.txt ./
RUN python -m pip install --no-cache-dir -r requirements-browser.txt \
    && mkdir -p /var/lib/evalops \
    && chown pwuser /var/lib/evalops

COPY app.py access_review.py browser_checks.py imaging.py media.py reliability.py ./
COPY static/ static/
COPY models/tiny-genimage-baseline.json models/
COPY tools/check_browser_runtime.py tools/

USER pwuser
EXPOSE 10000
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port \"$PORT\""]
