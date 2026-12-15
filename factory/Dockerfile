# Homebox podcast factory: recipes -> research -> script -> Kokoro voice -> master -> cover -> RSS
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir requests==2.32.3 feedparser==6.0.11 pyyaml==6.0.2 pillow==11.0.0 croniter==5.0.1 boto3==1.35.80
WORKDIR /app
COPY factory.py .
EXPOSE 8791
CMD ["python", "-u", "factory.py", "serve"]
