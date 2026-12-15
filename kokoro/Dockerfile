# Kokoro-82M voice server on the homebox (copied from DIGS Desk / Apxbuild Pod). CPU only; the model is baked in so cold starts download nothing.
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg curl espeak-ng \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir kokoro-onnx==0.6.1 soundfile numpy

RUN mkdir -p /models \
 && curl -fsSL -o /models/kokoro-v1.0.onnx https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx \
 && curl -fsSL -o /models/voices-v1.0.bin  https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin

WORKDIR /app
COPY server.py lexicon.json ./
ENV MODEL_DIR=/models PORT=8080
EXPOSE 8080
CMD ["python", "server.py"]
