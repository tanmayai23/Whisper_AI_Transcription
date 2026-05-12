FROM python:3.11-slim

WORKDIR /app

# Install Python deps first (layer-cached unless requirements.txt changes)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY backend/ backend/
COPY frontend/ frontend/
COPY run_local.py .
COPY .env.example .

# Pre-create writable directories
RUN mkdir -p outputs whisper_models

# Default config — override with docker run -e or docker-compose env_file
ENV HOST=0.0.0.0
ENV PORT=7860
ENV WHISPER_MODEL_SIZE=small
ENV WHISPER_DEVICE=auto
ENV WHISPER_DOWNLOAD_ROOT=/app/whisper_models
ENV OUTPUT_DIR=/app/outputs
ENV OUTPUT_TTL_HOURS=2
ENV MAX_UPLOAD_MB=500

EXPOSE 7860

CMD ["python", "run_local.py"]
