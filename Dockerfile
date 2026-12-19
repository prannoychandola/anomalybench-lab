FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements-hosted.txt .
RUN pip install --no-cache-dir -r requirements-hosted.txt
COPY anomalybench ./anomalybench
COPY data/nab ./data/nab
COPY results ./results
COPY web ./web
RUN python -m anomalybench.benchmark --verify results/nab-v1.1-report.json
RUN useradd --system --uid 10001 demo
USER demo
EXPOSE 10000
CMD ["gunicorn", "--bind", "0.0.0.0:10000", "--workers", "1", "--threads", "2", "--timeout", "90", "--access-logfile", "-", "anomalybench.hosted:create_app()"]
