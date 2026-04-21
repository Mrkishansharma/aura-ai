FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for PyMuPDF
RUN apt-get update && apt-get install -y --no-install-recommends \
    libmupdf-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Data directory will be mounted as a volume
RUN mkdir -p /app/data/chroma /app/data/uploads

EXPOSE 8000

CMD ["python", "-m", "server.main"]
