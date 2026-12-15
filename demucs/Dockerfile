# Demucs stem splitter (CPU). Splits a song into vocals / drums / bass / other, or vocals + instrumental.
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir demucs==4.0.1 "numpy<2" soundfile
WORKDIR /work
ENTRYPOINT ["demucs", "-o", "/work/out"]
