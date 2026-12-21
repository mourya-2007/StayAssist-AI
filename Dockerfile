FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TZ=Asia/Kolkata
WORKDIR /srv
COPY requirements-hosted.txt .
RUN pip install --no-cache-dir -r requirements-hosted.txt
COPY *.py hotel.json ./
COPY static ./static
CMD ["sh","-c","exec gunicorn --no-control-socket -w 1 --threads 6 --timeout 60 -b 0.0.0.0:${PORT:-8080} hosted:application"]
