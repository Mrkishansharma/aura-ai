#!/usr/bin/env bash
set -e

echo "=== AURA Setup ==="

# 1. Copy env if not present
if [ ! -f .env ]; then
    cp .env.example .env
    echo "Created .env from .env.example"
fi

# 2. Create data directories
mkdir -p data/chroma data/uploads
echo "Created data directories"

# 3. Install Python dependencies
echo "Installing Python dependencies..."
pip install -r requirements.txt

# 4. Check if Ollama is installed
if ! command -v ollama &> /dev/null; then
    echo ""
    echo "Ollama is not installed. Install it from: https://ollama.com/download"
    echo "Then run: ollama serve"
    exit 1
fi

# 5. Pull required models
echo ""
echo "Pulling AI models (this may take a while — ~15 GB total)..."
ollama pull qwen2.5:7b
ollama pull deepseek-r1:14b
ollama pull nomic-embed-text

echo ""
echo "=== Setup complete! ==="
echo ""
echo "To start AURA:"
echo "  Terminal 1: ollama serve"
echo "  Terminal 2: python -m server.main"
echo "  Terminal 3: streamlit run ui/app.py"
echo ""
echo "Then open: http://localhost:8501"
