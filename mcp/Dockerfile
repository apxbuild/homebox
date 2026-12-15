FROM python:3.12-slim
RUN pip install --no-cache-dir "mcp>=1.20,<2" "uvicorn>=0.30" requests
WORKDIR /app
COPY server.py .
EXPOSE 8765
CMD ["python", "server.py"]
