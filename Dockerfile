FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY deploy/fixed-volume.sh deploy/fixed-volume-remove.sh /app/deploy/
RUN chmod +x /app/deploy/fixed-volume.sh /app/deploy/fixed-volume-remove.sh
COPY manager ./manager
EXPOSE 8000
CMD ["uvicorn", "manager.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--workers", "1"]
