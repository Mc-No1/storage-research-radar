FROM python:3.12-slim
WORKDIR /app
COPY server.py ./server.py
COPY radar/ ./radar/
COPY web/ ./web/
ENV PORT=8080 HOST=0.0.0.0 PYTHONUNBUFFERED=1
RUN mkdir -p /app/data/backups
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=3)"
CMD ["python", "server.py"]
