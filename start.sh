#!/bin/bash

echo "🚀 Iniciando YouTube Audio Downloader & Transcriber"
echo ""

# Check Python
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 não encontrado. Por favor, instale Python 3."
    exit 1
fi

echo "✅ Python 3 encontrado: $(python3 --version)"

# Check ffmpeg
if ! command -v ffmpeg &> /dev/null; then
    echo "❌ ffmpeg não encontrado. Por favor, instale ffmpeg."
    echo "   Ubuntu/Debian: sudo apt install ffmpeg"
    exit 1
fi

echo "✅ ffmpeg encontrado"

# Check yt-dlp
if ! command -v yt-dlp &> /dev/null; then
    echo "❌ yt-dlp não encontrado. Instalando..."
    pip3 install yt-dlp
fi

echo "✅ yt-dlp encontrado"

# Check Whisper
if ! python3 -c "import whisper" 2>/dev/null; then
    echo "❌ Whisper não encontrado. Por favor, execute a instalação primeiro."
    exit 1
fi

echo "✅ Whisper encontrado"

# Check Flask
if ! python3 -c "import flask" 2>/dev/null; then
    echo "📦 Instalando dependências..."
    pip3 install -r requirements.txt
fi

echo "✅ Dependências instaladas"
echo ""
echo "🌐 Iniciando servidor na porta 9874..."
echo "   Acesse: http://localhost:9874"
echo ""

python3 app.py
