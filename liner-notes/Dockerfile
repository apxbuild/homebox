# Liner notes: sourced fact cards per track for the radio DJ (MusicBrainz, Wikipedia, your notes)
FROM python:3.12-slim
RUN pip install --no-cache-dir mutagen==1.47.0
WORKDIR /app
COPY liner_notes.py .
EXPOSE 8790
CMD ["python", "-u", "liner_notes.py"]
